"""Pont YAML ⇄ specs (couche 6) : lire un ``RunSpec``, écrire un corpus.

Un run est décrit par un fichier YAML, **validé** par Pydantic
(``RunSpec.model_validate`` — ``extra="forbid"`` rejette les clés inconnues),
puis dont les **chemins sont sécurisés** (``validated_path``, relatifs au dossier
du fichier ou à ``base_dir``). **Aucune résolution de classe d'adapter** ici : le
registre résout ``adapter_name → Module`` au runtime (journal D-010) — donc pas
d'import de chemin pointé arbitraire.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import ValidationError

from cinoc.app.ladder import check_ladders
from cinoc.app.security import PathSecurityError, validated_path
from cinoc.app.spec_coherence import (
    check_probes,
    check_transcription,
    check_view_profiles,
)
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef
from cinoc.domain.errors import CinocError
from cinoc.domain.run_spec import RunSpec


class RunSpecError(CinocError):
    """Le fichier de run est illisible ou ne décrit pas un ``RunSpec`` valide."""


class _Identifier(str):
    """Une chaîne qui s'écrit **toujours** entre guillemets en YAML.

    ``0009`` n'est pas un entier pour PyYAML (YAML 1.1 : chiffre non octal),
    qui l'écrit donc nu — mais un lecteur YAML 1.2 y lit l'entier 9, et
    ``0003`` est un octal pour qui suit 1.1. Un identifiant de document ne
    doit dépendre d'aucune de ces règles (pilote D-281, D21).
    """


def _represent_identifier(
    dumper: yaml.representer.BaseRepresenter, value: object
) -> yaml.Node:
    return dumper.represent_scalar("tag:yaml.org,2002:str", str(value), style="'")


class _CorpusDumper(yaml.SafeDumper):
    """``SafeDumper`` qui cite les identifiants (``_Identifier``)."""

    yaml_representers = {
        **yaml.SafeDumper.yaml_representers,
        _Identifier: _represent_identifier,
    }


def load_run_spec(
    path: str | Path,
    *,
    base_dir: str | Path | None = None,
    truths_must_exist: bool = True,
) -> RunSpec:
    """Charge un ``RunSpec`` depuis un YAML, chemins sécurisés sous ``base_dir``.

    ``truths_must_exist`` : les vérités terrain se lisent à l'évaluation, donc leur
    existence est exigée dès le chargement (erreur claire). ``False`` pour une spec
    dont on ne lit que les **vues** — ``archive rescore --spec`` : les vérités terrain
    sont celles de l'archive, la spec ne les porte que pour être comparées à elles."""
    yaml_path = Path(path)
    base = Path(base_dir) if base_dir is not None else yaml_path.parent
    try:
        raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise RunSpecError(f"YAML illisible : {exc}.") from exc
    if not isinstance(raw, dict):
        raise RunSpecError("YAML : un objet est attendu à la racine.")
    try:
        spec = RunSpec.model_validate(raw)
    except ValidationError as exc:
        raise RunSpecError(f"RunSpec invalide : {exc}.") from exc
    except CinocError as exc:
        # Un refus de validation de la spec qui n'est pas une ValidationError
        # (étape sans sortie, cible de vue invalide) : même erreur de chargement.
        raise RunSpecError(f"RunSpec invalide : {exc}") from exc
    try:
        # Les déclarations qui se lisent dans les données de cinoc (conventions,
        # profils définis par une vue) se refusent au chargement.
        check_transcription(spec)
        check_view_profiles(spec)
        check_ladders(spec)
    except CinocError as exc:
        raise RunSpecError(f"RunSpec invalide : {exc}") from exc
    secured = _secure_paths(spec, base, truths_must_exist)
    if truths_must_exist:
        # Les sondes de fidélité se lisent dans la vérité terrain : chemins résolus.
        try:
            check_probes(secured)
        except CinocError as exc:
            raise RunSpecError(f"RunSpec invalide : {exc}") from exc
    return secured


def load_corpus_spec(path: str | Path) -> CorpusSpec:
    """Charge le **corpus seul** d'un YAML (clé ``corpus``), chemins sécurisés.

    C'est le fichier qu'écrit ``cinoc corpus import`` : une recette lancée en
    ligne de commande (``cinoc run CORPUS --recipe NOM``) y prend son corpus,
    comme le web le prend dans son dépôt. Un fichier qui décrit **aussi** des
    pipelines ou une évaluation est refusé : deux descriptions d'un même run,
    dont l'une serait ignorée en silence.
    """
    yaml_path = Path(path)
    try:
        raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise RunSpecError(f"YAML illisible : {exc}.") from exc
    if not isinstance(raw, dict) or "corpus" not in raw:
        raise RunSpecError("YAML : une clé `corpus` est attendue à la racine.")
    autres = sorted(set(raw) - {"corpus"})
    if autres:
        raise RunSpecError(
            f"{yaml_path.name} décrit aussi {autres} : une recette fournit les "
            "pipelines et la notation, le fichier ne doit porter que `corpus`."
        )
    try:
        corpus = CorpusSpec.model_validate(raw["corpus"])
    except ValidationError as exc:
        raise RunSpecError(f"corpus invalide : {exc}.") from exc
    base = yaml_path.parent
    documents = tuple(_secure_document(doc, base) for doc in corpus.documents)
    return corpus.model_copy(update={"documents": documents})


def _secure_paths(spec: RunSpec, base: Path, truths_must_exist: bool) -> RunSpec:
    documents = tuple(
        _secure_document(doc, base, truths_must_exist) for doc in spec.corpus.documents
    )
    corpus = spec.corpus.model_copy(update={"documents": documents})
    return spec.model_copy(update={"corpus": corpus})


