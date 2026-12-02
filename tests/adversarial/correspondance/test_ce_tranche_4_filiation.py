"""Tranche 4 · M8 sous filiation vérifiée (§ 2.4 a, étape 1).

Quatre conditions, **toutes** requises, pour qu'une paire soit héritée (fixée
avant toute optimisation) :

1. la chaîne de ``StepRecord`` de l'hypothèse a consommé l'artefact de la VT
   (même ``content_hash``) ;
2. chaque étape de la chaîne est déclarée ``preserves_region_ids`` ;
3. même id, même page ;
4. géométrie de l'hypothèse **identique** à celle de la VT de même id (boîte et
   polygone, en entiers : N6).

Le contrat ne dit pas par quel canal l'évaluation (couche 3) apprend qu'une
filiation est vérifiée. Ces tests ne supposent donc aucun champ : ils montent
un **vrai run** — ``alto_source`` lit l'ALTO de la vérité terrain (la chaîne
consomme la VT), puis une brique tierce déclarée ``preserves_region_ids``
transforme la mise en page — et lisent ce que le ``RunResult`` publie. Le cas
canonique est la recette ``alto_corrige`` (ALTO → correction → ALTO).

Les contrôles négatifs (brique sans déclaration, ou déclarée mais qui ne lit
jamais la VT) bornent la règle : une déclaration seule n'est pas une preuve
(``k5_filiation_declaree.py``), une chaîne qui ne la déclare pas non plus.

Vérités terrain : ``r3_n6_heritage_hors_optimum.py`` (VT r1 = page, r2 = ses
60 % supérieurs).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.domain.layout import CanonicalLayout, LayoutPage
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance._correspondance import (
    RELATIONS,
    ajoute_ligne,
    alto,
    brique_layout,
    chaine_filiale,
    chaine_independante,
    decale_ligne,
    decale_regions,
    exiger_metrique,
    mise_en_page_json,
    monter,
    publie,
    region,
    transformation,
)

pytestmark = pytest.mark.tranche("4")

R1 = "TITRE corps du texte"
R2 = "TITRE"
H2 = "corps du texte"
PAGE_ENTIERE = (0, 0, 100, 100)
HAUT_60 = (0, 0, 100, 60)
BAS_60 = (0, 40, 100, 100)

#: VT de ``r3_n6_heritage_hors_optimum.py`` : r1 = la page, r2 = ses 60 % du haut.
VT = alto([("r1", PAGE_ENTIERE, R1), ("r2", HAUT_60, R2)])


def _remplace_r2_par_h2(layout: CanonicalLayout) -> CanonicalLayout:
    """La brique **garde r1 à l'identique** et remplace r2 par une région h2
    (les 60 % du bas) : (b) de ``r3_n6``."""
    p = layout.pages[0]
    regions = (p.regions[0], region("h2", BAS_60, H2))
    return layout.model_copy(
        update={
            "pages": (
                p.model_copy(
                    update={"regions": regions, "reading_order": ("r1", "h2")}
                ),
            )
        }
    )


def _echange_les_ids(layout: CanonicalLayout) -> CanonicalLayout:
    """``r2_r11_filiation_permutee.py`` : mêmes régions, **ids échangés** (la
    géométrie de r1 est celle de r2 et inversement)."""
    p = layout.pages[0]
    regions = (
        region("r1", HAUT_60, R2, ligne="r1.l1"),
        region("r2", PAGE_ENTIERE, R1, ligne="r2.l1"),
    )
    return layout.model_copy(
        update={"pages": (p.model_copy(update={"regions": regions}),)}
    )


def _non_applicable_herite(campagne, nom: str) -> None:  # type: ignore[no-untyped-def]
    """§ 2.4 d : ``regions_inherited`` est une valeur de l'axe 1 au niveau de la
    **chaîne** (conditions 1 et 2), y compris quand aucune paire ne satisfait les
    conditions 3 et 4."""
    score = campagne.score(nom)
    assert score.stat is None and score.value is None, (
        f"{nom} est notée sous héritage : {score.model_dump_json()}"
    )
    assert score.applicability == "regions_inherited", score.model_dump_json()


# --------------------------------------------------------------------------
# Sous filiation vérifiée
# --------------------------------------------------------------------------


def test_m8_filiation__la_paire_heritee_est_fixee_avant_l_optimisation(
    tmp_path: Path,
) -> None:
    """§ 2.4 a, C4 et ``r3_n6`` (b) : r1 est reprise à l'identique (même id, même
    page, même géométrie, chaîne ``alto_source → brique`` déclarée
    ``preserves_region_ids``). Elle est **fixée** ; l'optimum ne porte que sur
    le reste (r2 et h2, d'IoU 0,2 : aucune paire). ``region_cer`` vaut
    (0 + 5 + 14) / 25 = 0,76. L'optimum global, qui exclurait r1↔r1 du couplage
    de nombre maximal, donnerait 0,84.

    Sous héritage, ``region_detection`` est ``not_applicable``
    (``regions_inherited``) : l'hypothèse a hérité ses régions de la VT, la
    détection vaudrait 1 par construction pour un pipeline qui n'a rien segmenté
    (``k5_filiation_declaree.py``, b)."""
    brique = brique_layout(
        "ce_filiale", transformation(_remplace_r2_par_h2), entree=T.LAYOUT, declare=True
    )
    campagne = monter(
        tmp_path, verite=VT, pipeline_=chaine_filiale(brique), briques=[brique]
    )

    assert campagne.comptes_region_cer() == (19, 25), "la paire héritée r1↔r1 est fixée"

    detection = campagne.score("region_detection")
    assert detection.stat is None and detection.value is None, (
        f"region_detection est notée sous héritage : {detection.model_dump_json()}"
    )
    assert detection.applicability == "regions_inherited", (
        f"axe 1 attendu `regions_inherited` (§ 2.4 d) : {detection.model_dump_json()}"
    )
    assert publie("regions_inherited", detection, campagne.resultat)


def test_m8_filiation__ids_echanges_aucune_paire_heritee(tmp_path: Path) -> None:
    """``r2_r11_filiation_permutee.py`` (levé par N6) : la brique, déclarée
    ``preserves_region_ids``, **échange** les ids de r1 et r2 (régions qui se
    recouvrent). Les paires « par id » seraient admissibles (IoU 0,6) mais leur
    géométrie n'est pas celle de la VT : **aucune paire héritée**. L'optimum
    géométrique apparie chaque région avec sa jumelle : ``region_cer`` = 0 (et
    non 30/25 en croisant les textes)."""
    brique = brique_layout(
        "ce_echange", transformation(_echange_les_ids), entree=T.LAYOUT, declare=True
    )
    campagne = monter(
        tmp_path, verite=VT, pipeline_=chaine_filiale(brique), briques=[brique]
    )
    assert campagne.comptes_region_cer() == (0, 25)
    _non_applicable_herite(campagne, "region_detection")


def test_m8_filiation__une_declaration_ne_prouve_pas_la_geometrie(
    tmp_path: Path,
) -> None:
    """``k5_filiation_declaree.py`` (a) : une brique déclarée
    ``preserves_region_ids`` qui **garde les ids mais déplace les boîtes**
    (redressement, recadrage) n'hérite rien : la géométrie diffère (N6). Les
    deux régions déplacées ne recouvrent plus aucune région de la VT, donc
    aucun appariement : leur texte (parfait) compte en insertions et le texte de
    la VT en suppressions, (5 + 4 + 5 + 4) / 9 = 2.

    Les ids partagés auraient, eux, donné 0 : le défaut de K5 (l'identité
    déclarée tient lieu de preuve)."""
    vt = alto([("a", (0, 0, 100, 30), "alpha"), ("b", (0, 40, 100, 70), "beta")])
    brique = brique_layout(
        "ce_recadre",
        transformation(
            lambda layout: decale_regions(
                layout,
                {"a": ((0, 80, 100, 100), "alpha"), "b": ((0, 31, 100, 39), "beta")},
            )
        ),
        entree=T.LAYOUT,
        declare=True,
    )
    campagne = monter(
        tmp_path, verite=vt, pipeline_=chaine_filiale(brique), briques=[brique]
    )
    assert campagne.comptes_region_cer() == (18, 9)
    _non_applicable_herite(campagne, "region_detection")


def test_m8_filiation__alto_source_declare_preserves_region_ids() -> None:
    """§ 2.4 d : « ``alto_source`` lit la VT sans en changer la géométrie : il
    déclare ``preserves_region_ids`` » — sans quoi aucune chaîne qui commence par
    lui ne pourrait être vérifiée."""
    from cinoc.app.modules.registry import ModuleRegistry, register_default_modules

    registre = ModuleRegistry()
    register_default_modules(registre)
    module = registre.build("alto_source", {})
    assert getattr(module, "preserves_region_ids", None) is True


def test_m8_filiation__les_trois_relations_sont_non_applicables_sous_filiation(
    tmp_path: Path,
) -> None:
    """§ 2.4 d : sous filiation (conditions 1 et 2), ``region_merge_rate``,
    ``region_split_rate`` et ``region_ref_overlap`` sont, comme
    ``region_detection``, ``regions_inherited`` : les régions de l'hypothèse
    viennent de la VT, les mesurer contre elle ne mesure aucune segmentation."""
    exiger_metrique(*RELATIONS)
    brique = brique_layout(
        "ce_filiale_rel",
        transformation(_remplace_r2_par_h2),
        entree=T.LAYOUT,
        declare=True,
    )
    campagne = monter(
        tmp_path,
        verite=VT,
        pipeline_=chaine_filiale(brique),
        briques=[brique],
        metriques=("region_cer", "region_detection", *RELATIONS),
    )
    for nom in RELATIONS:
        _non_applicable_herite(campagne, nom)


def test_m8_filiation__la_condition_1_porte_sur_les_octets_de_la_vt(
    tmp_path: Path,
) -> None:
    """§ 2.4 d, condition 1 : fait foi l'empreinte des **octets** du fichier de VT
    (``GroundTruthRef.content_sha256``). La VT est ici un fichier distinct
    (``d1.gt.xml``) aux **mêmes octets** que l'ALTO que lit ``alto_source``
    (``d1.xml``) : la chaîne a consommé ces octets, la filiation tient (0,76 et
    détection non applicable)."""
    brique = brique_layout(
        "ce_memes_octets",
        transformation(_remplace_r2_par_h2),
        entree=T.LAYOUT,
        declare=True,
    )
    campagne = monter(
        tmp_path,
        verite=VT,
        nom_vt="d1.gt.xml",
        alto_voisin=VT,
        pipeline_=chaine_filiale(brique),
        briques=[brique],
    )
    assert campagne.comptes_region_cer() == (19, 25)
    _non_applicable_herite(campagne, "region_detection")


def test_m8_filiation__d_autres_octets_que_ceux_de_la_vt_ne_prouvent_rien(
    tmp_path: Path,
) -> None:
    """Condition 1, négatif : ``alto_source`` lit un ALTO **voisin** qui n'a pas
    les octets de la VT (un commentaire XML de plus : même mise en page, autre
    empreinte). La chaîne n'a pas consommé la VT : pas de filiation, l'optimum
    s'applique (21/25) et ``region_detection`` est notée (tp = 2)."""
    brique = brique_layout(
        "ce_autres_octets",
        transformation(_remplace_r2_par_h2),
        entree=T.LAYOUT,
        declare=True,
    )
    voisin = VT.replace(b"<Layout>", b"<!-- relu par un autre outil --><Layout>")
    assert voisin != VT
    campagne = monter(
        tmp_path,
        verite=VT,
        nom_vt="d1.gt.xml",
        alto_voisin=voisin,
        pipeline_=chaine_filiale(brique),
        briques=[brique],
    )
    assert campagne.comptes_region_cer() == (21, 25)
    assert campagne.comptes_detection() == (2, 0, 0)


# --------------------------------------------------------------------------
# Sans filiation : l'optimum, quels que soient les ids
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "declare", [None, False], ids=["attribut_absent", "declare_faux"]
)
def test_m8_sans_filiation__chaine_non_declaree_l_optimum_s_applique(
    tmp_path: Path, declare: bool | None
) -> None:
    """Condition 2 : une étape de la chaîne qui ne déclare pas
    ``preserves_region_ids`` (attribut absent — un module écrit avant la
    déclaration — ou ``False``) rompt la filiation. Même VT, même brique : r1 est
    la copie conforme de la VT, mais elle n'est **pas** fixée. L'optimum
    lexicographique (deux paires, r1↔h2 et r2↔h1, d'IoU 0,6) donne 21/25 = 0,84,
    et ``region_detection`` s'applique (tp = 2)."""
    brique = brique_layout(
        "ce_non_declaree",
        transformation(_remplace_r2_par_h2),
        entree=T.LAYOUT,
        declare=declare,
    )
    campagne = monter(
        tmp_path, verite=VT, pipeline_=chaine_filiale(brique), briques=[brique]
    )
    assert campagne.comptes_region_cer() == (21, 25)
    assert campagne.comptes_detection() == (2, 0, 0)


