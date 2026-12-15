"""Les zones exclues d'une VT font partie de l'expérience (D-404, F4).

Le fichier ``GroundTruthRef.exclusions`` change les mesures de structure : il est
donc haché avec la VT, entre dans l'identité du corpus et dans celle de chaque
observation qu'il touche, et il est copié dans l'archive — rejouable sans le
fichier d'origine. Sans zones, rien ne change : ni identité, ni sérialisation.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cinoc.app import run
from cinoc.app.archive import Archive
from cinoc.app.archive_check import ArchiveError
from cinoc.app.corpus_hashes import CorpusHashError, hashed_corpus
from cinoc.app.resume import ResumeStore
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.identity import CorpusIdentity, ObservationId
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.result import RunResult
from tests.app.test_resumed_units import _DOCS, _registry, _spec

_ZONES = {
    "width": 1000,
    "height": 1500,
    "zones": [{"box": [0, 1000, 1000, 1500], "reason": "illustration"}],
}


#: Le run de ``test_resumed_units`` note du **texte** : des zones n'y sont pas
#: situables et un tel run est refusé (D-437). Le fichier reste déclaré, haché et
#: archivé — ce que ces tests vérifient —, sans zone à appliquer.
_TEXT_ZONES = {**_ZONES, "zones": []}


def _with_zones(
    spec: RunSpec, folder: Path, payload: object = _TEXT_ZONES
) -> RunSpec:
    documents = []
    for document in spec.corpus.documents:
        zones = folder / f"{document.id}.exclusions.json"
        zones.write_text(json.dumps(payload), encoding="utf-8")
        truths = tuple(
            t.model_copy(update={"exclusions": str(zones)})
            for t in document.ground_truths
        )
        documents.append(document.model_copy(update={"ground_truths": truths}))
    corpus = spec.corpus.model_copy(update={"documents": tuple(documents)})
    return spec.model_copy(update={"corpus": corpus})


def _corpus(tmp_path: Path, payload: object | None) -> CorpusSpec:
    tmp_path.mkdir(parents=True, exist_ok=True)
    image = tmp_path / "p.png"
    image.write_bytes(b"png")
    truth = tmp_path / "p.gt.txt"
    truth.write_text("texte", encoding="utf-8")
    zones = None
    if payload is not None:
        zones = tmp_path / "p.exclusions.json"
        zones.write_text(json.dumps(payload), encoding="utf-8")
    ref = GroundTruthRef(
        type=ArtifactType.RAW_TEXT,
        uri=str(truth),
        exclusions=None if zones is None else str(zones),
    )
    document = DocumentRef(id="p", image_uri=str(image), ground_truths=(ref,))
    corpus = CorpusSpec(name="c", documents=(document,))
    return hashed_corpus(corpus, {"p": str(image)}, read_declared=True)


def test_the_zones_are_hashed_with_their_truth(tmp_path: Path) -> None:
    (truth,) = _corpus(tmp_path, _ZONES).documents[0].ground_truths
    assert truth.exclusions_sha256 is not None
    (bare,) = _corpus(tmp_path / "b", None).documents[0].ground_truths
    assert bare.exclusions_sha256 is None
    assert "exclusions_sha256" not in bare.model_dump()


def test_zones_changed_since_their_declared_hash_are_refused(tmp_path: Path) -> None:
    corpus = _corpus(tmp_path, _ZONES)
    Path(corpus.documents[0].ground_truths[0].exclusions or "").write_text(
        "{}", encoding="utf-8"
    )
    with pytest.raises(CorpusHashError, match="zones exclues"):
        hashed_corpus(corpus, {"p": str(tmp_path / "p.png")}, read_declared=True)


def test_the_zones_enter_the_corpus_identity_only_when_declared(
    tmp_path: Path,
) -> None:
    with_zones = CorpusIdentity.of(_corpus(tmp_path / "a", _ZONES))
    other = dict(_ZONES, zones=[])
    with_other = CorpusIdentity.of(_corpus(tmp_path / "b", other))
    bare = _corpus(tmp_path / "c", None)
    assert with_zones != with_other
    assert with_zones != CorpusIdentity.of(bare)


def test_an_observation_on_other_zones_is_another_observation() -> None:
    base = {
        "output_sha256": "a" * 64,
        "truth_sha256": "b" * 64,
        "protocol": "p",
        "view": "v",
        "metric": "m",
    }
    plain = ObservationId.of(**base)
    assert ObservationId.of(**base, exclusions_sha256=None) == plain
    assert ObservationId.of(**base, exclusions_sha256="c" * 64) != plain
    assert ObservationId.of(**base, exclusions_sha256="c" * 64) != ObservationId.of(
        **base, exclusions_sha256="d" * 64
    )


def test_the_archive_carries_the_zones_and_replays_without_the_original(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "corpus"
    spec = _with_zones(_spec(folder, _DOCS), folder).model_copy(update={"run_id": "R1"})
    store = ResumeStore(tmp_path / "cache")
    result = run(
        spec,
        registry=_registry(),
        code_version="t",
        resume_store=store,
        mode="fresh",
        max_workers=1,
        paths_root=folder,
    )
    archive = Archive.seal(
        cache=store, spec=spec, result=result, destination=tmp_path / "archive"
    )
    for zones in folder.glob("*.exclusions.json"):
        zones.unlink()
    for document in archive.spec.corpus.documents:
        (truth,) = document.ground_truths
        assert truth.exclusions is not None
        assert Path(truth.exclusions).is_relative_to(tmp_path / "archive")
        assert json.loads(Path(truth.exclusions).read_text()) == _TEXT_ZONES
    # ``reproduce`` exige l'égalité stricte des mesures et des identités.
    reproduced = archive.reproduce()
    assert reproduced.manifest.corpus_identity == result.manifest.corpus_identity


@pytest.mark.parametrize("identified", [True, False])
def test_a_run_older_than_the_zones_identity_is_still_sealed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, identified: bool
) -> None:
    """D-420 : avant D-404, ni l'identité ni le manifeste ne portaient l'empreinte
    des zones. Le même run **qui la porte** reste refusé sans la bonne identité."""
    folder = tmp_path / "corpus"
    spec = _with_zones(_spec(folder, _DOCS), folder)
    store = ResumeStore(tmp_path / "cache")
    real = ObservationId.of.__func__  # type: ignore[attr-defined]
    with monkeypatch.context() as before:
        before.setattr(
            ObservationId,
            "of",
            classmethod(
                lambda cls, **kw: real(cls, **{**kw, "exclusions_sha256": None})
            ),
        )
        result = run(
            spec,
            registry=_registry(),
            code_version="t",
            resume_store=store,
            paths_root=folder,
        )
    if not identified:
        raw = result.model_dump(mode="json")
        for document in raw["manifest"]["corpus"]["documents"]:
            for truth in document["ground_truths"]:
                assert truth.pop("exclusions_sha256")
        result = RunResult.model_validate(raw)

    def seal() -> Archive:
        return Archive.seal(
            cache=store, spec=spec, result=result, destination=tmp_path / "archive"
        )

    if identified:
        with pytest.raises(ArchiveError, match="ObservationId"):
            seal()
    else:
        assert seal().run_result == result
