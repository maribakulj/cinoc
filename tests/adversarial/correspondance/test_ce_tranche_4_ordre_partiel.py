"""Tranche 4 · ordre partiel de lecture et τ (§ 2.4 b, M5).

``LayoutPage.reading_order : tuple[str | OrderGroup, ...]`` avec
``OrderGroup(ordered: bool, members)`` — un changement de ``domain`` (couche 1),
mappé depuis les ``OrderedGroup`` / ``UnorderedGroup`` de PAGE ; ALTO n'a que des
groupes ordonnés. **La référence ordonne (a, b) seulement à travers un groupe
ordonné** : c'est ce que mesure le τ (``k1_tau_groupe_non_ordonne.py`` : deux
marginalia déclarées non ordonnées ne produisent plus de discordance).

Lecture retenue de la forme, la seule qui soit compatible avec le type écrit
dans le contrat : la suite racine est **ordonnée** (c'est l'ancienne liste
plate) ; ``OrderGroup.members`` est de même type que la suite racine. Les tests
comparent la **relation d'ordre** qu'un ``reading_order`` représente
(``paires_ordonnees``), jamais la forme exacte du tuple (un PAGE à racine
``OrderedGroup`` peut se lire à plat ou comme un groupe).

M5 : τ = (discordantes, paires que la référence ordonne), sur les régions
appariées ; avec un ordre total sans ex æquo, la valeur est (1 − τ)/2 de scipy.
"""

from __future__ import annotations

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st
from scipy.stats import kendalltau

from cinoc.domain.layout import CanonicalLayout, LayoutPage
from cinoc.formats.layout_xml import parse_layout_xml
from tests.adversarial._hypothese import DETERMINISTE
from tests.adversarial.correspondance._correspondance import (
    alto,
    exiger_order_group,
    mise_en_page,
    observer,
    page,
    paires_ordonnees,
    region,
    tau,
    une_page,
)

pytestmark = pytest.mark.tranche("4")

NS = "http://schema.primaresearch.org/PAGE/gts/pagecontent/2019-07-15"


# --------------------------------------------------------------------------
# domain : OrderGroup
# --------------------------------------------------------------------------


def test_ordre_partiel__order_group_est_un_type_de_domain_serialisable() -> None:
    """§ 2.4 b : ``OrderGroup(ordered, members)`` vit en ``domain`` (couche 1),
    modèle figé ``extra="forbid"`` comme tout type de domaine ; ``LayoutPage``
    accepte, dans ``reading_order``, des identifiants **et** des groupes, imbriqués,
    et la page survit à un aller-retour JSON (les artefacts ``LAYOUT`` sont des
    fichiers JSON)."""
    OrderGroup = exiger_order_group()
    assert OrderGroup.__module__.startswith("cinoc.domain"), OrderGroup.__module__
    groupe = OrderGroup(ordered=False, members=("m1", "m2"))
    ordre = (
        "a",
        OrderGroup(
            ordered=True, members=("b", OrderGroup(ordered=False, members=("c", "d")))
        ),
        groupe,
        "z",
    )
    p = LayoutPage(width=10, height=10, reading_order=ordre)
    assert LayoutPage.model_validate_json(p.model_dump_json()) == p
    with pytest.raises(Exception):  # noqa: B017 — figé : pydantic lève ValidationError
        groupe.ordered = True
    with pytest.raises(Exception):  # noqa: B017 — extra="forbid"
        OrderGroup(ordered=True, members=("a",), inconnu=1)


# --------------------------------------------------------------------------
# formats : PAGE (OrderedGroup / UnorderedGroup) et ALTO (ordonné)
# --------------------------------------------------------------------------


def _page_xml(ordre: str, ids: tuple[str, ...]) -> bytes:
    regions = "".join(
        f'<TextRegion id="{rid}"><Coords points="{10 * i},0 {10 * i + 8},0 '
        f'{10 * i + 8},8 {10 * i},8"/></TextRegion>'
        for i, rid in enumerate(ids)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<PcGts xmlns="{NS}"><Metadata><Creator>t</Creator>'
        "<Created>2020-01-01T00:00:00</Created>"
        "<LastChange>2020-01-01T00:00:00</LastChange></Metadata>"
        '<Page imageFilename="x.png" imageWidth="100" imageHeight="100">'
        f"<ReadingOrder>{ordre}</ReadingOrder>{regions}</Page></PcGts>"
    ).encode()