def _secure_document(
    document: DocumentRef, base: Path, truths_must_exist: bool = True
) -> DocumentRef:
    # Une image **distante** (corpus curé : référence http/https épinglée) passe
    # telle quelle — l'orchestrateur la matérialise au run via le fetch durci
    # (anti-SSRF + plafond). ``validated_path`` ne garde que les chemins locaux.
    raw_image = document.image_uri
    if raw_image is not None and raw_image.startswith(("http://", "https://")):
        image_uri: str | None = raw_image
    else:
        image_uri = (
            str(validated_path(raw_image, base)) if raw_image is not None else None
        )
    # La vérité-terrain est lue par l'évaluation : exiger son existence dès le
    # chargement donne une erreur claire (RunSpecError) au lieu d'un OSError
    # opaque en plein run. L'image, elle, n'est pas exigée ici — certains modules
    # (precomputed) ne la lisent pas, et tesseract signale clairement son absence.
    try:
        ground_truths = tuple(
            truth.model_copy(
                update={
                    "uri": str(
                        validated_path(truth.uri, base, must_exist=truths_must_exist)
                    ),
                    # Les zones exclues d'une VT (D-322) : un chemin utilisateur,
                    # sécurisé comme elle.
                    "exclusions": None
                    if truth.exclusions is None
                    else str(
                        validated_path(
                            truth.exclusions, base, must_exist=truths_must_exist
                        )
                    ),
                }
            )
            for truth in document.ground_truths
        )
    except PathSecurityError as exc:
        # Le chemin seul (« 0000.gt.txt ») ne dit pas contre quoi il a été
        # cherché : un bloc ``corpus:`` collé dans un fichier de run d'un autre
        # dossier échouait sans que le message dise pourquoi (D-281, D21).
        raise PathSecurityError(
            f"vérité terrain du document {document.id!r} : {exc} Les chemins "
            f"relatifs se lisent depuis le dossier du fichier de run ({base})."
        ) from exc
    return document.model_copy(
        update={"image_uri": image_uri, "ground_truths": ground_truths}
    )


def dump_corpus_spec(spec: CorpusSpec, path: str | Path) -> Path:
    """Écrit ``spec`` en YAML sous la clé ``corpus`` — le bloc d'un ``RunSpec``.

    **Pourquoi la clé et pas l'objet nu** : un ``RunSpec`` refuse les clés
    inconnues, donc un fichier corpus se colle tel quel dans un fichier de run,
    ou se complète de ``pipelines:`` et ``evaluation:``. Un objet nu obligerait à
    le ré-indenter à la main.

    **Chemins relatifs au fichier écrit** : l'import matérialise des images sous
    un dossier, et un chemin absolu rendrait le corpus intransportable d'une
    machine à l'autre. ``load_run_spec`` résout les relatifs contre le dossier du
    YAML — la boucle est donc fermée. Les URI **distantes** (``http``/``https``,
    corpus curé à références épinglées) passent inchangées : les réécrire n'aurait
    aucun sens.
    """
    cible = Path(path)
    # Résolue : l'importeur rend des chemins résolus, et ``--dest corpus``
    # (relatif) les laissait absolus faute de pouvoir les y rapporter (D-305).
    base = cible.parent.resolve()
    documents = [
        _relative_document(document, base) for document in spec.documents
    ]
    charge = {
        "corpus": {
            "name": _Identifier(spec.name),
            "documents": documents,
            **({"metadata": dict(spec.metadata)} if spec.metadata else {}),
        }
    }
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text(
        yaml.dump(
            charge, Dumper=_CorpusDumper, allow_unicode=True, sort_keys=False
        ),
        encoding="utf-8",
    )
    return cible


def _relative_document(document: DocumentRef, base: Path) -> dict[str, object]:
    entree: dict[str, object] = {"id": _Identifier(document.id)}
    if document.image_uri is not None:
        entree["image_uri"] = _portable_uri(document.image_uri, base)
    if document.ground_truths:
        entree["ground_truths"] = [
            {
                "type": truth.type.value,
                "uri": _portable_uri(truth.uri, base),
                # Écrites quand elles existent : un corpus relu les perdait sinon,
                # comme il perdait la grappe (D-318, D-322).
                **(
                    {"exclusions": _portable_uri(truth.exclusions, base)}
                    if truth.exclusions is not None
                    else {}
                ),
            }
            for truth in document.ground_truths
        ]
    if document.cluster is not None:
        # La grappe porte l'unité statistique (D-315) : la perdre en écrivant le
        # YAML rendait les pages d'un même volume indépendantes au run (D-318).
        entree["cluster"] = document.cluster
    if document.metadata:
        entree["metadata"] = dict(document.metadata)
    if document.probes:
        # Les sondes de fidélité déclarées (D-452) : les perdre à l'écriture ferait
        # taire ``rewrite_rate`` au corpus relu.
        entree["probes"] = [
            probe.model_dump(mode="json") for probe in document.probes
        ]
    return entree


def _portable_uri(uri: str, base: Path) -> str:
    """Chemin local → relatif à ``base`` (POSIX) ; URI distante → inchangée."""
    if uri.startswith(("http://", "https://")):
        return uri
    chemin = Path(uri)
    try:
        return chemin.resolve().relative_to(base).as_posix()
    except ValueError:
        # Hors du dossier du YAML (l'utilisateur a choisi deux emplacements
        # sans rapport) : on garde l'absolu plutôt qu'une chaîne de « .. »
        # qui casserait au premier déplacement.
        return chemin.as_posix()


__all__ = ["RunSpecError", "dump_corpus_spec", "load_corpus_spec", "load_run_spec"]
