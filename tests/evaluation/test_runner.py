"""Runner d'évaluation : agrégat + détail par-document, ``None`` si non applicable."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.run import RunManifest
from cinoc.evaluation.analysis import DiagnosticsPayload, RankAnalysesPayload
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.registry import MetricRegistry, register_default_metrics
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.runner import evaluate_run
from tests.declared_specs import declared_pipeline

FIXED = datetime(2026, 1, 1, tzinfo=UTC)
TEXT_VIEW = EvaluationView(
    name="text",
    candidate_types=frozenset({ArtifactType.RAW_TEXT}),
    metric_names=("cer",),
)


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def _doc(doc_id: str, gt: Path | None) -> DocumentRef:
    truths = ()
    if gt is not None:
        truths = (GroundTruthRef(type=ArtifactType.RAW_TEXT, uri=str(gt)),)
    return DocumentRef(id=doc_id, ground_truths=truths)


def _candidate(document_id: str, uri: Path) -> Artifact:
    return Artifact(
        id=f"{document_id}:precomputed:raw_text",
        document_id=document_id,
        type=ArtifactType.RAW_TEXT,
        uri=str(uri),
    )


def _manifest(n: int, steps: tuple[str, ...] = ("ocr",)) -> RunManifest:
    """Le manifeste du pipeline ``eng`` : ses étapes **déclarent** leurs types, et
    la vue note l'étape que la spec désigne (cible, sinon la plus aval)."""
    pipeline = declared_pipeline("eng", steps)
    return RunManifest(
        run_id="r",
        corpus_name="c",
        n_documents=n,
        pipeline_specs=(pipeline,),
        code_version="1.0",
        started_at=FIXED,
        completed_at=FIXED,
    )


def _registry() -> MetricRegistry:
    registry = MetricRegistry()
    register_default_metrics(registry)
    return registry


def test_aggregate_and_per_document(tmp_path: Path) -> None:
    # doc1 : GT "abcd" vs "abxd" -> CER 1/4 ; doc2 : GT "ef" vs "ef" -> 0
    gt1 = _write(tmp_path / "doc1.gt.txt", "abcd")
    hyp1 = _write(tmp_path / "doc1.eng.txt", "abxd")
    gt2 = _write(tmp_path / "doc2.gt.txt", "ef")
    hyp2 = _write(tmp_path / "doc2.eng.txt", "ef")
    corpus = CorpusSpec(name="c", documents=(_doc("doc1", gt1), _doc("doc2", gt2)))
    outputs = {
        "eng": {
            "doc1": {"ocr": {ArtifactType.RAW_TEXT: _candidate("doc1", hyp1)}},
            "doc2": {"ocr": {ArtifactType.RAW_TEXT: _candidate("doc2", hyp2)}},
        }
    }
    result = evaluate_run(
        corpus=corpus,
        evaluation=EvaluationSpec(views=(TEXT_VIEW,), analyses="toutes"),
        pipeline_outputs=outputs,
        registry=_registry(),
        manifest=_manifest(2),
    )
    aggregate = result.principal_aggregate(result.pipelines[0])[0]
    assert aggregate.metric == "cer"
    assert aggregate.support == 2
    # micro = Σ erreurs / Σ longueurs = (1 + 0) / (4 + 2) = 1/6, PAS la moyenne
    # macro mean(0.25, 0.0) = 0.125 : un long document pèse plus (cf. _aggregate).
    assert aggregate.value == pytest.approx(1 / 6)
    assert len(result.documents) == 2
    # le détail par-document porte la statistique (S, D, I, n_réf) → micro et
    # macro reconstructibles ; ``support`` n'est plus un poids par document.
    doc1_cer = result.documents[0].scores[0]
    assert doc1_cer.value == pytest.approx(0.25)
    assert doc1_cer.stat is not None and doc1_cer.stat.reference_length == 4
    assert doc1_cer.support is None


