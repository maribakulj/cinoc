"""Corpus de contrôle qualité de la segmentation (QC, Q2, D-318).

Un dossier, une page = trois fichiers : l'image ``<nom>.png``, l'ALTO **source**
(celui de Gallica) ``<nom>.xml``, la vérité terrain ``<nom>.gt.xml`` ; et un fichier
de métadonnées par document (``document``, ``ark`` → grappe, le reste → métadonnées).
Le contrôle **exclut avec motif** — jamais en silence — ce qui ne peut pas être
mesuré honnêtement, et **signale** une VT suspecte d'avoir repris les lignes de la
source.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from cinoc.app.qc_corpus import (
    LINEAGE_SUSPECT_SHARE,
    QcCorpusError,
    qc_corpus,
)
from cinoc.domain.artifacts import ArtifactType

_NS = "http://www.loc.gov/standards/alto/ns-v4#"

#: Deux lignes d'un bloc, en coordonnées d'une page de 1000 × 1500.
_LINES = ((100, 100, 800, 40), (100, 160, 800, 40))


def _alto(width: int, height: int, lines: tuple[tuple[int, int, int, int], ...]) -> str:
    body = "".join(
        f'<TextLine ID="L{k}" HPOS="{x}" VPOS="{y}" WIDTH="{w}" HEIGHT="{h}">'
        f'<String CONTENT="ligne{k}"/></TextLine>'
        for k, (x, y, w, h) in enumerate(lines, start=1)
    )
    return (
        f'<alto xmlns="{_NS}"><Layout><Page ID="P1" WIDTH="{width}" '
        f'HEIGHT="{height}"><PrintSpace><TextBlock ID="B1" HPOS="90" VPOS="90" '
        f'WIDTH="820" HEIGHT="120">{body}</TextBlock></PrintSpace></Page>'
        "</Layout></alto>"
    )


def _shifted(dy: int) -> tuple[tuple[int, int, int, int], ...]:
    return tuple((x, y + dy, w, h) for x, y, w, h in _LINES)


def _page(
    folder: Path,
    name: str,
    *,
    image: tuple[int, int] | None = (1000, 1500),
    source: str | None = None,
    truth: str | None = None,
) -> None:
    if image is not None:
        Image.new("L", image, 255).save(folder / f"{name}.png")
    if source is not None:
        (folder / f"{name}.xml").write_text(source, encoding="utf-8")
    if truth is not None:
        (folder / f"{name}.gt.xml").write_text(truth, encoding="utf-8")


def _ok(folder: Path, name: str) -> None:
    """Une page mesurable : VT tracée indépendamment (lignes décalées de 15 px)."""
    _page(
        folder,
        name,
        source=_alto(1000, 1500, _LINES),
        truth=_alto(1000, 1500, _shifted(15)),
    )


def test_a_valid_page_becomes_a_document_with_its_truth(tmp_path: Path) -> None:
    _ok(tmp_path, "p1")
    result = qc_corpus(tmp_path)
    (document,) = result.corpus.documents
    assert document.id == "p1"
    assert document.image_uri is not None and document.image_uri.endswith("p1.png")
    (truth,) = document.ground_truths
    assert truth.type is ArtifactType.LAYOUT and truth.uri.endswith("p1.gt.xml")
    assert result.excluded == () and result.lineage_suspects == ()


def test_scale_and_unit_differences_are_neutral(tmp_path: Path) -> None:
    # ALTO source en mm10 (page deux fois plus grande en unités), image réduite.
    source = _alto(
        2000, 3000, tuple((2 * x, 2 * y, 2 * w, 2 * h) for x, y, w, h in _LINES)
    )
    _page(
        tmp_path,
        "p1",
        image=(500, 750),
        source=source,
        truth=_alto(1000, 1500, _shifted(15)),
    )
    assert qc_corpus(tmp_path).excluded == ()


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"source": _alto(1000, 1500, _LINES)}, "no_ground_truth"),
        ({"truth": _alto(1000, 1500, _LINES)}, "no_source"),
        ({"source": _alto(1000, 1500, _LINES), "truth": "<alto"}, "unreadable"),
        (
            {"source": _alto(1000, 1500, _LINES), "truth": _alto(1000, 1200, _LINES)},
            "frame_mismatch",
        ),
        (
            {
                "image": (1000, 1300),
                "source": _alto(1000, 1500, _LINES),
                "truth": _alto(1000, 1500, _shifted(15)),
            },
            "frame_mismatch",
        ),
    ],
)
def test_unmeasurable_pages_are_excluded_with_a_reason(
    tmp_path: Path, kwargs: dict[str, object], reason: str
) -> None:
    _ok(tmp_path, "bon")
    _page(tmp_path, "mauvais", **kwargs)  # type: ignore[arg-type]
    result = qc_corpus(tmp_path)
    assert [d.id for d in result.corpus.documents] == ["bon"]
    (exclusion,) = result.excluded
    assert exclusion.document == "mauvais" and exclusion.reason == reason
    assert exclusion.detail


def test_a_truth_copied_from_the_source_is_flagged(tmp_path: Path) -> None:
    _ok(tmp_path, "independante")
    _page(
        tmp_path,
        "copiee",
        source=_alto(1000, 1500, _LINES),
        truth=_alto(1000, 1500, _LINES),
    )
    result = qc_corpus(tmp_path)
    assert {d.id for d in result.corpus.documents} == {"independante", "copiee"}
    (suspect,) = result.lineage_suspects
    assert suspect.document == "copiee"
    assert suspect.share >= LINEAGE_SUSPECT_SHARE


def test_a_copied_truth_in_columns_is_flagged(tmp_path: Path) -> None:
    """Deux colonnes, la VT reprise de la source : chaque ligne doit être retrouvée,
    quelle que soit sa colonne (Q11, D-333 — sur ArGiMi, les lignes de la colonne de
    droite échappaient à la recherche : la source était triée par abscisse)."""
    lines = tuple(
        (100 + 450 * (k % 2), 100 + 60 * (k // 2), 400, 40) for k in range(20)
    )
    _page(
        tmp_path, "colonnes", source=_alto(1000, 1500, lines),
        truth=_alto(1000, 1500, lines),
    )  # fmt: skip
    (suspect,) = qc_corpus(tmp_path).lineage_suspects
    assert suspect.share == 1.0


def test_metadata_gives_cluster_and_strata(tmp_path: Path) -> None:
    _ok(tmp_path, "p1")
    _ok(tmp_path, "p2")
    meta = tmp_path / "meta.csv"
    meta.write_text(
        "document,ark,stratum,siecle\n"
        "p1,bpt6k111,monographie,18e\n"
        "p2,bpt6k111,monographie,18e\n",
        encoding="utf-8",
    )
    corpus = qc_corpus(tmp_path, metadata=meta).corpus
    assert {d.cluster for d in corpus.documents} == {"bpt6k111"}
    assert corpus.documents[0].metadata["stratum"] == "monographie"
    assert corpus.documents[0].metadata["siecle"] == "18e"


@pytest.mark.parametrize(
    "content",
    [
        "document,ark\np1,a\np1,b\n",  # document en double
        "document,ark\ninconnu,a\n",  # document absent du dossier
        "ark\na\n",  # colonne ``document`` manquante
    ],
)
def test_inconsistent_metadata_is_refused(tmp_path: Path, content: str) -> None:
    _ok(tmp_path, "p1")
    meta = tmp_path / "meta.csv"
    meta.write_text(content, encoding="utf-8")
    with pytest.raises(QcCorpusError):
        qc_corpus(tmp_path, metadata=meta)


def test_an_empty_folder_is_refused(tmp_path: Path) -> None:
    with pytest.raises(QcCorpusError):
        qc_corpus(tmp_path)


def _zones(folder: Path, name: str, payload: object) -> None:
    (folder / f"{name}.exclusions.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )


def test_excluded_zones_are_attached_to_the_truth(tmp_path: Path) -> None:
    _ok(tmp_path, "p1")
    _zones(tmp_path, "p1", {"width": 2000, "height": 3000, "zones": []})
    _ok(tmp_path, "p2")
    result = qc_corpus(tmp_path)
    zones = [d.ground_truths[0].exclusions for d in result.corpus.documents]
    assert zones[0] is not None and zones[0].endswith("p1.exclusions.json")
    assert zones[1] is None


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        ({"width": 1000, "zones": []}, "unreadable"),
        ({"width": 1000, "height": 1000, "zones": []}, "frame_mismatch"),
    ],
)
def test_bad_excluded_zones_exclude_the_page(
    tmp_path: Path, payload: object, reason: str
) -> None:
    _ok(tmp_path, "p1")
    _zones(tmp_path, "p1", payload)
    _ok(tmp_path, "p2")
    (exclusion,) = qc_corpus(tmp_path).excluded
    assert (exclusion.document, exclusion.reason) == ("p1", reason)
