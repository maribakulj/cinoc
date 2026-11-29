"""Reprise d'exécution **par étape** : cache de records adressé par clé (couche 6).

L'unité d'enregistrement est l'**étape** d'un document (K3, ``CONTRATS.md``
§ 2.2) : à la fin de chacune, quelle qu'en soit l'issue, l'exécuteur remet son
``StepRecord`` au ledger, qui le rend **durable** avant que la suivante ne démarre.
Un run interrompu — panne, annulation, ``SIGINT`` — ne perd donc aucune étape
payée. Périmètre strict : seule l'**exécution** est conservée ; l'évaluation est
toujours recalculée (changer la vérité-terrain ou les métriques re-note sans
re-OCRiser).

**Trois objets** (K4, ``CONTRATS.md`` § 2.3 b, e) :

- :class:`BlobStore` : des contenus adressés par SHA-256, écrits durablement ;
- :class:`Cache` = ``BlobStore`` + un **index mutable** ``{lookup_key : StepRecord}``.
  C'est un cache : jetable, réécrit, jamais une preuve. Ce n'est **pas** l'archive
  du run — l'archive est un sac BagIt scellé (``app.archive``), que ``Cache`` ne
  contrefait plus (plus de ``binaries.json``, plus de dossier présenté comme
  archive dans le manifeste) ;
- :class:`ResumeStore` = ``Cache`` + la **validation** d'un record trouvé.

**Mode** (``RunMode``), choisi explicitement par l'appelant — jamais déduit de la
présence d'un cache :

- ``fresh`` : chaque étape s'exécute, le cache (s'il y en a un) est écrit, jamais
  lu ;
- ``resume`` : une étape dont le record est ``ok`` ou ``truncated`` **et valide**
  est **relue** (une troncature vient d'un réglage envoyé — ``max_tokens`` —, donc
  de la clé) ; ``partial`` et ``failed`` sont **retentées**, même après un réglage
  opérationnel relevé ;
- ``rescore`` : tout se relit, rien ne s'exécute ni ne s'écrit ni ne se valide ; un
  record absent est une erreur (``RecordMissing``).

**Deux temps** (P10, N4). La **clé** (``lookup_key``, ``pipeline.fingerprint``)
ne porte que ce qui est connu **avant** l'exécution : la définition déclarée de
l'étape, le **nom du pipeline** (deux pipelines ne partagent jamais un record ;
seuls les blobs sont mutualisés), le document, le ``(type, content_hash)`` de
chaque artefact consommé — l'image par son **empreinte déclarée**
(``DocumentRef.image_sha256``), jamais relue sur le disque —, le contenu des
fichiers que le module déclare lire (hook facultatif ``unit_inputs(document)`` :
une brique ``precomputed`` lit ``<stem>.<label>.txt`` posé à côté) et
l'identifiant de **répétition**. Seul le **nom** d'un fichier d'entrée y entre,
pas son dossier. Un fichier déclaré mais absent est haché « absent ». La version
du paquet, l'identifiant du run et les binaires n'y entrent pas.

La **validation** couvre le reste : la partie calculée de la définition (sources
sur disque de la brique et de sa fermeture, poids, binaires) et l'environnement
enregistré, recalculés dans le processus courant en **résolvant chaque élément par
son nom**. Un record qui ne la passe pas est réexécuté et **remplacé** — dans le
cache seulement.

**Disque** : un fichier par record, ``records/<lookup_key>.json`` ; les contenus
sont des blobs adressés par SHA-256, ``blobs/<sha256><suffixe>``, nommés dans le
record relativement au dossier du cache (il se déplace). Séquence de durabilité
(P14) : ``fsync`` de chaque blob (nom temporaire, puis renommé) et du dossier des
blobs ; record écrit dans un temporaire, ``fsync`` ; ``os.replace`` ; ``fsync`` du
dossier des records — un record ne désigne jamais un blob absent ou partiel. Le
format est dit par **un seul** fichier, ``cache.json``, écrit **en premier** de la
même façon : un autre format, ou un dossier **non vide sans** ``cache.json`` (cache
antérieur, archive historique), est **refusé** (``CacheFormatError``), jamais relu
ni converti ni écrit. Les temporaires d'une écriture interrompue
(``.<nom>.<hôte>.<pid>.<aléa>.tmp``) sont retirés à l'ouverture **s'ils sont
morts** : même hôte et processus absent (POSIX), sinon plus de 24 heures.
"""

