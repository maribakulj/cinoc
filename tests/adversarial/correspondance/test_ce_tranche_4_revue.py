"""Tranche 4 · contre-exemples de la contre-expertise de ``dca07e9``.

Portés en tests rouges contre CONTRATS.md § 2.4 d, **quatrième complément** (qui
remplace, là où ils divergent, le second et le troisième) :

- critère 4 défini : clé(r) = (page, y0, x0, y1, x1, texte) ; parmi les optima des
  critères 1 à 3, celui dont le vecteur indicateur est lexicographiquement maximal ;
  rangs canoniques, jamais l'indice de déclaration ; **texte absent = ``""``** ;
- régions sans géométrie (absente, d'aire nulle, page sans repère) hors de
  **toutes** les métriques de structure, qualificatifs ``unlocalized_reference`` /
  ``unlocalized_hypothesis``, toutes les pages sans région de VT localisée →
  ``not_applicable`` ; M7 et M4 sans exception ;
- condition 1 : seuls les octets **lus** comptent ;
- régions que l'ordre ne nomme pas : hors τ, linéarisées en N7 ; un id cité deux
  fois dans l'ordre est refusé à la validation du domaine ;
- unité d'appariement : toute feuille, et toute région qui porte des lignes ;
- projection unique sans exception (standardisation de dataset) ;
- calibration : chemin de la DP lexicographique retracé depuis la fin.

Oracles : ``_correspondance.optimum_canonique`` (énumération exhaustive, ``Fraction``,
clés canoniques), un tracé de DP écrit à la main pour la calibration.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
)
from tests.adversarial._hypothese import DETERMINISTE
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance._correspondance import (
    RELATIONS,
    alto,
    attendu_page,
    brique_layout,
    chaine_filiale,
    chaine_independante,
    decale_regions,
    detection,
    erreurs_region_cer,
    exiger_metrique,
    mise_en_page,
    mise_en_page_json,
    monter,
    observer,
    page,
    region,
    relations_observees,
    transformation,
    une_page,
)

pytestmark = pytest.mark.tranche("4")

PROFIL = settings(DETERMINISTE, max_examples=250)

BASE = [(0, 0, 10, 10), (0, 0, 10, 11), (0, 0, 11, 10), (0, 1, 10, 11), (1, 0, 11, 10)]


def _stat(obs):  # type: ignore[no-untyped-def]
    return None if obs is None else obs.stat.model_dump()


# --------------------------------------------------------------------------
# Critère 4 défini, texte absent = "" (crit4_ordre, perm_min, oracle_match2)
# --------------------------------------------------------------------------


@pytest.mark.parametrize("ordre", [(0, 1), (1, 0)], ids=["h0_h1", "h1_h0"])
def test_critere4__deux_boites_identiques_textes_distincts_rang_canonique(
    ordre: tuple[int, int],
) -> None:
    """``crit4_ordre.py`` : la VT a trois régions de boîtes voisines ; l'hypothèse
    deux régions de **même boîte**, de textes « » et « b ». L'optimum
    lexicographique est unique (critères 1 à 4 sur la géométrie et les textes) ;
    ``region_cer`` ne dépend pas de l'ordre de déclaration. Attendu : la valeur de
    l'énumération canonique (aujourd'hui 1/2 ou 2/2 selon l'ordre)."""
    ref = [
        ("r0", (0, 0, 10, 11), "b"),
        ("r1", (0, 0, 10, 10), "a"),
        ("r2", (0, 0, 11, 10), ""),
    ]
    hyps = [("h0", (0, 0, 10, 10), ""), ("h1", (0, 0, 10, 10), "b")]
    (attendu,) = attendu_page(ref, hyps, 100, 100)[1]
    declare = [hyps[k] for k in ordre]
    assert erreurs_region_cer(une_page(ref), une_page(declare))[0] == attendu


@pytest.mark.parametrize(
    "ordre", [("h1", "h2"), ("h2", "h1")], ids=["b_puis_ab", "ab_puis_b"]
)
def test_critere4__le_texte_departage_a_distance_egale(ordre: tuple[str, str]) -> None:
    """``perm_min.py`` : la VT « a » ; deux régions d'hypothèse de même boîte, « b »
    et « ab », toutes deux à distance 1. La clé inclut le texte : « ab » < « b »,
    c'est donc « ab » qui est apparié (1 édition + « b » inséré = 2), quel que soit
    l'ordre de déclaration (aujourd'hui 3 ou 2)."""
    ref = [("r", (0, 0, 10, 10), "a")]
    hyps = {"h1": ("h1", (0, 0, 10, 10), "b"), "h2": ("h2", (0, 0, 10, 10), "ab")}
    (attendu,) = attendu_page(ref, list(hyps.values()), 100, 100)[1]
    assert attendu == 2
    observe = erreurs_region_cer(une_page(ref), une_page([hyps[k] for k in ordre]))
    assert observe == (2, 1)