def _ordre_de(xml: bytes) -> set[tuple[str, str]]:
    return paires_ordonnees(parse_layout_xml(xml).pages[0].reading_order)


def test_ordre_partiel__page_unordered_group_n_ordonne_rien() -> None:
    """``k1_tau_groupe_non_ordonne.py`` : un ``UnorderedGroup`` de deux régions
    ne donne **aucune** paire ordonnée (aujourd'hui, ``flatten()`` l'efface et
    produit (m1, m2))."""
    xml = _page_xml(
        '<UnorderedGroup id="g"><RegionRef index="0" regionRef="m1"/>'
        '<RegionRef index="1" regionRef="m2"/></UnorderedGroup>',
        ("m1", "m2"),
    )
    assert _ordre_de(xml) == set()


def test_ordre_partiel__page_ordered_group_suit_les_index() -> None:
    """Un ``OrderedGroup`` ordonne ses membres selon ``index``, quel que soit
    l'ordre des éléments dans le fichier (garde : vert avant et après)."""
    xml = _page_xml(
        '<OrderedGroup id="g"><RegionRefIndexed index="1" regionRef="b"/>'
        '<RegionRefIndexed index="0" regionRef="a"/></OrderedGroup>',
        ("a", "b"),
    )
    assert _ordre_de(xml) == {("a", "b")}


def test_ordre_partiel__page_groupes_imbriques() -> None:
    """Un groupe non ordonné **dans** un groupe ordonné : a, {b, c}, d. Sont
    ordonnées toutes les paires qui traversent un groupe ordonné — a avant b, c et
    d ; b et c avant d — et **pas** (b, c)."""
    xml = _page_xml(
        '<OrderedGroup id="o">'
        '<RegionRefIndexed index="0" regionRef="a"/>'
        '<UnorderedGroupIndexed index="1" id="u">'
        '<RegionRef regionRef="b"/><RegionRef regionRef="c"/>'
        "</UnorderedGroupIndexed>"
        '<RegionRefIndexed index="2" regionRef="d"/></OrderedGroup>',
        ("a", "b", "c", "d"),
    )
    attendu = {("a", "b"), ("a", "c"), ("a", "d"), ("b", "d"), ("c", "d")}
    assert _ordre_de(xml) == attendu


def test_ordre_partiel__alto_n_a_que_des_groupes_ordonnes() -> None:
    """ALTO ne sait pas déclarer un groupe non ordonné : l'ordre de ses blocs est
    total, dans l'ordre du document (garde : vert avant et après)."""
    regions = [(f"b{i}", (10 * i, 0, 10 * i + 8, 8), "x") for i in range(4)]
    ordre = parse_layout_xml(alto(regions, 100, 100)).pages[0].reading_order
    assert paires_ordonnees(ordre) == {
        (f"b{i}", f"b{j}") for i in range(4) for j in range(i + 1, 4)
    }


# --------------------------------------------------------------------------
# M5 : le τ ne compte que les paires que la référence ordonne
# --------------------------------------------------------------------------


def test_m5__marginalia_non_ordonnees_aucune_paire_aucune_discordance() -> None:
    """``k1_tau_groupe_non_ordonne.py`` de bout en bout : la VT PAGE déclare m1 et
    m2 non ordonnées ; l'hypothèse les lit dans l'ordre inverse. Aucune paire n'est
    ordonnée par la référence : 0 discordante sur 0 paire, scalaire indéfini
    (aujourd'hui : 1 sur 1, τ = 1,0)."""
    vt = parse_layout_xml(
        _page_xml(
            '<UnorderedGroup id="g"><RegionRef regionRef="m1"/>'
            '<RegionRef regionRef="m2"/></UnorderedGroup>',
            ("m1", "m2"),
        )
    )
    hyp = une_page(
        [("h1", (0, 0, 8, 8), "x"), ("h2", (10, 0, 18, 8), "y")],
        100,
        100,
        ordre=("h2", "h1"),
    )
    observation = observer("reading_order_tau", vt, hyp)
    assert observation is None or (
        observation.stat.total == 0 and observation.value is None  # type: ignore[union-attr]
    ), f"τ défini sur un groupe non ordonné : {observation}"