from __future__ import annotations

import json
import logging
import os
import re
import socket
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import ValidationError

from cinoc.domain.artifacts import Artifact, compute_content_hash
from cinoc.domain.documents import DocumentRef
from cinoc.domain.errors import CinocError
from cinoc.domain.pipeline import PipelineStep
from cinoc.pipeline.environment import IdentityProbe
from cinoc.pipeline.fingerprint import (
    ComputedDefinition,
    StepDefinition,
    lookup_key,
)
from cinoc.pipeline.protocols import Module
from cinoc.pipeline.types import StepRecord

logger = logging.getLogger(__name__)

#: Ce que fait un run de son cache : jamais déduit, toujours explicite.
RunMode = Literal["fresh", "resume", "rescore"]

#: Version du format du cache : un fichier par ``StepRecord`` et des blobs adressés
#: par SHA-256. Le format 3 (une ``DocumentExecution`` par unité sous un
#: ``index.json``) est **refusé**, jamais converti.
CACHE_FORMAT = 4

#: Marqueur du format, posé à la création du dossier.
_MARKER = "cache.json"
#: Sous-dossiers du cache.
RECORDS_DIR = "records"
BLOBS_DIR = "blobs"
#: Haché d'un fichier d'entrée déclaré qui n'existe pas (ou n'est pas un fichier).
ABSENT = "absent"
#: Haché d'un fichier d'entrée qui existe mais ne se lit pas.
UNREADABLE = "illisible"

#: Issues d'un record qu'un ``resume`` relit (les autres sont retentées).
_REREAD = frozenset({"ok", "truncated"})


class CacheFormatError(CinocError):
    """Le dossier de reprise est d'un format que ce code ne lit pas."""


class RecordMissing(CinocError):
    """``rescore`` : le record d'une étape manque au cache (jamais produit, blob
    disparu, fichier d'entrée changé, définition ou répétition différente)."""

    def __init__(self, unit: str, step_id: str) -> None:
        super().__init__(f"{unit} : étape {step_id!r}")
        self.unit = unit
        self.step_id = step_id


def _file_digest(path: Path, digests: dict[Path, str]) -> str:
    """Haché du contenu de ``path`` (mémoïsé pour le run), ou un marqueur."""
    if path not in digests:
        if not path.is_file():
            digests[path] = ABSENT
        else:
            try:
                digests[path] = compute_content_hash(path.read_bytes())
            except OSError:
                digests[path] = UNREADABLE
    return digests[path]


def _fsync_dir(folder: Path) -> None:
    """``fsync`` d'un dossier : rend durables les renommages qu'il contient.

    **Limite de plateforme** : sous Windows un dossier ne s'ouvre pas pour être
    synchronisé et NTFS journalise lui-même les renommages ; seul ce ``fsync`` **de
    dossier** est omis — la séquence P14 y est la même, moins ce dernier pas."""
    if os.name == "nt":
        return
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


#: L'hôte, tel qu'il entre dans le nom d'un temporaire (lettres, chiffres, tirets).
_HOST = re.sub(r"[^A-Za-z0-9-]", "-", socket.gethostname()) or "hote"
#: ``.<nom>.<hôte>.<pid>.<32 hex>.tmp`` (hôte non vide) : un temporaire de Cinoc,
#: qu'un fichier d'utilisateur ne peut pas se confondre.
_TEMPORARY = re.compile(
    r"^\.(?P<owner>.+\.[^.]+)\.(?P<pid>\d+)\.[0-9a-f]{32}\.tmp$"
)
#: Les noms sous lesquels cet hôte s'écrit dans un temporaire.
_OWN_HOSTS = (_HOST, socket.gethostname())
#: Un temporaire d'un autre hôte, ou d'une plateforme où la vivacité d'un processus
#: ne se vérifie pas, n'est retiré qu'au-delà de cet âge.
_TEMPORARY_MAX_AGE = 24 * 3600.0