def test_critere4__texte_absent_vaut_chaine_vide_au_critere_3() -> None:
    """``perm_min.py`` (2ᵉ ligne) : la VT « abc » ; deux régions d'hypothèse de même
    boîte, l'une **sans ligne**, l'autre « abd ». Texte absent = ``""`` : la
    distance de la première est 3, celle de la seconde 1 — c'est « abd » qui est
    apparié : 1 édition. (Aujourd'hui la région sans ligne vaut « distance 0 » et
    est appariée : 6.)"""
    ref = une_page([("r", (0, 0, 10, 10), "abc")])
    hyp = une_page([("h0", (0, 0, 10, 10), None), ("h1", (0, 0, 10, 10), "abd")])
    seule = une_page([("h1", (0, 0, 10, 10), "abd")])
    assert erreurs_region_cer(ref, seule)[0] == 1
    assert erreurs_region_cer(ref, hyp) == (1, 3)


@st.composite
def instances_denses(draw: st.DrawFn):  # type: ignore[no-untyped-def]
    """Beaucoup d'ex æquo (cinq boîtes voisines), coordonnées multipliées par ``k``
    et décalées de 10⁴⁰ (``oracle_match2.py``), textes absents ou vides compris."""
    k = draw(st.sampled_from((1, 7)))
    decalage = draw(st.sampled_from((0, 20 * 10**40)))
    texte = st.sampled_from(["a", "b", "ab", "", None])
    # un tirage sur quatre : une hypothèse **sans aucune ligne** (segmentation seule
    # côté contenu, niveau texte présent côté déclaration)
    sans_ligne = draw(st.sampled_from((False, False, False, True)))

    def cote(prefixe: str, sans: bool = False):  # type: ignore[no-untyped-def]
        n = draw(st.integers(2, 5))
        return [
            (
                f"{prefixe}{i}",
                tuple(v * k + decalage for v in draw(st.sampled_from(BASE))),
                None if sans else draw(texte),
            )
            for i in range(n)
        ]

    return cote("r"), cote("h", sans_ligne), decalage + 12 * k


@settings(DETERMINISTE, max_examples=120)
@given(donnees=instances_denses())
def test_critere4__instances_denses_egales_a_l_enumeration_canonique(donnees) -> None:  # type: ignore[no-untyped-def]
    """``oracle_match2.py`` : sur des instances denses (ex æquo partout, grandes
    coordonnées, textes ``None``/``""``), ``(tp, fp, fn)`` et le numérateur de
    ``region_cer`` sont **ceux de l'unique appariement canonique** de
    l'énumération exhaustive (critères 1 à 4 définis)."""
    ref, hyp, taille = donnees
    attendu, erreurs, longueur = attendu_page(ref, hyp, taille, taille)
    mep_ref, mep_hyp = une_page(ref, taille, taille), une_page(hyp, taille, taille)
    assert detection(mep_ref, mep_hyp) == attendu
    if all(t is None for _, _, t in ref):
        # VT sans aucune ligne : ni texte de référence à compter ; le contrat ne dit
        # rien de ce niveau (question remontée) — rien n'est exigé de ``region_cer``.
        return
    # Le niveau texte d'une sortie ``LAYOUT`` est **déclaré**, jamais lu dans son
    # contenu (§ 2.4 d, seconde contre-expertise) : en appel direct il existe, et une
    # hypothèse sans aucune ligne perd toutes ses régions (texte absent = ``""``).
    assert erreurs_region_cer(mep_ref, mep_hyp) == (next(iter(erreurs)), longueur), (
        f"ref={ref}, hyp={hyp}"
    )


@st.composite
def instances_a_permuter(draw: st.DrawFn):  # type: ignore[no-untyped-def]
    n, m = draw(st.integers(2, 5)), draw(st.integers(2, 5))
    texte = st.sampled_from(["a", "b", "ab", "", None])
    ref = [(f"r{i}", draw(st.sampled_from(BASE)), draw(texte)) for i in range(n)]
    hyp = [(f"h{j}", draw(st.sampled_from(BASE)), draw(texte)) for j in range(m)]
    ordre_ref = draw(st.permutations([f"r{i}" for i in range(n)]))
    ordre_hyp = draw(st.permutations([f"h{j}" for j in range(m)]))
    return ref, hyp, tuple(ordre_ref), tuple(ordre_hyp)


@PROFIL
@given(donnees=instances_a_permuter(), melange=st.randoms())
def test_critere4__le_resultat_de_toutes_les_metriques_est_invariant_par_permutation(  # type: ignore[no-untyped-def]
    donnees, melange
) -> None:
    """§ 2.4 d : « M8 "invariant par permutation" vaut pour le résultat de **toutes**
    les métriques ». Régions de mêmes boîtes, textes absents ou vides, permutées des
    deux côtés (l'ordre de lecture est fixé, indépendant de la déclaration) :
    ``region_detection``, ``region_cer``, les trois relations, ``reading_order_tau``
    et ``reading_order_coverage`` publient la même statistique."""
    exiger_metrique(*RELATIONS)
    ref, hyp, ordre_ref, ordre_hyp = donnees
    noms = ("region_detection", "region_cer", *RELATIONS)
    # La clé du critère 4 porte le rang de lecture de chaque côté (§ 2.4 d) : τ et
    # couverture sont invariants, sans condition sur l'unicité des clés.
    noms += ("reading_order_tau", "reading_order_coverage")

    def resultats(r, h):  # type: ignore[no-untyped-def]
        a = une_page(r, 100, 100, ordre=ordre_ref)
        b = une_page(h, 100, 100, ordre=ordre_hyp)
        return {nom: _stat(observer(nom, a, b)) for nom in noms}

    avant = resultats(ref, hyp)
    ref2, hyp2 = list(ref), list(hyp)
    melange.shuffle(ref2)
    melange.shuffle(hyp2)
    assert resultats(ref2, hyp2) == avant, f"ref={ref}, hyp={hyp}"