def test_m8_sans_filiation__une_declaration_sans_lecture_de_la_vt_ne_prouve_rien(
    tmp_path: Path,
) -> None:
    """Condition 1 : un segmenteur **indépendant** (``IMAGE → LAYOUT``, il ne lit
    jamais la VT), même déclaré ``preserves_region_ids``, rend une mise en page
    qui porte par hasard les ids de la VT. Ce n'est pas une filiation : les ids
    partagés « par hasard » ne sont pas une preuve d'homologie
    (``test_la_matching`` : ``ids_identiques_non_homologues``). L'optimum
    s'applique : 21/25."""
    rendu = CanonicalLayout(
        pages=(
            LayoutPage(
                width=100,
                height=100,
                regions=(
                    region("r1", PAGE_ENTIERE, R1),
                    region("h2", BAS_60, H2),
                ),
                reading_order=("r1", "h2"),
            ),
        )
    )
    brique = brique_layout(
        "ce_independante",
        lambda _appel: mise_en_page_json(rendu),
        entree=T.IMAGE,
        declare=True,
    )
    campagne = monter(
        tmp_path, verite=VT, pipeline_=chaine_independante(brique), briques=[brique]
    )
    assert campagne.comptes_region_cer() == (21, 25)
    assert campagne.comptes_detection() == (2, 0, 0)