def test_m5__un_groupe_non_ordonne_entre_deux_ordonnes() -> None:
    """VT : a, {m1, m2}, z. Paires ordonnées : (a,m1) (a,m2) (a,z) (m1,z) (m2,z),
    5, et pas (m1, m2). L'hypothèse lit z, m2, m1, a : les cinq sont discordantes ;
    lisant a, m2, m1, z : aucune."""
    OrderGroup = exiger_order_group()
    boites = [(10 * i, 0, 10 * i + 8, 8) for i in range(4)]
    ref = mise_en_page(
        page(
            [
                region(n, b, "x")
                for n, b in zip(("a", "m1", "m2", "z"), boites, strict=True)
            ],
            100,
            100,
            ordre=("a", OrderGroup(ordered=False, members=("m1", "m2")), "z"),
        )
    )

    def hyp(ordre: tuple[str, ...]) -> CanonicalLayout:
        noms = {"a": 0, "m1": 1, "m2": 2, "z": 3}
        return une_page(
            [(f"h_{n}", boites[i], "x") for n, i in noms.items()],
            100,
            100,
            ordre=tuple(f"h_{n}" for n in ordre),
        )

    assert tau(ref, hyp(("z", "m2", "m1", "a"))) == (5, 5)
    assert tau(ref, hyp(("a", "m2", "m1", "z"))) == (0, 5)


@DETERMINISTE
@given(n=st.integers(2, 7), melange=st.randoms(), en_groupe=st.booleans())
def test_m5__ordre_total_sans_ex_aequo_vaut_un_moins_tau_de_scipy_sur_deux(
    n: int,
    melange,
    en_groupe: bool,  # type: ignore[no-untyped-def]
) -> None:
    """M5, oracle scipy : avec un ordre total sans ex æquo, la valeur du τ est
    (1 − τ)/2 de ``scipy.stats.kendalltau`` et la statistique est (discordantes,
    n(n−1)/2). La référence déclare son ordre total soit à plat, soit comme un
    groupe **ordonné** : même résultat."""
    boites = [(10 * i, 0, 10 * i + 8, 8) for i in range(n)]
    noms = [f"r{i}" for i in range(n)]
    if en_groupe:
        OrderGroup = exiger_order_group()
        ordre_ref: tuple = (OrderGroup(ordered=True, members=tuple(noms)),)
    else:
        ordre_ref = tuple(noms)
    ref = mise_en_page(
        page(
            [region(r, b, "x") for r, b in zip(noms, boites, strict=True)],
            10 * n,
            10,
            ordre_ref,
        )
    )
    permutation = list(range(n))
    melange.shuffle(permutation)
    hyp = une_page(
        [(f"h{i}", boites[i], "x") for i in range(n)],
        10 * n,
        10,
        ordre=tuple(f"h{i}" for i in permutation),
    )
    rang_hyp = [permutation.index(i) for i in range(n)]
    attendu = (1 - kendalltau(list(range(n)), rang_hyp).statistic) / 2
    observation = observer("reading_order_tau", ref, hyp)
    assert observation is not None
    assert observation.value == pytest.approx(attendu)
    assert observation.stat.total == n * (n - 1) // 2  # type: ignore[union-attr]


# --- propriété générale : toute structure d'ordre partiel, contre un oracle ---


def _numeroter(forme, compteur):  # type: ignore[no-untyped-def]
    """Forme (``"L"`` ou ``(ordonné, [sous-formes])``) → structure d'ids."""
    if forme == "L":
        compteur[0] += 1
        return compteur[0] - 1
    ordonne, sous = forme
    return (ordonne, [_numeroter(s, compteur) for s in sous])


def _chemin(structure, cible, chemin=()):  # type: ignore[no-untyped-def]
    """Chemin ``((noeud, rang), …)`` de la feuille ``cible`` dans la structure."""
    if isinstance(structure, int):
        return chemin if structure == cible else None
    ordonne, sous = structure
    for rang, s in enumerate(sous):
        trouve = _chemin(s, cible, (*chemin, (id(structure), ordonne, rang)))
        if trouve is not None:
            return trouve
    return None


