"""L'**archive** d'une campagne : un sac BagIt scellé (couche 6, K4).

``CONTRATS.md`` § 2.3 a, b, e. Le cache (``app.resume``) est mutable et jetable ;
l'archive est ce qu'on **publie** : un sac `BagIt <https://www.rfc-editor.org/rfc/rfc8493>`_
dont tout le contenu est sous ``data/`` ::

    data/spec.json            la spec, sans chemin d'origine ni secret
    data/run_result.json      le RunResult du run, octet pour octet
    data/observations.json    les records d'étape de chaque unité (définition,
                              environnement, artefacts) — ce qui a été noté
    data/environment.json     l'union des environnements des étapes du run (le
                              manifeste en publie l'empreinte, D9)
    data/objects/<sha256>.*   les sorties des étapes et les images du corpus
    data/ground_truth/<sha256>.*   les vérités terrain

**Intégrité, pas authenticité** (§ 2.3 a). BagIt dit que les octets sont ceux que le
sac liste ; il ne dit ni qu'ils sont immuables ni qui les a écrits. Donc :

- Cinoc **n'écrit jamais** dans une archive scellée, et la **vérifie à chaque
  lecture** (``bagit.Bag.validate`` re-hache tout ; chaque lecture d'un fichier
  re-hache le fichier) — un blob altéré sans que sa taille ni sa date bougent, un
  mode 0444 remis après coup, ne passent pas ;
- la lecture refuse **tout fichier hors des manifestes** et des fichiers de tags
  standard — ``bagit`` ne voit pas un fichier ajouté à la racine —, les liens
  symboliques, les liens durs (``st_nlink > 1``) hors option, ``fetch.txt``, un
  manifeste qui nomme un fichier hors du sac ;
- l'**authenticité** tient à l'**empreinte racine** : le SHA-256 du ``tagmanifest``,
  rendu au scellement, jamais écrit dans le sac, **transmise par un canal
  indépendant** (citée dans un commit, dans la provenance publiée d'une campagne, ou
  gardée par l'utilisateur) et comparée **seulement quand elle est fournie**. Le
  fichier voisin ``<archive>.anchor`` n'est qu'une commodité : il s'altère avec
  l'archive. Un attaquant qui modifie le sac et régénère ses manifestes obtient un
  sac valide pour BagIt : seule l'ancre indépendante le refuse. La signature est
  hors 1.0 (O9) ;
- une archive est validée **sémantiquement** : chaque scalaire se recalcule exactement
  depuis sa statistique, chaque agrégat depuis les observations
  (``evaluation.consistency``), à égalité stricte.

**Quatre opérations, quatre noms** (§ 2.3 d ; arbitrage du 29/11). Aucune n'écrit
l'archive.

- *Relecture* (:attr:`Archive.run_result`) : rien ne s'exécute ni ne se recalcule ;
  les octets sont ceux du run.
- *Reproduction métrologique* (:meth:`Archive.reproduce`) : sous le **même
  protocole** (même ``ProtocolDefinition``), l'évaluation est refaite depuis les
  sorties archivées, et **chaque statistique suffisante, chaque scalaire, chaque
  agrégat** doit égaler celui de l'archive — égalité stricte, aucune tolérance ; un
  écart, ou un protocole différent, est refusé. L'écart d'environnement n'est pas
  un échec : il est publié (``protocol_environment``).
- *Réévaluation* (:meth:`Archive.rescore`) : l'évaluation seule, depuis l'archive,
  éventuellement sous un **autre** protocole ; nouvelles identités avec filiation
  (``RunManifest.derived_from`` = l'empreinte racine), jamais sous l'identité
  d'origine, aucun coût moteur.
- *Réexécution des moteurs* (:meth:`Archive.rerun`) : les moteurs rejoués sur les
  entrées de l'archive — de **nouvelles sorties**. Aucune identité n'est promise pour
  un moteur stochastique (LLM, échantillonnage), seulement pour un moteur
  déterministe sous définition **et** environnement identiques. Une brique qui lit
  un fichier **voisin du corpus** (une sortie pré-calculée) ne se rejoue pas depuis
  l'archive seule : ce fichier n'y est pas.

**Authenticité** (voir plus haut) : ``<archive>.anchor`` n'est qu'une commodité —
altérable avec l'archive —, jamais un ancrage de confiance. :meth:`Archive.open` dit
``anchor_checked`` : sans ancre fournie, la conclusion est **intégrité seulement**.

**Mutualisation** (§ 2.3 b). Un blob du cache entre dans le sac par reflink
(copie-sur-écriture) quand le système de fichiers le permet, sinon par copie ; le
lien dur n'existe que sur option (``sharing="lien_dur"``) — il lie les copies : une
écriture en place les altère toutes, d'où le re-hachage à chaque lecture.

**``bagit``** est une dépendance de Cinoc. ``ocrd-fork-bagit`` (tiré par OCR-D, donc par
dinglehopper) fournit le **même** module ``bagit`` : deux distributions qui écrivent le
même fichier ne cohabitent pas dans un environnement. Cinoc et ses oracles vivent donc
dans deux environnements — dinglehopper et OCR-D dans un venv d'oracles, invoqués par
sous-processus depuis les tests d'oracle (``tests/oracles/``) — et ce qu'on vérifie est
la **stabilité de l'installation** (``pip check`` propre dans chacun, aucun fichier
écrit par deux distributions : ``tests/oracles/check_isolation.py``), pas la
compatibilité des appels.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Literal, Self

import bagit
from pydantic import BaseModel, ConfigDict

from cinoc.app.archive_check import ArchiveError, parse_manifest, verify
from cinoc.app.archive_observations import (
    check_complete,
    check_observations,
    check_record,
)
from cinoc.app.archive_rescore import refuse_undeclared, with_declared_truths
from cinoc.app.corpus_hashes import file_sha256
from cinoc.app.metric_registry import metric_registry_for
from cinoc.app.modules.registry import ModuleRegistry
from cinoc.app.orchestrator import run
from cinoc.app.results import run_result_bytes
from cinoc.app.resume import Cache, ResumeStore, read_verified
from cinoc.app.run_manifest import SECRET_PLACEHOLDER, sans_secrets
from cinoc.app.versioning import resolve_code_version
from cinoc.domain.artifacts import compute_content_hash
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.consistency import inconsistencies
from cinoc.evaluation.result import RunResult
from cinoc.pipeline.types import StepRecord

logger = logging.getLogger(__name__)

#: Comment un blob du cache entre dans le sac : ``auto`` (reflink, sinon copie) ou
#: ``lien_dur`` (sur option).
Sharing = Literal["auto", "lien_dur"]

_DATA = "data"
_SPEC = "spec.json"
_RESULT = "run_result.json"
_ENVIRONMENT = "environment.json"
_OBSERVATIONS = "observations.json"
_TAGMANIFEST = "tagmanifest-sha256.txt"
_MANIFEST = "manifest-sha256.txt"
#: ``FICLONE`` (``linux/fs.h``) : cloner les extents d'un fichier (reflink).
_FICLONE = 0x40049409


def _reflink(source: Path, destination: Path) -> bool:
    """Clone ``source`` en ``destination`` (copie-sur-écriture) si le système de
    fichiers le permet (Linux : ``FICLONE``) ; ``False`` sinon, rien d'écrit."""
    if sys.platform != "linux":
        return False
    import fcntl

    try:
        with open(source, "rb") as src, open(destination, "xb") as dst:
            try:
                fcntl.ioctl(dst.fileno(), _FICLONE, src.fileno())
            except OSError:
                dst.close()
                destination.unlink(missing_ok=True)
                return False
    except OSError:
        destination.unlink(missing_ok=True)
        return False
    return True


