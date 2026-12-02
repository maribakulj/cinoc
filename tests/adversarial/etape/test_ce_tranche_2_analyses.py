"""Tranche 2 · les analyses d'une vue lisent l'étape cible, et les coûts le préfixe.

``CONTRATS.md`` § 2.2, « Analyses » : ``correction``, ``decisions`` et
``economics`` lisent **l'étape cible et son entrée déclarée**, jamais le pool
(A11) ; § 3, A12 : « coût d'un préfixe ; facture de l'étape fautive comptée ».

Origine : les tests ``correction_*``, ``decisions_*`` et ``economie_*`` de
``layout_analyses/test_la_analyses_target.py`` (contre-expertise, classés
« valides » sauf l'économie, « discutable ») et les trois derniers de
``test_ce_echecs_partiels.py`` ; réécrits en **run complet** (briques tierces
branchées par ``discover_plugins``, ``cinoc.app.run``), parce que la signature de
``evaluate_run`` change avec la tranche. Textes (GT « le chat dort ») :
``ocr`` « le chat dart » (1 mot faux), ``correction`` « le chat dort »
(parfaite), ``refine`` « le chien dort » (régresse).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cinoc.domain.evaluation import EvaluationView
from cinoc.domain.usage import LineOutcomes, ResourceUsage
from cinoc.evaluation.analysis import (
    CorrectionPayload,
    DecisionsPayload,
    EconomicsPayload,
)
from cinoc.evaluation.result import RunResult
from tests.adversarial.applicabilite_echecs._kit import (
    T,
    corpus,
    spec,
    text_view,
)
from tests.adversarial.etape._etape import (
    Brique,
    echoue,
    etape,
    lancer,
    pipeline,
    texte,
)

pytestmark = pytest.mark.tranche("2")

GT = "le chat dort"
CANDIDATS = (T.RAW_TEXT, T.CORRECTED_TEXT)


def _decisions(etape_id: str, texte_final: str):  # type: ignore[no-untyped-def]
    ligne = {
        "document_id": "d1",
        "page_id": "P1",
        "line_id": f"{etape_id}.l1",
        "status": "corrected",
        "line_class": "corrected",
        "source_text": "le chat dart",
        "final_text": texte_final,
        "proposed_text": texte_final,
        "reason_code": None,
        "reason_detail": None,
    }
    corps = json.dumps({"document_id": "d1", "lines": [ligne]})
    return lambda _appel: corps


def _briques() -> tuple[Brique, Brique, Brique]:
    """``ocr`` (RAW + CONFIDENCES, sans jeton), ``correction`` (CORRECTED +
    DECISIONS, 1000/500 jetons), ``refine`` (CORRECTED + DECISIONS, 10/5)."""
    ocr = Brique(
        "ce_ocr",
        texte("le chat dart"),
        extras={
            T.CONFIDENCES: lambda _a: json.dumps([{"text": "dart", "confidence": 0.9}])
        },
    )
    correction = Brique(
        "ce_corr",
        texte("le chat dort"),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
        extras={T.DECISIONS: _decisions("correction", "le chat dort")},
        usage=ResourceUsage(tokens_in=1000, tokens_out=500),
        lignes=LineOutcomes(corrected=1),
    )
    refine = Brique(
        "ce_refine",
        texte("le chien dort"),
        in_type=T.CORRECTED_TEXT,
        out_type=T.CORRECTED_TEXT,
        extras={T.DECISIONS: _decisions("refine", "le chien dort")},
        usage=ResourceUsage(tokens_in=10, tokens_out=5),
        lignes=LineOutcomes(corrected=1),
    )
    return ocr, correction, refine


def _vue(nom: str, cible: str | None) -> EvaluationView:
    return text_view(nom, candidates=CANDIDATS, target_step=cible)


def _run_chaine(tmp_path: Path, *vues: EvaluationView) -> RunResult:
    ocr, correction, refine = _briques()
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"d1": GT}),
        [
            pipeline(
                "p",
                etape("ocr", ocr),
                etape("correction", correction),
                etape("refine", refine),
            )
        ],
        list(vues),
        analyses="toutes",
    )
    return lancer(run_spec, [ocr, correction, refine])


def _payload(resultat: RunResult, vue: str, genre: type):  # type: ignore[no-untyped-def]
    trouves = [
        a.payload
        for a in resultat.analyses
        if a.view == vue and isinstance(a.payload, genre)
    ]
    return trouves[0] if trouves else None


# --------------------------------------------------------------------------
# A11 · correction
# --------------------------------------------------------------------------


@pytest.mark.valide
def test_a11_correction__vue_cible_ocr__pas_de_bilan_hors_du_prefixe(
    tmp_path: Path,
) -> None:
    """A11 (port ``correction_vue_cible_ocr__pas_de_bilan_hors_du_prefixe_
    evalue``) : sous la vue « OCR seul » — le préfixe s'arrête à l'OCR — aucun
    étage de correction n'est évalué : pas de bilan de correction."""
    resultat = _run_chaine(tmp_path, _vue("ocr_seul", "ocr"))
    assert _payload(resultat, "ocr_seul", CorrectionPayload) is None


