"""Ingestion **sûre** d'un corpus depuis une archive ZIP (couche 6).

Le concept central est la **sécurité d'ingestion** : une archive
vient de l'extérieur, on la traite en supposant qu'elle est hostile.

Défenses (toutes testées) :

- **anti-traversal** : on **aplatit au basename** (aucun sous-dossier conservé)
  et on repasse chaque nom par ``validated_path`` (défense en profondeur) ;
- **anti-zip-bomb** : la taille **réellement décompressée** est plafonnée par
  fichier *et* au total (on ne fait pas confiance au ``file_size`` du header) ;
- **quotas** : taille de l'archive (selon le déploiement :
  :func:`upload_zip_limit`), nombre d'entrées, taille par fichier ;
- **dédup** : un basename en double est refusé ;
- **liste blanche d'extensions** + **signature** des images (magic bytes) ;
- **noms** restreints à un charset sûr (→ ``DocumentRef.id`` valide).

Sortie : une ``CorpusSpec`` (images appariées à leur vérité-terrain ``.txt`` par
radical) matérialisée sous ``dest`` — prête pour un run.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import threading
import uuid
import zipfile
from collections.abc import Callable, Mapping
from pathlib import Path, PurePath
from typing import BinaryIO

from pydantic import ValidationError

from cinoc.app.corpus_import import materialize_corpus
from cinoc.app.loader import dump_corpus_spec, load_corpus_spec
from cinoc.app.security import validated_path
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.errors import CinocError, CorpusSpecError, FormatError
from cinoc.domain.layout import CanonicalLayout
from cinoc.evaluation.projectors import layout_to_text
from cinoc.formats.images import IMAGE_SUFFIXES, looks_like_image
from cinoc.formats.layout_xml import layout_xml_kind, parse_layout_xml

#: Plafond de l'archive déposée sur un serveur **exposé** (mode public) : un
#: Space gratuit n'est pas un entrepôt.
PUBLIC_MAX_ZIP_BYTES = 25 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED = 200 * 1024 * 1024
logger = logging.getLogger(__name__)

#: Description d'un corpus déposé, écrite dans son dossier : c'est elle que le
#: registre relit au démarrage (D-307). Le format est celui de ``cinoc corpus
#: import`` — chemins relatifs au fichier, donc un dossier de données déplacé
#: reste lisible.
CORPUS_FILE = "corpus.yaml"

#: Une archive **locale** (``cinoc corpus import zip``, ou la page d'un serveur
#: hors mode public) n'est pas un dépôt sur un serveur exposé : seul le plafond
#: décompressé (anti-bombe) la borne. Le quota du Space refusait `37-GT-BNL`
#: (29 Mo zippé) à la CLI, puis à la page d'un serveur local (D-304, D-310).
LOCAL_MAX_ZIP_BYTES = MAX_TOTAL_UNCOMPRESSED
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_ENTRIES = 1000

_GT_EXT = frozenset({".txt"})
#: Vérité-terrain au format mise-en-page : ALTO 4.x ou PAGE XML. Convertie en
#: texte d'ordre de lecture à l'ingestion (cf. ``_xml_to_text``).
_GT_XML_EXT = frozenset({".xml"})
#: Clé de métadonnée disant **d'où vient** la vérité terrain d'un document :
#: ``"text"`` (un ``.txt`` fourni), ``"layout"`` (dérivée de l'ALTO/PAGE du même
#: document, ``<rad>.xml``), ``"gt_layout"`` (dérivée d'une vérité de mise en
#: page **distincte**, ``<rad>.gt.xml``, qu'``alto_source`` ne lit jamais —
#: D-314). La distinction n'est pas cosmétique : une GT dérivée de l'ALTO est
#: le texte que le pipeline **part corriger**, donc la comparer à lui-même donne
#: un zéro par construction. La file de recettes s'en sert pour refuser
#: (cf. ``alto_corpus.ground_truth_is_its_own_source``).
GT_SOURCE_KEY = "gt_source"

#: Basename sûr → garantit un ``DocumentRef.id`` valide (pas d'espace/accent/slash).
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_.\-]+$")


class CorpusUploadError(CinocError):
    """Archive rejetée (non sûre, hors quota, vide, ou mal formée)."""


class ArchiveTooLargeError(CorpusUploadError):
    """Archive plus lourde que le plafond de son déploiement — refusée avant
    tout dézippage (le web répond ``413``, pas ``422``)."""


def upload_zip_limit(*, public_mode: bool) -> int:
    """Plafond, en octets, d'une archive ZIP de corpus **selon le déploiement**.

    Serré sur un serveur exposé (mode public : :data:`PUBLIC_MAX_ZIP_BYTES`),
    celui d'une archive locale ailleurs (:data:`LOCAL_MAX_ZIP_BYTES`) — la page
    d'un ``cinoc serve`` lancé chez soi comme ``cinoc corpus import zip``. La
    seule règle : le dépôt web et la CLI la lisent, aucun ne la refait. Les
    autres garde-fous (décompressé total, entrées, taille par fichier, chemins,
    signatures) ne dépendent pas du déploiement."""
    return PUBLIC_MAX_ZIP_BYTES if public_mode else LOCAL_MAX_ZIP_BYTES


def _megabytes(n_bytes: int) -> str:
    return f"{n_bytes // 2**20} Mo" if n_bytes >= 2**20 else f"{n_bytes} octets"


def archive_corpus_name(filename: str) -> str:
    """Le nom d'un corpus importé d'une archive : le nom du fichier, sans
    dossier ni ``.zip`` (``pages.zip`` → ``pages``). Une règle pour le dépôt
    web et ``cinoc corpus import zip``."""
    base = PurePath(filename.replace("\\", "/")).name
    return base[:-4] if base.lower().endswith(".zip") else base


def extract_corpus_zip(
    source: BinaryIO, dest: Path, *, name: str, max_zip_bytes: int | None = None
) -> CorpusSpec:
    """Valide et extrait l'archive ``source`` (ZIP) sous ``dest`` → ``CorpusSpec``.

    ``source`` : un flux binaire **positionnable** — le fichier où le serveur a
    déjà recopié le dépôt, ou l'archive locale ouverte. Il est lu en place,
    entrée par entrée : jamais recopié en mémoire d'un bloc (une archive locale
    peut peser :data:`LOCAL_MAX_ZIP_BYTES`).

    ``max_zip_bytes`` : plafond de l'archive compressée (:func:`upload_zip_limit`) ;
    absent, le plus serré (mode public) — un appelant qui l'oublie refuse trop,
    jamais trop peu.
    """
    cap = upload_zip_limit(public_mode=True) if max_zip_bytes is None else max_zip_bytes
    size = source.seek(0, os.SEEK_END)
    source.seek(0)
    if size > cap:
        raise ArchiveTooLargeError(
            f"archive trop volumineuse : {_megabytes(cap)} au plus."
        )
    try:
        archive = zipfile.ZipFile(source)
    except zipfile.BadZipFile as exc:
        raise CorpusUploadError("archive ZIP invalide.") from exc

    entries = [
        info
        for info in archive.infolist()
        if not info.is_dir() and not _is_macos_metadata(info.filename)
    ]
    if not entries:
        raise CorpusUploadError("archive vide.")
    if len(entries) > MAX_ENTRIES:
        raise CorpusUploadError(f"trop d'entrées (> {MAX_ENTRIES}).")

    dest.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    total = 0
    for info in entries:
        base = _safe_basename(info.filename)
        ext = Path(base).suffix.lower()
        if ext not in IMAGE_SUFFIXES and ext not in _GT_EXT and ext not in _GT_XML_EXT:
            raise CorpusUploadError(f"extension non autorisée : {base!r}.")
        if base in written:
            raise CorpusUploadError(f"doublon de nom : {base!r}.")
        payload = _read_capped(archive, info)
        total += len(payload)
        if total > MAX_TOTAL_UNCOMPRESSED:
            raise CorpusUploadError("archive trop volumineuse décompressée (bombe ?).")
        if ext in IMAGE_SUFFIXES and not looks_like_image(payload):
            raise CorpusUploadError(f"image non reconnue : {base!r}.")
        target = validated_path(base, dest)  # défense en profondeur
        target.write_bytes(payload)
        written[base] = target

    # Les radicaux d'image deviennent des `DocumentRef.id` et le nom de fichier
    # devient le nom de corpus : deux images de même radical (`a.png`+`a.jpg`),
    # un radical invalide (`..`) ou un nom trop long font lever le `domain`
    # (`CorpusSpecError` / `ValidationError`). On les **traduit** en rejet propre
    # (→ 422), jamais en 500 : une archive « sûre mais bancale » reste une entrée.
    try:
        documents = _pair_documents(written)
        if not documents:
            raise CorpusUploadError("aucune image dans l'archive.")
        return CorpusSpec(name=name, documents=documents)
    except (CorpusSpecError, ValidationError) as exc:
        raise CorpusUploadError(f"corpus invalide : {exc}") from exc


def _is_macos_metadata(name: str) -> bool:
    """Entrées parasites des ZIP créés sous macOS, à ignorer silencieusement.

    AppleDouble (``._fichier`` — fork de ressources, jamais une vraie image) et
    le dossier ``__MACOSX/``. Les filtrer évite un rejet « image non reconnue »
    sur des sidecars que l'utilisateur n'a jamais voulu déposer.
    """
    parts = name.split("/")
    return "__MACOSX" in parts or parts[-1].startswith("._")


def _safe_basename(raw_name: str) -> str:
    """Basename validé : pas de traversal, charset sûr (→ id de document valide)."""
    if raw_name.startswith("/") or "\\" in raw_name or ".." in Path(raw_name).parts:
        raise CorpusUploadError(f"entrée non sûre : {raw_name!r}.")
    base = Path(raw_name).name
    if not base or not _SAFE_NAME.match(base):
        raise CorpusUploadError(f"nom de fichier non sûr : {raw_name!r}.")
    return base


def _read_capped(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    """Lit l'entrée avec un **plafond dur** (indépendant du ``file_size`` annoncé)."""
    with archive.open(info) as src:
        payload = src.read(MAX_FILE_BYTES + 1)
    if len(payload) > MAX_FILE_BYTES:
        raise CorpusUploadError(f"fichier trop volumineux : {info.filename!r}.")
    return payload