def _share(source: Path, destination: Path, sharing: Sharing) -> None:
    """``source`` dans le sac, sous ``destination`` : lien dur sur option, sinon
    reflink, sinon copie."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        return
    if sharing == "lien_dur":
        try:
            os.link(source, destination)
        except OSError as exc:
            raise ArchiveError(
                f"lien dur impossible de {source} vers {destination} (systèmes de "
                f"fichiers distincts ?) : {exc}. Scellez sans cette option."
            ) from exc
        return
    if not _reflink(source, destination):
        shutil.copyfile(source, destination)


def _json(payload: object) -> bytes:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")


class ArchiveVerdict(BaseModel):
    """Ce que la lecture d'une archive conclut : toujours l'**intégrité** (sinon elle
    a levé), et l'**authenticité** seulement ``confirmed`` — une ancre indépendante a
    été fournie et égale l'empreinte racine — ou ``not_checked`` (« intégrité
    seulement »). Un écart à l'ancre n'est pas un verdict : c'est une erreur."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    integrity: Literal["verified"] = "verified"
    authenticity: Literal["confirmed", "not_checked"]


class Archive:
    """Une archive scellée, **relue** : ``seal`` la crée, ``open`` la lit."""

    def __init__(self, path: Path, anchor_checked: bool, allow_links: bool) -> None:
        self.path = path
        self._allow_links = allow_links
        self.anchor_checked = anchor_checked
        self.verdict = ArchiveVerdict(
            authenticity="confirmed" if anchor_checked else "not_checked"
        )
        self._payload = parse_manifest(path / _MANIFEST)

    # -- sceller ----------------------------------------------------------------

    @classmethod
    def seal(
        cls,
        *,
        cache: Path | Cache,
        spec: RunSpec,
        result: RunResult,
        destination: Path,
        sharing: Sharing = "auto",
    ) -> Self:
        """Scelle ``result`` (et ce qui le fonde) dans un sac BagIt sous
        ``destination`` — qui ne doit pas exister — et rend l'archive **relue**.

        Les records viennent du ``cache`` (chaque étape du ``result`` désigne le sien
        par sa clé), les images et vérités terrain du corpus de ``spec``. Rien n'est
        écrit dans le cache. Le sac est construit à côté puis renommé : une archive
        n'existe jamais à moitié. L'empreinte racine est écrite **hors** du sac
        (``<destination>.anchor`` : commodité, elle s'altère avec l'archive)."""
        if destination.exists():
            raise ArchiveError(f"{destination} existe : une archive ne se réécrit pas.")
        store = cache if isinstance(cache, Cache) else Cache(Path(cache))
        partial = destination.with_name(f".{destination.name}.partial")
        shutil.rmtree(partial, ignore_errors=True)
        data = partial / "objects"
        try:
            data.mkdir(parents=True)
            sealed_spec = _seal_corpus(spec, result, partial, sharing, store)
            check_complete(result, spec)
            units, outputs = _seal_records(store, result, partial, sharing)
            check_observations(result, spec, outputs)
            (partial / _SPEC).write_bytes(_json(sealed_spec.model_dump(mode="json")))
            (partial / _RESULT).write_bytes(run_result_bytes(result))
            (partial / _OBSERVATIONS).write_bytes(_json({"units": units}))
            digest = result.manifest.environment_sha256
            if digest is not None:
                union = store.run_environment(digest)
                if union is None:
                    raise ArchiveError(
                        f"l'environnement du run ({digest[:12]}…) manque au cache ou "
                        "n'est pas celui que le manifeste désigne."
                    )
                (partial / _ENVIRONMENT).write_bytes(union)
            bagit.make_bag(
                str(partial),
                bag_info={
                    "Bagging-Date": result.manifest.completed_at.date().isoformat(),
                    "Bag-Software-Agent": "cinoc",
                    "Cinoc-Run-Id": result.manifest.run_id,
                    "Cinoc-Code-Version": result.manifest.code_version,
                },
                processes=1,
                checksums=["sha256"],
            )
            root = hashlib.sha256((partial / _TAGMANIFEST).read_bytes()).hexdigest()
            os.replace(partial, destination)
        except BaseException:
            shutil.rmtree(partial, ignore_errors=True)
            raise
        anchor = destination.with_name(f"{destination.name}.anchor")
        anchor.write_text(root + "\n", encoding="utf-8")
        # Sans ancre : celle qu'on vient de calculer ne prouve rien d'indépendant.
        return cls.open(destination, allow_links=sharing == "lien_dur")

    # -- lire -------------------------------------------------------------------

    @classmethod
    def open(
        cls, path: Path, anchor: str | None = None, allow_links: bool = False
    ) -> Self:
        """Relit l'archive ``path`` : la **vérifie entièrement** et lève
        ``ArchiveError`` à la moindre anomalie (voir le module).

        ``anchor`` : l'empreinte racine publiée, comparée quand elle est fournie.
        ``allow_links`` : accepte les liens durs (une archive scellée avec
        ``sharing="lien_dur"``) ; les liens symboliques ne sont jamais acceptés."""
        path = Path(path)
        verify(path, anchor, allow_links)
        archive = cls(path, anchor is not None, allow_links)
        archive._check_semantics()
        return archive

    @property
    def root_fingerprint(self) -> str:
        """L'empreinte racine : le SHA-256 du ``tagmanifest``."""
        return hashlib.sha256((self.path / _TAGMANIFEST).read_bytes()).hexdigest()

    @property
    def run_result(self) -> RunResult:
        """Le ``RunResult`` du run, relu — les octets que le sac scelle."""
        return RunResult.model_validate_json(self._read(_RESULT))

    @property
    def spec(self) -> RunSpec:
        """La spec du run, ses chemins résolus **dans** l'archive."""
        raw = json.loads(self._read(_SPEC))
        corpus = RunSpec.model_validate(raw).corpus
        documents = tuple(
            document.model_copy(
                update={
                    "image_uri": self._resolved(document.image_uri),
                    "ground_truths": tuple(
                        truth.model_copy(
                            update={
                                "uri": self._resolved(truth.uri),
                                "exclusions": self._resolved(truth.exclusions),
                            }
                        )
                        for truth in document.ground_truths
                    ),
                }
            )
            for document in corpus.documents
        )
        return RunSpec.model_validate(raw).model_copy(
            update={"corpus": corpus.model_copy(update={"documents": documents})}
        )

    def _resolved(self, uri: str | None) -> str | None:
        """Un chemin du sac (``objects/…``) → le fichier ; une URL reste telle."""
        if uri is None or "://" in uri:
            return uri
        return str(self._inside(uri))

    def _inside(self, relative: str) -> Path:
        target = (self.path / _DATA / relative).resolve()
        if not target.is_relative_to((self.path / _DATA).resolve()):
            raise ArchiveError(f"chemin hors de l'archive : {relative!r}")
        return target

    def _read(self, name: str) -> bytes:
        """Les octets de ``data/<name>``, **re-hachés** contre le manifeste."""
        payload = (self.path / _DATA / name).read_bytes()
        expected = self._payload.get(f"{_DATA}/{name}")
        if expected is None or compute_content_hash(payload) != expected:
            raise ArchiveError(f"{name} : octets différents de ceux que le sac scelle.")
        return payload

    def units(self) -> dict[tuple[str, str], tuple[StepRecord, ...]]:
        """Les records d'étape de chaque unité ``(pipeline, document)``, leurs
        artefacts nommés **dans** l'archive."""
        units: dict[tuple[str, str], tuple[StepRecord, ...]] = {}
        for unit in json.loads(self._read(_OBSERVATIONS))["units"]:
            records = []
            for raw in unit["steps"]:
                record = StepRecord.model_validate(raw)
                placed = {
                    kind: artifact.model_copy(
                        update={"uri": self._resolved(artifact.uri)}
                    )
                    for kind, artifact in record.artifacts.items()
                }
                records.append(record.model_copy(update={"artifacts": placed}))
            units[(unit["pipeline"], unit["document_id"])] = tuple(records)
        return units

    def _check_semantics(self) -> None:
        """Chaque scalaire et chaque agrégat se recalculent exactement."""
        problems = inconsistencies(self.run_result, metric_registry_for(self.spec))
        if problems:
            raise ArchiveError(
                f"{self.path} : l'archive ne se recalcule pas ({len(problems)} "
                f"écart(s)) — {'; '.join(problems[:3])}"
            )

    # -- opérations -------------------------------------------------------------

    @property
    def _verdict_name(self) -> Literal["integrity_only", "authenticated"]:
        """Le verdict, sous le nom que le manifeste d'un résultat dérivé publie."""
        confirmed = self.verdict.authenticity == "confirmed"
        return "authenticated" if confirmed else "integrity_only"

    def rescore(self, *, spec: RunSpec | None = None) -> RunResult:
        """**Réévalue** depuis l'archive seule : aucun moteur ne s'exécute **ni ne
        se construit** (les identités se lisent dans les records et la spec archivée),
        rien n'est téléchargé, l'archive n'est pas écrite. ``spec`` remplace
        l'évaluation
        (vues, profils, métriques) ; le corpus et les pipelines sont ceux de
        l'archive. Le résultat cite l'archive dont il dérive (``derived_from``).
        Sans ``spec``, l'évaluation est celle de l'archive (voir :meth:`reproduce`,
        qui en exige l'égalité)."""
        verify(self.path, None, self._allow_links)
        base = self._with_declared_images(self.spec)
        effective = base
        if spec is not None:
            refuse_undeclared(self.path, self.spec, spec)
            effective = base.model_copy(update={"evaluation": spec.evaluation})
        result = run(
            effective,
            code_version=resolve_code_version(),
            mode="rescore",
            archived=self.units(),
            derived_from=self.root_fingerprint,
            archive_verdict=self._verdict_name,
        )
        return with_declared_truths(result, self.run_result)

    def _with_declared_images(self, spec: RunSpec) -> RunSpec:
        """``spec`` dont l'image de chaque document est la **référence déclarée** que
        le ``RunResult`` scellé publie (``image_ref`` : relative à la racine du run,
        ou une URL), et non le chemin ``objects/<sha>`` du sac : une re-notation rend
        ainsi la même référence que le run (D-094 : les images sont des références).
        Sans référence publiée, le fichier du sac reste l'image du document (une
        image absente n'est jamais une référence)."""
        declared = {
            d.document_id: d.image_ref
            for d in self.run_result.documents
            if d.image_ref is not None
        }
        documents = tuple(
            document.model_copy(update={"image_uri": declared[document.id]})
            if document.id in declared
            else document
            for document in spec.corpus.documents
        )
        return spec.model_copy(
            update={"corpus": spec.corpus.model_copy(update={"documents": documents})}
        )

    def reproduce(self) -> RunResult:
        """**Reproduit métrologiquement** : réévalue les sorties archivées sous le
        **même protocole** et exige l'égalité stricte des statistiques, scalaires et
        agrégats de l'archive. Aucun moteur ne s'exécute. ``ArchiveError`` si le
        protocole d'aujourd'hui n'est plus celui de l'archive (les sources de
        ``domain``, ``formats`` ou ``evaluation`` ont changé : c'est une
        réévaluation, :meth:`rescore`) ou si un nombre diffère. Aucun module ne se
        construit."""
        archived = self.run_result
        result = self.rescore()
        was = (archived.manifest.protocol or {}).get("digest")
        now = (result.manifest.protocol or {}).get("digest")
        if was != now:
            raise ArchiveError(
                f"{self.path} : le protocole a changé (archive {str(was)[:12]}…, "
                f"aujourd'hui {str(now)[:12]}…) — ce n'est plus une reproduction ; "
                "réévaluer (rescore) publie de nouvelles identités avec filiation."
            )
        for part in ("documents", "pipelines"):
            if [x.model_dump(mode="json") for x in getattr(result, part)] != [
                x.model_dump(mode="json") for x in getattr(archived, part)
            ]:
                raise ArchiveError(
                    f"{self.path} : la reproduction ne rend pas les mêmes {part} que "
                    "l'archive — égalité stricte exigée."
                )
        return result

    def rerun(self, *, registry: ModuleRegistry) -> RunResult:
        """**Réexécute les moteurs** sur les entrées de l'archive, dans un cache
        jetable : de nouvelles sorties, notées sous le protocole d'aujourd'hui. Aucune
        identité n'est promise pour un moteur stochastique ; le résultat cite
        l'archive (``derived_from``) et ses coûts sont ceux du rejeu."""
        verify(self.path, None, self._allow_links)
        with tempfile.TemporaryDirectory(prefix="cinoc-rerun-") as work:
            return run(
                self.spec,
                registry=registry,
                code_version=resolve_code_version(),
                mode="fresh",
                resume_store=ResumeStore(Path(work) / "cache"),
                derived_from=self.root_fingerprint,
                archive_verdict=self._verdict_name,
            )


