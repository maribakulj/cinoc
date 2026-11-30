"""Tranche 4 · NER sous l'appariement unique (§ 2.4 a, P20, R8).

« Un seul appariement sert les boîtes de régions et les empans NER. » Le
``align_entities`` glouton (tri par IoU décroissant, premier arrivé) est
remplacé : les empans s'apparient comme les boîtes — optimum lexicographique
(nombre de paires admissibles, Σ IoU, …), admissibilité exacte
``2·|∩| ≥ |∪|``, invariant par permutation, égal à l'énumération exhaustive.

Une entité n'a pas d'identifiant et le texte d'un empan n'est pas celui d'une
région : seuls les trois premiers critères et l'invariance sont exercés. La
compatibilité des labels (``casefold``) est la règle actuelle de Cinoc que le
contrat ne modifie pas (M3 : « règle de Cinoc »).

Le test d'isomorphie (``region_detection`` ≡ ``ner_f1`` sur la même instance
unidimensionnelle) est la preuve **comportementale** qu'il n'y a qu'un
appariement : le contrat ne nomme pas la fonction commune.
"""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests.adversarial._hypothese import DETERMINISTE
from tests.adversarial.correspondance._correspondance import (
    Item,
    detection,
    observer,
    optima,
    relative,
    une_page,
)

pytestmark = pytest.mark.tranche("4")

PROFIL = settings(DETERMINISTE, max_examples=250)
LONGUEUR = 30
TEXTE = "abcdefghij" * 3
LABELS = ("PER", "per", "LOC")


def _ensemble(spans: list[tuple[int, int, str]]):  # type: ignore[no-untyped-def]
    from cinoc.evaluation.ner import Entity, EntitySet

    return EntitySet(
        text=TEXTE,
        entities=tuple(
            Entity(label=etiquette, start=debut, end=fin)
            for debut, fin, etiquette in spans
        ),
    )


def _comptes(nom: str, ref, hyp) -> tuple[int, int, int]:  # type: ignore[no-untyped-def]
    obs = observer(nom, _ensemble(ref), _ensemble(hyp))
    assert obs is not None
    return obs.stat.tp, obs.stat.fp, obs.stat.fn  # type: ignore[union-attr]


def _attendu(ref, hyp) -> tuple[int, int, int]:  # type: ignore[no-untyped-def]
    """Énumération exhaustive : le plus grand ensemble de paires d'IoU ≥ 1/2 et de
    labels égaux à la casse près."""
    refs = [Item(relative((s, 0, e, 1), LONGUEUR, 1)) for s, e, _ in ref]
    hyps = [Item(relative((s, 0, e, 1), LONGUEUR, 1)) for s, e, _ in hyp]
    n = len(
        optima(
            refs,
            hyps,
            lambda i, j: ref[i][2].casefold() == hyp[j][2].casefold(),
        )[0]
    )
    return n, len(hyp) - n, len(ref) - n


@st.composite
def empans(draw: st.DrawFn) -> list[tuple[int, int, str]]:
    sortie = []
    for _ in range(draw(st.integers(1, 5))):
        debut = draw(st.integers(0, 14))
        sortie.append(
            (debut, debut + draw(st.integers(2, 12)), draw(st.sampled_from(LABELS)))
        )
    return sortie


@PROFIL
@given(ref=empans(), hyp=empans())
def test_ner__les_comptes_sont_ceux_de_l_enumeration_exhaustive(ref, hyp) -> None:  # type: ignore[no-untyped-def]
    """P20, M8 : ``(tp, fp, fn)`` de ``ner_f1`` = ceux du **plus grand couplage**
    d'empans admissibles (IoU ≥ 1/2, labels égaux à la casse près), énuméré
    exhaustivement — pas ceux du glouton (premier arrivé par IoU décroissante)."""
    assert _comptes("ner_f1", ref, hyp) == _attendu(ref, hyp), f"ref={ref}, hyp={hyp}"


@PROFIL
@given(ref=empans(), hyp=empans(), melange=st.randoms())
def test_ner__invariant_par_permutation_des_entites(ref, hyp, melange) -> None:  # type: ignore[no-untyped-def]
    """M8 : déclarer les entités de la référence ou de la sortie dans un autre
    ordre ne change pas l'appariement."""
    ref2, hyp2 = list(ref), list(hyp)
    melange.shuffle(ref2)
    melange.shuffle(hyp2)
    assert _comptes("ner_f1", ref, hyp) == _comptes("ner_f1", ref2, hyp2)