@pytest.mark.valide
def test_a11_correction__vue_cible_correction__lit_la_sortie_de_cette_etape(
    tmp_path: Path,
) -> None:
    """A11 (port ``correction_vue_cible_correction__lit_la_sortie_de_cette_
    etape``) : la vue qui cible ``correction`` (CER 0) juge **cette** sortie —
    amélioration 1/1, 0 erreur de mot après — et non celle de ``refine``
    (« le chien dort », 1 erreur)."""
    resultat = _run_chaine(tmp_path, _vue("corr", "correction"))
    ligne = _payload(resultat, "corr", CorrectionPayload).pipelines[0]
    assert (ligne.improvement_rate, ligne.regression_rate, ligne.errors_after) == (
        1.0,
        0.0,
        0,
    )


@pytest.mark.valide
def test_a11_correction__le_brut_est_l_entree_declaree_du_correcteur(
    tmp_path: Path,
) -> None:
    """A11 (port ``correction_etape_brute_en_aval__le_brut_est_l_entree_du_
    correcteur``) : ``ocr → correction → texte`` (un RAW_TEXT **après** le
    CORRECTED_TEXT). Le « brut » du bilan de la vue qui cible ``correction`` est
    l'entrée déclarée de cette étape (l'OCR : 1 erreur de mot avant), pas le
    dernier RAW_TEXT du pipeline, qui est le texte reprojeté en aval."""
    ocr, correction, _ = _briques()
    reprojection = Brique(
        "ce_texte",
        texte("le chat dort"),
        in_type=T.CORRECTED_TEXT,
        out_type=T.RAW_TEXT,
    )
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"d1": GT}),
        [
            pipeline(
                "p",
                etape("ocr", ocr),
                etape("correction", correction),
                etape("texte", reprojection),
            )
        ],
        [_vue("corr", "correction")],
        analyses="toutes",
    )
    resultat = lancer(run_spec, [ocr, correction, reprojection])
    ligne = _payload(resultat, "corr", CorrectionPayload).pipelines[0]
    assert (ligne.errors_before, ligne.improvement_rate) == (1, 1.0)


def test_a11_correction__l_entree_declaree_de_refine_joue_le_role_du_avant(
    tmp_path: Path,
) -> None:
    """A11 (précisions de la tranche 2) : l'entrée déclarée de l'étape cible tient
    le rôle du « avant » quel que soit son type. ``refine`` consomme un
    ``CORRECTED_TEXT`` (la sortie de ``correction``, « le chat dort », 0 erreur) et
    rend « le chien dort » (1 erreur) : le bilan de la vue qui la cible compte
    0 erreur avant, 1 après, et une régression."""
    resultat = _run_chaine(tmp_path, _vue("affine", "refine"))
    ligne = _payload(resultat, "affine", CorrectionPayload).pipelines[0]
    assert (ligne.errors_before, ligne.errors_after) == (0, 1)
    assert (ligne.improvement_rate, ligne.regression_rate) == (0.0, 1.0)