# -- sceller : le contenu -----------------------------------------------------


def _suffix(uri: str) -> str:
    return Path(uri.split("?", 1)[0]).suffix.lower()


def _seal_corpus(
    spec: RunSpec, result: RunResult, bag: Path, sharing: Sharing, cache: Cache
) -> RunSpec:
    """La spec de l'archive : images et vérités terrain **copiées** sous
    ``objects/`` et ``ground_truth/`` (adressées par leur SHA-256), leurs chemins
    d'origine remplacés, les secrets masqués. Une image distante est prise dans le
    ``cache``, où le run l'a gardée par son empreinte (D-404, F3)."""
    published = result.manifest.corpus
    documents = []
    for document in spec.corpus.documents:
        declared = published.doc_by_id(document.id) if published is not None else None
        image_uri, image_sha = document.image_uri, document.image_sha256
        if declared is not None:
            image_sha = declared.image_sha256 or image_sha
        if image_uri is not None and "://" not in image_uri:
            digest = file_sha256(image_uri)
            if digest is None:
                raise ArchiveError(f"image illisible : {image_uri}")
            if image_sha is not None and digest != image_sha:
                raise ArchiveError(
                    f"document {document.id!r} : l'image a changé depuis le run."
                )
            name = f"objects/{digest}{_suffix(image_uri)}"
            _share(Path(image_uri), bag / name, "auto")
            image_uri, image_sha = name, digest
        elif image_uri is not None:
            image_uri = _seal_remote_image(
                document.id, image_uri, image_sha, bag, cache
            )
        truths = tuple(
            _seal_truth(document, truth, declared, bag)
            for truth in document.ground_truths
        )
        documents.append(
            document.model_copy(
                update={
                    "image_uri": image_uri,
                    "image_sha256": image_sha,
                    "ground_truths": truths,
                }
            )
        )
    # Les secrets que chaque brique **déclare** sont ceux que le manifeste du run
    # a déjà masqués : on les y lit, plutôt que de s'en tenir aux noms usuels
    # (D-404, F6 — un plugin peut nommer son secret autrement).
    masked = result.manifest.adapter_kwargs
    kwargs = {
        name: sans_secrets(
            values,
            frozenset(
                key
                for key, value in masked.get(name, {}).items()
                if value == SECRET_PLACEHOLDER
            ),
        )
        for name, values in spec.adapter_kwargs.items()
    }
    return spec.model_copy(
        update={
            "corpus": spec.corpus.model_copy(update={"documents": tuple(documents)}),
            "adapter_kwargs": kwargs,
        }
    )