def _temporary_name(destination: Path) -> str:
    return f".{destination.name}.{_HOST}.{os.getpid()}.{uuid4().hex}.tmp"


def _process_is_gone(pid: int) -> bool:
    """``True`` si le processus ``pid`` de **cet hôte** n'existe plus (POSIX)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except OSError:  # PermissionError : il existe, à un autre utilisateur
        return False
    return False


def _is_dead_temporary(path: Path, now: float) -> bool:
    """Un temporaire est **mort** si son écrivain ne peut plus le finir : même hôte
    et processus absent (POSIX) ; sinon, s'il a plus de 24 heures."""
    match = _TEMPORARY.match(path.name)
    if match is None:
        return False
    if os.name != "nt" and match["owner"].endswith(
        tuple(f".{host}" for host in _OWN_HOSTS)
    ):
        return _process_is_gone(int(match["pid"]))
    try:
        return now - path.stat().st_mtime > _TEMPORARY_MAX_AGE
    except OSError:
        return False


def _remove_dead_temporaries(*folders: Path) -> None:
    """Retire les temporaires morts de ``folders`` (ils ne sont lus de personne)."""
    now = time.time()
    for folder in folders:
        try:
            names = [p for p in folder.iterdir() if p.is_file()]
        except OSError:
            continue
        for path in names:
            if _is_dead_temporary(path, now):
                try:
                    path.unlink(missing_ok=True)
                except OSError as exc:
                    logger.warning("[resume] temporaire non retiré %s : %s", path, exc)


#: Plateforme où un fichier ouvert ne se remplace pas (testable : une constante).
_WINDOWS = os.name == "nt"
#: Sous Windows, ``os.replace`` vers un fichier qu'un autre processus a **ouvert**
#: (même pour le lire) échoue (``PermissionError``) : on réessaie un court instant.
_REPLACE_TRIES = 8
_REPLACE_PAUSE = 0.02


def _replace(temporary: Path, destination: Path, *, same_content: bool) -> None:
    """``os.replace(temporary, destination)``. Sous Windows, un refus d'accès est
    d'abord réessayé (le lecteur concurrent referme vite) ; ``same_content`` dit
    que ``destination``, si elle existe, a **par construction** les mêmes octets (un
    blob adressé par son contenu, le marqueur) : un refus qui persiste devant un
    fichier présent n'est alors pas un échec — l'autre processus l'a déjà posé."""
    for attempt in range(_REPLACE_TRIES):
        try:
            os.replace(temporary, destination)
            return
        except PermissionError:
            if same_content and destination.is_file():
                temporary.unlink(missing_ok=True)
                return
            if not _WINDOWS or attempt == _REPLACE_TRIES - 1:
                raise
            time.sleep(_REPLACE_PAUSE * (attempt + 1))


