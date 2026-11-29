"""D18 du pilote (D-281), fermé en S22 (D-294) : un modèle Ollama est tracé par
le **digest** de ses poids, pas par son tag.

Un tag se réaffecte (``ollama pull qwen…:3b`` après une mise à jour amont) : le
même nom désigne alors d'autres poids. Le digest lu dans ``/api/tags`` entre au
manifeste (``system_binaries_lock``) et dans la **définition calculée** de
l'étape (``identity_facts``, K4) — la clé ne le contient plus : un record
produit sous un autre digest est **refusé à la validation**, ré-exécuté et
remplacé, pas relu comme si c'était le même modèle.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from cinoc.adapters.llm.ollama import OllamaAdapter
from cinoc.app.run_manifest import module_identities
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec
from cinoc.pipeline.environment import IdentityProbe
from cinoc.pipeline.fingerprint import StepDefinition, lookup_key

_TAGS = json.loads(
    (
        Path(__file__).resolve().parents[1]
        / "fixtures"
        / "cassettes"
        / "models"
        / "ollama.json"
    ).read_text("utf-8")
)["responses"]["tags"]
_DIGEST = _TAGS["models"][0]["digest"]
_REAL_CLIENT = httpx.Client


def _serve(monkeypatch: pytest.MonkeyPatch, tags: dict[str, Any]) -> None:
    real = _REAL_CLIENT

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags", request.url
        return httpx.Response(200, json=tags)

    monkeypatch.setattr(
        httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )


def test_the_digest_of_the_served_tag_is_recorded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _serve(monkeypatch, _TAGS)
    adapter = OllamaAdapter(label="o", model="qwen-test:3b")
    assert adapter.identity_facts() == {"ollama:qwen-test:3b": _DIGEST}


def test_a_name_without_tag_is_traced_as_latest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _serve(monkeypatch, _TAGS)
    facts = OllamaAdapter(label="o", model="texte-test").identity_facts()
    assert list(facts) == ["ollama:texte-test:latest"]


def test_an_absent_model_or_a_silent_server_records_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _serve(monkeypatch, _TAGS)
    assert OllamaAdapter(label="o", model="absent:1b").identity_facts() == {}
    real = _REAL_CLIENT

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refusé", request=request)

    monkeypatch.setattr(
        httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(refuse), **kw)
    )
    assert OllamaAdapter(label="o", model="qwen-test:3b").identity_facts() == {}


def _key(tmp_path: Path) -> tuple[str, dict[str, str]]:
    """``(lookup_key, faits de la définition calculée)`` de l'unique étape."""
    image = tmp_path / "d.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n")
    step = PipelineStep(
        id="vlm",
        kind="transcription",
        adapter_name="ollama:o",
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.RAW_TEXT,),
    )
    pipeline = PipelineSpec(
        name="p", initial_inputs=(ArtifactType.IMAGE,), steps=(step,)
    )
    document = DocumentRef(id="d", image_uri=str(image))
    spec = RunSpec(
        corpus=CorpusSpec(name="c", documents=(document,)),
        pipelines=(pipeline,),
        evaluation=EvaluationSpec(
            views=(
                EvaluationView(
                    name="t", candidate_types=(ArtifactType.RAW_TEXT,), metric_names=()
                ),
            )
        ),
        adapter_kwargs={
            "ollama:o": {"label": "o", "model": "qwen-test:3b", "role": "zero_shot"}
        },
    )
    modules = {
        "ollama:o": OllamaAdapter(label="o", model="qwen-test:3b", role="zero_shot")
    }
    identity = module_identities(spec, modules, probe=IdentityProbe())["ollama:o"]
    key = lookup_key(
        StepDefinition.of(step, identity),
        pipeline_name=pipeline.name,
        document_id=document.id,
        consumed=[("image", "0" * 64)],
        unit_inputs=[],
        repetition_id=0,
    )
    return key, dict(identity.computed.facts)


def test_another_digest_under_the_same_tag_changes_the_definition_not_the_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _serve(monkeypatch, _TAGS)
    key, facts = _key(tmp_path)
    assert _key(tmp_path) == (key, facts)  # déterministe
    repulled = json.loads(json.dumps(_TAGS))
    repulled["models"][0]["digest"] = "f" * 64
    _serve(monkeypatch, repulled)
    other_key, other_facts = _key(tmp_path)
    # K4 : le digest est dans la partie calculée de la définition (validée avant
    # une relecture), pas dans la clé de recherche.
    assert other_key == key
    assert other_facts != facts
