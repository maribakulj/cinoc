"""Trier, recalculer, juger les erreurs d'un run (D-443) : les parts des types somment
au taux publié, un taux réduit n'en retire que ce qu'on écarte, et un jugement vaut
pour toute chaîne qui lit la même chose au même endroit."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest

from cinoc.app import run
from cinoc.app.error_index import ErrorIndexError, build_error_index
from cinoc.app.error_judgement import (
    Judgement,
    Place,
    judge_places,
    judge_selection,
)
from cinoc.app.error_rates import PipelineRates, RatesQuery, error_rates
from cinoc.app.error_search import (
    OccurrenceQuery,
    group_occurrences,
    occurrences_csv,
    search_occurrences,
)
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.notebook import list_notes, occurrence_statuses
from cinoc.app.results import dump_run_result, load_run_result
from cinoc.app.resume import ResumeStore
from cinoc.domain.run_spec import RunSpec

#: La VT porte une faute : l'image dit « on a vu », elle dit « ou a vu ». Deux
#: chaînes lisent « on » ; chacune a aussi ses propres écarts.
TRUTH = {"a": "et ou a vu - les règlements", "b": "un mot juste"}
READ = {
    "alpha": {"a": "et on a vu — les règlemens", "b": "un mot juste"},
    "beta": {"a": "et on a vu - les réglements", "b": "un mot jusle"},
}


@pytest.fixture
def result(tmp_path: Path) -> Path:
    return _indexed(tmp_path, TRUTH, READ)


def _indexed(
    tmp_path: Path, truth: dict[str, str], read: dict[str, dict[str, str]]
) -> Path:
    """Un run des chaînes de ``read`` sur ``truth``, et son index."""
    documents = []
    for name, text in truth.items():
        (tmp_path / f"{name}.png").write_bytes(b"")
        (tmp_path / f"{name}.gt.txt").write_text(text, encoding="utf-8")
        for label, texts in read.items():
            (tmp_path / f"{name}.{label}.txt").write_text(texts[name], encoding="utf-8")
        documents.append(
            {
                "id": name,
                "image_uri": str(tmp_path / f"{name}.png"),
                "ground_truths": [
                    {"type": "raw_text", "uri": str(tmp_path / f"{name}.gt.txt")}
                ],
            }
        )
    spec = RunSpec.model_validate(
        {
            "run_id": "essai",
            "corpus": {"name": "essai", "documents": documents},
            "pipelines": [
                {
                    "name": label,
                    "initial_inputs": ["image"],
                    "steps": [
                        {
                            "id": "ocr",
                            "kind": "recognition",
                            "adapter_name": f"precomputed:{label}",
                            "input_types": ["image"],
                            "output_types": ["raw_text"],
                            "inputs_from": {"image": "__initial__"},
                        }
                    ],
                }
                for label in read
            ],
            "evaluation": {
                "views": [
                    {
                        "name": "texte",
                        "candidate_types": ["raw_text"],
                        "normalization_profile": "flat_text",
                        "metric_names": ["cer"],
                    }
                ]
            },
            "adapter_kwargs": {
                f"precomputed:{label}": {"source_label": label} for label in read
            },
        }
    )
    registry = ModuleRegistry()
    register_default_modules(registry)
    path = tmp_path / "essai.json"
    cache = tmp_path / "cache"
    dump_run_result(
        run(
            spec,
            registry=registry,
            code_version="t",
            paths_root=tmp_path,
            resume_store=ResumeStore(cache),
        ),
        path,
    )
    build_error_index(
        path,
        spec,
        resume_dir=cache,
        registry=registry,
        code_version="t",
        paths_root=tmp_path,
    )
    return path


def _rates(result: Path, **query: object) -> dict[str, PipelineRates]:
    page = error_rates(result, RatesQuery.model_validate(query))
    return {p.pipeline: p for p in page.pipelines}


def test_the_shares_add_up_to_the_published_rate(result: Path) -> None:
    published = {
        p.pipeline: {s.metric: s.value for s in p.operational_aggregate}
        for p in load_run_result(result).pipelines
    }
    page = error_rates(result, RatesQuery())
    assert (page.view, page.metric, page.reduced) == ("texte", "cer", False)
    for p in page.pipelines:
        assert p.rate == p.kept_rate == pytest.approx(published[p.pipeline]["cer"])
        assert sum(t.share or 0 for t in p.types) == pytest.approx(p.rate)
        assert sum(t.edits for t in p.types) == p.edits
    assert {t.error_type for t in page.pipelines[0].types} == {
        "letter",
        "dash",
        "old_spelling",
    }


def test_a_rate_without_some_errors_only_loses_those_edits(result: Path) -> None:
    whole = _rates(result)
    plain = _rates(result, without_natures=("convention",))
    assert plain["alpha"].kept_edits == whole["alpha"].edits - 1  # le tiret long
    assert plain["beta"].kept_edits == whole["beta"].edits
    assert plain["alpha"].rate == whole["alpha"].rate  # le taux publié reste dit
    assert plain["alpha"].reference_length == whole["alpha"].reference_length
    typed = _rates(result, without_types=("letter",))
    assert (typed["beta"].clean, typed["beta"].kept_clean) == (0, 1)
    with pytest.raises(ErrorIndexError, match="'inconnu'"):
        _rates(result, without_types=("inconnu",))


def test_what_two_pipelines_read_alike_is_found_and_set_aside(result: Path) -> None:
    both = ("alpha", "beta")
    alike = search_occurrences(
        result, OccurrenceQuery(pipelines=("alpha",), same_as=("beta",))
    )
    assert [(r.truth_word, r.read_word) for r in alike.rows] == [("ou", "on")]
    alone = search_occurrences(
        result, OccurrenceQuery(pipelines=("alpha",), unlike=("beta",))
    )
    assert {r.error_type for r in alone.rows} == {"dash", "old_spelling"}
    # Une chaîne n'est pas sa propre confirmation.
    assert not search_occurrences(
        result, OccurrenceQuery(pipelines=("alpha",), same_as=("alpha",))
    ).rows
    rates = _rates(result, without_same_as=both)
    assert all(p.edits - p.kept_edits == 1 for p in rates.values())
    with pytest.raises(ErrorIndexError, match="gamma"):
        search_occurrences(result, OccurrenceQuery(same_as=("gamma",)))


def test_whole_words_group_sort_and_tell_a_plausible_word(result: Path) -> None:
    words = group_occurrences(result, OccurrenceQuery(), "word")
    found = {(g.key["truth_word"], g.key["read_word"]): g for g in words.rows}
    assert found["ou", "on"].occurrences == 2
    assert ("règlements", "règlemens") in found
    (row,) = search_occurrences(
        result, OccurrenceQuery(truth_word="juste", read_word="jusle")
    ).rows
    assert row.attested is False
    (dash,) = search_occurrences(result, OccurrenceQuery(error_types=("dash",))).rows
    assert dash.attested is None  # aucun mot à chercher
    errors = search_occurrences(result, OccurrenceQuery(natures=("error",)))
    assert "dash" not in {r.error_type for r in errors.rows}
    nothing = OccurrenceQuery(natures=("convention",), error_types=("letter",))
    assert search_occurrences(result, nothing).total == 0
    with pytest.raises(ErrorIndexError, match="inconnu"):
        search_occurrences(result, OccurrenceQuery(error_types=("inconnu",)))


def test_the_csv_holds_the_whole_selection(result: Path) -> None:
    rows = list(csv.DictReader(io.StringIO(occurrences_csv(
        result, OccurrenceQuery(limit=1)
    ))))
    assert len(rows) == search_occurrences(result, OccurrenceQuery()).total > 1
    assert {"truth_word", "read_word", "error_type", "attested"} <= set(rows[0])


def test_one_judgement_counts_for_every_pipeline_that_reads_alike(
    result: Path,
) -> None:
    """Une personne dit la VT fausse là où alpha lit « on » : beta y lit la même
    chose, son taux recalculé en tient compte aussi. Aucun chiffre publié ne bouge."""
    before = result.read_bytes()
    chosen = OccurrenceQuery(pipelines=("alpha",), same_as=("beta",))
    assert judge_selection(result, chosen, status="vt_fausse", author="Ada") == 1
    (note,) = list_notes(result)
    assert (note.author, note.author_kind) == ("Ada", "person")
    assert note.status == "vt_fausse"
    rates = _rates(result, without_statuses=("vt_fausse",))
    assert all(p.edits - p.kept_edits == 1 for p in rates.values())
    assert _rates(result, without_statuses=("tolerable",))["alpha"].kept_edits == (
        rates["alpha"].edits
    )
    assert result.read_bytes() == before
    # Ce qui attend encore un avis ; un avis vaut aussi pour la chaîne qui lit pareil.
    seen = search_occurrences(result, OccurrenceQuery(statuses=("vt_fausse",)))
    assert {r.pipeline for r in seen.rows} == {"alpha", "beta"}
    waiting = search_occurrences(result, OccurrenceQuery(unjudged=True))
    everything = search_occurrences(result, OccurrenceQuery())
    assert waiting.total == everything.total - 2
    assert not search_occurrences(result, OccurrenceQuery(statuses=("a_voir",))).rows
    with pytest.raises(ErrorIndexError, match="tolérée"):
        search_occurrences(result, OccurrenceQuery(unjudged=True, tolerated=True))
    # Le dernier avis l'emporte.
    place = Place(view="texte", pipeline="alpha", document="a", rank=note.rank or 0)
    judge_places(
        result, Judgement(status="confirme", author="Ada", places=(place,))
    )
    assert list(occurrence_statuses(result).values()) == ["confirme"]
    assert not any(
        p.edits - p.kept_edits
        for p in _rates(result, without_statuses=("vt_fausse",)).values()
    )


def test_a_judgement_never_lands_by_accident(result: Path) -> None:
    for query in (
        OccurrenceQuery(),
        OccurrenceQuery(pipelines=("alpha",)),
        OccurrenceQuery(unjudged=True),
    ):
        with pytest.raises(ErrorIndexError, match="aucun filtre"):
            judge_selection(result, query, status="vt_fausse", author="Ada")
    with pytest.raises(ErrorIndexError, match="aucune occurrence"):
        judge_selection(
            result, OccurrenceQuery(contains="zzz"), status="tolerable", author="Ada"
        )
    with pytest.raises(ErrorIndexError, match="tolérée"):
        judge_selection(
            result,
            OccurrenceQuery(contains="o", tolerated=True),
            status="tolerable",
            author="Ada",
        )
    known = Place(view="texte", pipeline="alpha", document="a", rank=0)
    unknown = known.model_copy(update={"rank": 99})
    with pytest.raises(ErrorIndexError, match="rank=99"):
        judge_places(
            result,
            Judgement(status="vt_fausse", author="Ada", places=(known, unknown)),
        )
    assert list_notes(result) == ()  # toutes, ou aucune


def test_a_word_replaced_by_another_real_word(tmp_path: Path) -> None:
    """Deux écarts pareils au compte des éditions : l'un est un mot mal lu, l'autre un
    autre mot de la langue. L'autre chaîne, qui lit la VT, la confirme."""
    result = _indexed(
        tmp_path,
        {"a": "dit Monseigneur au roi", "b": "bon jour Monsieur"},
        {
            "alpha": {"a": "dit Monsieur au roi", "b": "bon jonr Monsieur"},
            "beta": {"a": "dit Monseigneur au roi", "b": "bon jour Monsieur"},
        },
    )
    replaced = search_occurrences(
        result, OccurrenceQuery(error_types=("replaced_word",))
    )
    assert {(r.truth_word, r.read_word) for r in replaced.rows} == {
        ("Monseigneur", "Monsieur")
    }
    farthest = search_occurrences(result, OccurrenceQuery(order="distance"))
    assert farthest.rows[0].read_word == "Monsieur"
    assert farthest.rows[-1].read_word == "jonr"
    assert farthest.rows[-1].word_distance == pytest.approx(0.4)
    confirmed = OccurrenceQuery(pipelines=("alpha",), confirmed_by=("beta",))
    assert search_occurrences(result, confirmed).total == farthest.total
    # Une chaîne ne se confirme pas elle-même.
    alone = OccurrenceQuery(pipelines=("alpha",), confirmed_by=("alpha",))
    assert search_occurrences(result, alone).total == 0
    rates = _rates(result, without_types=("replaced_word",))
    assert rates["alpha"].kept_edits == 1


def test_a_pipeline_that_errs_there_confirms_nothing(result: Path) -> None:
    """« ou » : les deux lisent « on », aucune ne confirme la VT."""
    query = OccurrenceQuery(pipelines=("alpha",), confirmed_by=("beta",))
    confirmed = search_occurrences(result, query).rows
    assert {r.error_type for r in confirmed} == {"dash", "old_spelling"}
