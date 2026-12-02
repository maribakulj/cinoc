"""Suites de la tranche 3 (``CONTRATS.md``, « Après l'implémentation ») : l'économie
publie l'engagé et l'historique sans les additionner, l'environnement d'un record
est un blob adressé par contenu, un cache de la tranche 2 est refusé par son
marqueur, relire une archive ne construit aucun module, et la définition calculée
ne dépend pas de la présence d'un cache.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from cinoc.app import run
from cinoc.app.modules.registry import ModuleRegistry
from cinoc.app.resume import CacheFormatError, ResumeStore
from cinoc.domain.run_spec import RunSpec
from cinoc.domain.usage import ResourceUsage
from cinoc.evaluation.analysis import EconomicsPayload
from cinoc.evaluation.result import RunResult
from cinoc.pipeline.closure import SourceProbe
from cinoc.pipeline.types import StepOutput
from tests.app.test_resumed_units import _DOCS, _Ocr, _registry, _spec


def _named(spec: RunSpec, run_id: str) -> RunSpec:
    return spec.model_copy(update={"run_id": run_id})


def _go(spec: RunSpec, store: ResumeStore, mode: str) -> RunResult:
    return run(
        spec,
        registry=_registry(),
        code_version="t",
        resume_store=store,
        max_workers=1,
        mode=mode,  # type: ignore[arg-type]
    )


def _row(result: RunResult):  # type: ignore[no-untyped-def]
    (economics,) = [
        a.payload for a in result.analyses if isinstance(a.payload, EconomicsPayload)
    ]
    (row,) = economics.pipelines
    return row


class _PaidOcr(_Ocr):
    """Le module factice **déclare** une consommation en jetons : l'horloge de Windows
    (~15 ms) rend nulle la durée d'une étape factice, jamais ce que le module dit."""

    def execute(self, inputs, params, context, control):  # type: ignore[no-untyped-def]  # noqa: ANN001
        output = super().execute(inputs, params, context, control)
        return StepOutput(
            artifacts=output.artifacts, usage=ResourceUsage(tokens_in=100)
        )


def _paid_registry() -> ModuleRegistry:
    registry = ModuleRegistry()
    registry.register_builder("fakeocr", lambda _kwargs: _PaidOcr())
    return registry


def _go_paid(spec: RunSpec, store: ResumeStore, mode: str) -> RunResult:
    return run(
        spec,
        registry=_paid_registry(),
        code_version="t",
        resume_store=store,
        max_workers=1,
        mode=mode,  # type: ignore[arg-type]
    )


def test_the_economics_never_sums_engaged_and_historical(tmp_path: Path) -> None:
    store = ResumeStore(tmp_path / "cache")
    _go_paid(_named(_spec(tmp_path / "c", ("p1",)), "R1"), store, "fresh")
    second = _go_paid(_named(_spec(tmp_path / "c", _DOCS), "R2"), store, "resume")
    row = _row(second)
    lines = {u.document_id: u for u in second.usage}
    # Engagé : ce que R2 a exécuté (p2) ; historique : ce que R1 avait produit (p1).
    assert row.n_documents == 2 and row.n_resumed == 1
    assert row.duration_seconds == lines["p2"].usage.duration_seconds
    (origin,) = row.historical
    assert origin.produced_in == ("R1", 0) and origin.n_documents == 1
    # Chaque grandeur n'a que sa part : 100 jetons engagés (p2), 100 historiques
    # (p1) — jamais 200.
    assert row.tokens_in == 100 and lines["p2"].usage.tokens_in == 100
    assert origin.tokens_in == 100
    assert row.pages_per_hour_effective is None  # une unité relue : non ventilable


def test_a_run_that_only_rereads_engages_nothing(tmp_path: Path) -> None:
    store = ResumeStore(tmp_path / "cache")
    _go_paid(_named(_spec(tmp_path / "c", _DOCS), "R1"), store, "fresh")
    third = _go_paid(_named(_spec(tmp_path / "c", _DOCS), "R3"), store, "rescore")
    row = _row(third)
    assert row.duration_seconds == 0.0 and row.cost_eur == 0.0
    assert row.tokens_in is None and row.pages_per_hour is None
    (origin,) = row.historical
    assert origin.produced_in == ("R1", 0) and origin.n_documents == 2
    assert origin.tokens_in == 200


def test_a_record_cites_its_environment_by_hash(tmp_path: Path) -> None:
    store = ResumeStore(tmp_path / "cache")
    result = _go(_named(_spec(tmp_path / "c", _DOCS), "R1"), store, "fresh")
    cache = store.base_dir
    blobs = {p.name: p for p in (cache / "environments").iterdir()}
    keys = [s.lookup_key for u in result.usage for s in u.steps if s.lookup_key]
    assert len(keys) == 2
    cited = set()
    for key in keys:
        stored = json.loads((cache / "records" / f"{key}.json").read_text("utf-8"))
        assert set(stored["environment"]) == {"sha256"}
        digest = stored["environment"]["sha256"]
        payload = blobs[f"{digest}.json"].read_bytes()
        assert hashlib.sha256(payload).hexdigest() == digest
        cited.add(digest)
    # Le blob de l'union des environnements du run s'ajoute à ceux des étapes.
    union = result.manifest.environment_sha256
    assert union is not None and f"{union}.json" in blobs
    assert cited | {union} == {name.removesuffix(".json") for name in blobs}
    # La validation lit ce blob : le record se relit avec son environnement.
    record = store.lookup(keys[0])
    assert record is not None and record.environment.python


