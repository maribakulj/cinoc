"""Tranche 1b — la quatrième revue : les points du contrat que les tests rouges
ne couvrent pas (``CONTRATS.md``, « Réponses du 29/11 aux tests rouges de la
quatrième revue » : (1), (2), (4)).

Ajoutés avec l'implémentation, jamais en remplacement d'un test rouge : (4) un
correcteur dont **toutes** les unités échouent est ``declared``, avec des comptes
nuls ; (1) une fourchette de variance ne mêle jamais deux politiques ; (2) le
macro par document publié par le support global est le macro publié sous la
pondération ``document``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from cinoc.app.variance import summarize_runs
from cinoc.domain.pipeline import PipelineStep
from cinoc.domain.usage import LineOutcomes
from cinoc.evaluation.decisions import declared_line_outcomes
from cinoc.evaluation.result import DocumentUsage, PipelineResult
from tests.unit_support import unit_usage

from ._kit import T, pipeline, step
from .test_ce_revue_1ab_4 import run_historique, run_rangs


def _unite(document: str, outcome: str, etape: str = "corr") -> DocumentUsage:
    return unit_usage(
        document,
        "P",
        steps=(etape,),
        outcome=outcome,  # type: ignore[arg-type]
        reason="engine" if outcome == "failed" else None,
    )


def test_4__un_correcteur_a_unites_toutes_en_echec_est_declare_a_comptes_nuls() -> None:
    """(4), réponse du 29/11 (« un correcteur dont toutes les unités échouent est
    ``declared`` avec des comptes nuls : aucune ligne n'a été produite, aucune n'est
    non déclarée ») : l'étape déclare ``DECISIONS`` en sortie, ses deux unités
    échouent. Le pipeline n'est ni ``not_declared`` ni sans statut."""
    correcteur = pipeline(
        "P",
        PipelineStep(
            id="corr",
            kind="correction",
            adapter_name="ce_corr",
            input_types=(T.IMAGE,),
            output_types=(T.CORRECTED_TEXT, T.DECISIONS),
        ),
    )
    unites = {("P", "d1"): _unite("d1", "failed"), ("P", "d2"): _unite("d2", "failed")}
    assert declared_line_outcomes(correcteur, unites) == (LineOutcomes(), "declared")


def test_4__un_pipeline_sans_classes_a_declarer_n_a_pas_de_statut() -> None:
    """(4) (``None`` pour un pipeline sans étape qui déclare des classes de
    lignes) : une étape OCR, des unités qui n'ont rien déclaré, ou toutes échouées."""
    ocr = pipeline("P", step("ocr", "ce_ocr"))
    unites = {
        ("P", "d1"): _unite("d1", "ok", "ocr"),
        ("P", "d2"): _unite("d2", "failed", "ocr"),
    }
    assert declared_line_outcomes(ocr, unites) == (None, None)


def test_4__les_comptes_de_lignes_suivent_le_statut() -> None:
    """(4) : des comptes sans le statut ``declared`` (ou l'inverse) sont refusés à la
    construction : le statut et les comptes ne se contredisent pas."""
    with pytest.raises(ValidationError):
        PipelineResult(
            line_outcomes_status=None,
            pipeline="p",
            view="v",
            line_outcomes=LineOutcomes(),
        )
    with pytest.raises(ValidationError):
        PipelineResult(pipeline="p", view="v", line_outcomes_status="declared")
    with pytest.raises(ValidationError):
        PipelineResult(
            pipeline="p",
            view="v",
            line_outcomes_status="not_declared",
            line_outcomes=LineOutcomes(),
        )


def test_1__une_fourchette_de_variance_ne_melange_pas_deux_politiques(
    tmp_path: Path,
) -> None:
    """(1) (« deux politiques ne sont **jamais** dans la même série », étendu à la
    variance) : deux runs sous ``exclude`` et deux sous ``empty_page`` donnent deux
    fourchettes du même ``cer``, chacune de deux runs, qui nomment leur politique et
    leur qualité."""
    runs = [
        run_historique(tmp_path, "exclude", "a", 1),
        run_historique(tmp_path, "exclude", "b", 2, fautes=(2, 3, 4)),
        run_historique(tmp_path, "empty_page", "c", 3),
        run_historique(tmp_path, "empty_page", "d", 4, fautes=(2, 3, 4)),
    ]
    cer = [s for s in summarize_runs(runs).spreads if s.metric == "cer"]
    assert [(s.failure_policy, s.principal_quality, s.n) for s in cer] == [
        ("empty_page", "operational", 2),
        ("exclude", "conditional", 2),
    ]


@pytest.mark.parametrize("politique", ["exclude", "empty_page"])
def test_2__sans_grappe_le_macro_par_document_est_le_macro_publie(
    tmp_path: Path, politique: str
) -> None:
    """(2) : sous la pondération ``document`` (aucune grappe déclarée), le macro par
    document du support global est exactement le macro publié ; sous ``grappe``, il
    en diffère (voir ``test_ce_revue_1ab_4_rapport``)."""
    result = run_rangs(tmp_path, politique, "mer")
    data = json.loads(result.model_dump_json())
    (comparaison,) = [
        a["payload"]
        for a in data["analyses"]
        if a["payload"]["kind"] == "comparison" and a["payload"]["metric"] == "mer"
    ]
    support = comparaison["global_support"]
    assert support["document_macro"] == support["macro"]
    assert all(v is not None for v in support["document_macro"].values())
