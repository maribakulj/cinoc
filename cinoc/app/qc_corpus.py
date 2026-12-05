"""Corpus de **contrôle qualité de la segmentation** (QC, Q2, D-318) — couche 6.

Question du plan (``PLAN_QC_SEGMENTATION.md``) : peut-on réocriser une page Gallica
en gardant la segmentation de son ALTO, ou faut-il resegmenter ? Le corpus est
constitué **hors de Cinoc** ; ce module le **lit une fois terminé**, sans rien savoir
de qui a produit la vérité terrain.

**Rangement** — les conventions déjà en vigueur, rien de neuf :

- ``<nom>.png`` (ou toute extension d'image reconnue) : la page ;
- ``<nom>.xml`` (puis ``<nom>.alto.xml``) : l'ALTO **source**, celui de Gallica, que
  lit l'étape ``alto_source`` (``alto_candidates``) ;
- ``<nom>.gt.xml`` : la vérité terrain de mise en page (``truths_beside``) — jamais
  confondue avec la source, par construction ;
- facultatif, ``<nom>.exclusions.json`` : les zones que la VT laisse de côté
  (``formats.exclusions``, D-322), retirées des deux côtés à la mesure ;
- facultatif, un CSV de métadonnées : colonne ``document`` (le nom), ``ark`` (la
  grappe : les pages d'une monographie ne sont pas indépendantes, D-315), toute
  autre colonne → ``DocumentRef.metadata`` (``stratum`` est la strate).

**Contrôle.** Une page qu'on ne peut pas mesurer honnêtement est **exclue avec son
motif**, jamais ignorée en silence : sans source, sans VT, fichier illisible, page
sans dimensions, **proportions incohérentes** entre image, source et VT
(:func:`~cinoc.evaluation.regions.frames_agree`, Q1 — l'évaluation, elle, ne fait
que signaler, contrat M8). Une VT dont les lignes **reprennent** celles de la source
est **signalée** (:data:`LINEAGE_SUSPECT_SHARE`) : elle jugerait Gallica contre
lui-même (circularité constatée sur les VT presse BnF, D-316). Signalée, pas exclue :
c'est au mainteneur de trancher sur pièces.
"""

from __future__ import annotations

import bisect
import csv
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from cinoc.adapters.images import image_size
from cinoc.adapters.layout.alto_source import alto_candidates
from cinoc.adapters.layout.truth_layout import TRUTH_SUFFIX
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.errors import CinocError
from cinoc.domain.layout import CanonicalLayout, LayoutPage, Region
from cinoc.evaluation.matching import Box, common_factors, scale
from cinoc.evaluation.regions import frames_agree
from cinoc.evaluation.representations import load_representation
from cinoc.formats._geometry import geometry_box
from cinoc.formats.exclusions import ExclusionsError, read_exclusions
from cinoc.formats.images import IMAGE_SUFFIXES

#: Part des lignes de la VT retrouvées dans la source (IoU ≥ :data:`_SAME_LINE_IOU`)
#: au-delà de laquelle la VT est **suspecte de filiation**. Deux segmenteurs
#: indépendants ne tombent presque jamais au pixel près sur 7 lignes sur 10. Mesuré
#: sur ArGiMi (Q11, D-333) : les VT presse BnF reprises de Gallica en sont à 78–100 %
#: (``bnf.zip``, 32 pages), NewsEye à ≥ 80 % (38 pages) ; 0,8 en laissait passer deux.
#: Signaler n'exclut rien : un faux signal coûte un coup d'œil, un oubli une mesure
#: circulaire.
LINEAGE_SUSPECT_SHARE = 0.7

#: Recouvrement à partir duquel deux lignes sont « la même ligne, au pixel près ».
_SAME_LINE_IOU = 0.9

#: Suffixe de la vérité terrain de mise en page (la règle de ``truths_beside``).
#: Celui que lit la chaîne VV (``truth_layout``) : un seul nom pour les deux.
_TRUTH_SUFFIX = TRUTH_SUFFIX

#: Suffixe du fichier facultatif de zones exclues de la VT (D-322).
_ZONES_SUFFIX = ".exclusions.json"

ExclusionReason = Literal[
    "no_source", "no_ground_truth", "unreadable", "no_frame", "frame_mismatch"
]


class QcCorpusError(CinocError):
    """Corpus QC inutilisable en l'état : dossier vide, métadonnées incohérentes."""


@dataclass(frozen=True)
class QcExclusion:
    """Une page écartée du corpus, et pourquoi (``detail`` : en clair)."""

    document: str
    reason: ExclusionReason
    detail: str


@dataclass(frozen=True)
class QcLineage:
    """Une VT suspecte d'avoir repris les lignes de la source."""

    document: str
    #: Part des lignes de la VT retrouvées dans la source, dans [0, 1].
    share: float