def test_missing_ground_truth_is_not_applicable(tmp_path: Path) -> None:
    hyp1 = _write(tmp_path / "doc1.eng.txt", "abc")
    corpus = CorpusSpec(name="c", documents=(_doc("doc1", None),))
    outputs = {
        "eng": {"doc1": {"ocr": {ArtifactType.RAW_TEXT: _candidate("doc1", hyp1)}}}
    }
    result = evaluate_run(
        corpus=corpus,
        evaluation=EvaluationSpec(views=(TEXT_VIEW,), analyses="toutes"),
        pipeline_outputs=outputs,
        registry=_registry(),
        manifest=_manifest(1),
    )
    aggregate = result.principal_aggregate(result.pipelines[0])[0]
    assert aggregate.value is None
    assert aggregate.support == 0
    assert result.documents[0].scores[0].value is None


def test_normalization_profile_neutralises_case(tmp_path: Path) -> None:
    # vue "caseless" : "ABC DEF" (GT) vs "abc def" (hyp) → CER 0 (casse neutralisée)
    gt = _write(tmp_path / "doc1.gt.txt", "ABC DEF")
    hyp = _write(tmp_path / "doc1.eng.txt", "abc def")
    corpus = CorpusSpec(name="c", documents=(_doc("doc1", gt),))
    view = EvaluationView(
        name="caseless",
        candidate_types=frozenset({ArtifactType.RAW_TEXT}),
        metric_names=("cer",),
        normalization_profile="caseless",
    )
    outputs = {
        "eng": {"doc1": {"ocr": {ArtifactType.RAW_TEXT: _candidate("doc1", hyp)}}}
    }
    result = evaluate_run(
        corpus=corpus,
        evaluation=EvaluationSpec(views=(view,), analyses="toutes"),
        pipeline_outputs=outputs,
        registry=_registry(),
        manifest=_manifest(1),
    )
    assert result.principal_aggregate(result.pipelines[0])[0].value == 0.0


def test_unknown_normalization_profile_raises(tmp_path: Path) -> None:
    gt = _write(tmp_path / "doc1.gt.txt", "x")
    hyp = _write(tmp_path / "doc1.eng.txt", "x")
    corpus = CorpusSpec(name="c", documents=(_doc("doc1", gt),))
    view = EvaluationView(
        name="bad",
        candidate_types=frozenset({ArtifactType.RAW_TEXT}),
        metric_names=("cer",),
        normalization_profile="does_not_exist",
    )
    outputs = {
        "eng": {"doc1": {"ocr": {ArtifactType.RAW_TEXT: _candidate("doc1", hyp)}}}
    }
    with pytest.raises(EvaluationError):
        evaluate_run(
            corpus=corpus,
            evaluation=EvaluationSpec(views=(view,), analyses="toutes"),
            pipeline_outputs=outputs,
            registry=_registry(),
            manifest=_manifest(1),
        )


def _two_text_views(
    tmp_path: Path, raw_text: str, corrected_text: str, *views: EvaluationView
) -> RunResult:
    """Un pipeline ``ocr → llm`` sur un document de GT « alpha »."""
    gt = _write(tmp_path / "d.gt.txt", "alpha")
    raw = _write(tmp_path / "d.raw.txt", raw_text)
    corrected = _write(tmp_path / "d.corr.txt", corrected_text)
    outputs = {
        "eng": {
            "d": {
                "ocr": {ArtifactType.RAW_TEXT: _candidate("d", raw)},
                "llm": {
                    ArtifactType.CORRECTED_TEXT: Artifact(
                        id="d:llm:corrected_text",
                        document_id="d",
                        type=ArtifactType.CORRECTED_TEXT,
                        uri=str(corrected),
                    )
                },
            }
        }
    }
    return evaluate_run(
        corpus=CorpusSpec(name="c", documents=(_doc("d", gt),)),
        evaluation=EvaluationSpec(views=views, analyses="toutes"),
        pipeline_outputs=outputs,
        registry=_registry(),
        manifest=_manifest(1, ("ocr", "llm")),
    )