def test_ner__piege_du_glouton_deux_par_deux() -> None:
    """Le contre-exemple minimal (``test_la_matching``), en empans : A = [3, 13),
    B = [5, 15) pour la référence, X = [4, 14), Y = [0, 10) pour la sortie ; IoU
    (A,X) = (B,X) = 9/11, (A,Y) = 7/13, (B,Y) = 1/3. Le glouton retient A↔X et
    laisse B sans paire admissible (tp = 1) ; l'optimum est A↔Y, B↔X : tp = 2."""
    ref = [(3, 13, "PER"), (5, 15, "PER")]
    hyp = [(4, 14, "PER"), (0, 10, "PER")]
    assert _comptes("ner_f1", ref, hyp) == (2, 0, 0)


@PROFIL
@given(
    spans=st.lists(
        st.tuples(st.integers(0, 14), st.integers(2, 12)), min_size=1, max_size=5
    ),
    spans_hyp=st.lists(
        st.tuples(st.integers(0, 14), st.integers(2, 12)), min_size=1, max_size=5
    ),
)
def test_p20__un_seul_appariement_boites_et_empans_donnent_les_memes_comptes(
    spans,
    spans_hyp,  # type: ignore[no-untyped-def]
) -> None:
    """P20, R8 : « un seul appariement sert les boîtes de régions et les empans
    NER ». Une instance unidimensionnelle (intervalles) est lue deux fois : comme
    des **empans** d'une même catégorie, et comme des **boîtes** pleine hauteur
    sur une page de même largeur. ``ner_f1`` et ``region_detection`` donnent les
    mêmes ``(tp, fp, fn)`` — dans les deux sens de comparaison (glouton ou
    id d'abord d'un côté seulement les feraient diverger)."""
    ref = [(d, d + w) for d, w in spans]
    hyp = [(d, d + w) for d, w in spans_hyp]
    comptes_ner = _comptes(
        "ner_f1", [(s, e, "PER") for s, e in ref], [(s, e, "PER") for s, e in hyp]
    )
    comptes_boites = detection(
        une_page(
            [(f"r{i}", (s, 0, e, 10), None) for i, (s, e) in enumerate(ref)],
            LONGUEUR,
            10,
        ),
        une_page(
            [(f"h{j}", (s, 0, e, 10), None) for j, (s, e) in enumerate(hyp)],
            LONGUEUR,
            10,
        ),
    )
    assert comptes_ner == comptes_boites, f"ref={ref}, hyp={hyp}"


def test_ner__le_troisieme_critere_lit_la_forme_aux_offsets() -> None:
    """§ 2.4 d (NER, critère 3) : le texte d'un empan est sa **forme lue aux
    offsets dans son texte** (``Entity.text`` reste informatif) ; l'IoU se calcule
    après reprojection R14 des empans d'hypothèse en coordonnées de la référence.

    Cas trouvé par énumération (``ner_search``) : texte de référence
    ``aaabaaaa``, texte de sortie ``aaaababa``. R1 = [2, 5) « aba » et
    R2 = [0, 2) « aa » ; la sortie propose H1 = [2, 5) « aab » et
    H2 = [3, 6) « aba ». Après R14, H1 → [2, 4) et H2 → [3, 5) : **même IoU 2/3
    avec R1** (critères 1 et 2 ex æquo). Le critère 3 départage : « aba » contre
    « aba » (distance 0) bat « aab » (distance 2) : H2 est apparié, sa forme est
    exacte. ``ner_f1_exact`` : tp = 1, fp = 1 (H1, sans vis-à-vis), fn = 1 (R2, jamais
    retrouvée) — le glouton, qui prend le plus petit indice, apparie H1 : tp = 0."""
    from cinoc.evaluation.ner import Entity, EntitySet

    ref = EntitySet(
        text="aaabaaaa",
        entities=(Entity("PER", 2, 5), Entity("PER", 0, 2)),
    )
    hyp = EntitySet(
        text="aaaababa",
        entities=(Entity("PER", 2, 5), Entity("PER", 3, 6)),
    )
    exact = observer("ner_f1_exact", ref, hyp)
    assert exact is not None
    assert (exact.stat.tp, exact.stat.fp, exact.stat.fn) == (1, 1, 1)  # type: ignore[union-attr]
    permissif = observer("ner_f1", ref, hyp)
    assert permissif is not None
    assert (permissif.stat.tp, permissif.stat.fp, permissif.stat.fn) == (1, 1, 1)  # type: ignore[union-attr]
