"""Tranche 4 · la calibration juge par alignement (§ 2.4 d, O3).

« Les mots préparés des jetons, dans l'ordre des jetons, sont alignés aux mots
préparés de la VT par l'alignement canonique de M1 au niveau du mot (DP
lexicographique). Un jeton est juste si chacun de ses mots est aligné en égalité.
Le multi-ensemble (``_judge``) est supprimé. »

Un multi-ensemble juge « juste » tout mot **présent** dans la VT, où qu'il soit :
un mot déplacé ou répété hors de sa place compte pour juste, et la confiance du
moteur semble mieux calibrée qu'elle ne l'est.

Test existant à signaler (non modifié) : ``tests/evaluation/test_calibration.py ::
test_analysis_scores_tokens_against_reference_multiset`` porte « multiset » dans
son nom ; son attendu (GT « le chat noir », jetons « chat » 0,9 et « chien » 0,7 :
ECE 0,4, MCE 0,7) reste **vrai** sous l'alignement (« chat » est aligné en
égalité, « chien » substitue « noir »), seul son nom décrit la règle supprimée.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationView
from cinoc.evaluation.calibration import calibration_analysis

pytestmark = pytest.mark.tranche("4")

VUE = EvaluationView(name="texte", candidate_types=frozenset({ArtifactType.RAW_TEXT}))


def _ligne_de_calibration(tmp_path: Path, verite: str, jetons: list[tuple[str, float]]):  # type: ignore[no-untyped-def]
    gt = tmp_path / "d1.gt.txt"
    gt.write_text(verite, encoding="utf-8")
    sidecar = tmp_path / "d1.confidences.json"
    sidecar.write_text(
        json.dumps([{"text": t, "confidence": c} for t, c in jetons]),
        encoding="utf-8",
    )
    corpus = CorpusSpec(
        name="c",
        documents=(
            DocumentRef(
                id="d1",
                ground_truths=(
                    GroundTruthRef(type=ArtifactType.RAW_TEXT, uri=str(gt)),
                ),
            ),
        ),
    )
    sorties = {
        "tess": {
            "d1": (
                "ocr",
                {
                    ArtifactType.CONFIDENCES: Artifact(
                        id="d1:tess:confidences",
                        document_id="d1",
                        type=ArtifactType.CONFIDENCES,
                        uri=str(sidecar),
                    )
                },
            )
        }
    }
    analyse = calibration_analysis(VUE, corpus, sorties)
    assert analyse is not None
    return analyse.payload.pipelines[0]  # type: ignore[union-attr]


def test_o3__un_mot_deplace_n_est_pas_juste_a_sa_place(tmp_path: Path) -> None:
    """VT « a b c » ; le moteur lit « c a b » (le dernier mot lu en premier), tous
    à 0,9. L'alignement canonique de M1 au mot (distance 2) apparie a et b en
    égalité et traite c comme une insertion : **deux jetons justes sur trois**.
    ECE = |2 − 3·0,9| / 3 = 0,7/3 ≈ 0,2333 (le multi-ensemble juge les trois
    mots présents, donc justes : 0,1)."""
    ligne = _ligne_de_calibration(
        tmp_path, "a b c", [("c", 0.9), ("a", 0.9), ("b", 0.9)]
    )
    assert ligne.bins[0].correct == 2 and ligne.bins[0].count == 3
    assert ligne.ece == pytest.approx(0.7 / 3)


def test_o3__un_mot_repete_hors_de_sa_place(tmp_path: Path) -> None:
    """VT « le chat noir » ; le moteur lit « noir le chat » (le dernier mot en
    tête), confiances 0,8. Mots tous présents dans la VT ; l'alignement n'en
    retient que deux à leur place : ECE = |2 − 3·0,8| / 3 = 0,4/3 (le
    multi-ensemble : |3 − 2,4| / 3 = 0,2)."""
    ligne = _ligne_de_calibration(
        tmp_path, "le chat noir", [("noir", 0.8), ("le", 0.8), ("chat", 0.8)]
    )
    assert ligne.bins[0].correct == 2
    assert ligne.ece == pytest.approx(0.4 / 3)


def test_o3__un_jeton_bien_place_reste_juste(tmp_path: Path) -> None:
    """Garde (vert avant et après) : dans l'ordre de la VT, l'alignement et le
    multi-ensemble s'accordent — ECE de « le chat » à 0,9 contre « le chat
    noir » : deux justes, ECE = |2 − 1,8| / 2 = 0,1."""
    ligne = _ligne_de_calibration(
        tmp_path, "le chat noir", [("le", 0.9), ("chat", 0.9)]
    )
    assert ligne.ece == pytest.approx(0.1)