def _pair_documents(written: dict[str, Path]) -> tuple[DocumentRef, ...]:
    """Apparie chaque image à sa vérité-terrain par radical (``_ground_truth_for``)."""
    documents: list[DocumentRef] = []
    for base, path in sorted(written.items()):
        if Path(base).suffix.lower() not in IMAGE_SUFFIXES:
            continue
        stem = Path(base).stem
        refs, source = _ground_truth_for(stem, written)
        documents.append(
            DocumentRef(
                id=stem,
                image_uri=str(path),
                ground_truths=refs,
                metadata={GT_SOURCE_KEY: source} if source else {},
            )
        )
    return tuple(documents)


def truths_beside(
    stem: str, files: Mapping[str, Path]
) -> tuple[tuple[GroundTruthRef, ...], str]:
    """Vérités-terrain **déposées** à côté d'une image, et la provenance du texte.

    Une seule règle pour un ZIP déposé (web, ``cinoc corpus import zip``) et un
    dossier d'ALTO à corriger (``cinoc correct``, D-307) :

    - texte (``RAW_TEXT``) : ``<rad>.gt.txt`` puis ``<rad>.txt`` → ``"text"`` ;
    - mise en page (``LAYOUT``) : ``<rad>.gt.xml`` **seul** — une mise en page
      n'est une vérité que nommée comme telle. ``<rad>.xml`` est la source que
      lit ``alto_source`` (l'ALTO à corriger, le plus souvent celui d'un OCR) :
      en faire la vérité de la vue ``structure`` noterait ``alto_corrige``
      contre son propre ALTO, et tout autre pipeline contre l'accord avec un
      OCR. ``alto_source`` ne lit jamais ``<rad>.gt.xml`` : l'auto-comparaison
      est impossible par construction.

    ``files`` : nom de fichier → chemin, pour les fichiers du dossier.
    """
    layout: tuple[GroundTruthRef, ...] = ()
    if (gt_xml := f"{stem}.gt.xml") in files:
        _read_layout(files[gt_xml])  # illisible → 422, comme le texte
        layout = (GroundTruthRef(type=ArtifactType.LAYOUT, uri=str(files[gt_xml])),)
    txt = next((c for c in (f"{stem}.gt.txt", f"{stem}.txt") if c in files), None)
    if txt is None:
        return layout, ""
    ref = GroundTruthRef(type=ArtifactType.RAW_TEXT, uri=str(files[txt]))
    return (ref, *layout), "text"