# --------------------------------------------------------------------------
# Régions sans géométrie : hors de toutes les métriques de structure
# --------------------------------------------------------------------------

STRUCTURE = ("region_cer", "region_detection", *RELATIONS)
#: § 2.4 d, 4ᵉ complément : τ et couverture en font partie.
STRUCTURE_COMPLETE = (*STRUCTURE, "reading_order_tau", "reading_order_coverage")


def test_non_localisee__aucune_region_de_vt_localisee_tout_est_non_applicable() -> None:
    """``m7_sans_geometrie.py`` (§ 2.4 d, 4ᵉ complément) : une VT dont **aucune**
    région n'est localisée (ni boîte, ni polygone) n'a rien à mesurer : toutes les
    métriques de structure sont ``not_applicable`` (niveau absent). L'hypothèse
    identique à la VT ne peut donc pas être notée : aujourd'hui ``region_cer``
    publie 10 sur 5, un layout identique à sa VT."""
    exiger_metrique(*RELATIONS)
    vt = une_page([("r1", None, "abc"), ("r2", None, "de")])
    notees = {nom: _stat(observer(nom, vt, vt)) for nom in STRUCTURE_COMPLETE}
    assert notees == dict.fromkeys(STRUCTURE_COMPLETE), notees


def test_non_localisee__une_page_sans_repere_est_hors_des_metriques() -> None:
    """``page_sans_repere.py`` : deux pages, p1 localisée, p2 **sans dimensions**
    (pas de repère : ses régions sont sans géométrie). Hypothèse identique à la VT.
    p2 est hors de toutes les métriques : ni fp, ni fn, ni texte perdu ou inséré.
    ``region_detection`` = (1, 0, 0) ; ``region_cer`` : 0 édition (aujourd'hui
    (1, 1, 1) et 4 sur 4)."""
    p1 = LayoutPage(width=100, height=100, regions=(region("a", (0, 0, 50, 50), "aa"),))
    p2 = LayoutPage(
        width=None, height=None, regions=(region("b", (0, 0, 50, 50), "bb"),)
    )
    vt = CanonicalLayout(pages=(p1, p2))
    assert detection(vt, vt) == (1, 0, 0)
    # numérateur **et** longueur de référence excluent le texte non localisé
    assert erreurs_region_cer(vt, vt) == (0, 2)
    # couverture = régions de VT localisées appariées / régions de VT localisées
    couverture = observer("reading_order_coverage", vt, vt)
    assert couverture is not None
    assert (couverture.stat.count, couverture.stat.total) == (1, 1)  # type: ignore[union-attr]


def test_non_localisee__l_aire_nulle_n_est_pas_localisee() -> None:
    """Une région d'aire nulle (largeur 0) n'est localisée ni côté VT ni côté
    hypothèse : hors des métriques. VT = hypothèse = {a : aire nulle « abc »,
    b : « x » localisée} : ``region_cer`` = 0 et ``region_detection`` = (1, 0, 0)."""
    couche = une_page(
        [("a", (10, 0, 10, 50), "abc"), ("b", (50, 50, 90, 90), "x")], 100, 100
    )
    assert detection(couche, couche) == (1, 0, 0)
    assert erreurs_region_cer(couche, couche) == (0, 1)


@st.composite
def mises_en_page_hasardeuses(draw: st.DrawFn) -> CanonicalLayout:
    """Une page de 1 à 4 régions : boîte normale, d'aire nulle, ou absente ; textes
    éventuellement vides ; la page peut manquer de dimensions."""
    regions = []
    for i in range(draw(st.integers(1, 4))):
        genre = draw(st.sampled_from(("boite", "boite", "nulle", "absente")))
        if genre == "boite":
            x, y = draw(st.integers(0, 15)), draw(st.integers(0, 15))
            boite = (x, y, x + draw(st.integers(2, 10)), y + draw(st.integers(2, 10)))
        elif genre == "nulle":
            boite = (5, 5, 5, 20)
        else:
            boite = None
        regions.append(
            region(f"r{i}", boite, draw(st.sampled_from(["a", "bc", "", "abc"])))
        )
    dims = draw(st.sampled_from(((30, 30), (30, 30), (None, None))))
    return CanonicalLayout(
        pages=(LayoutPage(width=dims[0], height=dims[1], regions=tuple(regions)),)
    )


