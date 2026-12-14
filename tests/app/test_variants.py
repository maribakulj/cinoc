"""I8 (D-431) : les variantes d'une spec, déclarées par une personne dans
``<spec>.variants.yaml`` — un agent ou une ligne de commande ne choisit qu'à
l'intérieur de cette liste blanche (H2), validée contre les ``PARAMS`` des briques."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.variants import (
    VariantError,
    apply_variant,
    describe_settings,
    load_variants,
    parse_assignments,
    variants_path_for,
)
from cinoc.domain.run_spec import RunSpec


def _step(step_id: str, adapter: str) -> dict[str, object]:
    return {
        "id": step_id,
        "kind": "ocr",
        "adapter_name": adapter,
        "input_types": ["image"],
        "output_types": ["raw_text"],
    }


SPEC = {
    "corpus": {"name": "c", "documents": [{"id": "d", "image_uri": "d.png"}]},
    "pipelines": [
        {"name": "tess", "initial_inputs": ["image"],
         "steps": [_step("ocr", "tesseract:t")]},
        {"name": "pre", "initial_inputs": ["image"],
         "steps": [_step("ocr", "precomputed:p")]},
    ],  # fmt: skip
    "evaluation": {
        "views": [
            {"name": "t", "candidate_types": ["raw_text"], "metric_names": ["cer"]}
        ]
    },
    "adapter_kwargs": {
        "tesseract:t": {"label": "t", "psm": 6},
        "precomputed:p": {"source_label": "p"},
    },
    "run_id": "base",
}


@pytest.fixture
def registry() -> ModuleRegistry:
    registry = ModuleRegistry()
    register_default_modules(registry)
    return registry


def _spec(**changes: object) -> RunSpec:
    return RunSpec.model_validate({**SPEC, **changes})


def _variants(tmp_path: Path, declared: object) -> Path:
    path = tmp_path / "bench.variants.yaml"
    path.write_text(yaml.safe_dump(declared, allow_unicode=True), encoding="utf-8")
    return path


def test_the_variants_file_sits_beside_its_spec(tmp_path: Path) -> None:
    assert variants_path_for(tmp_path / "bench.yaml") == tmp_path / (
        "bench.variants.yaml"
    )
    assert variants_path_for(tmp_path / "bench.yml") == tmp_path / (
        "bench.variants.yaml"
    )


def test_a_declared_variant_changes_only_its_step(
    tmp_path: Path, registry: ModuleRegistry
) -> None:
    variants = load_variants(
        _variants(
            tmp_path,
            {"tess.ocr.psm": [3, 6, 11], "tess.ocr.dpi": {"min": 150, "max": 600}},
        ),
        _spec(),
        registry,
    )
    assert variants.keys() == ("tess.ocr.dpi", "tess.ocr.psm")
    varied = apply_variant(_spec(), variants, {"tess.ocr.psm": 11, "tess.ocr.dpi": 300})
    assert varied.adapter_kwargs["tesseract:t"] == {
        "label": "t", "psm": 11, "dpi": 300,
    }  # fmt: skip
    assert varied.adapter_kwargs["precomputed:p"] == {"source_label": "p"}
    # Le nom du run porte un condensé des réglages : deux variantes, deux noms ;
    # la même variante, le même nom.
    other = apply_variant(_spec(), variants, {"tess.ocr.psm": 3})
    again = apply_variant(_spec(), variants, {"tess.ocr.dpi": 300, "tess.ocr.psm": 11})
    assert varied.run_id is not None and varied.run_id.startswith("base-v")
    assert varied.run_id != other.run_id and varied.run_id == again.run_id
    assert describe_settings({"tess.ocr.psm": 11, "tess.ocr.dpi": 300}) == (
        "tess.ocr.dpi=300, tess.ocr.psm=11"
    )
    assert apply_variant(_spec(), variants, {}) == _spec()


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ({"tess.ocr.oem": 1}, r"tess\.ocr\.oem.*hors de la liste.*tess\.ocr\.psm"),
        ({"tess.ocr.psm": 4}, r"4.*hors des valeurs déclarées.*3, 6, 11"),
        ({"tess.ocr.psm": True}, r"int attendu, reçu True"),
        ({"tess.ocr.dpi": 100}, r"100.*hors des bornes \[150, 600\]"),
        ({"tess.ocr.dpi": 300.5}, r"int attendu, reçu 300\.5"),
    ],
)
def test_a_setting_outside_the_list_is_refused_by_name(
    tmp_path: Path,
    registry: ModuleRegistry,
    settings: dict[str, object],
    message: str,
) -> None:
    variants = load_variants(
        _variants(
            tmp_path,
            {"tess.ocr.psm": [3, 6, 11], "tess.ocr.dpi": {"min": 150, "max": 600}},
        ),
        _spec(),
        registry,
    )
    with pytest.raises(VariantError, match=message):
        apply_variant(_spec(), variants, settings)


@pytest.mark.parametrize(
    ("declared", "message"),
    [
        ({"tess.ocr.psmm": [3]}, r"réglage inconnu 'psmm'.*'psm'"),
        ({"tess.seg.psm": [3]}, r"étape 'seg' absente du pipeline 'tess'"),
        ({"autre.ocr.psm": [3]}, r"pipeline 'autre' absent"),
        ({"psm": [3]}, r"pipeline\.étape\.réglage"),
        ({"tess.ocr.psm": [3, 14]}, r"14 > 13"),
        ({"tess.ocr.psm": []}, r"au moins une valeur"),
        ({"tess.ocr.dpi": {"min": 600, "max": 150}}, r"min > max"),
        ({"tess.ocr.dpi": {"min": 10, "max": 600}}, r"10 < 70"),
        ({"tess.ocr.lang": {"min": 1, "max": 2}}, r"bornes.*str"),
        ({"tess.ocr.psm": "3"}, r"une liste de valeurs ou des bornes"),
    ],
)
def test_a_bad_variants_file_is_refused_by_name(
    tmp_path: Path, registry: ModuleRegistry, declared: object, message: str
) -> None:
    with pytest.raises(VariantError, match=message):
        load_variants(_variants(tmp_path, declared), _spec(), registry)


def test_a_setting_shared_with_another_step_is_refused(
    tmp_path: Path, registry: ModuleRegistry
) -> None:
    """Les réglages d'une brique valent pour chaque étape qui l'emploie : faire
    varier une étape en ferait varier une autre, en silence."""
    shared = {
        **SPEC,
        "pipelines": [
            {"name": "a", "initial_inputs": ["image"],
             "steps": [_step("ocr", "tesseract:t")]},
            {"name": "b", "initial_inputs": ["image"],
             "steps": [_step("ocr", "tesseract:t")]},
        ],  # fmt: skip
        "adapter_kwargs": {"tesseract:t": {"label": "t"}},
    }
    with pytest.raises(VariantError, match=r"aussi l'étape 'ocr' du pipeline 'b'"):
        load_variants(
            _variants(tmp_path, {"a.ocr.psm": [3]}),
            RunSpec.model_validate(shared),
            registry,
        )


def test_a_command_line_assignment_reads_like_yaml() -> None:
    assert parse_assignments(["tess.ocr.psm=11", "tess.ocr.lang=fra+lat"]) == {
        "tess.ocr.psm": 11,
        "tess.ocr.lang": "fra+lat",
    }
    with pytest.raises(VariantError, match="clé=valeur"):
        parse_assignments(["tess.ocr.psm"])
    with pytest.raises(VariantError, match="deux fois"):
        parse_assignments(["tess.ocr.psm=3", "tess.ocr.psm=6"])
    with pytest.raises(VariantError, match="valeur simple"):
        parse_assignments(["tess.ocr.psm=[3, 6]"])


def test_a_secret_never_varies(tmp_path: Path, registry: ModuleRegistry) -> None:
    """Un réglage secret irait au nom du run et au journal : il ne varie pas."""
    step = {**_step("seg", "remote_segmenter:r"), "output_types": ["layout"]}
    spec = RunSpec.model_validate(
        {
            **SPEC,
            "pipelines": [
                {"name": "seg", "initial_inputs": ["image"], "steps": [step]}
            ],
            "evaluation": {
                "views": [
                    {"name": "l", "candidate_types": ["layout"],
                     "metric_names": ["region_detection"]}
                ]
            },  # fmt: skip
            "adapter_kwargs": {"remote_segmenter:r": {"endpoint": "http://x"}},
        }
    )
    with pytest.raises(VariantError, match="secret"):
        load_variants(_variants(tmp_path, {"seg.seg.token": ["a"]}), spec, registry)
    allowed = load_variants(
        _variants(tmp_path, {"seg.seg.min_score": {"min": 0.2, "max": 0.8}}),
        spec,
        registry,
    )
    varied = apply_variant(spec, allowed, {"seg.seg.min_score": 0.3})
    assert varied.adapter_kwargs["remote_segmenter:r"]["min_score"] == 0.3