_MULTI = EvaluationView(
    name="multi",
    candidate_types=frozenset({ArtifactType.RAW_TEXT, ArtifactType.CORRECTED_TEXT}),
    metric_names=("cer",),
)


def test_candidate_is_the_most_downstream_step(tmp_path: Path) -> None:
    # Sans cible : l'étape la plus aval (``llm``), pas l'ordre des types.
    result = _two_text_views(tmp_path, "beta", "alpha", _MULTI)
    corrected = result.principal_aggregate(result.pipelines[0])[0]
    assert corrected.value == 0.0  # CORRECTED choisi


def test_target_step_scores_an_upstream_step(tmp_path: Path) -> None:
    """Deux vues, deux étapes, un seul jeu de sorties : l'ablation sans
    réexécution (P5e 1b)."""
    ocr_seul = _MULTI.model_copy(update={"name": "ocr_seul", "target_step": "ocr"})
    result = _two_text_views(tmp_path, "alphb", "alpha", ocr_seul, _MULTI)
    by_view = {
        p.view: result.principal_aggregate(p)[0].value for p in result.pipelines
    }
    assert by_view == {"ocr_seul": pytest.approx(0.2), "multi": 0.0}


def test_candidate_is_the_terminal_step_not_the_richest_type(tmp_path: Path) -> None:
    """Une correction **suivie** d'une remise en ordre : c'est la sortie finale
    qui est notée, pas l'intermédiaire corrigé.

    Défaut réel : un pipeline ``…→ correction VLM → ordre de lecture →
    projection`` publie un ``CORRECTED_TEXT`` au milieu et finit sur un
    ``RAW_TEXT``. La précédence par type notait le texte **d'avant** la remise en
    ordre — mêmes mots, mauvaise séquence.
    """
    gt = _write(tmp_path / "d.gt.txt", "alpha beta")
    corrigé = _write(tmp_path / "d.corr.txt", "beta alpha")  # mots justes, désordre
    final = _write(tmp_path / "d.raw.txt", "alpha beta")  # CER 0 si choisi
    corpus = CorpusSpec(name="c", documents=(_doc("d", gt),))
    outputs = {
        "eng": {
            "d": {
                "corr": {
                    ArtifactType.CORRECTED_TEXT: Artifact(
                        id="d:corr:corrected_text",
                        document_id="d",
                        type=ArtifactType.CORRECTED_TEXT,
                        uri=str(corrigé),
                    )
                },
                "txt": {
                    ArtifactType.RAW_TEXT: Artifact(
                        id="d:txt:raw_text",
                        document_id="d",
                        type=ArtifactType.RAW_TEXT,
                        uri=str(final),
                    )
                },
            }
        }
    }
    result = evaluate_run(
        corpus=corpus,
        evaluation=EvaluationSpec(views=(_MULTI,), analyses="toutes"),
        pipeline_outputs=outputs,
        registry=_registry(),
        manifest=_manifest(1, ("corr", "txt")),
    )
    # L'étape terminale est ``txt`` : c'est son RAW_TEXT qui est noté.
    assert result.principal_aggregate(result.pipelines[0])[0].value == 0.0


def test_one_step_publishing_two_candidate_types_is_refused(tmp_path: Path) -> None:
    """Plus de précédence par type : deux types candidats d'une **même** étape
    rendent la vue ambiguë, et le runner le dit au lieu de choisir."""
    gt = _write(tmp_path / "d.gt.txt", "alpha")
    raw = _write(tmp_path / "d.raw.txt", "beta")
    outputs = {
        "eng": {
            "d": {
                "llm": {
                    ArtifactType.RAW_TEXT: _candidate("d", raw),
                    ArtifactType.CORRECTED_TEXT: Artifact(
                        id="d:llm:corrected_text",
                        document_id="d",
                        type=ArtifactType.CORRECTED_TEXT,
                        uri=str(raw),
                    ),
                }
            }
        }
    }
    with pytest.raises(EvaluationError, match="corrected_text, raw_text"):
        evaluate_run(
            corpus=CorpusSpec(name="c", documents=(_doc("d", gt),)),
            evaluation=EvaluationSpec(views=(_MULTI,)),
            pipeline_outputs=outputs,
            registry=_registry(),
            manifest=_manifest(1, ("llm",)),
        )


