"""Tranche 4 · seconde contre-expertise (à ``5284a00``), § 2.4 d de ``a7fda5a``.

- **Niveau texte déclaré** : le niveau texte d'une sortie ``LAYOUT`` est un fait
  déclaré (``segmentation_only = True`` sur le module), jamais lu dans son contenu ;
  sans déclaration (appel direct), le niveau texte existe : une page vide perd toutes
  ses régions, du texte seulement non localisé n'est jamais mieux noté que rien ;
- NER : comptes par catégorie indexés par le label ``casefold`` ;
- N7 : clé (y0, x0, y1, x1, texte, id) — l'id ne départage que des régions de
  même boîte et de même texte ;
- un PAGE sans ``ReadingOrder`` n'a aucune région nommée ;
- sans hook ``files_read``, un module n'a rien lu au sens de la filiation ;
- ``rescore`` relit la déclaration enregistrée, ``resume`` refuse un record produit
  sous une autre déclaration.

Scripts : ``texte_non_localise.py``, ``ner_perm.py``, ``tau_ids_hyp.py``,
``alto_id_double.py``, ``reprise_declaration.py``.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from cinoc.domain.layout import CanonicalLayout, LayoutPage
from tests.adversarial._hypothese import DETERMINISTE
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance._correspondance import (
    BASE_BOITES,
    brique_layout,
    chaine_filiale,
    chaine_independante,
    erreurs_region_cer,
    mise_en_page,
    mise_en_page_json,
    monter,
    observer,
    page,
    paires_ordonnees,
    region,
    tau,
    transformation,
    une_page,
)
from tests.adversarial.correspondance.test_ce_tranche_4_filiation import (
    VT,
    _remplace_r2_par_h2,
)

pytestmark = pytest.mark.tranche("4")

PROFIL = settings(DETERMINISTE, max_examples=400)


# --------------------------------------------------------------------------
# Niveau texte déclaré
# --------------------------------------------------------------------------

VERITE = CanonicalLayout(
    pages=(
        LayoutPage(
            width=100, height=100, regions=(region("r", (0, 0, 50, 50), "abc"),)
        ),
    )
)


def _hyp(*regions) -> CanonicalLayout:  # type: ignore[no-untyped-def]
    return CanonicalLayout(
        pages=(LayoutPage(width=100, height=100, regions=tuple(regions)),)
    )


@pytest.mark.parametrize(
    ("nom", "regions", "attendu"),
    [
        ("A coquille", [region("h", (0, 0, 50, 50), "abd")], (1, 3)),
        ("B page vide", [], (3, 3)),
        ("C texte non localisé", [region("h", None, "abc")], (3, 3)),
        ("D région localisée sans ligne", [region("h", (0, 0, 50, 50), None)], (3, 3)),
        (
            "E C + D",
            [region("h", None, "abc"), region("g", (0, 0, 50, 50), None)],
            (3, 3),
        ),
    ],
    ids=["A", "B", "C", "D", "E"],
)
def test_niveau_texte__en_appel_direct_il_existe_et_rien_n_est_mieux_note_que_perdre(
    nom: str, regions: list, attendu: tuple[int, int]
) -> None:
    """``texte_non_localise.py`` : la VT a une région localisée « abc ». Sans
    déclaration (appel direct d'une fonction de notation), le niveau texte existe :
    (B) une page vide, (D) une région sans ligne, (C) du texte seulement non
    localisé, (E) les deux, perdent toute la VT — 3 sur 3 — et ne sont **jamais
    mieux notées que rien** ; (A) une coquille : 1 sur 3. Aujourd'hui B et D valent
    ``None`` (le niveau est lu dans le contenu) : un pipeline qui perd tout sort du
    classement au lieu d'y être dernier."""
    assert erreurs_region_cer(VERITE, _hyp(*regions)) == attendu, nom


def _niveau_texte(
    tmp_path: Path,
    rendu: CanonicalLayout,
    *,
    segmentation_only: bool,
    metriques: tuple[str, ...] = ("region_cer", "region_detection"),
):  # type: ignore[no-untyped-def]
    brique = brique_layout(
        "ce_niveau",
        lambda _a: mise_en_page_json(rendu),
        entree=T.IMAGE,
        segmentation_only=segmentation_only,
    )
    return monter(
        tmp_path,
        verite=mise_en_page_json(VERITE),
        pipeline_=chaine_independante(brique),
        briques=[brique],
        metriques=metriques,
        nom_vt="d1.gt.json",
    )


def test_niveau_texte__une_page_vide_d_un_reconnaisseur_perd_toutes_ses_regions(
    tmp_path: Path,
) -> None:
    """Run complet : un module **sans** déclaration ``segmentation_only`` rend une
    page vide. Son niveau texte existe (déclaré par défaut) : ``region_cer`` est
    applicable, toutes les régions de la VT sont perdues — 3 sur 3 (aujourd'hui
    non notée : une page vide sortirait du classement)."""
    campagne = _niveau_texte(
        tmp_path, _hyp(), segmentation_only=False, metriques=("region_cer",)
    )
    assert campagne.comptes_region_cer() == (3, 3)


def test_niveau_texte__une_region_sans_ligne_d_un_reconnaisseur_est_notee(
    tmp_path: Path,
) -> None:
    """Un module sans déclaration rend la région localisée **sans ligne** (texte
    perdu) : ``region_cer`` = 3 sur 3, et non « niveau absent » déduit du contenu."""
    campagne = _niveau_texte(
        tmp_path,
        _hyp(region("h", (0, 0, 50, 50), None)),
        segmentation_only=False,
        metriques=("region_cer",),
    )
    assert campagne.comptes_region_cer() == (3, 3)


def test_niveau_texte__un_segmenteur_declare_n_a_pas_de_niveau_texte(
    tmp_path: Path,
) -> None:
    """Un module qui déclare ``segmentation_only = True`` et rend la même région sans
    ligne : sa sortie n'a pas de niveau texte, ``region_cer`` est non applicable
    (aucune statistique, aucune valeur) ; ``region_detection`` reste notée
    (témoin : vert avant et après)."""
    campagne = _niveau_texte(
        tmp_path,
        _hyp(region("h", (0, 0, 50, 50), None)),
        segmentation_only=True,
    )
    cer = campagne.score("region_cer")
    assert cer.stat is None and cer.value is None, cer.model_dump_json()
    assert campagne.comptes_detection() == (1, 0, 0)


# --------------------------------------------------------------------------
# NER : catégories indexées par le label casefold
# --------------------------------------------------------------------------

LABELS = ("PER", "per", "LOC", "Loc")


def _signature(c) -> tuple:  # type: ignore[no-untyped-def]
    return (
        c.tp,
        c.fp,
        c.fn,
        c.tp_exact,
        dict(c.cat_tp),
        dict(c.cat_fp),
        dict(c.cat_fn),
        Counter((e.label.casefold(), e.start, e.end) for e in c.missed),
        Counter((e.label.casefold(), e.start, e.end) for e in c.hallucinated),
    )


def test_ner__les_categories_sont_indexees_par_le_label_casefold() -> None:
    """Une référence « PER » et une sortie « per » s'apparient (labels comparés
    ``casefold``) : la catégorie est **une**, indexée en ``casefold`` —
    ``cat_tp == {"per": 1}`` — et non ``{"PER": 1}`` ou ``{"per": 1}`` selon l'ordre
    des entités. Une entité manquée et une entité inventée sont, elles aussi,
    comptées sous le label ``casefold``."""
    from cinoc.evaluation.ner import Entity, EntitySet, compute_ner

    texte = "abcdefgh"
    ref = EntitySet(texte, (Entity("PER", 0, 3), Entity("LOC", 4, 7)))
    hyp = EntitySet(texte, (Entity("per", 0, 3), Entity("Loc", 0, 2)))
    c = compute_ner(ref, hyp)
    assert dict(c.cat_tp) == {"per": 1}
    assert dict(c.cat_fn) == {"loc": 1}
    assert dict(c.cat_fp) == {"loc": 1}
    for compte in (c.cat_tp, c.cat_fp, c.cat_fn):
        assert all(cle == cle.casefold() for cle in compte)


@st.composite
def entites(draw: st.DrawFn):  # type: ignore[no-untyped-def]
    from cinoc.evaluation.ner import Entity

    sortie = []
    for _ in range(draw(st.integers(0, 4))):
        debut = draw(st.integers(0, 6))
        sortie.append(
            Entity(
                draw(st.sampled_from(LABELS)), debut, draw(st.integers(debut + 1, 8))
            )
        )
    return sortie


@PROFIL
@given(ref=entites(), hyp=entites(), melange=st.randoms())
def test_ner__invariance_par_permutation_avec_labels_ne_differant_que_par_la_casse(  # type: ignore[no-untyped-def]
    ref, hyp, melange
) -> None:
    """``ner_perm.py`` : ``compute_ner`` est invariant par permutation des entités
    des deux côtés, y compris ses comptes par catégorie et ses entités manquées ou
    inventées, quand des labels ne diffèrent que par la casse (« PER » et « per »
    ont la même clé d'appariement mais pas le même texte)."""
    from cinoc.evaluation.ner import EntitySet, compute_ner

    texte = "abababab"
    base = _signature(
        compute_ner(EntitySet(texte, tuple(ref)), EntitySet(texte, tuple(hyp)))
    )
    r2, h2 = list(ref), list(hyp)
    melange.shuffle(r2)
    melange.shuffle(h2)
    assert (
        _signature(
            compute_ner(EntitySet(texte, tuple(r2)), EntitySet(texte, tuple(h2)))
        )
        == base
    )


# --------------------------------------------------------------------------
# N7 : clé (y0, x0, y1, x1, texte, id)
# --------------------------------------------------------------------------


def test_n7__tau_ne_depend_pas_du_nom_des_ids_de_l_hypothese() -> None:
    """``tau_ids_hyp.py`` : deux régions d'hypothèse non ordonnées partagent
    (y0, x0) mais ont des boîtes différentes. La clé N7 est (y0, x0, y1, x1, texte,
    id) : l'id ne départage que des régions de même boîte et de même texte — donc
    renommer les ids de l'hypothèse ne change pas le τ (aujourd'hui 0/1 ou 1/1)."""
    ref = mise_en_page(
        page(
            [region("a", (0, 0, 10, 10), "A"), region("b", (0, 0, 20, 10), "B")],
            100,
            100,
            ("a", "b"),
        )
    )
    resultats = set()
    for ida, idb in (("x", "y"), ("y", "x")):
        hyp = mise_en_page(
            page(
                [region(ida, (0, 0, 10, 10), "A"), region(idb, (0, 0, 20, 10), "B")],
                100,
                100,
                (),
            )
        )
        resultats.add(tau(ref, hyp))
    assert len(resultats) == 1, resultats


@PROFIL
@given(
    boites=st.lists(st.sampled_from(BASE_BOITES), min_size=2, max_size=4, unique=True),
    ids=st.permutations(["u", "v", "w", "x", "y", "z"]),
    autres=st.permutations(["u", "v", "w", "x", "y", "z"]),
)
def test_n7__tau_invariant_par_renommage_des_ids_de_l_hypothese(
    boites, ids, autres
) -> None:  # type: ignore[no-untyped-def]
    """Propriété : des régions d'hypothèse de boîtes distinctes, sans ordre nommé,
    renommées par deux permutations d'un même fonds d'ids : le τ (et la couverture)
    sont identiques — l'id n'entre jamais avant la boîte et le texte."""
    ref = une_page(
        [(f"r{i}", b, "t") for i, b in enumerate(boites)],
        100,
        100,
        ordre=tuple(f"r{i}" for i in range(len(boites))),
    )

    def resultat(noms):  # type: ignore[no-untyped-def]
        hyp = une_page(
            [(noms[i], b, "t") for i, b in enumerate(boites)], 100, 100, ordre=()
        )
        return (tau(ref, hyp), _stat(observer("reading_order_coverage", ref, hyp)))

    assert resultat(ids) == resultat(autres)


def _stat(obs):  # type: ignore[no-untyped-def]
    return None if obs is None else obs.stat.model_dump()


# --------------------------------------------------------------------------
# PAGE sans ReadingOrder
# --------------------------------------------------------------------------

NS = "http://schema.primaresearch.org/PAGE/gts/pagecontent/2019-07-15"


def _region_page(i: str, y: int, t: str) -> str:
    coords = f"0,{y} 100,{y} 100,{y + 10} 0,{y + 10}"
    return (
        f'<TextRegion id="{i}"><Coords points="{coords}"/>'
        f'<TextLine id="{i}l"><Coords points="{coords}"/>'
        f"<TextEquiv><Unicode>{t}</Unicode></TextEquiv></TextLine></TextRegion>"
    )


@pytest.mark.parametrize(
    "corps",
    [
        _region_page("b", 50, "BAS") + _region_page("a", 0, "HAUT"),
        _region_page("a", 0, "HAUT") + _region_page("b", 50, "BAS"),
    ],
    ids=["bas_puis_haut", "haut_puis_bas"],
)
def test_ordre__un_page_sans_reading_order_n_a_aucune_region_nommee(corps: str) -> None:
    """``alto_id_double.py`` (2ᵉ partie), § 2.4 d : un PAGE sans ``ReadingOrder`` n'a
    pas d'ordre : toutes ses régions sont non nommées — aucun ordre n'est écrit
    depuis l'ordre du fichier XML. Le τ n'a donc aucune paire à compter, et la
    projection range les régions en N7 (y0, x0, id) : « HAUT\\nBAS » quel que soit
    l'ordre du XML (aujourd'hui l'ordre déclaré : « BAS\\nHAUT »)."""
    from cinoc.formats.layout_xml import parse_layout_xml
    from tests.adversarial.correspondance._correspondance import projection_unique

    xml = (
        f'<PcGts xmlns="{NS}"><Page imageFilename="p.jpg" imageWidth="100" '
        f'imageHeight="100">{corps}</Page></PcGts>'
    ).encode()
    layout = parse_layout_xml(xml)
    assert paires_ordonnees(layout.pages[0].reading_order) == set()
    assert projection_unique()(layout) == "HAUT\nBAS"
    hyp = une_page(
        [("a", (0, 0, 100, 10), "HAUT"), ("b", (0, 50, 100, 60), "BAS")],
        100,
        100,
        ordre=("b", "a"),
    )
    observe = tau(layout, hyp)
    assert observe in (None, (0, 0))


def test_ordre__un_alto_a_id_de_bloc_double_est_illisible() -> None:
    """§ 2.4 d : un ALTO dont deux blocs portent le même ``ID`` est invalide
    (illisible) — le mapping ne fabrique pas un ordre qui cite deux fois un id (garde :
    refus déjà en place)."""
    from pydantic import ValidationError

    from cinoc.domain.errors import CinocError
    from cinoc.formats.layout_xml import parse_layout_xml
    from tests.adversarial.correspondance._correspondance import alto

    xml = alto([("b1", (0, 0, 100, 40), "premier"), ("b1", (0, 50, 100, 90), "second")])
    with pytest.raises((ValidationError, CinocError, ValueError)):
        parse_layout_xml(xml)


# --------------------------------------------------------------------------
# Sans hook files_read : aucune filiation
# --------------------------------------------------------------------------


def _chaine_sonde(tmp_path: Path, *, lit: bool):  # type: ignore[no-untyped-def]
    """Un module tiers factice, **déclaré** ``preserves_region_ids``, dont
    ``unit_inputs`` **sonde** la VT (``d1.xml``) mais qui produit lui-même sa mise en
    page, aux ids et à la géométrie de la VT. ``lit`` : il déclare aussi la lecture
    (hook ``files_read``)."""
    rendu = CanonicalLayout(
        pages=(
            LayoutPage(
                width=100,
                height=100,
                regions=(
                    region("r1", (0, 0, 100, 100), "TITRE corps du texte"),
                    region("h2", (0, 40, 100, 100), "corps du texte"),
                ),
                reading_order=("r1", "h2"),
            ),
        )
    )

    def vt(document):  # type: ignore[no-untyped-def]
        return [Path(document.ground_truths[0].uri)]

    brique = brique_layout(
        "ce_sonde",
        lambda _a: mise_en_page_json(rendu),
        entree=T.IMAGE,
        declare=True,
        fichiers_declares=vt,
        fichiers_lus=vt if lit else None,
    )
    return monter(
        tmp_path,
        verite=VT,
        pipeline_=chaine_independante(brique),
        briques=[brique],
    )


def test_filiation__sans_hook_files_read_un_module_n_a_rien_lu(tmp_path: Path) -> None:
    """§ 2.4 d : sans le hook ``files_read``, un module n'a **rien** lu au sens de la
    filiation — défaut sûr — même si son ``unit_inputs`` nomme la VT (il la
    **sonde**). Pas de filiation : l'optimum s'applique (21/25) et
    ``region_detection`` est notée (2, 0, 0). Aujourd'hui le défaut est « tout
    ``unit_inputs`` » : 19/25 et ``regions_inherited``."""
    campagne = _chaine_sonde(tmp_path, lit=False)
    assert campagne.comptes_region_cer() == (21, 25)
    assert campagne.comptes_detection() == (2, 0, 0)


def test_filiation__le_hook_files_read_declare_une_lecture(tmp_path: Path) -> None:
    """Témoin (vert avant et après) : le même module qui **déclare** lire la VT par
    ``files_read`` a une chaîne filiale : 19/25, ``region_detection`` non
    applicable (``regions_inherited``)."""
    campagne = _chaine_sonde(tmp_path, lit=True)
    assert campagne.comptes_region_cer() == (19, 25)
    assert campagne.score("region_detection").applicability == "regions_inherited"


# --------------------------------------------------------------------------
# rescore relit la déclaration enregistrée ; resume refuse un autre record
# --------------------------------------------------------------------------


def _filiale(tmp_path: Path, cache: Path, declare: bool, mode: str):  # type: ignore[no-untyped-def]
    brique = brique_layout(
        "ce_decl",
        transformation(_remplace_r2_par_h2),
        entree=T.LAYOUT,
        declare=declare,
    )
    campagne = monter(
        tmp_path,
        verite=VT,
        pipeline_=chaine_filiale(brique),
        briques=[brique],
        cache=cache,
        mode=mode,
    )
    return campagne, brique


def test_reprise__rescore_relit_la_declaration_enregistree(tmp_path: Path) -> None:
    """``reprise_declaration.py`` : ``rescore`` relit ce qui a été **exécuté** :
    le record garde la déclaration sous laquelle il a été produit. Run frais déclaré
    ``True``, puis ``rescore`` avec un code qui déclarerait ``False`` : rien n'est
    réexécuté, et la détection reste ``regions_inherited`` (témoin : peut être vert)."""
    cache = tmp_path / "cache"
    _filiale(tmp_path / "w", cache, True, "fresh")
    campagne, brique = _filiale(tmp_path / "w", cache, False, "rescore")
    assert brique.appels == []
    assert campagne.score("region_detection").applicability == "regions_inherited"


def test_reprise__resume_refuse_un_record_produit_sous_une_autre_declaration(
    tmp_path: Path,
) -> None:
    """``resume`` ne relit pas un record produit sous une autre déclaration
    ``preserves_region_ids`` : run frais déclaré ``True``, puis ``resume`` avec une
    brique qui déclare ``False`` : elle est **réexécutée**, et la filiation n'est pas
    établie (détection notée)."""
    cache = tmp_path / "cache"
    _filiale(tmp_path / "w", cache, True, "fresh")
    campagne, brique = _filiale(tmp_path / "w", cache, False, "resume")
    assert brique.appels != [], "le record d'une autre déclaration a été relu"
    assert campagne.score("region_detection").applicability == "applicable"
