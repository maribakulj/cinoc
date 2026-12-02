"""Outillage de la tranche 2 (K3, enregistrement par étape).

Ce module regroupe, en un seul endroit, tout ce que les tests de la tranche
supposent de l'API **à venir** : l'endroit où l'on renomme si l'implémentation
choisit un autre nom que celui que le contrat laisse libre. Il ne calcule rien
de ce qu'il vérifie : aucune fonction ici ne « devine » un champ absent, elle
lève ``ContratNonImplemente`` (une ``NotImplementedError``) qui nomme le champ
et le paragraphe de ``CONTRATS.md`` ; le test est collecté, rouge, lisible.

Ce que le contrat **fixe** (§ 2.2) et que les tests lisent :

- ``StepRecord(step_id, outcome, reason, message, artifacts, usage,
  served_models, definition, lookup_key, produced_in)`` ;
- ``DocumentExecution(steps)`` ; ``RunContext.workspace_uri =
  <ws>/<pipeline>/<step_id>/`` ; ``RunMode = fresh | resume | rescore`` ;
  ``repetition_id`` ; ``reread`` ; ``produced_in = (run_id, repetition_id)``.

Ce qu'il **ne fixe pas**, et que ce module centralise :

- où les enregistrements sont rangés : ``enregistrements`` les relit **du
  disque** en cherchant tout objet JSON qui porte ``step_id`` **et**
  ``lookup_key`` (les deux noms du contrat), quel que soit le fichier ;
- comment un run reçoit son mode, son identifiant de répétition et son cache :
  ``lancer`` (``mode=``, ``repetition_id=``, ``resume_store=``) ;
- où le ``RunResult`` publie ``reread`` et ``produced_in`` : ``observations``
  parcourt le JSON du résultat.

Les briques (``Brique``) sont des modules tiers écrits comme le documente
``cinoc.adapters.extension`` : branchés par ``discover_plugins`` (entry-points
simulés), exécutés par ``cinoc.app.run``. Seules les pannes sont simulées.
"""

from __future__ import annotations

import hashlib
import inspect
import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cinoc.adapters.extension import (
    AdapterStepError,
    Artifact,
    ArtifactType,
    Param,
    RunContext,
    RunControl,
    StepOutput,
    compute_content_hash,
    workspace_artifact_path,
)
from cinoc.app import run
from cinoc.app.modules.registry import ModuleRegistry
from cinoc.app.resume import ResumeStore
from cinoc.domain.documents import DocumentRef
from cinoc.domain.errors import UNDECLARED
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec
from cinoc.domain.usage import LineOutcomes, ResourceUsage
from cinoc.evaluation.result import RunResult
from tests.adversarial._contrat import ContratNonImplemente, exige
from tests.adversarial.applicabilite_echecs._kit import registry_with

T = ArtifactType

#: Les champs qu'un ``StepRecord`` porte en tranche 2 (CONTRATS.md § 2.2) —
#: ``environment`` relève de la tranche 3 et n'est jamais lu ici.
CHAMPS_RECORD = (
    "step_id",
    "outcome",
    "reason",
    "message",
    "artifacts",
    "usage",
    "served_models",
    "definition",
    "lookup_key",
    "produced_in",
)

_SUFFIXES = {T.IMAGE: "png", T.CONFIDENCES: "json", T.DECISIONS: "json"}


def sha(octets: bytes) -> str:
    """Empreinte SHA-256 (référence indépendante : ``hashlib``)."""
    return hashlib.sha256(octets).hexdigest()


# --------------------------------------------------------------------------
# Briques tierces
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Appel:
    """Ce qu'une brique reçoit pour un document, et son rang."""

    brique: str
    document_id: str
    params: Mapping[str, object]
    entrees: Mapping[ArtifactType, Artifact]
    workspace_uri: str | None
    pipeline: str
    rang: int  # n-ième appel de cette brique pour ce document (1-based)
    control: RunControl

    def entree(self, type_: ArtifactType) -> bytes:
        """Octets de l'artefact consommé de ce type (relus sur disque)."""
        uri = self.entrees[type_].uri
        assert uri is not None
        return Path(uri).read_bytes()


Contenu = Callable[[Appel], "str | bytes | AdapterStepError"]