def test_cross_engine_significance_written(tmp_path: Path) -> None:
    # 2 pipelines (a parfait, b avec erreurs) → RunResult.cross_engine peuplé
    gt1 = _write(tmp_path / "d1.gt.txt", "abcd")
    gt2 = _write(tmp_path / "d2.gt.txt", "abcd")
    a1 = _write(tmp_path / "d1.a.txt", "abcd")
    a2 = _write(tmp_path / "d2.a.txt", "abcd")
    b1 = _write(tmp_path / "d1.b.txt", "xbcd")
    b2 = _write(tmp_path / "d2.b.txt", "xycd")
    corpus = CorpusSpec(name="c", documents=(_doc("d1", gt1), _doc("d2", gt2)))
    manifest = RunManifest(
        run_id="r",
        corpus_name="c",
        n_documents=2,
        pipeline_specs=(
            declared_pipeline("a"),
            declared_pipeline("b"),
        ),
        code_version="1.0",
        started_at=FIXED,
        completed_at=FIXED,
    )
    outputs = {
        "a": {
            "d1": {"ocr": {ArtifactType.RAW_TEXT: _candidate("d1", a1)}},
            "d2": {"ocr": {ArtifactType.RAW_TEXT: _candidate("d2", a2)}},
        },
        "b": {
            "d1": {"ocr": {ArtifactType.RAW_TEXT: _candidate("d1", b1)}},
            "d2": {"ocr": {ArtifactType.RAW_TEXT: _candidate("d2", b2)}},
        },
    }
    result = evaluate_run(
        corpus=corpus,
        evaluation=EvaluationSpec(views=(TEXT_VIEW,), analyses="toutes"),
        pipeline_outputs=outputs,
        registry=_registry(),
        manifest=manifest,
    )
    keys = {score.metric for score in result.cross_engine}
    assert "text:cer:significance_p" in keys