@PROFIL
@given(layout=mises_en_page_hasardeuses())
def test_m7_structure__un_layout_identique_ne_fait_aucune_erreur(layout) -> None:  # type: ignore[no-untyped-def]
    """M7 sans exception : un layout **identique** à sa VT n'a jamais d'erreur sur
    une métrique de structure applicable — quelles que soient les régions sans
    géométrie, d'aire nulle ou à page sans repère. ``region_cer`` : 0 édition ;
    ``region_detection`` : ni fp ni fn ; ``region_merge_rate`` et
    ``region_split_rate`` ne comptent rien de ce que l'hypothèse ajoute."""
    cer = observer("region_cer", layout, layout)
    assert cer is None or cer.stat.errors == 0, cer  # type: ignore[union-attr]
    det = observer("region_detection", layout, layout)
    assert det is None or (det.stat.fp, det.stat.fn) == (0, 0), det  # type: ignore[union-attr]


def _boite_de(r: Region) -> tuple[int, int, int, int] | None:
    if r.geometry is None or r.geometry.bbox is None:
        return None
    b = r.geometry.bbox
    return (b.x, b.y, b.x + b.width, b.y + b.height)


@st.composite
def cas_m4(draw: st.DrawFn):  # type: ignore[no-untyped-def]
    """Régions de VT (boîtes qui se recouvrent, certaines sans géométrie ou d'aire
    nulle, parfois un bloc composé sans géométrie qui en enveloppe deux), et la
    région ``k`` qu'on corrige ou qu'on perd."""
    n = draw(st.integers(1, 5))
    regions = []
    for i in range(n):
        genre = draw(st.sampled_from(("boite", "boite", "boite", "nulle", "absente")))
        if genre == "boite":
            x, y = draw(st.integers(0, 20)), draw(st.integers(0, 20))
            boite = (x, y, x + draw(st.integers(5, 30)), y + draw(st.integers(5, 30)))
        else:
            boite = (3, 3, 3, 9) if genre == "nulle" else None
        texte = "".join(draw(st.lists(st.sampled_from("abc"), min_size=1, max_size=4)))
        regions.append(region(f"r{i}", boite, texte))
    return regions, draw(st.integers(0, n - 1)), draw(st.booleans())


def _page_m4(regions: list[Region], compose: bool) -> CanonicalLayout:
    regions = list(regions)
    if compose and len(regions) >= 2:
        regions = [Region(id="blk", regions=tuple(regions[:2])), *regions[2:]]
    return CanonicalLayout(
        pages=(LayoutPage(width=100, height=100, regions=tuple(regions)),)
    )


@PROFIL
@given(cas=cas_m4())
def test_m4_structure__perdre_une_region_n_est_jamais_mieux_note_qu_une_coquille(
    cas,
) -> None:  # type: ignore[no-untyped-def]
    """M4 sans exception (``m4_prop.py``) : sur des régions qui se recouvrent,
    sans géométrie, d'aire nulle ou imbriquées, perdre la région ``k`` n'a jamais
    un numérateur de ``region_cer`` inférieur à celui d'une coquille dans cette
    région (quand les deux sont notées). Aujourd'hui le texte non localisé d'une
    hypothèse compte en insertions et fausse la comparaison."""
    regions, k, compose = cas
    texte = regions[k].lines[0].text
    coquille = list(regions)
    coquille[k] = region(regions[k].id, _boite_de(regions[k]), "z" + texte[1:])
    perdue = regions[:k] + regions[k + 1 :]
    vt = _page_m4(regions, compose)
    observe_coquille = observer("region_cer", vt, _page_m4(coquille, compose))
    observe_perdue = observer("region_cer", vt, _page_m4(perdue, compose))
    # Niveau texte présent en appel direct (§ 2.4 d) : une page vide perd toutes ses
    # régions et reste **notée** ; seule une VT sans région localisée n'est pas
    # applicable. (Resserrement : un ``assume`` masquait les observations absentes.)
    if not _vt_localisee(regions):
        assert observe_coquille is None and observe_perdue is None
        return
    assert observe_coquille is not None and observe_perdue is not None
    assert observe_perdue.stat.errors >= observe_coquille.stat.errors  # type: ignore[union-attr]


@PROFIL
@given(cas=cas_m4())
def test_m4_structure__produire_du_texte_non_localise_n_est_jamais_pire_que_rien(
    cas,
) -> None:  # type: ignore[no-untyped-def]
    """§ 2.4 d : « produire du texte non localisé n'est jamais pire que ne rien
    produire ». Ajouter à l'hypothèse une région **sans géométrie** portant du
    texte ne fait jamais monter le numérateur de ``region_cer``."""
    regions, k, compose = cas
    vt = _page_m4(regions, compose)
    reste = regions[:k] + regions[k + 1 :]
    sans = _page_m4(reste, compose)  # peut être une page vide : « rien »
    avec = _page_m4([*reste, region("x", None, "inventé")], compose)
    a, b = observer("region_cer", vt, sans), observer("region_cer", vt, avec)
    # Resserrement : plus d'``assume`` — « rien » est noté (niveau texte présent),
    # et le texte non localisé ne change ni l'applicabilité ni le numérateur.
    if not _vt_localisee(regions):
        assert a is None and b is None
        return
    assert a is not None and b is not None
    assert b.stat.errors <= a.stat.errors  # type: ignore[union-attr]