@dataclass(frozen=True)
class QcCorpus:
    """Le corpus retenu, les pages exclues et les VT suspectes de filiation."""

    corpus: CorpusSpec
    excluded: tuple[QcExclusion, ...]
    lineage_suspects: tuple[QcLineage, ...]


def qc_corpus(
    directory: str | Path,
    *,
    metadata: str | Path | None = None,
    name: str | None = None,
) -> QcCorpus:
    """Lit et contrôle un corpus QC rangé dans ``directory`` (voir le module)."""
    folder = Path(directory)
    if not folder.is_dir():
        raise QcCorpusError(f"dossier introuvable : {folder}")
    files = {p.name: p.resolve() for p in folder.iterdir() if p.is_file()}
    images = _images(files)
    if not images:
        raise QcCorpusError(
            f"aucune image dans {folder} (extensions : {IMAGE_SUFFIXES})."
        )
    rows = _metadata(Path(metadata), set(images)) if metadata is not None else {}
    documents: list[DocumentRef] = []
    excluded: list[QcExclusion] = []
    suspects: list[QcLineage] = []
    for stem in sorted(images):
        verdict = _check(stem, images[stem], files)
        if isinstance(verdict, QcExclusion):
            excluded.append(verdict)
            continue
        source, truth, zones, share = verdict
        if share is not None and share >= LINEAGE_SUSPECT_SHARE:
            suspects.append(QcLineage(stem, share))
        row = dict(rows.get(stem, {}))
        cluster = row.pop("ark", "") or None
        documents.append(
            DocumentRef(
                id=stem,
                image_uri=str(images[stem]),
                ground_truths=(
                    GroundTruthRef(
                        type=ArtifactType.LAYOUT,
                        uri=str(truth),
                        exclusions=None if zones is None else str(zones),
                    ),
                ),
                cluster=cluster,
                metadata={k: v for k, v in row.items() if v},
            )
        )
    if not documents:
        motifs = sorted({e.reason for e in excluded})
        raise QcCorpusError(
            f"aucune page mesurable dans {folder} : {len(excluded)} exclue(s) "
            f"({', '.join(motifs)})."
        )
    return QcCorpus(
        CorpusSpec(name=name or folder.name, documents=tuple(documents)),
        tuple(excluded),
        tuple(suspects),
    )


def recheck_documents(
    documents: Sequence[DocumentRef],
) -> tuple[tuple[QcExclusion, ...], tuple[QcLineage, ...]]:
    """Le contrôle de :func:`qc_corpus` **refait** sur les documents d'un corpus déjà
    lu (``cinoc run --qc-segmentation --check``, Q7b) : les fichiers ont pu changer
    depuis. Chaque dossier n'est listé qu'une fois."""
    listings: dict[Path, dict[str, Path]] = {}
    excluded: list[QcExclusion] = []
    suspects: list[QcLineage] = []
    for document in documents:
        if document.image_uri is None:
            continue
        image = Path(document.image_uri)
        folder = image.parent
        if folder not in listings:
            listings[folder] = (
                {p.name: p.resolve() for p in folder.iterdir() if p.is_file()}
                if folder.is_dir()
                else {}
            )
        verdict = _check(image.stem, image, listings[folder])
        if isinstance(verdict, QcExclusion):
            excluded.append(verdict)
        elif verdict[3] is not None and verdict[3] >= LINEAGE_SUSPECT_SHARE:
            suspects.append(QcLineage(image.stem, verdict[3]))
    return tuple(excluded), tuple(suspects)


def _images(files: dict[str, Path]) -> dict[str, Path]:
    """Une image par radical, dans l'ordre de préférence de ``IMAGE_SUFFIXES``."""
    images: dict[str, Path] = {}
    for suffix in IMAGE_SUFFIXES:
        for path in sorted(files.values()):
            if path.suffix.lower() == suffix:
                images.setdefault(path.stem, path)
    return images


