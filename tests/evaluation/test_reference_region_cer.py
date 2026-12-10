"""Le CER par région de la VT (``reference_region_cer``, QC segmentation Q8, D-327)
et par groupe de régions (``reference_group_cer``, D-338) : le coût d'une
segmentation au texte, à reconnaisseur constant — tests à réponse connue sur deux
colonnes de deux lignes."""

from __future__ import annotations

from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
)
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.metrics.lines import reference_group_cer, reference_region_cer
from cinoc.evaluation.statistics import ErrorCounts


def _box(x: int, y: int, w: int = 400, h: int = 40) -> Geometry:
    return Geometry(bbox=BBox(x=x, y=y, width=w, height=h))


def _line(text: str, x: int, y: int, w: int = 400) -> Line:
    return Line(text=text, geometry=_box(x, y, w))


def _layout(*regions: Region) -> CanonicalLayout:
    return CanonicalLayout(
        pages=(LayoutPage(width=1000, height=1000, regions=regions),)
    )


def _column(rid: str, x: int, *texts: str) -> Region:
    return Region(
        id=rid,
        geometry=_box(x, 100, 400, 60 * len(texts)),
        lines=tuple(_line(t, x, 100 + 60 * k) for k, t in enumerate(texts)),
    )


#: Deux colonnes : 5 + 5 + 4 + 4 caractères, plus un saut de ligne par colonne.
_GT = _layout(_column("g", 50, "aaaaa", "bbbbb"), _column("d", 550, "cccc", "dddd"))


def _stat(hyp: CanonicalLayout, *, absent: bool = False) -> ErrorCounts | None:
    context = DocContext(
        document_id="p",
        reference=_GT,
        hypothesis=hyp,
        layout_text_level="absent" if absent else "present",
    )
    observation = reference_region_cer.fn(context)
    return None if observation is None else observation.stat  # type: ignore[return-value]


def test_the_ground_truth_against_itself_costs_nothing() -> None:
    assert _stat(_GT) == ErrorCounts(errors=0, reference_length=20)


def test_merged_columns_keep_their_text() -> None:
    """Un seul bloc pour les deux colonnes, lignes intactes : chaque ligne retrouve
    sa colonne, aucun caractère perdu (``region_cer`` les compterait tous)."""
    merged = Region(
        id="m",
        geometry=_box(40, 90, 920, 140),
        lines=(
            _line("aaaaa", 50, 100), _line("cccc", 550, 100),
            _line("bbbbb", 50, 160), _line("dddd", 550, 160),
        ),
    )  # fmt: skip
    assert _stat(_layout(merged)) == ErrorCounts(errors=0, reference_length=20)


def test_a_missed_line_costs_its_characters_and_its_join() -> None:
    hyp = _layout(_column("g", 50, "aaaaa"), _column("d", 550, "cccc", "dddd"))
    assert _stat(hyp) == ErrorCounts(errors=6, reference_length=20)


def test_a_line_across_both_columns_joins_one_of_them() -> None:
    """Une ligne qui traverse les deux colonnes (« aaaaa cccc ») rejoint la colonne
    qu'elle recouvre le plus : la gauche reçoit 5 caractères de trop, la droite en
    perd 4 et son saut de ligne."""
    across = _layout(
        Region(
            id="x",
            lines=(
                _line("aaaaa cccc", 50, 100, w=500),
                _line("bbbbb", 50, 160),
                _line("dddd", 550, 160),
            ),
        )
    )
    assert _stat(across) == ErrorCounts(errors=5 + 5, reference_length=20)


def test_lines_outside_the_ground_truth_blocks_are_not_judged() -> None:
    folio = Region(id="f", lines=(_line("12", 450, 900, w=100),))
    hyp = _layout(*_GT.pages[0].regions, folio)
    assert _stat(hyp) == ErrorCounts(errors=0, reference_length=20)


def test_a_segmenter_without_text_is_not_applicable() -> None:
    assert _stat(_GT, absent=True) is None


# --------------------------------------------------------------------------- #
# Le texte localisé par sa région (D-335)
# --------------------------------------------------------------------------- #


def _block(
    rid: str, x: int, *texts: str, y: int = 100, h: int = 120, w: int = 400
) -> Region:
    """Une région localisée dont les lignes n'ont pas de géométrie : une VT à
    régions seules, ou un bloc lu par un lecteur qui ne rend que du texte."""
    return Region(
        id=rid,
        geometry=_box(x, y, w, h),
        lines=tuple(Line(text=t) for t in texts),
    )


#: La même page, sans lignes localisées : le texte est porté par les régions.
_GT_BLOCKS = _layout(
    _block("g", 50, "aaaaa", "bbbbb"), _block("d", 550, "cccc", "dddd")
)