def _seal_remote_image(
    document_id: str, uri: str, sha: str | None, bag: Path, cache: Cache
) -> str:
    """L'image distante lue par le run, copiée depuis le cache dans le sac."""
    kept = (
        []
        if sha is None
        else sorted(cache.folder.glob(f"{sha}.*")) + sorted(cache.folder.glob(sha))
    )
    if sha is None or not kept:
        raise ArchiveError(
            f"document {document_id!r} : image distante absente du cache ({uri}) — "
            "relancez le run en reprise sur ce cache pour la conserver ; une archive "
            "ne dépend pas d'un serveur."
        )
    source = kept[0]
    if file_sha256(str(source)) != sha:
        raise ArchiveError(
            f"document {document_id!r} : la copie de l'image distante ne correspond "
            "plus à son empreinte."
        )
    name = f"objects/{sha}{_suffix(uri)}"
    _share(source, bag / name, "auto")
    return name


def _seal_truth(
    document: DocumentRef,
    truth: GroundTruthRef,
    published: DocumentRef | None,
    bag: Path,
) -> GroundTruthRef:
    digest = file_sha256(truth.uri)
    if digest is None:
        raise ArchiveError(f"document {document.id!r} : vérité terrain illisible.")
    declared = published.gt_for(truth.type) if published is not None else None
    expected = (declared.content_sha256 if declared is not None else None) or (
        truth.content_sha256
    )
    if expected is not None and digest != expected:
        raise ArchiveError(
            f"document {document.id!r} : la vérité terrain a changé depuis le run."
        )
    name = f"ground_truth/{digest}{_suffix(truth.uri)}"
    _share(Path(truth.uri), bag / name, "auto")
    update: dict[str, str] = {"uri": name, "content_sha256": digest}
    if truth.exclusions is not None:
        # Les zones exclues changent la mesure : scellées avec la VT (D-404, F4).
        zones = file_sha256(truth.exclusions)
        if zones is None:
            raise ArchiveError(f"document {document.id!r} : zones exclues illisibles.")
        expected = (
            declared.exclusions_sha256 if declared is not None else None
        ) or truth.exclusions_sha256
        if expected is not None and zones != expected:
            raise ArchiveError(
                f"document {document.id!r} : les zones exclues ont changé depuis "
                "le run."
            )
        zones_name = f"ground_truth/{zones}{_suffix(truth.exclusions)}"
        _share(Path(truth.exclusions), bag / zones_name, "auto")
        update |= {"exclusions": zones_name, "exclusions_sha256": zones}
    return truth.model_copy(update=update)