def _metadata(path: Path, stems: set[str]) -> dict[str, dict[str, str]]:
    """Le CSV de métadonnées, par document ; incohérent ⇒ :class:`QcCorpusError`."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None or "document" not in reader.fieldnames:
                raise QcCorpusError(f"{path} : colonne « document » manquante.")
            rows: dict[str, dict[str, str]] = {}
            for row in reader:
                document = (row.pop("document") or "").strip()
                if document in rows:
                    raise QcCorpusError(f"{path} : document « {document} » en double.")
                rows[document] = {
                    k.strip(): (v or "").strip() for k, v in row.items() if k
                }
    except OSError as exc:
        raise QcCorpusError(f"métadonnées illisibles : {path} ({exc}).") from exc
    if unknown := sorted(set(rows) - stems):
        raise QcCorpusError(
            f"{path} : documents sans image dans le dossier : {', '.join(unknown[:5])}"
            + (" …" if len(unknown) > 5 else "")
        )
    return rows


def _check(
    stem: str, image: Path, files: dict[str, Path]
) -> QcExclusion | tuple[Path, Path, Path | None, float | None]:
    """La page est-elle mesurable ? Sinon l'exclusion ; si oui, ses fichiers (source,
    VT, zones exclues) et la part de lignes de la VT retrouvées dans la source
    (``None`` : rien à comparer)."""
    source = next((c for c in alto_candidates(image) if c.name in files), None)
    if source is None:
        return QcExclusion(stem, "no_source", f"ni {stem}.xml ni {stem}.alto.xml")
    truth = files.get(stem + _TRUTH_SUFFIX)
    if truth is None:
        return QcExclusion(stem, "no_ground_truth", f"{stem}{_TRUTH_SUFFIX} absent")
    pages: list[LayoutPage] = []
    for role, path in (("source", source), ("vérité terrain", truth)):
        try:
            layout = load_representation(str(path), ArtifactType.LAYOUT)
        except CinocError as exc:
            return QcExclusion(stem, "unreadable", f"{role} illisible : {exc}")
        if not isinstance(layout, CanonicalLayout) or len(layout.pages) != 1:
            return QcExclusion(
                stem, "unreadable", f"{role} : une page attendue ({path.name})"
            )
        pages.append(layout.pages[0])
    source_page, truth_page = pages
    sizes = {"source": _size(source_page), "vérité terrain": _size(truth_page)}
    if missing := [role for role, size in sizes.items() if size is None]:
        return QcExclusion(
            stem, "no_frame", f"page sans dimensions : {', '.join(missing)}"
        )
    zones = files.get(stem + _ZONES_SUFFIX)
    if zones is not None:
        try:
            declared = read_exclusions(zones)
        except ExclusionsError as exc:
            return QcExclusion(stem, "unreadable", f"zones exclues : {exc}")
        sizes["zones exclues"] = (declared.width, declared.height)
    if (size := image_size(image)) is not None:
        sizes = {"image": size, **sizes}
    frames = [(role, size) for role, size in sizes.items() if size is not None]
    reference_role, reference = frames[0]
    for role, size in frames[1:]:
        if not frames_agree(reference, size):
            return QcExclusion(
                stem,
                "frame_mismatch",
                f"proportions {role} {size[0]}×{size[1]} contre {reference_role} "
                f"{reference[0]}×{reference[1]}",
            )
    return source, truth, zones, _lineage_share(source_page, truth_page)


def _size(page: LayoutPage) -> tuple[int, int] | None:
    if not page.width or not page.height or page.width < 1 or page.height < 1:
        return None
    return page.width, page.height


def _lines(regions: tuple[Region, ...]) -> Iterator[Box]:
    for region in regions:
        for line in region.lines:
            if (box := geometry_box(line.geometry)) is not None:
                yield box
        yield from _lines(region.regions)


def _lineage_share(source: LayoutPage, truth: LayoutPage) -> float | None:
    """Part des lignes de la VT retrouvées dans la source, au pixel près (IoU ≥
    :data:`_SAME_LINE_IOU`, dans le repère commun des deux pages)."""
    s_size, t_size = _size(source), _size(truth)
    assert s_size is not None and t_size is not None  # vérifié par l'appelant
    t_factors, s_factors = common_factors(t_size, s_size)
    truth_lines = [
        b for b in (scale(x, *t_factors) for x in _lines(truth.regions)) if b
    ]
    if not truth_lines:
        return None
    # Triées par **haut** de ligne : la recherche des candidates en dépend (Q11).
    source_lines = sorted(
        (b for b in (scale(x, *s_factors) for x in _lines(source.regions)) if b),
        key=lambda b: b[1],
    )
    tops = [b[1] for b in source_lines]
    tallest = max((b[3] - b[1] for b in source_lines), default=0)
    same = 0
    for box in truth_lines:
        # Candidates : les lignes de la source qui commencent assez près en hauteur.
        lo = bisect.bisect_left(tops, box[1] - tallest)
        hi = bisect.bisect_right(tops, box[3])
        if any(_iou(box, other) >= _SAME_LINE_IOU for other in source_lines[lo:hi]):
            same += 1
    return same / len(truth_lines)


def _iou(a: Box, b: Box) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


__all__ = [
    "LINEAGE_SUSPECT_SHARE",
    "QcCorpus",
    "QcCorpusError",
    "QcExclusion",
    "QcLineage",
    "qc_corpus",
    "recheck_documents",
]