def _stat_on(
    reference: CanonicalLayout, hyp: CanonicalLayout, *, grouped: bool = False
) -> ErrorCounts | None:
    context = DocContext(
        document_id="p",
        reference=reference,
        hypothesis=hyp,
        layout_text_level="present",
    )
    metric = reference_group_cer if grouped else reference_region_cer
    observation = metric.fn(context)
    return None if observation is None else observation.stat  # type: ignore[return-value]


def test_a_ground_truth_of_regions_only_is_measured_by_its_regions() -> None:
    assert _stat_on(_GT_BLOCKS, _GT_BLOCKS) == ErrorCounts(
        errors=0, reference_length=20
    )
    # Les lignes localisées d'une sortie se rangent dans ces régions.
    assert _stat_on(_GT_BLOCKS, _GT) == ErrorCounts(errors=0, reference_length=20)


def test_a_block_reader_without_line_geometry_is_judged() -> None:
    """Un lecteur de bloc qui ne rend que du texte (le fan-out d'un VLM) : ses
    lignes n'ont pas de géométrie, son texte se range par la boîte du bloc. Il
    était perdu tout entier — 20 caractères d'erreur sur 20."""
    assert _stat_on(_GT, _GT_BLOCKS) == ErrorCounts(errors=0, reference_length=20)
    one_block_short = _layout(
        _block("g", 50, "aaaaa"), _block("d", 550, "cccc", "dddd")
    )
    assert _stat_on(_GT, one_block_short) == ErrorCounts(errors=6, reference_length=20)


def test_a_block_over_both_regions_gives_its_text_to_one() -> None:
    """Un seul bloc de la sortie sur les deux colonnes de la VT, sans lignes
    localisées : son texte entier rejoint la colonne qu'il recouvre le plus (la
    gauche, à égalité la première) ; la droite perd ses 9 caractères, la gauche
    reçoit les siens et un saut de ligne de trop."""
    both = _layout(
        Region(
            id="m",
            geometry=_box(50, 100, 900, 120),
            lines=(Line(text="aaaaa\nbbbbb"), Line(text="cccc\ndddd")),
        )
    )
    assert _stat_on(_GT_BLOCKS, both) == ErrorCounts(errors=9 + 10, reference_length=20)


def test_unlocalized_regions_stay_unjudged() -> None:
    """Ni la région ni ses lignes localisées : aucun lieu, rien à mesurer."""
    nowhere = _layout(Region(id="g", lines=(Line(text="aaaaa"),)))
    assert _stat_on(nowhere, _GT) is None


# Par groupe de régions (D-338)
# --------------------------------------------------------------------------- #

#: Un seul bloc de la sortie sur les deux colonnes, lu sans faute.
_BOTH = _layout(
    Region(
        id="m",
        geometry=_box(50, 100, 900, 120),
        lines=(Line(text="aaaaa\nbbbbb"), Line(text="cccc\ndddd")),
    )
)


def test_a_block_over_both_regions_reads_them_as_one_group() -> None:
    """Le bloc qui couvre les deux colonnes les réunit : lu sans faute, il ne coûte
    rien — 19 erreurs par région. Le dénominateur reste celui des régions."""
    assert _stat_on(_GT_BLOCKS, _BOTH, grouped=True) == ErrorCounts(
        errors=0, reference_length=20
    )


def test_a_group_still_pays_what_its_block_misreads() -> None:
    misread = _layout(
        Region(
            id="m",
            geometry=_box(50, 100, 900, 120),
            lines=(Line(text="aaaaa\nbbbbb"), Line(text="cccc")),
        )
    )
    assert _stat_on(_GT_BLOCKS, misread, grouped=True) == ErrorCounts(
        errors=5, reference_length=20
    )


def test_without_a_covering_block_groups_are_the_regions() -> None:
    """Des lignes localisées, chacune dans sa colonne : aucun groupe, la mesure est
    celle par région — une ligne manquée coûte pareil des deux côtés."""
    for hyp in (_GT, _GT_BLOCKS, _layout(_block("g", 50, "aaaaa"))):
        assert _stat_on(_GT_BLOCKS, hyp, grouped=True) == _stat_on(_GT_BLOCKS, hyp)


def test_a_block_that_only_grazes_a_region_does_not_absorb_it() -> None:
    """Moins de la moitié de la colonne droite sous le bloc gauche : pas de groupe,
    la droite reste jugée seule (et perd ses 9 caractères)."""
    grazing = _layout(_block("m", 50, "aaaaa", "bbbbb", w=600))
    assert _stat_on(_GT_BLOCKS, grazing, grouped=True) == ErrorCounts(
        errors=9, reference_length=20
    )