def test_the_same_environment_is_stored_once(tmp_path: Path) -> None:
    store = ResumeStore(tmp_path / "cache")
    result = _go(_named(_spec(tmp_path / "c", ("p1",)), "R1"), store, "fresh")
    (key,) = [s.lookup_key for u in result.usage for s in u.steps if s.lookup_key]
    record = store.lookup(key)
    assert record is not None
    before = sorted((store.base_dir / "environments").iterdir())
    store.commit(record.model_copy(update={"lookup_key": "f" * 64}))
    assert sorted((store.base_dir / "environments").iterdir()) == before
    assert len(list((store.base_dir / "records").iterdir())) == 2


def test_an_altered_environment_blob_makes_the_record_unreadable(
    tmp_path: Path,
) -> None:
    store = ResumeStore(tmp_path / "cache")
    result = _go(_named(_spec(tmp_path / "c", ("p1",)), "R1"), store, "fresh")
    (key,) = [s.lookup_key for u in result.usage for s in u.steps if s.lookup_key]
    for blob in (store.base_dir / "environments").iterdir():
        blob.write_bytes(blob.read_bytes() + b" ")
    assert ResumeStore(store.base_dir).lookup(key) is None


def test_a_tranche_2_cache_is_refused_by_its_marker(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "cache.json").write_text('{"format": 4}', encoding="utf-8")
    with pytest.raises(CacheFormatError, match="format 4"):
        ResumeStore(cache)


class _Exploding(ModuleRegistry):
    def build(self, name: str, kwargs):  # type: ignore[no-untyped-def]  # noqa: ANN001
        raise AssertionError(f"module {name!r} construit pour relire une archive")


def test_rereading_an_archive_builds_no_module(tmp_path: Path) -> None:
    spec = _spec(tmp_path / "c", _DOCS)
    store = ResumeStore(tmp_path / "cache")
    first = _go(_named(spec, "R1"), store, "fresh")
    archived = {
        (u.pipeline, u.document_id): tuple(
            record
            for step in u.steps
            if (record := store.lookup(step.lookup_key or "")) is not None
        )
        for u in first.usage
    }
    reread = run(
        _named(spec, "R2"),
        code_version="t",
        mode="rescore",
        archived=archived,
        derived_from="a" * 64,
    )
    assert [d.scores for d in reread.documents] == [d.scores for d in first.documents]
    assert reread.manifest.module_versions == first.manifest.module_versions
    assert reread.manifest.adapter_kwargs == first.manifest.adapter_kwargs
    with pytest.raises(AssertionError, match="construit"):
        run(_named(spec, "R3"), registry=_Exploding(), code_version="t")


def test_the_computed_definition_does_not_depend_on_a_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    original = SourceProbe.closure

    def spy(self, module_name, dynamic=()):  # type: ignore[no-untyped-def]  # noqa: ANN001
        seen.append(module_name)
        return original(self, module_name, dynamic)

    monkeypatch.setattr(SourceProbe, "closure", spy)
    run(
        _spec(tmp_path / "c", ("p1",)),
        registry=_registry(),
        code_version="t",
        max_workers=1,
    )
    assert _Ocr.__module__ in seen




def test_seal_refuses_a_cache_rewritten_by_another_run(tmp_path: Path) -> None:
    """V5 : R2, de contenu **identique**, réécrit les records de R1 sous les mêmes
    clés ; seul ``produced_in`` change (hors ``record_sha256``, pour le
    déterminisme). Une archive attribue la production et les coûts historiques au run
    qu'elle contient : ``seal(R1)`` est refusé ; sans réécriture, il est accepté."""
    from cinoc.app.archive import Archive
    from cinoc.domain.errors import CinocError

    spec = _spec(tmp_path / "c", ("p1",))
    store = ResumeStore(tmp_path / "cache")
    r1 = _go(_named(spec, "R1"), store, "fresh")
    sealed = Archive.seal(
        cache=store, spec=_named(spec, "R1"), result=r1, destination=tmp_path / "ok"
    )
    assert sealed.run_result.manifest.run_id == "R1"
    _go(_named(spec, "R2"), store, "fresh")
    with pytest.raises(CinocError, match="scellez depuis le cache de ce run"):
        Archive.seal(
            cache=store,
            spec=_named(spec, "R1"),
            result=r1,
            destination=tmp_path / "refuse",
        )
    assert not (tmp_path / "refuse").exists()