def _vt_localisee(regions: list[Region]) -> bool:
    for r in regions:
        boite = _boite_de(r)
        if boite is not None and boite[2] > boite[0] and boite[3] > boite[1]:
            return True
    return False


def _qualificatifs(score) -> tuple[str, ...]:  # type: ignore[no-untyped-def]
    from tests.adversarial._contrat import exige

    return tuple(exige(score, "qualifiers", "§ 2.4 d, qualificatifs de document"))


@pytest.mark.parametrize(
    ("vt_sans_geo", "hyp_sans_geo", "attendu"),
    [
        (True, False, ("unlocalized_reference",)),
        (False, True, ("unlocalized_hypothesis",)),
        (True, True, ("unlocalized_hypothesis", "unlocalized_reference")),
        (False, False, ()),
    ],
    ids=["vt", "hypothese", "les_deux", "aucune"],
)
def test_non_localisee__le_document_porte_les_qualificatifs(
    tmp_path: Path,
    vt_sans_geo: bool,
    hyp_sans_geo: bool,
    attendu: tuple[str, ...],
) -> None:
    """§ 2.4 d : un document dont une région de VT (resp. d'hypothèse) est sans
    géométrie porte ``unlocalized_reference`` (resp. ``unlocalized_hypothesis``) ;
    ``qualifiers`` est trié. Les autres régions sont localisées et appariées : la
    mesure existe, et dit ce qu'elle n'a pas vu. Le qualificatif est porté par le
    ``MetricScore`` de **chacune** des métriques de structure du document :
    détection, ``region_cer``, les trois relations, τ et couverture."""
    vt = mise_en_page(
        page(
            [
                region("r1", (0, 0, 100, 40), "alpha"),
                region("r2", None if vt_sans_geo else (0, 60, 100, 100), "beta"),
            ]
        )
    )
    hyp = mise_en_page(
        page(
            [
                region("h1", (0, 0, 100, 40), "alpha"),
                region("h2", None if hyp_sans_geo else (0, 60, 100, 100), "beta"),
            ]
        )
    )
    brique = brique_layout("ce_hyp", lambda _a: mise_en_page_json(hyp), entree=T.IMAGE)
    campagne = monter(
        tmp_path,
        verite=mise_en_page_json(vt),
        pipeline_=chaine_independante(brique),
        briques=[brique],
        metriques=(*STRUCTURE_COMPLETE,),
        nom_vt="d1.gt.json",
    )
    for nom in STRUCTURE_COMPLETE:
        assert _qualificatifs(campagne.score(nom)) == attendu, nom


def test_non_localisee__une_paire_heritee_exige_une_geometrie_localisee(
    tmp_path: Path,
) -> None:
    """``heritee_aire_nulle.py`` : sous filiation, la région ``a`` de la VT est
    d'aire nulle (largeur 0), reprise avec le même id et la même boîte mais un
    texte corrigé (« abd » pour « abc »). Une paire héritée exige une géométrie
    localisée **des deux côtés** : ``a`` n'est ni appariée ni comptée (aujourd'hui
    la paire se forme et compte 1 édition). Seule ``b`` est mesurée, et exacte."""
    vt = alto([("a", (10, 0, 10, 50), "abc"), ("b", (50, 50, 90, 90), "x")])
    brique = brique_layout(
        "ce_aire_nulle",
        transformation(
            lambda layout: decale_regions(layout, {"a": ((10, 0, 10, 50), "abd")})
        ),
        entree=T.LAYOUT,
        declare=True,
    )
    campagne = monter(
        tmp_path, verite=vt, pipeline_=chaine_filiale(brique), briques=[brique]
    )
    assert campagne.comptes_region_cer()[0] == 0


# --------------------------------------------------------------------------
# Condition 1 : seuls les octets lus comptent (filiation_voisin)
# --------------------------------------------------------------------------


def test_filiation__un_emplacement_sonde_mais_non_lu_n_est_pas_une_lecture(
    tmp_path: Path,
) -> None:
    """``filiation_voisin.py`` : ``alto_source`` sonde ``<stem>.xml`` puis
    ``<stem>.alto.xml``. L'OCR est ``d1.xml`` (lu) ; la VT est ``d1.alto.xml`` (aux
    octets différents, jamais lue). L'emplacement sondé entre dans la ``lookup_key``,
    **jamais** dans les lectures qui fondent la filiation : pas de filiation, donc
    21/25 et ``region_detection`` notée (2, 0, 0) — comme pour ``d1.gt.xml``
    (aujourd'hui 19/25 et ``regions_inherited``)."""
    from tests.adversarial.correspondance.test_ce_tranche_4_filiation import (
        VT,
        _remplace_r2_par_h2,
    )

    brique = brique_layout(
        "ce_voisin", transformation(_remplace_r2_par_h2), entree=T.LAYOUT, declare=True
    )
    ocr = VT.replace(b"<Layout>", b"<!-- OCR, pas la VT --><Layout>")
    campagne = monter(
        tmp_path,
        verite=VT,
        nom_vt="d1.alto.xml",
        alto_voisin=ocr,
        pipeline_=chaine_filiale(brique),
        briques=[brique],
    )
    assert campagne.comptes_region_cer() == (21, 25)
    assert campagne.comptes_detection() == (2, 0, 0)


