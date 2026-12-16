"""Les types d'erreurs (D-413) : des règles en données, refusées sans leurs
exemples ou quand un exemple échoue ; chaque occurrence de l'index a son type,
et la part non classée est toujours dite."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from cinoc.app import run
from cinoc.app.demo import demo_run_spec, write_demo_corpus
from cinoc.app.error_index import build_error_index
from cinoc.app.error_search import (
    OccurrenceQuery,
    group_occurrences,
    search_occurrences,
)
from cinoc.app.error_types import (
    OTHER,
    ErrorTypeError,
    load_error_types,
    parse_error_types,
)
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.results import dump_run_result
from cinoc.app.resume import ResumeStore
from cinoc.evaluation.occurrences import Occurrence, occurrences
from cinoc.evaluation.word_shape import WordPair


def _rule(**changes: object) -> dict[str, object]:
    rule: dict[str, object] = {
        "id": "long_s",
        "nature": "convention",
        "labels": {"fr": "s long", "en": "long s"},
        "shapes": [{"reference": "ſ", "hypothesis": "[fs]"}],
        "examples": {
            "positive": [["ainſi", "ainfi"]],
            "negative": [["ainsi", "ainfi"]],
        },
    }
    return {**rule, **changes}


def _classify(o: Occurrence, truth: str = "", read: str = "") -> str:
    return load_error_types().classify(o, WordPair(truth, read, known=True))


def _parse(*rules: dict[str, object]) -> object:
    return parse_error_types(yaml.safe_dump(list(rules), allow_unicode=True))


def test_the_shipped_rules_load_and_each_one_has_both_kinds_of_example() -> None:
    types = load_error_types()
    assert [r.id for r in types.rules][:3] == [
        "unreadable_truth",
        "ligature",
        "long_s",
    ]
    for rule in types.rules:
        assert rule.examples.positive and rule.examples.negative
    assert types.labels("fr")[OTHER] and types.labels("en")[OTHER]


@pytest.mark.parametrize(
    "examples",
    [
        {"positive": [["ainſi", "ainfi"]]},
        {"negative": [["ainsi", "ainfi"]]},
        {"positive": [], "negative": [["ainsi", "ainfi"]]},
    ],
)
def test_a_rule_without_its_examples_does_not_load(examples: object) -> None:
    with pytest.raises(ErrorTypeError, match="long_s|invalide"):
        _parse(_rule(examples=examples))


def test_a_failing_example_refuses_the_whole_set() -> None:
    with pytest.raises(ErrorTypeError, match="exemple positif"):
        _parse(
            _rule(examples={"positive": [["ainsi", "ainfi"]], "negative": [["a", "b"]]})
        )
    with pytest.raises(ErrorTypeError, match="exemple négatif"):
        _parse(
            _rule(
                examples={
                    "positive": [["ainſi", "ainfi"]],
                    "negative": [["ainſi", "ainsi"]],
                }
            )
        )


def test_an_example_masked_by_an_earlier_rule_fails() -> None:
    """Les exemples sont rejoués sur la classification complète : une règle
    placée avant, qui prend la même occurrence, la masque — refus."""
    greedy = _rule(
        id="any_s",
        labels={"fr": "tout s", "en": "any s"},
        shapes=[{"reference": "[ſs]", "hypothesis": "[fs]"}],
        examples={"positive": [["ainſi", "ainfi"]], "negative": [["a", "b"]]},
    )
    with pytest.raises(ErrorTypeError, match="'long_s'.*positif"):
        _parse(greedy, _rule())


def test_reserved_or_duplicated_ids_and_missing_labels_are_refused() -> None:
    with pytest.raises(ErrorTypeError):
        _parse(_rule(id=OTHER))
    with pytest.raises(ErrorTypeError, match="double"):
        _parse(_rule(), _rule())
    with pytest.raises(ErrorTypeError):
        _parse(_rule(labels={"fr": "s long"}))


def test_an_occurrence_no_rule_knows_is_other() -> None:
    types = load_error_types()
    (o,) = occurrences("le 12 mai", "le ab mai")
    assert _classify(o) == "digit_letter"
    (o,) = occurrences("le 2e, mai", "le 2° mai")
    assert _classify(o) == OTHER
    assert types.nature(OTHER) == "error"


@pytest.mark.parametrize(
    ("reference", "hypothesis", "expected", "nature"),
    [
        # Le même signe écrit autrement : une convention, pas une lecture fausse.
        ("Paris - Lyon", "Paris — Lyon", "dash", "convention"),
        ("habile? dit", "habile ? dit", "punctuation_space", "convention"),
        ("exem- ple", "exemple", "line_end_hyphen", "convention"),
        ("le 3e prix", "le 3° prix", "superscript", "convention"),
        # Des lectures fausses.
        ("les renseignements", "les renseignemens", "old_spelling", "error"),
        ("le jour mais", "le jour mois", "letter", "error"),
        ("cette ville", "cetteville", "word_boundary", "error"),
        ("en 1843", "en 1848", "digit", "error"),
        ("la dépêche", "la dépeche", "diacritic", "error"),
        ("le Roi", "le roi", "case", "error"),
        ("dans la ville", "dans ville", "words_lost", "error"),
        # La VT dit elle-même qu'elle n'a pas su lire.
        ("Val�chie", "Valachie", "unreadable_truth", "truth"),
    ],
)
def test_a_convention_is_told_from_a_reading_error(
    reference: str, hypothesis: str, expected: str, nature: str
) -> None:
    types = load_error_types()
    (o,) = occurrences(reference, hypothesis)
    assert _classify(o) == expected
    assert types.nature(expected) == nature
    assert expected in types.of_nature(nature)  # type: ignore[arg-type]


def test_a_rule_says_its_nature_and_at_least_one_shape() -> None:
    rule = _rule()
    del rule["nature"]
    with pytest.raises(ErrorTypeError, match="nature"):
        _parse(rule)
    with pytest.raises(ErrorTypeError, match="equal_ignoring"):
        _parse(_rule(shapes=[{"before": "a"}]))


def test_the_index_types_each_occurrence_and_states_the_unclassified_share(
    tmp_path: Path,
) -> None:
    registry = ModuleRegistry()
    register_default_modules(registry)
    spec = demo_run_spec(write_demo_corpus(tmp_path))
    dump_run_result(
        run(
            spec,
            registry=registry,
            code_version="t",
            paths_root=tmp_path,
            resume_store=ResumeStore(tmp_path / "cache"),
        ),
        tmp_path / "demo.json",
    )
    build_error_index(
        tmp_path / "demo.json",
        spec,
        resume_dir=tmp_path / "cache",
        registry=registry,
        code_version="t",
        paths_root=tmp_path,
    )
    result = tmp_path / "demo.json"
    groups = group_occurrences(result, OccurrenceQuery(view="texte"), "type")
    counts = {g.key["error_type"]: g.occurrences for g in groups.rows}
    assert sum(counts.values()) == groups.share.occurrences
    assert counts.get(OTHER, 0) == groups.share.unclassified
    # Les cas réels de la démo : « ss » lu « ſſ », un u lu v, des accents
    # perdus (« Imprimé à » lu « Imprime a »).
    assert counts == {"long_s": 1, "u_v": 2, "diacritic": 2}, counts
    assert groups.share.unclassified == 0

    long_s = search_occurrences(
        result, OccurrenceQuery(view="texte", error_types=("long_s",), limit=500)
    )
    assert long_s.total == counts["long_s"]
    assert all("ſ" in r.reference + r.hypothesis for r in long_s.rows)
    # La part non classée ne dépend pas du type demandé.
    assert long_s.share == groups.share

    # La page Erreurs dit la part non classée au-dessus de toute liste.
    from fastapi.testclient import TestClient

    from cinoc.interfaces.web.app import create_app

    client = TestClient(
        create_app(reports_dir=tmp_path, data_dir=tmp_path / "data", rate_limit=1000)
    )
    html = client.get("/reports/demo/errors?group_by=type&view=texte").text
    assert "Non classées (autre) : 0 sur 5 (0,0 %)" in html
    assert "s long (ſ) lu f ou s" in html