def test_inference_analyses_through_evaluate_run(tmp_path: Path) -> None:
    """6 docs × 3 pipelines → le runner produit le payload ``rank_analyses`` ;
    sans hypothèse déclarée, aucune ligne appariée n'est publiée (``analyses`` =
    ``toutes`` demande des lignes exploratoires : elles, oui)."""
    gt_texts = ["abcdefgh", "ijklmnop", "qrstuvwx", "yzabcdef", "ghijklmn", "opqrstuv"]
    # alpha = parfait ; beta = 2 erreurs/doc ; gamma = 1 erreur/doc.
    documents = []
    outputs: dict[str, dict[str, dict[str, dict[ArtifactType, Artifact]]]] = {
        "alpha": {}, "beta": {}, "gamma": {},
    }
    for i, text in enumerate(gt_texts):
        doc_id = f"d{i}"
        gt = _write(tmp_path / f"{doc_id}.gt.txt", text)
        documents.append(_doc(doc_id, gt))
        for name, hyp in (
            ("alpha", text),
            ("beta", "XY" + text[2:]),
            ("gamma", "X" + text[1:]),
        ):
            path = _write(tmp_path / f"{doc_id}.{name}.txt", hyp)
            outputs[name][doc_id] = {
                "ocr": {ArtifactType.RAW_TEXT: _candidate(doc_id, path)}
            }
    corpus = CorpusSpec(name="c", documents=tuple(documents))
    manifest = RunManifest(
        run_id="r",
        corpus_name="c",
        n_documents=6,
        pipeline_specs=tuple(
            declared_pipeline(n)
            for n in ("alpha", "beta", "gamma")
        ),
        code_version="1.0",
        started_at=FIXED,
        completed_at=FIXED,
    )
    # Sauts de ligne gardés : les analyses par ligne ne vivent que sous un
    # profil qui les préserve (D-285 ; le défaut est à plat).
    lines_view = TEXT_VIEW.model_copy(
        update={"normalization_profile": "keep_line_breaks"}
    )
    result = evaluate_run(
        corpus=corpus,
        evaluation=EvaluationSpec(views=(lines_view,), analyses="toutes"),
        pipeline_outputs=outputs,
        registry=_registry(),
        manifest=manifest,
    )
    by_kind = {a.payload.kind: a for a in result.analyses}
    flat = evaluate_run(
        corpus=corpus,
        evaluation=EvaluationSpec(views=(TEXT_VIEW,), analyses="toutes"),
        pipeline_outputs=outputs,
        registry=_registry(),
        manifest=manifest,
    )
    flat_kinds = {a.payload.kind: a.payload for a in flat.analyses}
    # À plat, rien de ce qui se lit par ligne : ni distribution, ni pire ligne.
    assert {"lines", "document_lines"}.isdisjoint(flat_kinds)
    flat_diagnostics = flat_kinds["diagnostics"]
    assert isinstance(flat_diagnostics, DiagnosticsPayload)
    assert flat_diagnostics.worst_lines == ()
    assert set(by_kind) == {
        "comparison",
        "paired_inference",
        "rank_analyses",
        "diagnostics",
        "taxonomy",
        "document_texts",
        "document_lines",
        "textual_fidelity",
        "inter_engine",
        "lines",
        "word_errors",
    }
    analysis = by_kind["rank_analyses"]
    assert analysis.view == "text" and analysis.scope == "corpus"
    payload = analysis.payload
    assert isinstance(payload, RankAnalysesPayload)
    friedman = next(
        r for r in payload.rows if r.test == "friedman" and r.metric == "cer"
    )
    assert friedman.n_documents == 6
    # Le diagnostic voit les mêmes textes : beta (2 erreurs/doc) produit des
    # confusions X→i/j/q/y..., et les documents sont classés par CER moyen.
    diagnostics = by_kind["diagnostics"].payload
    assert diagnostics.confusions and diagnostics.hardest_documents
    assert diagnostics.worst_lines[0].cer > 0
    # Taxonomie : beta remplace les 2 premiers chars (« XY... » : substitution
    # résiduelle), gamma 1 char — classes comptées par règles pures.
    taxonomy = by_kind["taxonomy"].payload
    assert {row.pipeline for row in taxonomy.pipelines} == {"beta", "gamma"}
    assert all(row.total_errors > 0 for row in taxonomy.pipelines)
    # Inter-moteurs : alpha rattrape tous les tokens (oracle = parfait = 1.0,
    # gap nul) ; beta/gamma remplacent le seul mot de chaque doc → profils
    # taxonomy identiques ({other}) → divergence à 0, pas de paire max.
    inter_engine = by_kind["inter_engine"].payload
    comp = inter_engine.complementarity
    assert comp is not None and comp.n_documents == 6
    assert comp.best_engine == "alpha"
    assert comp.oracle_recall == 1.0 and comp.absolute_gap == 0.0
    divergence = inter_engine.taxonomy_divergence
    assert divergence is not None
    assert [(p.a, p.b) for p in divergence.pairs] == [("beta", "gamma")]
    assert divergence.pairs[0].divergence == 0.0
    assert divergence.max_pair is None
    # Lignes (vue sans profil → sauts de ligne préservés) : 1 ligne par doc,
    # CER ligne = CER doc — beta 2/8, gamma 1/8, alpha parfait.
    lines = by_kind["lines"].payload
    by_pipeline = {row.pipeline: row for row in lines.pipelines}
    assert set(by_pipeline) == {"alpha", "beta", "gamma"}
    assert all(row.line_count == 6 for row in lines.pipelines)
    assert by_pipeline["alpha"].mean_cer == 0.0
    assert by_pipeline["beta"].mean_cer == 0.25
    assert by_pipeline["gamma"].mean_cer == 0.125
    assert by_pipeline["beta"].gini == 0.0  # erreurs uniformes (0.25 partout)
    assert [r.pipeline for r in friedman.mean_ranks] == ["alpha", "beta", "gamma"]
    assert friedman.pairwise and friedman.p is not None
    paired = by_kind["paired_inference"].payload
    assert {r.status for r in paired.rows} == {"exploratory"}  # rien n'est déclaré
    assert paired.families == ()
    # Carte des mots : alpha parfait → 0 raté ; beta et gamma ratent l'unique mot
    # de chaque doc → 6 mots, chacun « partial » (2 moteurs sur 3, total 2).
    word_errors = by_kind["word_errors"].payload
    assert word_errors.pipelines == ("alpha", "beta", "gamma")
    assert {w.word for w in word_errors.words} == set(gt_texts)
    assert all(
        w.group == "partial"
        and w.total_errors == 2
        and {e.pipeline for e in w.per_engine} == {"beta", "gamma"}
        for w in word_errors.words
    )
    # Round-trip JSON : le payload structuré survit tel quel.
    reloaded = RunResult.model_validate_json(result.model_dump_json())
    assert reloaded.analyses == result.analyses