@dataclass
class Brique:
    """Module ``in_type → out_type`` (+ sorties annexes), écrit comme un tiers.

    ``contenu(appel)`` rend le contenu de la sortie principale, ou l'erreur
    typée à lever. ``troncature``/``partielle`` rendent le motif que le module
    déclare (ou ``None``) ; ``servi`` les modèles que le fournisseur dit avoir
    servis ; ``avant`` est un point d'accroche appelé avant l'écriture ;
    ``fichiers_declares`` alimente le hook facultatif ``unit_inputs``.
    ``ecrits`` garde ``(document, chemin, sha256 à l'écriture)`` de chaque
    fichier écrit : de quoi vérifier, après coup, qu'aucun ne l'a été en place
    par une autre étape.
    """

    name: str
    contenu: Contenu
    in_type: ArtifactType = T.IMAGE
    out_type: ArtifactType = T.RAW_TEXT
    extras: Mapping[ArtifactType, Callable[[Appel], str | bytes]] = field(
        default_factory=dict
    )
    usage: ResourceUsage | None = None
    version: str = "1.0"
    troncature: Callable[[Appel], str | None] | None = None
    partielle: Callable[[Appel], str | None] | None = None
    servi: Callable[[Appel], tuple[str, ...] | None] | None = None
    lignes: LineOutcomes | None = None
    avant: Callable[[Appel], None] | None = None
    fichiers_declares: Callable[[DocumentRef], Sequence[Path]] | None = None
    appels: list[Appel] = field(default_factory=list)
    ecrits: list[tuple[str, str, str]] = field(default_factory=list)

    @property
    def input_types(self) -> frozenset[ArtifactType]:
        return frozenset({self.in_type})

    @property
    def output_types(self) -> frozenset[ArtifactType]:
        return frozenset({self.out_type, *self.extras})

    @property
    def documents(self) -> list[str]:
        """Les documents des appels, dans l'ordre."""
        return [a.document_id for a in self.appels]

    def unit_inputs(self, document: DocumentRef) -> list[Path]:
        if self.fichiers_declares is None:
            return []
        return list(self.fichiers_declares(document))

    def execute(
        self,
        inputs: Mapping[ArtifactType, Artifact],
        params: Mapping[str, object],
        context: RunContext,
        control: RunControl,
    ) -> StepOutput:
        control.raise_if_cancelled()
        document = context.document_id
        appel = Appel(
            brique=self.name,
            document_id=document,
            params=dict(params),
            entrees=dict(inputs),
            workspace_uri=context.workspace_uri,
            pipeline=context.pipeline_name,
            rang=1 + self.documents.count(document),
            control=control,
        )
        self.appels.append(appel)
        if self.avant is not None:
            self.avant(appel)
            control.raise_if_cancelled()
        produit = self.contenu(appel)
        if isinstance(produit, AdapterStepError):
            raise produit
        assert context.workspace_uri is not None
        contenus: dict[ArtifactType, str | bytes] = {self.out_type: produit}
        contenus.update({t: f(appel) for t, f in self.extras.items()})
        artefacts: dict[ArtifactType, Artifact] = {}
        for type_, brut in contenus.items():
            octets = brut.encode("utf-8") if isinstance(brut, str) else brut
            label = self.name.replace(":", "_")
            if type_ is not self.out_type:
                label += f".{type_.value}"
            chemin = workspace_artifact_path(
                context.workspace_uri, document, label, _SUFFIXES.get(type_, "txt")
            )
            chemin.write_bytes(octets)
            self.ecrits.append((document, str(chemin), sha(octets)))
            artefacts[type_] = Artifact(
                id=f"{document}:{self.name}:{type_.value}",
                document_id=document,
                type=type_,
                uri=str(chemin),
                content_hash=compute_content_hash(octets),
            )
        return StepOutput(
            artifacts=artefacts,
            usage=self.usage,
            truncation=None if self.troncature is None else self.troncature(appel),
            served_models=UNDECLARED if self.servi is None else self.servi(appel),  # type: ignore[arg-type]
            partial=None if self.partielle is None else self.partielle(appel),
            line_outcomes=self.lignes,
        )


def avec_params(*params: Param) -> type[Brique]:
    """Une ``Brique`` qui déclare ses réglages (``PARAMS``, ``pipeline.params``)."""
    return type("BriqueDeclarante", (Brique,), {"PARAMS": tuple(params)})


def texte(valeur: str) -> Contenu:
    """Contenu constant."""
    return lambda _appel: valeur


def par_document(valeurs: Mapping[str, str]) -> Contenu:
    """Contenu propre à chaque document."""
    return lambda appel: valeurs[appel.document_id]