def _ordonnees(racine, feuilles):  # type: ignore[no-untyped-def]
    """Oracle indépendant : (a, b) est ordonnée ⇔ le **plus bas ancêtre commun**
    de a et de b est ordonné (la racine l'est) et la branche de a précède celle
    de b."""
    structure = (True, racine)
    chemins = {f: _chemin(structure, f) for f in feuilles}
    paires = set()
    for a in feuilles:
        for b in feuilles:
            if a == b:
                continue
            for (na, oa, ra), (nb, _ob, rb) in zip(
                chemins[a], chemins[b], strict=False
            ):
                if na != nb:
                    break
                if ra != rb:
                    if oa and ra < rb:
                        paires.add((a, b))
                    break
    return paires


formes = st.recursive(
    st.just("L"),
    lambda interieur: st.tuples(
        st.booleans(), st.lists(interieur, min_size=2, max_size=3)
    ),
    max_leaves=5,
)


@DETERMINISTE
@given(
    racine=st.lists(formes, min_size=1, max_size=3),
    melange=st.randoms(),
    absentes=st.sets(st.integers(0, 14), max_size=3),
)
def test_m5__tau_d_une_structure_d_ordre_partiel_quelconque(
    racine,
    melange,
    absentes,  # type: ignore[no-untyped-def]
) -> None:
    """M5, propriété : pour toute structure d'ordre partiel (suite racine ordonnée,
    groupes ordonnés ou non, imbriqués), le τ compte, parmi les paires que la
    référence ordonne **et** que l'hypothèse a retrouvées, celles que l'hypothèse
    inverse — l'oracle est le plus bas ancêtre commun, écrit indépendamment."""
    OrderGroup = exiger_order_group()
    compteur = [0]
    structure = [_numeroter(f, compteur) for f in racine]
    n = compteur[0]
    assume(2 <= n <= 8)

    def vers_domaine(s):  # type: ignore[no-untyped-def]
        if isinstance(s, int):
            return f"r{s}"
        ordonne, sous = s
        return OrderGroup(ordered=ordonne, members=tuple(vers_domaine(x) for x in sous))

    boites = [(10 * i, 0, 10 * i + 8, 8) for i in range(n)]
    ref = mise_en_page(
        page(
            [region(f"r{i}", boites[i], "x") for i in range(n)],
            10 * n,
            10,
            tuple(vers_domaine(s) for s in structure),
        )
    )
    retrouvees = [i for i in range(n) if i not in absentes]
    ordre_hyp = list(retrouvees)
    melange.shuffle(ordre_hyp)
    hyp = une_page(
        [(f"h{i}", boites[i], "x") for i in retrouvees],
        10 * n,
        10,
        ordre=tuple(f"h{i}" for i in ordre_hyp),
    )
    rang = {i: k for k, i in enumerate(ordre_hyp)}
    ordonnees = {
        (a, b)
        for a, b in _ordonnees(structure, list(range(n)))
        if a in rang and b in rang
    }
    attendu = (sum(1 for a, b in ordonnees if rang[a] > rang[b]), len(ordonnees))
    observe = tau(ref, hyp)
    if attendu[1] == 0:
        assert observe in (None, (0, 0))
    else:
        assert observe == attendu, f"structure={structure}, hyp={ordre_hyp}"


def test_m5__les_ids_partages_ne_decident_pas_de_l_ordre() -> None:
    """Branche « id » de ``_ordres`` supprimée : la VT a r1 (haut) puis r2 (bas) ;
    l'hypothèse nomme ses régions comme la VT mais **à contresens** (« r1 » est en
    bas) et les lit de haut en bas, comme la VT. Une fois les régions appariées
    par la géométrie, l'ordre est identique : 0 discordante sur 1 paire (garder
    les ids donnerait 1 sur 1 : ``test_la_matching``,
    ``ids_identiques_non_homologues``)."""
    haut, bas = (0, 0, 128, 60), (0, 64, 128, 124)
    ref = une_page(
        [("r1", haut, "alpha"), ("r2", bas, "beta")], 128, 128, ordre=("r1", "r2")
    )
    hyp = une_page(
        [("r1", bas, "beta"), ("r2", haut, "alpha")], 128, 128, ordre=("r2", "r1")
    )
    assert tau(ref, hyp) == (0, 1)