def test_m8_sans_filiation__ids_partages_par_hasard_n_apparient_pas(
    tmp_path: Path,
) -> None:
    """Un segmenteur indépendant numérote ses régions comme la VT par coïncidence
    (r1, r2) mais **à contresens** : « r1 » est en bas, « r2 » en haut. Sans
    filiation, aucun id n'intervient : l'optimum géométrique apparie chaque
    région avec sa jumelle, ``region_cer`` = 0."""
    rendu = CanonicalLayout(
        pages=(
            LayoutPage(
                width=100,
                height=100,
                regions=(
                    region("r1", HAUT_60, R2),
                    region("r2", PAGE_ENTIERE, R1),
                ),
                reading_order=("r1", "r2"),
            ),
        )
    )
    brique = brique_layout(
        "ce_hasard", lambda _appel: mise_en_page_json(rendu), entree=T.IMAGE
    )
    campagne = monter(
        tmp_path, verite=VT, pipeline_=chaine_independante(brique), briques=[brique]
    )
    assert campagne.comptes_region_cer() == (0, 25)


# --------------------------------------------------------------------------
# Les lignes : ``line_identity_*`` n'existent que sous filiation (P19, M4)
# --------------------------------------------------------------------------


def test_m4_line_identity_n_est_pas_applicable_sans_filiation(tmp_path: Path) -> None:
    """§ 2.4 a « Héritage » et M4 : ``line_identity_*`` ne s'appliquent que sous
    filiation vérifiée des lignes. Un segmenteur indépendant dont les lignes
    portent par hasard les ids de la VT (``r1.l1``, ``r2.l1``) n'a aucune
    identité de ligne à comparer : ``line_identity_cer`` et
    ``line_identity_coverage`` sont non applicables (aucune statistique)."""
    rendu = CanonicalLayout(
        pages=(
            LayoutPage(
                width=100,
                height=100,
                regions=(
                    region("r1", PAGE_ENTIERE, R1),
                    region("r2", HAUT_60, R2),
                ),
                reading_order=("r1", "r2"),
            ),
        )
    )
    brique = brique_layout(
        "ce_lignes", lambda _appel: mise_en_page_json(rendu), entree=T.IMAGE
    )
    campagne = monter(
        tmp_path,
        verite=VT,
        pipeline_=chaine_independante(brique),
        briques=[brique],
        metriques=("line_identity_cer", "line_identity_coverage"),
    )
    for nom in ("line_identity_cer", "line_identity_coverage"):
        score = campagne.score(nom)
        assert score.stat is None and score.value is None, (
            f"{nom} est notée sans filiation : {score.model_dump_json()}"
        )