def echoue(
    message: str = "refus du fournisseur",
    *,
    billed: ResourceUsage | None = None,
    documents: frozenset[str] | None = None,
    cette_fois: Callable[[Appel], bool] | None = None,
    sinon: str = "ok",
) -> Contenu:
    """Lève ``AdapterStepError`` (facture comprise) pour ``documents`` (tous si
    ``None``) et, si ``cette_fois`` est donné, seulement quand il rend vrai."""

    def contenu(appel: Appel) -> str | AdapterStepError:
        vise = documents is None or appel.document_id in documents
        if vise and (cette_fois is None or cette_fois(appel)):
            return AdapterStepError(message, billed=billed)
        return sinon

    return contenu


# --------------------------------------------------------------------------
# Specs
# --------------------------------------------------------------------------


def etape(
    step_id: str,
    brique: Brique,
    *,
    params: Mapping[str, str | int | float | bool] | None = None,
    inputs_from: Mapping[ArtifactType, str] | None = None,
    sorties: Sequence[ArtifactType] | None = None,
    kind: str | None = None,
) -> PipelineStep:
    """Une étape qui exécute ``brique`` ; ses sorties **déclarées** sont, sauf
    ``sorties``, celles de la brique."""
    declarees = (
        tuple(sorties) if sorties is not None else (brique.out_type, *brique.extras)
    )
    return PipelineStep(
        id=step_id,
        kind=kind or ("ocr" if brique.in_type is T.IMAGE else "correction"),
        adapter_name=brique.name,
        params=dict(params or {}),
        input_types=(brique.in_type,),
        output_types=declarees,
        inputs_from=dict(inputs_from or {}),
    )


def pipeline(nom: str, *etapes: PipelineStep) -> PipelineSpec:
    return PipelineSpec(name=nom, initial_inputs=(T.IMAGE,), steps=etapes)


def avec_run_id(spec: RunSpec, run_id: str) -> RunSpec:
    return spec.model_copy(update={"run_id": run_id})


def avec_kwargs(
    spec: RunSpec, adapter: str, **reglages: str | int | float | bool
) -> RunSpec:
    """``spec`` + des ``adapter_kwargs`` pour ``adapter`` (réglages saisis)."""
    return spec.model_copy(
        update={"adapter_kwargs": {**spec.adapter_kwargs, adapter: dict(reglages)}}
    )


def registre(*briques: Brique) -> ModuleRegistry:
    """Socle + briques branchées par la découverte d'entry-points."""
    return registry_with(*briques)


# --------------------------------------------------------------------------
# Lancer un run (mode, répétition, cache)
# --------------------------------------------------------------------------


def lancer(
    spec: RunSpec,
    briques: Sequence[Brique] | ModuleRegistry,
    *,
    cache: Path | None = None,
    mode: str | None = None,
    repetition_id: int = 0,
    control: RunControl | None = None,
    code_version: str = "ce",
) -> RunResult:
    """``cinoc.app.run`` en séquentiel (``max_workers=1``).

    ``cache`` : dossier du cache de reprise (``resume_store``). ``mode`` :
    ``fresh`` / ``resume`` / ``rescore`` (``RunMode``, ``cinoc.app.resume``) ;
    défaut ``fresh`` ; ``resume`` et ``rescore`` exigent un cache (§ 2.2,
    précisions de la tranche 2). ``repetition_id`` : entier, défaut 0. Tant que
    ``run`` n'a pas ces paramètres, le banc traduit pour que les tests échouent
    sur leur substance : ``resume`` et le défaut sont le comportement d'un
    ``resume_store`` sans ``offline``, ``rescore`` est ``offline=True`` ; un
    ``fresh`` **explicite** et un ``repetition_id`` non nul, sans équivalent
    actuel, lèvent ``ContratNonImplemente``.
    """
    registry = briques if isinstance(briques, ModuleRegistry) else registre(*briques)
    parametres = inspect.signature(run).parameters
    options: dict[str, Any] = {}
    if "mode" in parametres:
        options["mode"] = mode or "fresh"
    elif mode == "rescore":
        options["offline"] = True
    elif mode == "fresh":
        raise ContratNonImplemente(
            "run() n'a pas de paramètre `mode` : le mode `fresh` "
            "(RunMode, CONTRATS.md § 2.2) n'a pas d'équivalent actuel"
        )
    if "repetition_id" in parametres:
        options["repetition_id"] = repetition_id
    elif repetition_id:
        raise ContratNonImplemente(
            "run() n'a pas de paramètre `repetition_id` "
            "(CONTRATS.md § 2.2, « Répétitions »)"
        )
    if cache is not None:
        options["resume_store"] = ResumeStore(cache)
    if control is not None:
        options["control"] = control
    return run(
        spec, registry=registry, code_version=code_version, max_workers=1, **options
    )