def _ground_truth_for(
    stem: str, written: dict[str, Path]
) -> tuple[tuple[GroundTruthRef, ...], str]:
    """Vérités-terrain d'un radical déposé par ZIP, **et la provenance de son texte**.

    1. Ce qui est déposé comme vérité (:func:`truths_beside`).
    2. À défaut de texte, ALTO/PAGE (``<rad>.gt.xml`` puis ``<rad>.xml``) : texte
       d'ordre de lecture extrait par ``layout_to_text`` (la **projection même**
       du scoring), matérialisé en ``<rad>.gt.txt`` dérivé → le GT reste un
       ``RAW_TEXT``, un seul chemin d'évaluation, déterministe.
    3. Sinon ``()`` : le run reste exécutable, simplement non scoré.

    La **provenance** est retournée avec les références (``"text"`` /
    ``"layout"`` / ``"gt_layout"`` / ``""``) : elle seule distingue une
    transcription fournie d'un texte **extrait de l'ALTO du document**, et
    cette différence décide si un run de post-correction mesure quelque chose
    ou se compare à lui-même.
    """
    refs, source = truths_beside(stem, written)
    if source:
        return refs, source
    xml = next((c for c in (f"{stem}.gt.xml", f"{stem}.xml") if c in written), None)
    if xml is None:
        return refs, ""
    derived = written[xml].with_name(f"{stem}.gt.txt")
    derived.write_text(_xml_to_text(written[xml]), encoding="utf-8")
    ref = GroundTruthRef(type=ArtifactType.RAW_TEXT, uri=str(derived))
    # Seul ``<rad>.xml`` est la source que lit ``alto_source`` : une vérité
    # tirée de ``<rad>.gt.xml`` ne se compare pas à elle-même (D-314).
    return (ref, *refs), "gt_layout" if xml.endswith(".gt.xml") else "layout"