# --------------------------------------------------------------------------
# Régions que l'ordre ne nomme pas ; id dupliqué dans l'ordre
# --------------------------------------------------------------------------


def _non_nommees(ordre: tuple[str, ...], declaration: str) -> CanonicalLayout:
    boites = {"a": (0, 0, 100, 5), "b": (0, 10, 100, 15), "c": (0, 50, 100, 55)}
    regions = [region(i, boites[i], i.upper()) for i in declaration]
    return mise_en_page(page(regions, 100, 100, ordre))


@pytest.mark.parametrize("declaration", ["acb", "abc", "cba"])
def test_ordre__les_regions_non_nommees_viennent_apres_dans_l_ordre_canonique(
    declaration: str,
) -> None:
    """``non_nommees.py`` (4ᵉ complément) : l'ordre ne nomme que « a » ; « b » (y0 = 10)
    et « c » (y0 = 50) ne sont pas nommées. La linéarisation les place après les
    régions nommées, dans l'ordre canonique N7 (y0, x0, id) — **jamais dans l'ordre de
    déclaration** : « A\\nB\\nC » quelle que soit la déclaration (aujourd'hui, l'ordre
    déclaré)."""
    from tests.adversarial.correspondance._correspondance import projection_unique

    texte = projection_unique()(_non_nommees(("a",), declaration))
    assert texte == "A\nB\nC"


def test_ordre__la_reference_n_ordonne_pas_ce_que_l_ordre_ne_nomme_pas() -> None:
    """Le τ exclut toute paire qui contient une région que l'ordre de la référence
    ne nomme pas. Référence : l'ordre ne nomme que « a » (b et c sont libres) ;
    hypothèse a, b, c : aucune paire à compter (0 sur 0), pas 1 sur 3 comme quand
    b et c étaient « ordonnées » entre elles par l'ordre de déclaration."""
    ref = _non_nommees(("a",), "acb")
    hyp = _non_nommees(("a", "b", "c"), "abc")
    obs = observer("reading_order_tau", ref, hyp)
    assert obs is None or (obs.stat.count, obs.stat.total) == (0, 0), obs  # type: ignore[union-attr]


def test_ordre__seules_les_paires_nommees_comptent() -> None:
    """Référence : l'ordre nomme a et b (« a » puis « b »), « c » est libre ;
    l'hypothèse lit b, a, c : une seule paire est ordonnée par la référence (a, b),
    et elle est inversée : 1 sur 1."""
    ref = _non_nommees(("a", "b"), "abc")
    hyp = _non_nommees(("b", "a", "c"), "abc")
    obs = observer("reading_order_tau", ref, hyp)
    assert obs is not None and (obs.stat.count, obs.stat.total) == (1, 1)  # type: ignore[union-attr]


def test_ordre__un_alto_est_mappe_avec_un_reading_order_explicite() -> None:
    """§ 2.4 d : « un ALTO, dont l'ordre est celui des blocs du fichier, est mappé
    avec un ``reading_order`` explicite » : les identifiants des blocs, dans
    l'ordre du fichier."""
    from cinoc.formats.layout_xml import parse_layout_xml

    regions = [(f"b{i}", (10 * i, 0, 10 * i + 8, 8), "x") for i in range(3)]
    ordre = parse_layout_xml(alto(regions, 100, 100)).pages[0].reading_order
    assert ordre == ("b0", "b1", "b2")


def test_ordre__un_id_cite_deux_fois_est_refuse_a_la_validation_du_domaine() -> None:
    """``ordre_doublon.py`` : un ``reading_order`` qui cite deux fois un id (PAGE mal
    formé, membre répété d'un groupe) est **refusé** à la validation du domaine —
    une VT qui ordonnerait (a, b) et (b, a) ne note rien (« VT ou sortie
    illisible »). Aujourd'hui, τ d'une VT contre elle-même : 1 sur 3."""
    from pydantic import ValidationError

    from cinoc.domain.errors import CinocError
    from tests.adversarial.correspondance._correspondance import exiger_order_group

    OrderGroup = exiger_order_group()
    for ordre in (
        ("a", "b", "a"),
        ("a", OrderGroup(ordered=True, members=("b", "a"))),
        (OrderGroup(ordered=False, members=("a", "b")), "b"),
    ):
        with pytest.raises((ValidationError, CinocError)):
            LayoutPage(width=100, height=100, reading_order=ordre)


# --------------------------------------------------------------------------
# Unité d'appariement : une région qui porte elle-même des lignes
# --------------------------------------------------------------------------


def _bloc_compose(avec_titre: bool) -> CanonicalLayout:
    g = Geometry(bbox=BBox(x=0, y=0, width=100, height=100))
    titre = (Line(id="c1", text="TITRE DU BLOC"),) if avec_titre else ()
    enfant = region("l", (0, 50, 100, 90), "enfant")
    return CanonicalLayout(
        pages=(
            LayoutPage(
                width=100,
                height=100,
                regions=(Region(id="c", geometry=g, lines=titre, regions=(enfant,)),),
            ),
        )
    )