# --------------------------------------------------------------------------
# Relire le disque : enregistrements, fichiers, observations
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Enregistrement:
    """Un ``StepRecord`` relu du disque (JSON brut) et le fichier qui le porte."""

    brut: dict[str, Any]
    fichier: Path

    @property
    def step_id(self) -> str:
        return str(self.brut["step_id"])

    @property
    def cle(self) -> str:
        return str(self.brut["lookup_key"])

    @property
    def issue(self) -> str | None:
        valeur = self.brut.get("outcome")
        return None if valeur is None else str(valeur)

    @property
    def artefacts(self) -> list[dict[str, Any]]:
        brut = self.brut.get("artifacts") or {}
        valeurs = brut.values() if isinstance(brut, dict) else brut
        return [a for a in valeurs if isinstance(a, dict)]

    @property
    def documents(self) -> set[str]:
        return {str(a["document_id"]) for a in self.artefacts if "document_id" in a}


def _objets(valeur: object) -> Iterator[dict[str, Any]]:
    if isinstance(valeur, dict):
        yield valeur
        for sous in valeur.values():
            yield from _objets(sous)
    elif isinstance(valeur, list):
        for sous in valeur:
            yield from _objets(sous)


def fichiers(dossier: Path) -> list[Path]:
    """Tous les fichiers réguliers sous ``dossier`` (temporaires compris)."""
    return sorted(p for p in dossier.rglob("*") if p.is_file())


def enregistrements(dossier: Path, *, exiger: bool = True) -> list[Enregistrement]:
    """Les ``StepRecord`` **relus du disque** : tout objet JSON qui porte
    ``step_id`` et ``lookup_key`` (les deux noms du contrat, § 2.2).

    Lève ``ContratNonImplemente`` quand le dossier n'en contient aucun (sauf
    ``exiger=False``) : sans enregistrement par étape sur disque, aucun des
    invariants de reprise ne se lit. Les doublons (même fichier, même clé) sont
    dédoublonnés.
    """
    trouves: dict[tuple[Path, str, str], Enregistrement] = {}
    for chemin in fichiers(dossier):
        try:
            contenu = json.loads(chemin.read_bytes())
        except (OSError, ValueError):
            continue
        for objet in _objets(contenu):
            if "step_id" in objet and "lookup_key" in objet:
                enr = Enregistrement(objet, chemin)
                trouves[(chemin, enr.step_id, enr.cle)] = enr
    if not trouves and exiger:
        raise ContratNonImplemente(
            f"aucun enregistrement par étape sous {dossier} : aucun objet JSON "
            "ne porte `step_id` et `lookup_key` (CONTRATS.md § 2.2, StepRecord)"
        )
    return list(trouves.values())


def cles(dossier: Path) -> dict[tuple[str, str], str]:
    """``{(document, step_id) : lookup_key}`` des enregistrements qui portent
    des artefacts (un document par enregistrement)."""
    resultat: dict[tuple[str, str], str] = {}
    for enr in enregistrements(dossier):
        for document in enr.documents:
            resultat[(document, enr.step_id)] = enr.cle
    return resultat


def empreintes(dossier: Path) -> dict[str, list[Path]]:
    """``{sha256 : fichiers}`` de **tous** les fichiers de ``dossier`` — l'oracle
    indépendant du contenu réellement écrit."""
    trouve: dict[str, list[Path]] = {}
    for chemin in fichiers(dossier):
        trouve.setdefault(sha(chemin.read_bytes()), []).append(chemin)
    return trouve


def blobs_manquants(dossier: Path) -> list[str]:
    """Les artefacts des enregistrements dont **aucun fichier** du dossier n'a
    l'empreinte enregistrée (absent, partiel ou écrasé) : ``étape:empreinte``."""
    presents = empreintes(dossier)
    manque: list[str] = []
    for enr in enregistrements(dossier, exiger=False):
        for artefact in enr.artefacts:
            attendu = artefact.get("content_hash")
            if attendu is not None and attendu not in presents:
                manque.append(f"{enr.step_id}:{str(attendu)[:12]}")
    return manque


def lignes_d_execution(resultat: RunResult) -> list[dict[str, Any]]:
    """Les lignes d'exécution (document × pipeline) du JSON du résultat."""
    donnees = json.loads(resultat.model_dump_json())
    return list(donnees["usage"])