# --------------------------------------------------------------------------
# § 2.4 d : forme exacte du mapping PAGE, et τ avec groupes côté hypothèse
# --------------------------------------------------------------------------


def _ordre_exact(xml: bytes) -> tuple:  # type: ignore[type-arg]
    return parse_layout_xml(xml).pages[0].reading_order


def test_ordre_partiel__page_racine_ordered_group_se_mappe_a_plat() -> None:
    """§ 2.4 d : « un PAGE dont la racine est un ``OrderedGroup`` se mappe à
    plat » : ``reading_order == ("a", "b")``, sans groupe racine (garde : vert
    avant et après)."""
    xml = _page_xml(
        '<OrderedGroup id="g"><RegionRefIndexed index="0" regionRef="a"/>'
        '<RegionRefIndexed index="1" regionRef="b"/></OrderedGroup>',
        ("a", "b"),
    )
    assert _ordre_exact(xml) == ("a", "b")


def test_ordre_partiel__page_racine_unordered_group_un_seul_order_group() -> None:
    """§ 2.4 d : un ``UnorderedGroup`` racine se mappe en **un seul**
    ``OrderGroup(ordered=False)`` : ``(OrderGroup(False, ("m1", "m2")),)``."""
    OrderGroup = exiger_order_group()
    xml = _page_xml(
        '<UnorderedGroup id="g"><RegionRef regionRef="m1"/>'
        '<RegionRef regionRef="m2"/></UnorderedGroup>',
        ("m1", "m2"),
    )
    assert _ordre_exact(xml) == (OrderGroup(ordered=False, members=("m1", "m2")),)


def test_ordre_partiel__page_ordered_racine_groupe_membre_reste_un_groupe() -> None:
    """Racine ``OrderedGroup`` à plat, dont un membre est un groupe non ordonné :
    ``("a", OrderGroup(False, ("b", "c")), "d")`` — seule la racine est mise à
    plat."""
    OrderGroup = exiger_order_group()
    xml = _page_xml(
        '<OrderedGroup id="o">'
        '<RegionRefIndexed index="0" regionRef="a"/>'
        '<UnorderedGroupIndexed index="1" id="u">'
        '<RegionRef regionRef="b"/><RegionRef regionRef="c"/>'
        "</UnorderedGroupIndexed>"
        '<RegionRefIndexed index="2" regionRef="d"/></OrderedGroup>',
        ("a", "b", "c", "d"),
    )
    assert _ordre_exact(xml) == (
        "a",
        OrderGroup(ordered=False, members=("b", "c")),
        "d",
    )


@pytest.mark.parametrize(
    "declaration", [("h_b", "h_c"), ("h_c", "h_b")], ids=["b_puis_c", "c_puis_b"]
)
def test_m5__le_reading_order_de_l_hypothese_peut_porter_des_groupes(
    declaration: tuple[str, str],
) -> None:
    """§ 2.4 d : le τ ne compte que les paires que la **référence** ordonne, et lit
    la position des régions d'hypothèse dans la linéarisation N7 **de
    l'hypothèse**. Référence : a, b, c ordonnées (b est en bas, c au milieu) ;
    hypothèse : h_a, puis un groupe non ordonné {h_b, h_c}, aux mêmes boîtes. La
    linéarisation canonique de l'hypothèse range h_c (y0 = 20) avant h_b
    (y0 = 40), quelle que soit la déclaration : sur les trois paires de la
    référence, (b, c) est discordante : (1, 3)."""
    OrderGroup = exiger_order_group()
    boites = {"a": (0, 0, 8, 8), "b": (0, 40, 8, 48), "c": (0, 20, 8, 28)}
    ref = une_page(
        [(f"r_{n}", b, "x") for n, b in boites.items()],
        100,
        100,
        ordre=("r_a", "r_b", "r_c"),
    )
    hyp = une_page(
        [(f"h_{n}", b, "x") for n, b in boites.items()],
        100,
        100,
        ordre=("h_a", OrderGroup(ordered=False, members=declaration)),
    )
    assert tau(ref, hyp) == (1, 3)
