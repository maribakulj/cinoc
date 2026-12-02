"""Tranche 2 · provenance par étape et par unité (I7).

``CONTRATS.md`` § 3, I7 : « provenance **par unité et par étape** (servi ou
« inconnu ») » ; § 2.2 : ``StepRecord.served_models | None`` et « Supprime :
``served_models`` stocké » (au niveau du manifeste du run et de la ligne d'usage
de l'unité : voir ``test_supprime__served_models_...``).

Origine : ``test_alias_modele__*`` de la contre-expertise (``provenance_campagne
/test_pc_provenance.py``, classé « discutable » parce que ``served_models`` était
documenté comme une union) ; l'arbitrage I7 le rend normatif, et le test reformulé
lit le record de chaque étape sur le disque.

**Non écrit** : « un modèle distant sans modèle servi est publié « inconnu » » —
ni ce qui rend un module « distant », ni la représentation de « inconnu » (``None``
contre ``()``) ne sont fixés par le contrat : question remontée dans le rapport.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cinoc.adapters.extension import StepOutput
from tests.adversarial.applicabilite_echecs._kit import corpus, spec
from tests.adversarial.etape._etape import (
    Brique,
    T,
    avec_kwargs,
    enregistrements,
    etape,
    lancer,
    pipeline,
    texte,
)

pytestmark = pytest.mark.tranche("2")

GT = "abcd"


def _montage(tmp_path: Path, documents: tuple[str, ...], lecture: Brique):  # type: ignore[no-untyped-def]
    dossier = tmp_path / "corpus"
    dossier.mkdir(exist_ok=True)
    run_spec = spec(
        corpus(dossier, {d: GT for d in documents}),
        [pipeline("p", etape("lecture", lecture))],
        [],
    )
    return avec_kwargs(run_spec, "ce_ocr", model="m-latest")


@pytest.mark.discutable("C18-provenance-par-unite")
def test_i7_alias__la_bascule_est_attribuee_a_chaque_unite_et_a_chaque_etape(
    tmp_path: Path,
) -> None:
    """I7 (port ``alias_modele__reprise_apres_bascule_attribue_le_modele_par_
    unite``) : l'alias ``m-latest`` bascule entre deux runs repris — ``d1`` est
    servie par ``m-2503``, ``d2`` par ``m-2506``. Le ``RunResult`` dit, par unité,
    quel modèle a servi, et le record de chaque étape garde le sien : la relecture
    de ``d1`` n'hérite pas du modèle de ``d2``."""
    servi = {"maintenant": "m-2503"}
    lecture = Brique("ce_ocr", texte(GT), servi=lambda _appel: (servi["maintenant"],))
    cache = tmp_path / "cache"
    lancer(_montage(tmp_path, ("d1",), lecture), [lecture], cache=cache)
    servi["maintenant"] = "m-2506"  # l'alias change de cible chez le fournisseur
    # Relecture : mode explicite (précisions de la tranche 2 : le défaut est
    # « fresh », qui ré-exécute tout ; seule « resume » relit l'archive).
    final = lancer(
        _montage(tmp_path, ("d1", "d2"), lecture), [lecture], cache=cache, mode="resume"
    )
    assert lecture.documents == ["d1", "d2"]  # d1 relue de l'archive
    par_unite = {
        u["document_id"]: json.dumps(u) for u in final.model_dump(mode="json")["usage"]
    }
    assert "m-2503" in par_unite["d1"] and "m-2506" not in par_unite["d1"], par_unite[
        "d1"
    ]
    assert "m-2506" in par_unite["d2"] and "m-2503" not in par_unite["d2"], par_unite[
        "d2"
    ]
    servis = {
        doc: enr.brut["served_models"]
        for enr in enregistrements(cache)
        for doc in enr.documents
    }
    assert servis == {"d1": ["m-2503"], "d2": ["m-2506"]}


def test_i7_par_etape__chaque_record_garde_les_modeles_de_son_etape(
    tmp_path: Path,
) -> None:
    """I7 (§ 2.2, ``StepRecord.served_models``) : deux étapes d'un même
    pipeline, servies par deux modèles différents — chaque record garde les
    modèles de **son** étape, pas l'union du run."""
    a = Brique("ce_a", texte("A"), servi=lambda _appel: ("modele-a-1",))
    b = Brique(
        "ce_b",
        texte("B"),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
        servi=lambda _appel: ("modele-b-1", "modele-b-2"),
    )
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"d1": GT}),
        [pipeline("p", etape("a", a), etape("b", b))],
        [],
    )
    cache = tmp_path / "cache"
    lancer(run_spec, [a, b], cache=cache)
    par_etape = {e.step_id: e.brut["served_models"] for e in enregistrements(cache)}
    assert par_etape == {"a": ["modele-a-1"], "b": ["modele-b-1", "modele-b-2"]}


def _enregistre(tmp_path: Path, brique: Brique) -> list:  # type: ignore[type-arg]
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"d1": GT}),
        [pipeline("p", etape("lecture", brique))],
        [],
    )
    cache = tmp_path / "cache"
    lancer(run_spec, [brique], cache=cache)
    return enregistrements(cache)


def test_i7_module_distant_sans_modele_servi__le_record_dit_inconnu(
    tmp_path: Path,
) -> None:
    """I7 (précisions de la tranche 2) : un module qui a appelé un modèle
    **distant** dont la réponse ne dit pas lequel déclare
    ``StepOutput.served_models = None`` ; son record porte ``served_models is
    None`` (publié « inconnu »), jamais le modèle demandé, jamais ``()``."""
    champ = StepOutput.__dataclass_fields__["served_models"]
    assert "None" in str(champ.type), (
        f"StepOutput.served_models : {champ.type} n'admet pas None, donc un modèle "
        "distant sans modèle servi ne peut pas se déclarer « inconnu »"
    )
    distant = Brique("ce_ocr", texte(GT), servi=lambda _appel: None)
    (record,) = _enregistre(tmp_path, distant)
    assert record.brut["served_models"] is None


def test_i7_moteur_local__le_record_porte_un_tuple_vide(tmp_path: Path) -> None:
    """I7 (précisions) : un moteur sans modèle servi (local) déclare ``()`` ;
    son record porte ``[]`` — distinct de « inconnu » (``None``)."""
    local = Brique("ce_ocr", texte(GT), servi=lambda _appel: ())
    (record,) = _enregistre(tmp_path, local)
    assert record.brut["served_models"] == []