def observations_de_ligne(ligne: dict[str, Any], champ: str) -> list[dict[str, Any]]:
    """Les objets d'une ligne d'exécution qui portent ``champ``."""
    return [objet for objet in _objets(ligne) if champ in objet]


@dataclass
class Espion:
    """Ce que ``PipelineExecutor.execute_document`` a rendu — ou levé — pendant
    un run : le seul producteur public d'une ``DocumentExecution``."""

    executions: list[Any] = field(default_factory=list)
    erreurs: list[BaseException] = field(default_factory=list)
    #: Octets de chaque artefact (par ``uri``) **au moment où l'exécution est
    #: rendue** : le workspace est effacé à la fin du run.
    octets: dict[str, bytes] = field(default_factory=dict)

    def photographier(self, execution: Any) -> None:
        """Relit les fichiers des artefacts des records et du pool, tant que le
        workspace existe (un attribut absent n'est pas une erreur ici : c'est
        le test qui le lira et dira ce qui manque)."""
        artefacts: list[Artifact] = []
        for record in getattr(execution, "steps", ()):
            propres = getattr(record, "artifacts", {})
            artefacts.extend(
                propres.values() if hasattr(propres, "values") else propres
            )
        try:
            artefacts.extend(execution.artifacts.values())
        except AttributeError:
            pass
        for artefact in artefacts:
            if artefact.uri is not None and Path(artefact.uri).is_file():
                self.octets[artefact.uri] = Path(artefact.uri).read_bytes()

    def texte(self, artefact: Artifact) -> str:
        """Le contenu texte d'un artefact tel qu'il était à la sortie de l'étape."""
        assert artefact.uri is not None
        return self.octets[artefact.uri].decode("utf-8")

    def une(self) -> Any:
        """L'unique ``DocumentExecution`` observée, ou un échec lisible."""
        if self.erreurs and not self.executions:
            erreur = self.erreurs[0]
            raise AssertionError(
                "l'exécuteur a levé "
                f"{type(erreur).__name__}({erreur}) au lieu de rendre une "
                "DocumentExecution dont le dernier record est `failed` "
                "(CONTRATS.md § 2.2, F2)"
            )
        assert len(self.executions) == 1, (
            f"{len(self.executions)} DocumentExecution observées, 1 attendue"
        )
        return self.executions[0]


def espionner(monkeypatch: Any) -> Espion:
    """Observe ``PipelineExecutor.execute_document`` (``monkeypatch`` le remet)."""
    from cinoc.pipeline.executor import PipelineExecutor

    espion = Espion()
    original = PipelineExecutor.execute_document

    def observe(self: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            rendu = original(self, *args, **kwargs)
        except BaseException as erreur:
            espion.erreurs.append(erreur)
            raise
        espion.executions.append(rendu)
        espion.photographier(rendu)
        return rendu

    monkeypatch.setattr(PipelineExecutor, "execute_document", observe)
    return espion


def etapes(execution: object) -> tuple[Any, ...]:
    """Les ``StepRecord`` des étapes du pipeline, dans l'ordre. Les entrées
    initiales ne sont **pas** une étape : aucun record ``__initial__`` (précisions
    de la tranche 2)."""
    from cinoc.domain.pipeline import INITIAL_STEP_ID

    steps = exige(execution, "steps", "§ 2.2, DocumentExecution(steps)")
    ids = [getattr(r, "step_id", None) for r in steps]
    assert INITIAL_STEP_ID not in ids, (
        f"un record {INITIAL_STEP_ID!r} existe : les entrées initiales sont des "
        "unit_inputs, pas une étape (CONTRATS.md, précisions de la tranche 2)"
    )
    return tuple(steps)


def lire(objet: object, attribut: str, ou: str) -> Any:
    """``exige`` (``tests/adversarial/_contrat.py``), importé ici pour les tests."""
    return exige(objet, attribut, ou)


__all__ = [
    "CHAMPS_RECORD",
    "Appel",
    "Brique",
    "ContratNonImplemente",
    "Enregistrement",
    "Espion",
    "avec_kwargs",
    "avec_params",
    "avec_run_id",
    "blobs_manquants",
    "cles",
    "echoue",
    "empreintes",
    "enregistrements",
    "espionner",
    "etapes",
    "etape",
    "fichiers",
    "lancer",
    "lignes_d_execution",
    "lire",
    "observations_de_ligne",
    "par_document",
    "pipeline",
    "registre",
    "sha",
    "texte",
]