def test_only_established_metrics_are_tested(tmp_path: Path) -> None:
    """D-289 : les analyses de rangs ne portent que sur les métriques établies.
    ``cer_diplo`` (adaptée), ``unanchored_trigrams`` (exploratoire) et
    ``char_accuracy`` (1 − CER borné, adaptée) sont notées, sans analyse de rangs
    (une hypothèse déclarée peut, elle, porter sur n'importe laquelle)."""
    gt_texts = ["abcdefgh", "ijklmnop", "qrstuvwx", "yzabcdef", "ghijklmn", "opqrstuv"]
    documents = []
    outputs: dict[str, dict[str, dict[str, dict[ArtifactType, Artifact]]]] = {
        "alpha": {}, "beta": {}, "gamma": {},
    }
    for i, text in enumerate(gt_texts):
        doc_id = f"d{i}"
        documents.append(_doc(doc_id, _write(tmp_path / f"{doc_id}.gt.txt", text)))
        for name, hyp in (("alpha", text), ("beta", "XY" + text[2:]),
                          ("gamma", "X" + text[1:])):
            path = _write(tmp_path / f"{doc_id}.{name}.txt", hyp)
            outputs[name][doc_id] = {
                "ocr": {ArtifactType.RAW_TEXT: _candidate(doc_id, path)}
            }
    view = TEXT_VIEW.model_copy(update={"metric_names": (
        "cer", "cer_diplo", "unanchored_trigrams", "char_accuracy", "wer",
    )})
    result = evaluate_run(
        corpus=CorpusSpec(name="c", documents=tuple(documents)),
        evaluation=EvaluationSpec(views=(view,)),
        pipeline_outputs=outputs,
        registry=_registry(),
        manifest=RunManifest(
            run_id="r", corpus_name="c", n_documents=6,
            pipeline_specs=tuple(
                declared_pipeline(n)
                for n in ("alpha", "beta", "gamma")
            ),
            code_version="1.0", started_at=FIXED, completed_at=FIXED,
        ),
    )
    (ranks,) = (
        a.payload for a in result.analyses if isinstance(a.payload, RankAnalysesPayload)
    )
    assert {row.metric for row in ranks.rows} == {"cer", "wer"}
    assert {s.metric for s in result.cross_engine} == {
        "text:cer:significance_p", "text:wer:significance_p",
    }
    # Toutes restent notées : le diagnostic ne perd rien.
    aggregate = {s.metric for s in result.principal_aggregate(result.pipelines[0])}
    assert aggregate == set(view.metric_names)