def test_m4_line_identity_sous_filiation_compare_les_lignes_par_identite(
    tmp_path: Path,
) -> None:
    """Contre-exemple de la règle précédente (garde, vert avant et après) : sous
    filiation vérifiée — ``alto_source → brique`` déclarée, lignes de même id et de
    même géométrie —, ``line_identity_cer`` compare chaque ligne à son homologue :
    une seule lettre changée sur r1.l1 = 1 édition sur 25 caractères de
    référence."""
    brique = brique_layout(
        "ce_une_lettre",
        transformation(
            lambda layout: decale_regions(
                layout, {"r1": (PAGE_ENTIERE, "TITRE corps du textx")}
            )
        ),
        entree=T.LAYOUT,
        declare=True,
    )
    campagne = monter(
        tmp_path,
        verite=VT,
        pipeline_=chaine_filiale(brique),
        briques=[brique],
        metriques=("line_identity_cer",),
    )
    score = campagne.score("line_identity_cer")
    assert score.stat is not None, score.model_dump_json()
    assert (score.stat.errors, score.stat.reference_length) == (1, 25)  # type: ignore[union-attr]


def _lignes(
    tmp_path: Path,
    transforme,
    metriques=("line_identity_cer", "line_identity_coverage"),
):  # type: ignore[no-untyped-def]
    brique = brique_layout(
        "ce_lignes_filiales", transformation(transforme), entree=T.LAYOUT, declare=True
    )
    return monter(
        tmp_path,
        verite=VT,
        pipeline_=chaine_filiale(brique),
        briques=[brique],
        metriques=metriques,
    )