def _xml_to_text(path: Path) -> str:
    """Texte d'ordre de lecture d'une vérité-terrain ALTO/PAGE (``_read_layout``).
    Texte vide → rejet propre (``CorpusUploadError`` → 422)."""
    text = layout_to_text(_read_layout(path), {})
    if not isinstance(text, str) or not text.strip():
        raise CorpusUploadError(
            f"vérité-terrain XML sans texte exploitable : {path.name!r}."
        )
    return text


def _read_layout(path: Path) -> CanonicalLayout:
    """Mise en page d'une vérité-terrain ALTO/PAGE.

    ALTO ou PAGE selon le marqueur de racine (même heuristique que l'évaluation).
    Le parse passe par la couche 2 (``safe_parse_xml`` durci : pas de XXE/DTD).
    Parse en échec → rejet propre (``CorpusUploadError`` → 422), jamais un 500.
    """
    data = path.read_bytes()
    try:
        return parse_layout_xml(data)
    except (ValueError, FormatError) as exc:
        raise CorpusUploadError(
            f"vérité-terrain {layout_xml_kind(data)} illisible : {path.name!r} ({exc})."
        ) from exc


class CorpusStore:
    """Registre des corpus déposés (id → ``CorpusSpec`` + dossier).

    Chaque corpus vit sous ``base_dir/<id>/`` avec sa description
    (:data:`CORPUS_FILE`) ; le registre **relit** ce dossier à sa construction.
    Un serveur relancé sur le même dossier de données retrouve donc ses corpus —
    il les perdait tous, le dossier étant temporaire et le registre en mémoire
    (D-307). Un dossier dont la description ne se relit pas est **ignoré, dit**
    (avertissement), jamais un démarrage en échec.
    """

    def __init__(self, base_dir: Path) -> None:
        self._base = base_dir
        self._corpora: dict[str, CorpusSpec] = {}
        self._lock = threading.Lock()
        self._reload()

    def _reload(self) -> None:
        if not self._base.is_dir():
            return
        for folder in sorted(self._base.iterdir()):
            description = folder / CORPUS_FILE
            if not description.is_file():
                continue
            try:
                self._corpora[folder.name] = load_corpus_spec(description)
            except CinocError as exc:
                logger.warning(
                    "[corpus_upload] dégradé : corpus %s ignoré (%s)", folder.name, exc
                )

    def _register(self, corpus_id: str, spec: CorpusSpec) -> None:
        dump_corpus_spec(spec, self._base / corpus_id / CORPUS_FILE)
        with self._lock:
            self._corpora[corpus_id] = spec

    def save(
        self, name: str, source: BinaryIO, *, max_zip_bytes: int
    ) -> tuple[str, CorpusSpec]:
        """Extrait l'archive dans un dossier neuf et enregistre la ``CorpusSpec``.

        ``name`` : le nom du fichier déposé — le corpus prend son radical
        (``archive_corpus_name``), comme ``cinoc corpus import zip``.
        ``max_zip_bytes`` : le plafond du déploiement (:func:`upload_zip_limit`)."""
        corpus_id = uuid.uuid4().hex
        spec = extract_corpus_zip(
            source,
            self._base / corpus_id,
            name=archive_corpus_name(name) or corpus_id,
            max_zip_bytes=max_zip_bytes,
        )
        self._register(corpus_id, spec)
        return corpus_id, spec

    def materialize(
        self, builder: Callable[[Path], CorpusSpec]
    ) -> tuple[str, CorpusSpec]:
        """Enregistre un corpus **construit** dans un dossier neuf sous ``base_dir``.

        ``builder`` reçoit le dossier de destination et renvoie la ``CorpusSpec``
        matérialisée — agnostique de la source (importeurs IIIF/eScriptorium/
        Gallica…). Le store reste un **registre** : il alloue l'id et le dossier,
        sans connaître le format d'entrée.

        **Atomicité (F3)** : déléguée à ``materialize_corpus`` — un builder qui
        échoue en cours de route ne laisse pas de dossier à demi importé, et rien
        n'est enregistré. Le store n'ajoute que ce qui lui est propre :
        l'allocation d'un identifiant et l'inscription au registre. La garantie,
        elle, n'a **qu'une** implémentation, partagée avec la CLI.
        """
        corpus_id = uuid.uuid4().hex
        dest = self._base / corpus_id
        spec = materialize_corpus(dest, builder)
        self._register(corpus_id, spec)
        return corpus_id, spec

    def get(self, corpus_id: str) -> CorpusSpec | None:
        with self._lock:
            return self._corpora.get(corpus_id)

    def list_corpora(self) -> list[tuple[str, CorpusSpec]]:
        """Corpus enregistrés ``(id, spec)``, triés par nom puis id (ordre stable)."""
        with self._lock:
            items = list(self._corpora.items())
        return sorted(items, key=lambda kv: (kv[1].name, kv[0]))

    def delete(self, corpus_id: str) -> bool:
        """Supprime un corpus (registre **et** dossier). Vrai s'il existait."""
        with self._lock:
            existed = self._corpora.pop(corpus_id, None) is not None
        if existed:
            shutil.rmtree(self._base / corpus_id, ignore_errors=True)
        return existed


__all__ = [
    "CORPUS_FILE",
    "GT_SOURCE_KEY",
    "LOCAL_MAX_ZIP_BYTES",
    "PUBLIC_MAX_ZIP_BYTES",
    "ArchiveTooLargeError",
    "CorpusStore",
    "CorpusUploadError",
    "archive_corpus_name",
    "extract_corpus_zip",
    "truths_beside",
    "upload_zip_limit",
]
