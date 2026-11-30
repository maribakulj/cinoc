"""Tranche 4 · M7, la projection unique et la linéarisation canonique (§ 2.4 b).

« ``formats.layout_text`` est l'unique projection » (§ 2.4 « Autres »). Aujourd'hui
il y en a deux : ``evaluation.projectors.layout_to_text`` (la VT et les candidats
projetés par une vue : blocs séparés par ``\\n\\n``, ordre lu au premier niveau
seulement) et ``adapters.layout.to_text`` (l'étape ``projection`` des recettes :
blocs séparés par ``\\n``, ordre lu à tous les niveaux). Un candidat parfait n'a
donc pas un CER nul (``test_la_reassembly``, CER 4/28 sous la vue qui garde les
sauts de ligne).

Linéarisation (N7, O14) : les membres d'un groupe **non ordonné** sont rangés
dans l'ordre géométrique canonique — (y0, x0) de leur boîte, puis id — **jamais**
dans l'ordre de déclaration. Un membre sans géométrie est rangé après les autres,
par id, et l'observation porte l'étiquette ``order_by_id``.

Séparateur de blocs (O12, rendu en § 2.4 d) : ``\\n``, une ligne par ligne,
aucune ligne vide entre blocs ; nom et signature :
``cinoc.formats.layout_text.layout_text(layout) -> str``. Le CER s'obtient sur
la projection elle-même (oracle : ``levenshtein`` écrit à la main).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.layout import CanonicalLayout, Line
from cinoc.formats.text import NORMALIZATION_PROFILES
from tests.adversarial._hypothese import DETERMINISTE
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance._correspondance import (
    Boite,
    alto,
    exiger_order_group,
    levenshtein,
    mise_en_page,
    mise_en_page_json,
    monter_candidat_layout_projete,
    monter_projection,
    page,
    projection_unique,
    region,
)
from tests.adversarial.etape._etape import Brique, etape, pipeline

pytestmark = pytest.mark.tranche("4")


def _feuille(rid: str, boite: Boite | None, texte: str | None = None):  # type: ignore[no-untyped-def]
    return region(rid, boite, rid.upper() if texte is None else texte)


def _projeter_par_les_deux_chemins_existants(
    layout: CanonicalLayout, tmp_path: Path
) -> tuple[str, str]:
    """Le texte que rendent, pour ``layout``, le projecteur de vue
    (``layout_to_text`` de ``ProjectionSpec``) et l'étape ``projection`` des
    recettes (module ``layout_to_text``), tous deux résolus **par leur nom**."""
    from cinoc.app.modules.registry import ModuleRegistry, register_default_modules
    from cinoc.evaluation.projectors import get_projector
    from cinoc.pipeline.run_control import RunControl
    from cinoc.pipeline.types import RunContext

    vue = get_projector("layout_to_text")(layout, {})
    assert isinstance(vue, str)
    registre = ModuleRegistry()
    register_default_modules(registre)
    module = registre.build("layout_to_text:t", {"label": "t"})
    source = tmp_path / "layout.json"
    source.write_bytes(mise_en_page_json(layout))
    sortie = module.execute(
        {
            ArtifactType.LAYOUT: Artifact(
                id="d:l", document_id="d", type=ArtifactType.LAYOUT, uri=str(source)
            )
        },
        {},
        RunContext(
            document_id="d",
            code_version="0",
            pipeline_name="p",
            workspace_uri=str(tmp_path),
        ),
        RunControl(),
    )
    uri = sortie.artifacts[ArtifactType.RAW_TEXT].uri
    assert uri is not None
    return vue, Path(uri).read_text(encoding="utf-8")


def _gabarits() -> dict[str, CanonicalLayout]:
    plat = mise_en_page(
        page(
            [_feuille("a", (0, 0, 40, 40)), _feuille("b", (50, 0, 90, 40))],
            100,
            100,
            ("a", "b"),
        )
    )
    # bloc composé C {c1, c2}, ordre de lecture à plat c2 → c1
    compose = region("C", None)
    compose = compose.model_copy(
        update={
            "regions": (
                _feuille("c1", (0, 0, 40, 40), "alpha"),
                _feuille("c2", (50, 0, 90, 40), "beta"),
            )
        }
    )
    imbrique = mise_en_page(page([compose], 100, 100, ("c2", "c1")))
    deux_pages = mise_en_page(
        page([_feuille("p1", (0, 0, 40, 40), "un")], 100, 100),
        page([_feuille("p2", (0, 0, 40, 40), "deux")], 100, 100),
    )
    cinq = mise_en_page(
        page(
            [
                _feuille(f"r{i}", (10 * i, 0, 10 * i + 8, 8), f"mot{i}")
                for i in range(5)
            ],
            100,
            100,
        )
    )
    return {"plat": plat, "imbrique": imbrique, "deux_pages": deux_pages, "cinq": cinq}


@pytest.mark.parametrize("nom", ["plat", "imbrique", "deux_pages", "cinq"])
def test_m7__projecteur_de_vue_et_etape_projection_rendent_le_meme_texte(
    nom: str, tmp_path: Path
) -> None:
    """§ 2.4 « Autres », « Supprime : une projection » : le projecteur de vue
    (``layout_to_text`` d'une ``ProjectionSpec``) et l'étape ``projection`` des
    recettes (module ``layout_to_text``) sont **la même projection** : pour une
    même mise en page, le même texte (à plat, imbriquée avec ordre de lecture à
    plat, deux pages, cinq blocs). Aujourd'hui : ``\\n\\n`` contre ``\\n``, et l'ordre
    imbriqué lu par l'une seulement."""
    vue, etape_projection = _projeter_par_les_deux_chemins_existants(
        _gabarits()[nom], tmp_path
    )
    assert vue == etape_projection, (
        f"deux projections : projecteur de vue {vue!r}, étape {etape_projection!r}"
    )


@pytest.mark.parametrize("nom", ["plat", "imbrique", "deux_pages", "cinq"])
def test_m7__formats_layout_text_est_l_unique_projection(
    nom: str, tmp_path: Path
) -> None:
    """§ 2.4 « Autres » : ``formats.layout_text`` existe et c'est **elle** que les
    deux chemins appellent : leur texte est le sien."""
    layout = _gabarits()[nom]
    unique = projection_unique()(layout)
    vue, etape_projection = _projeter_par_les_deux_chemins_existants(layout, tmp_path)
    assert (vue, etape_projection) == (unique, unique)


def test_m7__un_layout_identique_donne_un_cer_nul_sous_toute_vue(
    tmp_path: Path,
) -> None:
    """M7 (``test_la_reassembly``, ``deux_projections__candidat_parfait…``) : la
    vérité terrain est une mise en page de trois blocs ; le candidat est cette
    même mise en page, projetée en texte par l'étape ``projection`` d'un pipeline
    (``alto_source → layout_to_text``). Le CER est **nul sous chaque profil de
    normalisation** — aujourd'hui, la VT est projetée avec ``\\n\\n`` et le
    candidat avec ``\\n`` : tout profil qui garde les sauts de ligne compte des
    suppressions."""
    from cinoc.domain.pipeline import PipelineSpec, PipelineStep
    from tests.adversarial.correspondance._correspondance import etape_source

    verite = alto(
        [
            ("a", (0, 0, 40, 40), "alpha beta"),
            ("b", (50, 0, 90, 40), "gamma"),
            ("c", (0, 50, 40, 90), "delta eps"),
        ]
    )
    chaine = PipelineSpec(
        name="p",
        initial_inputs=(T.IMAGE,),
        steps=(
            etape_source(),
            PipelineStep(
                id="proj",
                kind="projection",
                adapter_name="layout_to_text:proj",
                input_types=(T.LAYOUT,),
                output_types=(T.RAW_TEXT,),
                inputs_from={T.LAYOUT: "source"},
            ),
        ),
    )
    profils = sorted(NORMALIZATION_PROFILES)
    resultat = monter_projection(
        tmp_path,
        verite=verite,
        pipeline_=chaine,
        briques=[],
        profils=profils,
        nom_vt="d1.xml",
        adapter_kwargs={"layout_to_text:proj": {"label": "proj"}},
    )
    non_nuls = {
        entree.view: entree.scores[0].value
        for entree in resultat.documents
        if entree.scores[0].value != 0.0
    }
    assert not non_nuls, f"CER non nul sous {len(non_nuls)} vue(s) : {non_nuls}"


# --------------------------------------------------------------------------
# N7 : linéarisation canonique d'un groupe non ordonné
# --------------------------------------------------------------------------

MARGINALIA = {
    "m1": ((50, 800, 400, 840), "Nota bene en marge"),
    "m2": ((50, 1200, 400, 1240), "Renvoi au folio 12"),
}


def _marginalia(
    declaration: tuple[str, ...], regions: tuple[str, ...]
) -> CanonicalLayout:
    OrderGroup = exiger_order_group()
    return mise_en_page(
        page(
            [region(r, MARGINALIA[r][0], MARGINALIA[r][1]) for r in regions],
            2000,
            2000,
            (OrderGroup(ordered=False, members=declaration),),
        )
    )


def test_m7__permuter_les_declarations_ne_change_ni_projection_ni_cer() -> None:
    """``r2_r3_groupe_non_ordonne_cer.py`` et ``r3_n7_rejeu.py`` : deux marginalia
    déclarées **non ordonnées**. Que le groupe les déclare (m1, m2) ou (m2, m1),
    et que le fichier liste les régions dans un ordre ou l'autre : la projection
    est la même — m1 (y0 = 800) avant m2 (y0 = 1200) — donc le CER aussi (0,919
    contre 0,0 avant la correction, identiques après)."""
    projection = projection_unique()
    hypothese = "Renvoi au folio 12\nNota bene en marge"
    projections = {
        (declaration, regions): projection(_marginalia(declaration, regions))
        for declaration in (("m1", "m2"), ("m2", "m1"))
        for regions in (("m1", "m2"), ("m2", "m1"))
    }
    assert len(set(projections.values())) == 1, projections
    (texte,) = set(projections.values())
    assert texte.index("Nota bene") < texte.index("Renvoi"), texte
    cers = {levenshtein(p, hypothese) / len(p) for p in projections.values()}
    assert len(cers) == 1


def _jeton(rid: str) -> str:
    return f"t{rid}"


@st.composite
def groupes_non_ordonnes(draw: st.DrawFn):  # type: ignore[no-untyped-def]
    """Un groupe non ordonné de 2 à 5 membres, aux boîtes tirées sur une très
    petite grille (pour des ex æquo sur (y0, x0) : l'id départage), et dont
    certains membres n'ont **aucune** géométrie."""
    ids = draw(
        st.lists(st.sampled_from("abcdefg"), min_size=2, max_size=5, unique=True)
    )
    boites: dict[str, Boite | None] = {}
    for rid in ids:
        if draw(st.integers(0, 4)) == 0:
            boites[rid] = None
        else:
            x0, y0 = draw(st.integers(0, 2)) * 10, draw(st.integers(0, 2)) * 10
            boites[rid] = (x0, y0, x0 + 8, y0 + 8)
    return ids, boites


def _attendu(boites: dict[str, Boite | None]) -> list[str]:
    """N7, écrit à la main : (y0, x0) puis id ; sans géométrie : après, par id."""
    avec = sorted(
        (r for r, b in boites.items() if b is not None),
        key=lambda r: (boites[r][1], boites[r][0], r),
    )  # type: ignore[index]
    sans = sorted(r for r, b in boites.items() if b is None)
    return [_jeton(r) for r in avec + sans]


@DETERMINISTE
@given(groupe=groupes_non_ordonnes(), melange=st.randoms())
def test_m7__linearisation_canonique_y0_x0_puis_id_et_sans_geometrie_apres(
    groupe,
    melange,  # type: ignore[no-untyped-def]
) -> None:
    """N7, propriété : pour tout groupe non ordonné, la projection range les
    membres par (y0, x0) de leur boîte puis par id, **ceux sans géométrie
    après les autres, par id** ; et déclarer le groupe (ou lister les régions)
    dans un autre ordre ne change rien."""
    OrderGroup = exiger_order_group()
    ids, boites = groupe

    def projeter(declaration: list[str], regions: list[str]) -> str:
        return projection_unique()(
            mise_en_page(
                page(
                    [region(r, boites[r], _jeton(r)) for r in regions],
                    100,
                    100,
                    (OrderGroup(ordered=False, members=tuple(declaration)),),
                )
            )
        )

    declaration, regions = list(ids), list(ids)
    melange.shuffle(declaration)
    melange.shuffle(regions)
    texte = projeter(declaration, regions)
    assert texte.split() == _attendu(boites), (declaration, regions, boites)
    assert texte == projeter(list(ids), list(ids))


def test_m7__un_groupe_non_ordonne_au_milieu_d_une_suite_ordonnee() -> None:
    """La suite racine reste ordonnée : a, {m2 (y0 = 20), m1 (y0 = 0)}, z. Le
    groupe se lit m1 puis m2 (ordre géométrique), a avant et z après."""
    OrderGroup = exiger_order_group()
    layout = mise_en_page(
        page(
            [
                region("a", (0, 80, 8, 88), "ta"),
                region("m1", (0, 0, 8, 8), "tm1"),
                region("m2", (0, 20, 8, 28), "tm2"),
                region("z", (0, 40, 8, 48), "tz"),
            ],
            100,
            100,
            ("a", OrderGroup(ordered=False, members=("m2", "m1")), "z"),
        )
    )
    assert projection_unique()(layout).split() == ["ta", "tm1", "tm2", "tz"]


# --------------------------------------------------------------------------
# L'étiquette ``order_by_id`` sur l'observation
# --------------------------------------------------------------------------


def _cer_du_groupe(tmp_path: Path, boite_m2: Boite | None):  # type: ignore[no-untyped-def]
    """CER d'un candidat texte contre une VT dont un groupe non ordonné compte m1
    (géométrie) et m2 (géométrie ou non, selon ``boite_m2``)."""
    OrderGroup = exiger_order_group()
    verite = mise_en_page(
        page(
            [region("m1", (0, 0, 40, 10), "alpha"), region("m2", boite_m2, "beta")],
            100,
            100,
            (OrderGroup(ordered=False, members=("m1", "m2")),),
        )
    )
    brique = Brique(
        name="ce_texte",
        contenu=lambda _appel: "alpha\nbeta",
        in_type=T.IMAGE,
        out_type=T.RAW_TEXT,
    )
    resultat = monter_projection(
        tmp_path,
        verite=mise_en_page_json(verite),
        pipeline_=pipeline("p", etape("s", brique)),
        briques=[brique],
        profils=["keep_line_breaks"],
    )
    (entree,) = resultat.documents
    return entree.scores[0]


def _qualificateurs(score) -> tuple[str, ...]:  # type: ignore[no-untyped-def]
    """``MetricScore.qualifiers`` (§ 2.4 d), ou ``ContratNonImplemente``."""
    from tests.adversarial._contrat import exige

    return tuple(exige(score, "qualifiers", "§ 2.4 d, `order_by_id`"))


def test_m7__un_membre_sans_geometrie_porte_le_qualificatif_order_by_id(
    tmp_path: Path,
) -> None:
    """N7, § 2.4 d : « un membre sans géométrie est rangé après les autres, par id »
    et le ``MetricScore`` **du document** porte
    ``qualifiers == ("order_by_id",)`` — la valeur du CER dépend alors d'un ordre
    qui n'est pas géométrique, et le dit."""
    score = _cer_du_groupe(tmp_path, boite_m2=None)
    assert _qualificateurs(score) == ("order_by_id",), score.model_dump_json()


def test_m7__sans_membre_sans_geometrie_pas_de_qualificatif(tmp_path: Path) -> None:
    """Contrôle : tous les membres ont une géométrie, l'ordre est géométrique,
    ``qualifiers`` est vide (c'est son défaut) et la CER est notée."""
    score = _cer_du_groupe(tmp_path, boite_m2=(0, 20, 40, 30))
    assert _qualificateurs(score) == ()
    assert score.stat is not None


def test_m7__le_qualificatif_vaut_aussi_pour_la_projection_de_l_hypothese(
    tmp_path: Path,
) -> None:
    """§ 2.4 d : « la projection, de la référence **ou de l'hypothèse**, a rangé un
    membre sans géométrie par id ». Ici la vérité terrain est un texte ; c'est le
    candidat (une mise en page à groupe non ordonné dont m2 n'a pas de
    géométrie) que la vue projette."""
    OrderGroup = exiger_order_group()
    candidat = mise_en_page(
        page(
            [region("m1", (0, 0, 40, 10), "alpha"), region("m2", None, "beta")],
            100,
            100,
            (OrderGroup(ordered=False, members=("m1", "m2")),),
        )
    )
    resultat = monter_candidat_layout_projete(
        tmp_path, verite_texte="alpha\nbeta", candidat=candidat
    )
    (entree,) = resultat.documents
    assert _qualificateurs(entree.scores[0]) == ("order_by_id",)


def test_oracle__attendu_n7_est_coherent() -> None:
    """Garde de l'oracle (pas du produit) : ``_attendu`` range (y0, x0, id), puis
    les membres sans géométrie par id."""
    boites = {
        "c": (0, 10, 8, 18),
        "a": (10, 10, 18, 18),
        "b": (0, 0, 8, 8),
        "z": None,
        "y": None,
    }
    assert _attendu(boites) == ["tb", "tc", "ta", "ty", "tz"]


# --------------------------------------------------------------------------
# § 2.4 d : séparateur `\n`, signature, membres qui sont eux-mêmes des groupes
# --------------------------------------------------------------------------


def test_m7__une_ligne_par_ligne_aucune_ligne_vide_entre_blocs() -> None:
    """§ 2.4 d (O12) : séparateur de blocs ``\\n`` — « une ligne par ligne, aucune
    ligne vide entre blocs ». Textes exacts de la projection unique
    ``layout_text(layout) -> str`` : à plat, imbriquée avec ordre à plat, deux
    pages, cinq blocs, et deux blocs de plusieurs lignes."""
    projection = projection_unique()
    gabarits = _gabarits()
    assert projection(gabarits["plat"]) == "A\nB"
    assert projection(gabarits["imbrique"]) == "beta\nalpha"
    assert projection(gabarits["deux_pages"]) == "un\ndeux"
    assert projection(gabarits["cinq"]) == "mot0\nmot1\nmot2\nmot3\nmot4"
    deux_lignes = region("a", (0, 0, 40, 40), "l1").model_copy(
        update={
            "lines": (
                Line(id="a.l1", text="l1"),
                Line(id="a.l2", text="l2"),
            )
        }
    )
    layout = mise_en_page(
        page([deux_lignes, region("b", (50, 0, 90, 40), "l3")], 100, 100)
    )
    assert projection(layout) == "l1\nl2\nl3"


def test_m7_n7__un_membre_groupe_se_range_par_l_union_de_ses_boites() -> None:
    """§ 2.4 d : un membre de groupe non ordonné qui est lui-même un groupe se
    range par le (y0, x0) de l'**union** des boîtes de ses régions, puis par le
    plus petit id de région qu'il contient. Ici, le groupe ordonné (a, b) a pour
    union y0 = 0 (b est en haut) : il passe avant m (y0 = 10), et se lit dans
    **son** ordre — a puis b."""
    OrderGroup = exiger_order_group()
    layout = mise_en_page(
        page(
            [
                region("a", (0, 30, 8, 38), "ta"),
                region("b", (0, 0, 8, 8), "tb"),
                region("m", (0, 10, 8, 18), "tm"),
            ],
            100,
            100,
            (
                OrderGroup(
                    ordered=False,
                    members=("m", OrderGroup(ordered=True, members=("a", "b"))),
                ),
            ),
        )
    )
    assert projection_unique()(layout).split() == ["ta", "tb", "tm"]


def test_m7_n7__ex_aequo_d_union_le_plus_petit_id_de_region_departage() -> None:
    """§ 2.4 d : à union ex æquo en (y0, x0), le plus petit id de région contenu
    départage. Le groupe (c, d) et la région b commencent tous deux en (0, 0) ;
    b < c : b d'abord. Déclarer le groupe en premier n'y change rien."""
    OrderGroup = exiger_order_group()
    regions = [
        region("b", (0, 0, 8, 8), "tb"),
        region("c", (0, 0, 8, 8), "tc"),
        region("d", (10, 0, 18, 8), "td"),
    ]
    for membres in (
        ("b", OrderGroup(ordered=True, members=("c", "d"))),
        (OrderGroup(ordered=True, members=("c", "d")), "b"),
    ):
        layout = mise_en_page(
            page(regions, 100, 100, (OrderGroup(ordered=False, members=membres),))
        )
        assert projection_unique()(layout).split() == ["tb", "tc", "td"]


def _lineariser(element, boites):  # type: ignore[no-untyped-def]
    """Oracle N7 (§ 2.4 d, clé d'un membre composé) sur des structures
    ``str | (ordonné, [membres])`` : liste des jetons, dans l'ordre de projection."""

    def feuilles_de(e):  # type: ignore[no-untyped-def]
        return [e] if isinstance(e, str) else [f for m in e[1] for f in feuilles_de(m)]

    def cle(e):  # type: ignore[no-untyped-def]
        """Clé N7 d'un membre (§ 2.4 d) : (y0, x0, y1, x1) de l'**union** des boîtes
        de ses régions, texte de ses feuilles **dans leur linéarisation** joint par
        ``\\n``, plus petit id de région qu'il contient. Sans géométrie : après les
        autres, par id."""
        fs = feuilles_de(e)
        plus_petit = min(fs)
        avec = [boites[f] for f in fs if boites[f] is not None]
        if not avec:
            return (1, 0, 0, 0, 0, "", plus_petit)
        texte = "\n".join(_lineariser(e, boites))
        return (
            0,
            min(b[1] for b in avec),
            min(b[0] for b in avec),
            max(b[3] for b in avec),
            max(b[2] for b in avec),
            texte,
            plus_petit,
        )

    if isinstance(element, str):
        return [_jeton(element)]
    ordonne, membres = element
    suite = membres if ordonne else sorted(membres, key=cle)
    return [j for m in suite for j in _lineariser(m, boites)]


@st.composite
def groupes_imbriques(draw: st.DrawFn):  # type: ignore[no-untyped-def]
    """Un groupe non ordonné dont les membres sont des régions ou des groupes (de
    2 à 3 régions, ordonnés ou non), boîtes sur une petite grille (ex æquo),
    certaines régions sans géométrie."""
    ids = draw(
        st.lists(st.sampled_from("abcdefgh"), min_size=3, max_size=7, unique=True)
    )
    boites: dict[str, Boite | None] = {}
    for rid in ids:
        if draw(st.integers(0, 5)) == 0:
            boites[rid] = None
        else:
            x0, y0 = draw(st.integers(0, 2)) * 10, draw(st.integers(0, 2)) * 10
            boites[rid] = (x0, y0, x0 + 8, y0 + 8)
    membres = []
    restant = list(ids)
    while restant:
        taille = draw(st.integers(1, min(3, len(restant))))
        pris, restant = restant[:taille], restant[taille:]
        if taille == 1:
            membres.append(pris[0])
        else:
            membres.append((draw(st.booleans()), pris))
    return membres, boites


@DETERMINISTE
@given(donnees=groupes_imbriques(), melange=st.randoms())
def test_m7_n7__linearisation_d_un_groupe_non_ordonne_de_groupes(
    donnees, melange
) -> None:  # type: ignore[no-untyped-def]
    """§ 2.4 d, propriété : la projection d'un groupe non ordonné dont des membres
    sont des groupes suit l'oracle N7 (clé (y0, x0, y1, x1, texte, plus petit id) de
    l'union ; sans géométrie après), et déclarer les membres dans un autre ordre
    ne change rien."""
    OrderGroup = exiger_order_group()
    membres, boites = donnees

    def vers_domaine(m):  # type: ignore[no-untyped-def]
        if isinstance(m, str):
            return m
        return OrderGroup(ordered=m[0], members=tuple(m[1]))

    def projeter(liste) -> str:  # type: ignore[no-untyped-def]
        regions = [region(r, b, _jeton(r)) for r, b in boites.items()]
        return projection_unique()(
            mise_en_page(
                page(
                    regions,
                    100,
                    100,
                    (
                        OrderGroup(
                            ordered=False, members=tuple(vers_domaine(m) for m in liste)
                        ),
                    ),
                )
            )
        )

    attendu = _lineariser((False, membres), boites)
    melanges = list(membres)
    melange.shuffle(melanges)
    assert projeter(membres).split() == attendu, (membres, boites)
    assert projeter(melanges) == projeter(membres)


def test_m7_n7__contre_exemple_de_la_revue_la_cle_complete_departage() -> None:
    """Contre-exemple de la contre-expertise : membres a, {b, c}, {d, e, g}, f ;
    g et f ont la même boîte (0, 0, 8, 8), les autres régions n'ont pas de
    géométrie. Le groupe {d, e, g} a pour union la boîte de g — égale à celle de f —
    et pour texte « tg\\ntd\\nte » (g d'abord, d et e sans géométrie ensuite) : « tf »
    est plus petit, **f vient donc avant** ce groupe, bien que son plus petit id (d)
    soit inférieur à « f » (l'ancienne clé : y0, x0, plus petit id)."""
    OrderGroup = exiger_order_group()
    boites = {
        "a": None,
        "b": None,
        "c": None,
        "d": None,
        "e": None,
        "g": (0, 0, 8, 8),
        "f": (0, 0, 8, 8),
    }
    membres = [
        "a",
        OrderGroup(ordered=False, members=("b", "c")),
        OrderGroup(ordered=False, members=("d", "e", "g")),
        "f",
    ]
    layout = mise_en_page(
        page(
            [region(r, b, _jeton(r)) for r, b in boites.items()],
            100,
            100,
            (OrderGroup(ordered=False, members=tuple(membres)),),
        )
    )
    attendu = _lineariser(
        (False, ["a", (False, ["b", "c"]), (False, ["d", "e", "g"]), "f"]), boites
    )
    # f précède le groupe {d, e, g} : « tf » < « tg\ntd\nte »
    assert attendu.index("tf") < attendu.index("tg")
    assert projection_unique()(layout).split() == attendu