# --------------------------------------------------------------------------
# A11 · décisions
# --------------------------------------------------------------------------


@pytest.mark.valide
def test_a11_decisions__vue_cible_ocr__aucune_decision_hors_du_prefixe(
    tmp_path: Path,
) -> None:
    """A11 (port ``decisions_vue_cible_ocr__pas_de_decisions_hors_du_prefixe``) :
    sous « OCR seul », les décisions d'un correcteur en aval n'ont pas lieu."""
    resultat = _run_chaine(tmp_path, _vue("ocr_seul", "ocr"))
    assert _payload(resultat, "ocr_seul", DecisionsPayload) is None


@pytest.mark.valide
def test_a11_decisions__vue_cible_correction__lit_les_decisions_de_cette_etape(
    tmp_path: Path,
) -> None:
    """A11 (port ``decisions_vue_cible_correction__lit_les_decisions_de_cette_
    etape``) : deux étapes publient des DECISIONS ; la vue cible la première :
    l'échantillon montre sa ligne (``correction.l1``), pas celle de ``refine``."""
    resultat = _run_chaine(tmp_path, _vue("corr", "correction"))
    decisions = _payload(resultat, "corr", DecisionsPayload)
    assert [s.line_id for s in decisions.pipelines[0].samples] == ["correction.l1"]


# --------------------------------------------------------------------------
# A11 / A12 · économie : le coût d'un préfixe
# --------------------------------------------------------------------------


def _ligne_economie(resultat: RunResult, vue: str):  # type: ignore[no-untyped-def]
    payload = _payload(resultat, vue, EconomicsPayload)
    assert payload is not None, (
        f"aucune analyse économique sous la vue {vue!r} : ce que les unités ont "
        "fait facturer ne figure pas au bilan"
    )
    (ligne,) = payload.pipelines
    return ligne


@pytest.mark.discutable("C12-granularite-etape")
def test_a12_economie__vue_cible_ocr__ne_facture_pas_l_etage_llm(
    tmp_path: Path,
) -> None:
    """A12 (port ``economie_vue_cible_ocr__ne_facture_pas_l_etage_llm``) : sous
    « OCR seul », le coût mis en regard du CER de l'OCR ne porte pas les jetons
    de l'étage LLM (l'OCR n'en consomme aucun) ; sous la vue de ``correction``,
    ceux de son étage (1000), sans ceux de ``refine`` en aval."""
    resultat = _run_chaine(
        tmp_path, _vue("ocr_seul", "ocr"), _vue("corr", "correction")
    )
    assert not _ligne_economie(resultat, "ocr_seul").tokens_in
    assert _ligne_economie(resultat, "corr").tokens_in == 1000


def _trois_etages(tmp_path: Path, echec_b: bool = False) -> RunResult:
    """``a`` (10 jetons) → ``b`` (100) → ``c`` (1000), deux documents ; une vue
    par étape ; avec ``echec_b``, ``b`` refuse le document ``y`` (facture 300)."""
    a = Brique("ce_a", texte("A"), usage=ResourceUsage(tokens_in=10))
    b = Brique(
        "ce_b",
        echoue(
            billed=ResourceUsage(tokens_in=300),
            documents=frozenset({"y"} if echec_b else set()),
            sinon="B",
        ),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
        usage=ResourceUsage(tokens_in=100),
    )
    c = Brique(
        "ce_c",
        texte("C"),
        in_type=T.CORRECTED_TEXT,
        out_type=T.CORRECTED_TEXT,
        usage=ResourceUsage(tokens_in=1000),
    )
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"x": GT, "y": GT}),
        [pipeline("p", etape("a", a), etape("b", b), etape("c", c))],
        [
            text_view("va", candidates=(T.RAW_TEXT,), target_step="a"),
            text_view("vb", candidates=(T.CORRECTED_TEXT,), target_step="b"),
            text_view("vc", candidates=(T.CORRECTED_TEXT,), target_step="c"),
        ],
        analyses=("economics",),
    )
    return lancer(run_spec, [a, b, c])