def test_p19_line_identity__une_geometrie_de_ligne_differente_perd_la_ligne(
    tmp_path: Path,
) -> None:
    """§ 2.4 d (P19, O1) : sous filiation, une ligne de VT et une ligne
    d'hypothèse de même id ne sont homologues que si leurs géométries sont
    **identiques en entiers**. La brique garde le texte et l'id de ``r1.l1`` mais
    en change la géométrie : la ligne de VT est **perdue** (ses 20 caractères au
    numérateur) et la ligne d'hypothèse **insérée** (20 de plus) ; ``r2.l1`` est
    inchangée. ``line_identity_cer`` = 40 / 25 ; ``line_identity_coverage`` le dit :
    1 ligne retrouvée sur 2."""
    campagne = _lignes(
        tmp_path, lambda layout: decale_ligne(layout, "r1", (0, 0, 100, 50))
    )
    cer = campagne.score("line_identity_cer")
    assert cer.stat is not None, cer.model_dump_json()
    assert (cer.stat.errors, cer.stat.reference_length) == (40, 25)  # type: ignore[union-attr]
    couverture = campagne.score("line_identity_coverage")
    assert couverture.stat is not None, couverture.model_dump_json()
    assert (couverture.stat.count, couverture.stat.total) == (1, 2)  # type: ignore[union-attr]


def test_p19_line_identity__une_ligne_fantome_compte_ses_insertions(
    tmp_path: Path,
) -> None:
    """O1 : « les lignes fantômes comptent leurs insertions ». La brique ajoute à
    ``r2`` une ligne ``r2.l2`` (« extra », 5 caractères) que la VT n'a pas : 5
    insertions sur 25 caractères de référence (aujourd'hui, ignorée) ; la
    couverture reste 2 sur 2."""
    campagne = _lignes(
        tmp_path, lambda layout: ajoute_ligne(layout, "r2", "r2.l2", "extra")
    )
    cer = campagne.score("line_identity_cer")
    assert cer.stat is not None, cer.model_dump_json()
    assert (cer.stat.errors, cer.stat.reference_length) == (5, 25)  # type: ignore[union-attr]
    couverture = campagne.score("line_identity_coverage")
    assert (couverture.stat.count, couverture.stat.total) == (2, 2)  # type: ignore[union-attr]