def _write_durably(
    destination: Path, payload: bytes, *, same_content: bool = False
) -> None:
    """``payload`` sous ``destination`` : fichier temporaire, ``fsync``, puis
    ``os.replace`` — le nom final ne désigne jamais un contenu partiel. Le dossier
    n'est **pas** synchronisé ici : l'appelant le fait une fois pour tous.
    ``same_content`` : voir :func:`_replace`."""
    temporary = destination.parent / _temporary_name(destination)
    try:
        with open(temporary, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        _replace(temporary, destination, same_content=same_content)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _read_marker(marker: Path) -> object:
    """Le ``format`` que dit ``cache.json`` (``None`` s'il est illisible). Sous
    Windows, lire un fichier qu'un autre processus est en train de remplacer
    échoue un instant : on réessaie avant de conclure qu'il est illisible."""
    for attempt in range(_REPLACE_TRIES):
        try:
            return json.loads(marker.read_bytes()).get("format")
        except (ValueError, AttributeError):
            return None
        except OSError:
            if not _WINDOWS or attempt == _REPLACE_TRIES - 1:
                return None
            time.sleep(_REPLACE_PAUSE * (attempt + 1))
    return None


class BlobStore:
    """Des contenus adressés par leur SHA-256 : ``<dossier>/<sha256><suffixe>``.

    Le même contenu a le même nom : une seconde étape qui produit le même texte ne
    recopie rien, et deux archives scellées du même cache en partagent les blobs
    (§ 2.3 b)."""

    def __init__(self, folder: Path) -> None:
        self._blobs = folder
        folder.mkdir(parents=True, exist_ok=True)

    def store(self, source: Path) -> tuple[str, str]:
        """Range un contenu par son SHA-256, une fois ; renvoie ``(nom, sha256)``.

        Écrit sous un nom temporaire, ``fsync``, puis renommé : un blob sous son nom
        final est entier."""
        payload = source.read_bytes()
        digest = compute_content_hash(payload)
        name = f"{digest}{source.suffix.lower()}"
        destination = self._blobs / name
        if not destination.is_file():
            _write_durably(destination, payload, same_content=True)
        return name, digest

    def sync(self) -> None:
        """Rend durables les noms des blobs écrits."""
        _fsync_dir(self._blobs)


class Cache(BlobStore):
    """``BlobStore`` + un **index mutable** ``{lookup_key : StepRecord}`` (K4).

    Un cache est jetable et réécrit ; ce n'est pas une archive (``app.archive``).
    """

    def __init__(self, base_dir: Path) -> None:
        self._base = base_dir
        self._check_format()
        self._records = base_dir / RECORDS_DIR
        self._records.mkdir(parents=True, exist_ok=True)
        super().__init__(base_dir / BLOBS_DIR)
        _remove_dead_temporaries(self._base, self._records, self._blobs)

    @property
    def base_dir(self) -> Path:
        """Le dossier du cache."""
        return self._base

    def _check_format(self) -> None:
        """Pose le marqueur d'un dossier neuf ; refuse un autre format."""
        marker = self._base / _MARKER
        if marker.is_file():
            found = _read_marker(marker)
            if found != CACHE_FORMAT:
                raise CacheFormatError(
                    f"{self._base} : cache de reprise au format {found!r}, ce code "
                    f"lit le format {CACHE_FORMAT} — il n'est ni relu ni converti."
                )
            return
        self._base.mkdir(parents=True, exist_ok=True)
        # Un dossier non vide sans marqueur (cache antérieur, archive historique,
        # dossier étranger) est **refusé** : l'ouvrir comme neuf y écrirait sans
        # le dire. Les temporaires de Cinoc ne comptent pas (un autre processus
        # pose le marqueur).
        present = sorted(
            entry.name
            for entry in self._base.iterdir()
            if _TEMPORARY.match(entry.name) is None
        )
        if present:
            if marker.is_file():  # un autre processus l'a posé entre-temps
                return self._check_format()
            raise CacheFormatError(
                f"{self._base} : dossier non vide sans {_MARKER} (contient "
                f"{', '.join(present[:3])}{'…' if len(present) > 3 else ''}) — "
                "ce n'est pas un cache de ce code ; il n'est ni relu, ni converti, "
                "ni écrit. Utilisez un dossier neuf."
            )
        # ``cache.json`` est écrit **en premier**, comme un record (P14) : un
        # second processus lit le marqueur entier ou pas de marqueur.
        _write_durably(
            marker,
            json.dumps({"format": CACHE_FORMAT}, sort_keys=True).encode(),
            same_content=True,  # l'autre processus pose les mêmes octets
        )
        _fsync_dir(self._base)

    # -- lecture -------------------------------------------------------------

    def lookup(self, key: str) -> StepRecord | None:
        """Le record de la clé, ses artefacts nommés **où ils sont maintenant**,
        ou ``None`` : absent, corrompu, ou dont un blob a disparu."""
        try:
            data = json.loads((self._records / f"{key}.json").read_bytes())
            record = StepRecord.model_validate(data)
        except (OSError, ValueError, ValidationError):
            return None
        if record.lookup_key != key:
            return None
        artifacts = {}
        for artifact_type, artifact in record.artifacts.items():
            placed = self._placed(artifact)
            if placed is None:
                logger.warning(
                    "[resume] record %s : un fichier nommé hors du cache "
                    "n'est pas suivi ; étape ré-exécutée.",
                    key,
                )
                return None
            if (
                placed.uri is not None
                and "://" not in placed.uri
                and not Path(placed.uri).is_file()
            ):
                return None  # fichier disparu → étape incomplète : ré-exécutée
            artifacts[artifact_type] = placed
        return record.model_copy(update={"artifacts": artifacts})

    def _placed(self, artifact: Artifact) -> Artifact | None:
        """Un fichier du cache est nommé relativement à son dossier : on le
        rattache au dossier où il se trouve **maintenant**. ``None`` si le nom en
        sort : un dossier se déplace, et un ``../..`` ne doit pas y désigner un
        fichier de la machine qui le relit."""
        uri = artifact.uri
        if uri is None or "://" in uri or Path(uri).is_absolute():
            return artifact
        resolved = Path(os.path.normpath(self._base / uri))
        if not resolved.is_relative_to(Path(os.path.normpath(self._base))):
            return None
        return artifact.model_copy(update={"uri": str(resolved)})

    # -- écriture (P14) ------------------------------------------------------

    def commit(self, record: StepRecord) -> None:
        """Rend le record durable : blobs, record temporaire, ``os.replace``,
        ``fsync`` des dossiers — dans cet ordre. Best-effort pour les erreurs
        du système de fichiers (un disque plein n'abat pas le run) ; une panne du
        processus, elle, n'est jamais attrapée."""
        try:
            stored = self._stored(record)
            self.sync()
            payload = json.dumps(
                stored.model_dump(mode="json"), ensure_ascii=False, sort_keys=True
            ).encode("utf-8")
            _write_durably(self._records / f"{record.lookup_key}.json", payload)
            _fsync_dir(self._records)
        except OSError as exc:
            logger.warning(
                "[resume] persistance dégradée (étape %s) : %s", record.step_id, exc
            )

    def _stored(self, record: StepRecord) -> StepRecord:
        """``record`` dont chaque artefact-fichier est un blob du cache."""
        artifacts = {}
        for artifact_type, artifact in record.artifacts.items():
            entry = artifact
            if artifact.uri is not None and Path(artifact.uri).is_file():
                name, digest = self.store(Path(artifact.uri))
                entry = artifact.model_copy(
                    update={"uri": f"{BLOBS_DIR}/{name}", "content_hash": digest}
                )
            artifacts[artifact_type] = entry
        return record.model_copy(update={"artifacts": artifacts})


class ResumeStore(Cache):
    """Un cache **de reprise** : ``Cache`` + la règle de **réutilisation** d'un
    record trouvé (deuxième temps de la reprise, P10)."""

    @staticmethod
    def refusals(
        record: StepRecord, current: ComputedDefinition, probe: IdentityProbe
    ) -> list[str]:
        """Pourquoi ``record`` ne se réutilise pas, ou ``[]``.

        Compare la partie **calculée** de sa définition à ``current`` (lue sur le
        disque au début du run) et chaque élément de son environnement à ce que
        **ce** processus résout aujourd'hui, par nom (``IdentityProbe.mismatches``).
        """
        was = record.definition.computed
        reasons = [
            f"définition : {name}"
            for name in ComputedDefinition.model_fields
            if getattr(was, name) != getattr(current, name)
        ]
        changes = probe.mismatches(record.environment)
        reasons += [f"environnement : {change}" for change in changes]
        return reasons


class UnitLedger:
    """Le ledger d'**une unité** (pipeline × document) : la clé de chaque étape,
    ce qu'on en relit selon le mode, et ce qu'on en rend durable.

    Implémente ``pipeline.StepLedger`` (couche 4). ``reread`` garde les étapes que
    **ce** run a relues plutôt qu'exécutées : le ``RunResult`` le publie, étape par
    étape, à côté de leur ``produced_in``. ``digests`` mémoïse les hachés de
    fichiers le temps d'un run (un sidecar commun au corpus n'est lu qu'une fois) ;
    ``computed`` est la partie calculée de la définition de chaque module, lue au
    début du run — ce que ``resume`` compare à celle du record trouvé.
    """

    def __init__(
        self,
        *,
        store: ResumeStore | None,
        mode: RunMode,
        unit: str,
        pipeline_name: str,
        document: DocumentRef,
        modules: Mapping[str, Module],
        repetition_id: int,
        digests: dict[Path, str],
        computed: Mapping[str, ComputedDefinition] | None = None,
        probe: IdentityProbe | None = None,
    ) -> None:
        self._store = store
        self._mode = mode
        self._unit = unit
        self._pipeline_name = pipeline_name
        self._document = document
        self._modules = modules
        self._repetition_id = repetition_id
        self._digests = digests
        self._computed = computed or {}
        self._probe = probe
        self.reread: set[str] = set()

    def key(
        self,
        step: PipelineStep,
        definition: StepDefinition,
        consumed: Sequence[Artifact],
    ) -> str:
        return lookup_key(
            definition,
            pipeline_name=self._pipeline_name,
            document_id=self._document.id,
            consumed=[(a.type.value, self._content_hash(a)) for a in consumed],
            unit_inputs=self._unit_inputs(step),
            repetition_id=self._repetition_id,
        )

    def reuse(self, key: str, step: PipelineStep) -> StepRecord | None:
        if self._mode == "fresh" or self._store is None:
            return None
        record = self._store.lookup(key)
        if record is not None and record.step_id != step.id:
            record = None
        if self._mode == "rescore":
            if record is None:
                raise RecordMissing(self._unit, step.id)
        elif record is None or record.outcome not in _REREAD:
            return None
        elif not self._valid(record, step):
            return None
        self.reread.add(step.id)
        return record

    def _valid(self, record: StepRecord, step: PipelineStep) -> bool:
        """Deuxième temps : le record trouvé se réutilise-t-il ? Sinon l'étape est
        réexécutée et son record **remplacé** (même clé), dans le cache seulement."""
        if self._store is None or self._probe is None:
            return True
        current = self._computed.get(step.adapter_name, ComputedDefinition())
        reasons = self._store.refusals(record, current, self._probe)
        if reasons:
            logger.info(
                "[resume] %s · étape %r : record refusé (%s) ; ré-exécutée.",
                self._unit,
                step.id,
                "; ".join(reasons[:3]),
            )
        return not reasons

    def commit(self, record: StepRecord) -> None:
        if self._store is not None and self._mode != "rescore":
            self._store.commit(record)

    def _content_hash(self, artifact: Artifact) -> str:
        """L'empreinte d'un artefact consommé : celle du blob que son étape a
        archivé — l'exécuteur a **vérifié** qu'elle est celle des octets du fichier
        (``ArtifactIntegrityError`` sinon) ; pour l'image d'une unité, celle que le
        corpus **déclare** (``DocumentRef.image_sha256``) : la clé ne relit jamais
        l'image. Sans empreinte du tout, le fichier est haché."""
        if artifact.content_hash is not None:
            return artifact.content_hash
        if artifact.uri is None:
            return ""
        return _file_digest(Path(artifact.uri), self._digests)

    def _unit_inputs(self, step: PipelineStep) -> list[tuple[str, str]]:
        """Les fichiers que le module de ``step`` déclare lire pour ce document
        (hook **facultatif** ``unit_inputs(document)``) : ``(nom, haché)``."""
        probe = getattr(self._modules.get(step.adapter_name), "unit_inputs", None)
        if not callable(probe):
            return []
        return [
            (path.name, _file_digest(path, self._digests))
            for path in (Path(p) for p in probe(self._document))
        ]


__all__ = [
    "ABSENT",
    "BLOBS_DIR",
    "CACHE_FORMAT",
    "RECORDS_DIR",
    "UNREADABLE",
    "BlobStore",
    "Cache",
    "CacheFormatError",
    "RecordMissing",
    "ResumeStore",
    "RunMode",
    "UnitLedger",
]
