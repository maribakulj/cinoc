"""Un fan-out est filial si son layout d'entrée l'est (§ 2.4 d, 3ᵉ complément).

Le fan-out ne fait que remplir les lignes des régions qu'on lui donne : il conserve
par construction leurs ids et leur géométrie, sans que le module de reconnaissance
ait à déclarer ``preserves_region_ids``. Une chaîne « ``alto_source`` (la vérité
terrain) → reconnaissance par région » hérite donc ses régions de la vérité terrain :
la détection et les relations n'y mesurent aucune segmentation
(``regions_inherited``), le CER par région s'appuie sur les paires héritées. Le
témoin : la même chaîne sur un ALTO aux octets différents de la vérité terrain n'en
descend pas, et la détection est notée.
"""

from __future__ import annotations

from pathlib import Path

from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance._correspondance import (
    RELATIONS,
    alto,
    etape_source,
    monter,
)
from tests.adversarial.etape._etape import Appel, Brique

TEXTES = {"r1": "TITRE corps du texte", "r2": "TITRE"}
VT = alto(
    [
        ("r1", (0, 0, 100, 100), TEXTES["r1"]),
        ("r2", (0, 0, 100, 60), TEXTES["r2"]),
    ]
)
METRIQUES = ("region_cer", "region_detection", *RELATIONS)


def _reconnaisseur() -> Brique:
    """Rend, pour la région qu'on lui donne, son texte — sans rien déclarer."""

    def contenu(appel: Appel) -> str:
        return TEXTES[appel.entrees[T.IMAGE].region_id or ""]

    return Brique("ce_reco", contenu, in_type=T.IMAGE, out_type=T.RAW_TEXT)


def _chaine(reco: Brique) -> PipelineSpec:
    return PipelineSpec(
        name="p",
        initial_inputs=(T.IMAGE,),
        steps=(
            etape_source(),
            PipelineStep(
                id="reco",
                kind="recognition",
                adapter_name=reco.name,
                input_types=(T.LAYOUT, T.IMAGE),
                output_types=(T.LAYOUT,),
                inputs_from={T.LAYOUT: "source"},
                fanout=True,
            ),
        ),
    )


def test_un_fan_out_dont_l_entree_est_la_verite_terrain_est_filial(
    tmp_path: Path,
) -> None:
    reco = _reconnaisseur()
    campagne = monter(
        tmp_path,
        verite=VT,
        pipeline_=_chaine(reco),
        briques=[reco],
        metriques=METRIQUES,
    )
    for nom in ("region_detection", *RELATIONS):
        score = campagne.score(nom)
        assert score.applicability == "regions_inherited", score.model_dump_json()
        assert score.stat is None and score.value is None
    assert campagne.comptes_region_cer() == (0, 25)


def test_temoin_un_alto_aux_octets_differents_de_la_verite_n_est_pas_filial(
    tmp_path: Path,
) -> None:
    reco = _reconnaisseur()
    voisin = VT.replace(b"<Layout>", b"<!-- relu par un autre outil --><Layout>")
    campagne = monter(
        tmp_path,
        verite=VT,
        nom_vt="d1.gt.xml",
        alto_voisin=voisin,
        pipeline_=_chaine(reco),
        briques=[reco],
        metriques=METRIQUES,
    )
    assert campagne.score("region_detection").applicability == "applicable"
    assert campagne.comptes_detection() == (2, 0, 0)
    assert campagne.comptes_region_cer() == (0, 25)