def test_a12_cout_d_un_prefixe__somme_des_records_du_prefixe(tmp_path: Path) -> None:
    """A12 (§ 2.2) : le coût d'un préfixe est la somme des records du préfixe —
    10, 100 et 1000 jetons par document, deux documents : la vue qui cible ``a``
    coûte 20, celle de ``b`` 220, celle de ``c`` 2220 (arithmétique)."""
    resultat = _trois_etages(tmp_path)
    assert [_ligne_economie(resultat, v).tokens_in for v in ("va", "vb", "vc")] == [
        20,
        220,
        2220,
    ]


def test_a12_etape_fautive__sa_facture_est_comptee_dans_son_prefixe(
    tmp_path: Path,
) -> None:
    """A12 : ``b`` refuse ``y`` (300 jetons facturés) et réussit sur ``x`` (100).
    Le préfixe de la vue qui cible ``b`` compte la facture de l'étape fautive :
    ``a`` 10 + 10, ``b`` 100 + 300 = 420 ; celui de ``a`` ne la compte pas : 20."""
    resultat = _trois_etages(tmp_path, echec_b=True)
    assert _ligne_economie(resultat, "va").tokens_in == 20
    assert _ligne_economie(resultat, "vb").tokens_in == 420


# --------------------------------------------------------------------------
# A12 · échecs partiels (port de test_ce_echecs_partiels.py)
# --------------------------------------------------------------------------

REF = "abcdefghijklmnopqrst"
OCR_USAGE = ResourceUsage(tokens_in=500, tokens_out=200, billed_pages=1)
LLM_USAGE = ResourceUsage(tokens_in=300, tokens_out=100)
LLM_REFUSE = ResourceUsage(tokens_in=300)


def _ocr_llm(tmp_path: Path, *, tout_echoue: bool = False) -> RunResult:
    """OCR facturé puis correcteur qui refuse ``b`` (ou tous les documents) en
    se faisant facturer 300 jetons ; une vue qui cible l'étage ``llm``."""
    ocr = Brique("ce_ocr", texte(REF[:-1] + "X"), usage=OCR_USAGE)
    llm = Brique(
        "ce_llm",
        echoue(
            "réponse refusée",
            billed=LLM_REFUSE,
            documents=None if tout_echoue else frozenset({"b"}),
            sinon=REF,
        ),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
        usage=LLM_USAGE,
    )
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"a": REF, "b": REF}),
        [pipeline("ocr_llm", etape("ocr", ocr), etape("llm", llm))],
        [text_view("final", candidates=CANDIDATS, target_step="llm")],
        analyses=("economics",),
    )
    return lancer(run_spec, [ocr, llm])


@pytest.mark.valide
def test_a12_bilan_economique__compte_l_amont_paye(tmp_path: Path) -> None:
    """A12 (port ``echec_partiel__le_bilan_economique_compte_lamont_paye``) :
    ``a`` = 800 jetons d'entrée (500 + 300) ; ``b`` = 500 (OCR) + 300 (refus) =
    800 ; total 1600 sous la vue qui cible l'étage ``llm``."""
    resultat = _ocr_llm(tmp_path)
    assert _ligne_economie(resultat, "final").tokens_in == 1600


@pytest.mark.valide
def test_a12_pipeline_tout_en_echec__garde_sa_facture_au_bilan(
    tmp_path: Path,
) -> None:
    """A12 (port ``echec_partiel__pipeline_tout_en_echec_garde_sa_facture``) :
    si le correcteur échoue sur **toutes** les pages, ce que le pipeline a fait
    facturer ne disparaît pas du bilan : une ligne, 2 × (500 + 300) jetons."""
    resultat = _ocr_llm(tmp_path, tout_echoue=True)
    assert _ligne_economie(resultat, "final").tokens_in == 1600