def test_unite__un_bloc_compose_a_texte_propre_est_une_unite_d_appariement() -> None:
    """``texte_compose.py`` : un bloc composé qui porte des lignes **à son niveau**
    (PAGE : ``TextRegion`` avec ``TextLine`` et sous-régions) est une unité
    d'appariement. L'hypothèse perd son titre : 13 caractères perdus, 0 pour
    l'enfant, sur 19 de référence (aujourd'hui : 0 sur 6, le texte du bloc n'est ni
    compté ni perdu). Et le bloc recouvre son enfant : ``region_ref_overlap`` = 2
    sur 2."""
    exiger_metrique(*RELATIONS)
    vt, hyp = _bloc_compose(True), _bloc_compose(False)
    assert erreurs_region_cer(vt, hyp) == (13, 19)
    assert relations_observees(vt, vt)["region_ref_overlap"] == (2, 2)


# --------------------------------------------------------------------------
# Projection unique, sans exception : la standardisation de dataset
# --------------------------------------------------------------------------


def test_projection_unique__la_standardisation_de_dataset_passe_par_layout_text(
    tmp_path: Path,
) -> None:
    """``seconde_projection.py`` : ``standardize_corpus`` écrit la vérité terrain
    texte (``ground_truth/<id>.gt.txt``) d'une page PAGE. Cette VT est la
    projection de la même page par ``formats.layout_text`` — l'ordre de lecture
    (b avant a), pas l'ordre du fichier — sinon un candidat ``LAYOUT`` identique à la
    VT n'a pas un CER nul (aujourd'hui 12 sur 40)."""
    from PIL import Image

    from cinoc.app.dataset_standardize import StandardizeConfig, standardize_corpus
    from cinoc.formats.layout_xml import parse_layout_xml
    from tests.adversarial.correspondance._correspondance import projection_unique

    ns = "http://schema.primaresearch.org/PAGE/gts/pagecontent/2019-07-15"

    def reg(i: str, y: int, t: str) -> str:
        coords = f"0,{y} 100,{y} 100,{y + 10} 0,{y + 10}"
        return (
            f'<TextRegion id="{i}"><Coords points="{coords}"/>'
            f'<TextLine id="{i}l"><Coords points="{coords}"/>'
            f"<TextEquiv><Unicode>{t}</Unicode></TextEquiv></TextLine></TextRegion>"
        )

    xml = (
        f'<PcGts xmlns="{ns}"><Page imageFilename="p.jpg" imageWidth="100" '
        'imageHeight="100"><ReadingOrder><OrderedGroup id="ro">'
        '<RegionRefIndexed index="0" regionRef="b"/>'
        '<RegionRefIndexed index="1" regionRef="a"/></OrderedGroup></ReadingOrder>'
        + reg("a", 0, "premier dans le XML")
        + reg("b", 50, "premier dans l'ordre")
        + "</Page></PcGts>"
    ).encode()
    brut = tmp_path / "raw"
    (brut / "page").mkdir(parents=True)
    (brut / "jpg").mkdir()
    (brut / "page" / "p.xml").write_bytes(xml)
    Image.new("RGB", (100, 100), (200, 180, 160)).save(brut / "jpg" / "p.jpg")
    config = StandardizeConfig(
        name="ce",
        stratum="s",
        language="fr",
        transcription_license="cc-by-4.0",
        image_rights="PDM",
        attribution="t",
    )
    sortie = standardize_corpus(brut, tmp_path / "out", config)
    verite = (sortie / "ground_truth" / "p.gt.txt").read_text(encoding="utf-8")
    assert verite == projection_unique()(parse_layout_xml(xml))
    assert verite == "premier dans l'ordre\npremier dans le XML"


# --------------------------------------------------------------------------
# Calibration : le chemin de la DP lexicographique de M1
# --------------------------------------------------------------------------


def _mots_egaux_alignes(ref: tuple[str, ...], hyp: tuple[str, ...]) -> set[int]:
    """Oracle écrit à la main (§ 2.4 d, O3) : DP lexicographique de M1 (coût
    minimal, puis substitutions maximales), chemin **retracé depuis la fin** avec
    la préférence diagonale, puis suppression (mot de VT sauté), puis insertion.
    Rend les rangs des mots de ``hyp`` alignés **en égalité**."""
    n, m = len(ref), len(hyp)
    inf = (10**9, 0)
    d = [[inf] * (m + 1) for _ in range(n + 1)]
    d[0][0] = (0, 0)
    for i in range(n + 1):
        for j in range(m + 1):
            if i == 0 and j == 0:
                continue
            candidats = []
            if i and j:
                egal = ref[i - 1] == hyp[j - 1]
                c, s = d[i - 1][j - 1]
                candidats.append((c + (0 if egal else 1), s - (0 if egal else 1)))
            if i:
                c, s = d[i - 1][j]
                candidats.append((c + 1, s))
            if j:
                c, s = d[i][j - 1]
                candidats.append((c + 1, s))
            d[i][j] = min(candidats)
    i, j, egaux = n, m, set()
    while i or j:
        if i and j:
            egal = ref[i - 1] == hyp[j - 1]
            c, s = d[i - 1][j - 1]
            if (c + (0 if egal else 1), s - (0 if egal else 1)) == d[i][j]:
                if egal:
                    egaux.add(j - 1)
                i, j = i - 1, j - 1
                continue
        if i and (d[i - 1][j][0] + 1, d[i - 1][j][1]) == d[i][j]:
            i -= 1
            continue
        j -= 1
    return egaux