def _seal_records(
    cache: Cache, result: RunResult, bag: Path, sharing: Sharing
) -> tuple[list[dict[str, Any]], dict[tuple[str, str], dict[str, Any]]]:
    """Les records de chaque unité du ``result``, tirés du cache par leur clé ;
    leurs artefacts copiés sous ``objects/`` et re-hachés au passage. Rend aussi les
    artefacts de chaque étape, tels que le cache les porte (pour D2)."""
    units: list[dict[str, Any]] = []
    outputs: dict[tuple[str, str], dict[str, Any]] = {}
    for line in result.usage:
        records = []
        outputs[(line.pipeline, line.document_id)] = {}
        for step in line.steps:
            record = cache.lookup(step.lookup_key) if step.lookup_key else None
            if record is None:
                raise ArchiveError(
                    f"{line.pipeline} × {line.document_id} · étape {step.step_id!r} : "
                    "record introuvable dans le cache — le cache n'est pas celui de "
                    "ce run, ou une étape n'a pas été conservée."
                )
            check_record(f"{line.pipeline} × {line.document_id}", step, record)
            outputs[(line.pipeline, line.document_id)][step.step_id] = record.artifacts
            artifacts = {}
            for kind, artifact in record.artifacts.items():
                shared = artifact
                if artifact.uri is not None and "://" not in artifact.uri:
                    read_verified(artifact)  # le blob du cache est bien celui qu'il dit
                    name = f"objects/{Path(artifact.uri).name}"
                    _share(Path(artifact.uri), bag / name, sharing)
                    shared = artifact.model_copy(update={"uri": name})
                artifacts[kind] = shared
            records.append(
                record.model_copy(update={"artifacts": artifacts}).model_dump(
                    mode="json"
                )
            )
        unit = {"pipeline": line.pipeline, "document_id": line.document_id}
        units.append({**unit, "steps": records})
    return units, outputs


__all__ = ["Archive", "ArchiveError", "ArchiveVerdict", "Sharing", "read_verified"]