def test_o3__le_chemin_est_celui_de_la_dp_lexicographique_retracee_depuis_la_fin(
    tmp_path: Path,
) -> None:
    """``calib_chemin.py`` : le chemin suivi pour juger les jetons n'est pas celui
    d'une bibliothèque (RapidFuzz, quand ses comptes sont canoniques) : de mêmes
    comptes, deux chemins ne jugent pas les mêmes jetons justes sur des mots
    répétés (« a » contre « a a »). Exhaustif sur l'alphabet {a, b}, VT et sortie de
    1 à 3 mots : un jeton par classe de confiance (une classe par jeton), le jeton est
    juste ⇔ l'oracle l'aligne en égalité."""
    from tests.adversarial.correspondance.test_ce_tranche_4_calibration import (
        _ligne_de_calibration,
    )

    ecarts = []
    for lr, lh in itertools.product(range(1, 4), repeat=2):
        for ref in itertools.product("ab", repeat=lr):
            for hyp in itertools.product("ab", repeat=lh):
                jetons = [(mot, 0.05 + 0.1 * k) for k, mot in enumerate(hyp)]
                ligne = _ligne_de_calibration(tmp_path, " ".join(ref), jetons)
                justes = {round(b.lower * 10) for b in ligne.bins if b.accuracy == 1.0}
                attendus = _mots_egaux_alignes(ref, hyp)
                if justes != attendus:
                    ecarts.append((ref, hyp, sorted(justes), sorted(attendus)))
    assert not ecarts, (
        f"{len(ecarts)} écarts, p. ex. (VT, sortie, produit, DP) {ecarts[:3]}"
    )


# --------------------------------------------------------------------------
# Boîte inversée = côté non positif = aire nulle = non localisée
# --------------------------------------------------------------------------

INVERSEES = {
    "x_inverse": (100, 60, 0, 100),
    "y_inverse": (0, 100, 100, 60),
    "dimension_nulle": (0, 60, 0, 100),
}


@pytest.mark.parametrize("genre", sorted(INVERSEES))
def test_non_localisee__une_boite_inversee_est_hors_des_metriques(genre: str) -> None:
    """§ 2.4 d (niveau texte absent, boîtes dégénérées) : une boîte de largeur ou de
    hauteur **non positive** est d'aire nulle, donc non localisée — côté VT comme
    côté hypothèse : ni paire, ni fp, ni fn, ni texte perdu ou inséré. VT = {a
    localisée « alpha », b inversée « beta »} ; hypothèse = {a, et une région
    inversée « inventé »} : ``region_detection`` (1, 0, 0), ``region_cer`` 0
    édition sur la seule « alpha »."""
    inversee = INVERSEES[genre]
    ref = une_page([("a", (0, 0, 100, 50), "alpha"), ("b", inversee, "beta")])
    hyp = une_page([("a", (0, 0, 100, 50), "alpha"), ("x", inversee, "inventé")])
    assert detection(ref, hyp) == (1, 0, 0)
    assert erreurs_region_cer(ref, hyp) == (0, 5)


@pytest.mark.parametrize(
    ("cote", "attendu"),
    [
        ("vt", ("unlocalized_reference",)),
        ("hypothese", ("unlocalized_hypothesis",)),
    ],
)
def test_non_localisee__la_boite_inversee_porte_le_qualificatif(
    tmp_path: Path, cote: str, attendu: tuple[str, ...]
) -> None:
    """Une boîte inversée côté VT (resp. hypothèse) donne au document le
    qualificatif ``unlocalized_reference`` (resp. ``unlocalized_hypothesis``), sur le
    ``MetricScore`` de ``region_cer`` comme de ``region_detection``."""
    inversee = INVERSEES["y_inverse"]
    vt = mise_en_page(
        page(
            [
                region("r1", (0, 0, 100, 40), "alpha"),
                region("r2", inversee if cote == "vt" else (0, 60, 100, 100), "beta"),
            ]
        )
    )
    hyp = mise_en_page(
        page(
            [
                region("h1", (0, 0, 100, 40), "alpha"),
                region(
                    "h2", inversee if cote == "hypothese" else (0, 60, 100, 100), "beta"
                ),
            ]
        )
    )
    brique = brique_layout("ce_hyp", lambda _a: mise_en_page_json(hyp), entree=T.IMAGE)
    campagne = monter(
        tmp_path,
        verite=mise_en_page_json(vt),
        pipeline_=chaine_independante(brique),
        briques=[brique],
        metriques=("region_cer", "region_detection"),
        nom_vt="d1.gt.json",
    )
    for nom in ("region_cer", "region_detection"):
        assert _qualificatifs(campagne.score(nom)) == attendu, nom
