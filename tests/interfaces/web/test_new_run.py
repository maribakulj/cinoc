"""« Nouveau run » (D-442) : ce que la page demande passe par les fonctions de la
ligne de commande — le plan de ``--check``, la campagne de ``--qc-segmentation``,
``--repeat`` et ``--budget`` — et le plan montré est celui qui sera lancé.
"""

from __future__ import annotations

import io
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cinoc.app import engines
from cinoc.app.qc_recipe import (
    QC_UNITS,
    SegmentationCampaign,
    plan_qc_segmentation,
    qc_segmentation_entries,
)
from cinoc.app.recipes import RecipeError
from cinoc.app.variance import read_variance
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef
from cinoc.interfaces.web.app import create_app
from cinoc.interfaces.web.catalog import available_reports
from cinoc.interfaces.web.security.csrf import CSRF_HEADER

_CSRF = {CSRF_HEADER: "1"}
_PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
_ALTO = """<?xml version="1.0" encoding="UTF-8"?>
<alto xmlns="http://www.loc.gov/standards/alto/ns-v4#"><Layout>
<Page ID="P1" WIDTH="1000" HEIGHT="1500"><PrintSpace>
<TextBlock ID="TB1" HPOS="90" VPOS="90" WIDTH="820" HEIGHT="60">
<TextLine ID="TL1" HPOS="100" VPOS="100" WIDTH="800" HEIGHT="40">
<String CONTENT="vrai" HPOS="100" VPOS="100" WIDTH="800" HEIGHT="40"/>
</TextLine></TextBlock></PrintSpace></Page></Layout></alto>"""
_REPLAY = {"recipe": "ocr_simple", "choices": {"ocr": "precomputed"}}


def _client(tmp_path: Path, *, public_mode: bool = False) -> TestClient:
    return TestClient(
        create_app(
            reports_dir=tmp_path / "reports",
            data_dir=tmp_path / "data",
            rate_limit=1000,
            public_mode=public_mode,
        )
    )


def _deposit(client: TestClient, *, alto: bool = False) -> str:
    """Deux pages, leur texte et une lecture rejouée ; ``alto`` : l'ALTO d'origine et
    la mise en page de référence en plus."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for page in ("p1", "p2"):
            archive.writestr(f"{page}.png", _PNG)
            archive.writestr(f"{page}.gt.txt", "vrai")
            archive.writestr(f"{page}.ocr.txt", "vrni")
            if alto:
                archive.writestr(f"{page}.xml", _ALTO)
                archive.writestr(f"{page}.gt.xml", _ALTO)
    name = "avec-alto.zip" if alto else "simple.zip"
    reply = client.post(
        "/api/corpus",
        files={"file": (name, buffer.getvalue(), "application/zip")},
        headers=_CSRF,
    )
    assert reply.status_code == 201, reply.json()
    return str(reply.json()["corpus_id"])


def _everything_available(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("engine_statuses", "segmenter_statuses"):
        probe = getattr(engines, name)
        monkeypatch.setattr(
            f"cinoc.interfaces.web.app.{name}",
            lambda probe=probe: tuple(
                s.model_copy(update={"available": True}) for s in probe()
            ),
        )


def _finish(client: TestClient, job_id: str) -> dict[str, object]:
    limit = time.time() + 30
    while time.time() < limit:
        job: dict[str, object] = client.get(f"/api/runs/{job_id}").json()
        if job["state"] in {"done", "failed", "cancelled"}:
            return job
        time.sleep(0.02)
    raise AssertionError("job non terminé dans le délai")


def test_the_plan_counts_what_would_run_and_runs_nothing(tmp_path: Path) -> None:
    client = _client(tmp_path)
    request = {"corpus_id": _deposit(client), "entries": [_REPLAY], "repeat": 5}
    plan = client.post("/api/runs/plan", json=request, headers=_CSRF)
    assert plan.status_code == 200, plan.json()
    body = plan.json()
    assert (body["documents"], len(body["pipelines"]), body["units"]) == (2, 1, 10)
    assert body["estimate"]["billed_calls"] == 0 and body["refusal"] is None
    assert "aucune grappe" in body["independence"]
    assert available_reports(tmp_path / "reports") == []


def test_the_plan_refuses_what_the_launch_refuses(tmp_path: Path) -> None:
    client = _client(tmp_path)
    request = {
        "corpus_id": _deposit(client),
        "entries": [{"recipe": "ocr_simple", "choices": {"ocr": "cli_layout"}}],
    }
    replies = [
        client.post(url, json=request, headers=_CSRF)
        for url in ("/api/runs/plan", "/api/runs")
    ]
    assert replies[0].status_code == replies[1].status_code >= 400
    assert replies[0].json() == replies[1].json()


def test_a_cap_on_paid_calls_is_said_with_the_plan_and_stops_the_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le plan dit de combien le plafond serait dépassé ; le lancement, lui, refuse
    aussitôt — pas un job qui échoue une minute plus tard."""
    _everything_available(monkeypatch)
    client = _client(tmp_path)
    paid = {
        "recipe": "vlm_seul",
        "choices": {"vlm": "openai"},
        "params": {"vlm": {"model": "un-modele"}},
    }
    request = {"corpus_id": _deposit(client), "entries": [paid], "budget": 1}
    plan = client.post("/api/runs/plan", json=request, headers=_CSRF).json()
    assert plan["estimate"]["billed_calls"] == 2
    assert "budget de 1" in plan["refusal"]
    launch = client.post("/api/runs", json=request, headers=_CSRF)
    assert (launch.status_code, launch.json()["detail"]) == (422, plan["refusal"])


def test_a_named_run_keeps_its_name_and_replaces_nothing(tmp_path: Path) -> None:
    client = _client(tmp_path)
    request = {
        "corpus_id": _deposit(client),
        "entries": [_REPLAY],
        "name": "Été 1890, ../Le Temps",
    }
    names = []
    for _ in range(2):
        launched = client.post("/api/runs", json=request, headers=_CSRF).json()
        names.append(str(_finish(client, launched["job_id"])["report_name"]))
    assert len(set(names)) == 2
    assert all(name.startswith("Ete-1890-Le-Temps-") for name in names)


def test_a_repeated_run_shows_its_spread_and_lists_once(tmp_path: Path) -> None:
    client = _client(tmp_path)
    request = {"corpus_id": _deposit(client), "entries": [_REPLAY], "repeat": 3}
    launched = client.post("/api/runs", json=request, headers=_CSRF).json()
    job = _finish(client, launched["job_id"])
    assert job["state"] == "done", job.get("error")
    assert (job["done"], job["total"]) == (6, 6)
    name = str(job["report_name"])
    served = [r for r in (tmp_path / "data").rglob(f"{name}.json")]
    assert len(served) == 1
    spread = read_variance(served[0])
    assert spread is not None and spread.runs == 3
    # La fourchette est rangée à côté du résultat : elle n'est pas un run de plus.
    assert available_reports(served[0].parent) == [name]
    page = client.get(f"/reports/{name}/summary").text
    assert "Dispersion sur 3 passages" in page
    assert "25,00 % – 25,00 %" in page


@pytest.mark.parametrize("unit", sorted(QC_UNITS))
def test_the_campaign_of_the_page_is_the_one_of_the_command_line(unit: str) -> None:
    campaign = SegmentationCampaign(
        unit=unit,  # type: ignore[arg-type]
        choices={"seg": "tesseract_layout", "reco": "tesseract_layout"},
        params={"reco": {"lang": "fra"}},
    )
    asked = qc_segmentation_entries(
        unit=unit,
        bricks=("seg=tesseract_layout", "reco=tesseract_layout"),
        settings=("reco.lang=fra",),
    )
    corpus = CorpusSpec(name="c", documents=(DocumentRef(id="d", image_uri="d.png"),))
    assert plan_qc_segmentation(
        corpus, campaign.entries(), run_id="x"
    ) == plan_qc_segmentation(corpus, asked, run_id="x")


def test_the_campaign_refuses_a_step_it_does_not_have() -> None:
    with pytest.raises(RecipeError, match="étape inconnue ocr"):
        SegmentationCampaign(choices={"ocr": "tesseract"}).entries()


def test_the_page_plans_a_segmentation_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _everything_available(monkeypatch)
    client = _client(tmp_path)
    request = {
        "corpus_id": _deposit(client, alto=True),
        "segmentation": {"triage_threshold": 2, "triage_confidence": 0.95},
    }
    plan = client.post("/api/runs/plan", json=request, headers=_CSRF)
    assert plan.status_code == 200, plan.json()
    assert len(plan.json()["pipelines"]) == len(QC_UNITS["line"])
    half = {**request, "segmentation": {"triage_threshold": 2}}
    refused = client.post("/api/runs/plan", json=half, headers=_CSRF)
    assert refused.status_code == 422 and "ensemble" in refused.json()["detail"]
    both = {**request, "entries": [_REPLAY]}
    assert client.post("/api/runs/plan", json=both, headers=_CSRF).status_code == 422


def test_the_exported_campaign_names_its_secret_and_keeps_the_rest(
    tmp_path: Path,
) -> None:
    campaign = {
        "unit": "region",
        "choices": {"seg": "remote_segmenter"},
        "params": {"seg": {"endpoint": "http://localhost:1", "token": "chut"}},
    }
    reply = _client(tmp_path).post(
        "/api/runs/config", json={"segmentation": campaign}, headers=_CSRF
    )
    assert reply.status_code == 200 and "chut" not in reply.text
    out = reply.json()["config"]["segmentation"]
    assert out["withheld_secrets"] == ["seg.token"] and out["unit"] == "region"
    with pytest.raises(RecipeError, match="saisis-le"):
        plan_qc_segmentation(
            CorpusSpec(
                name="c", documents=(DocumentRef(id="d", image_uri="d.png"),)
            ),
            SegmentationCampaign.model_validate(out).entries(),
            run_id="x",
        )


def test_each_question_offers_the_corpora_that_can_answer_it(tmp_path: Path) -> None:
    client = _client(tmp_path)
    _deposit(client)
    _deposit(client, alto=True)
    page = client.get("/benchmark").text
    assert page.count('data-alto="1" data-layout="1"') == 1
    assert page.count('data-alto="0" data-layout="0"') == 1
    for question in ("compare", "segmentation", "alto"):
        assert f'data-question="{question}"' in page


def test_public_mode_asks_only_what_it_runs(tmp_path: Path) -> None:
    """Le socle public ne lit pas d'ALTO et lance un passage : la page n'offre ni les
    deux autres questions ni les répétitions, et la route refuse ces dernières."""
    client = _client(tmp_path, public_mode=True)
    page = client.get("/benchmark").text
    assert "data-question" not in page and 'id="repeat"' not in page
    request = {"corpus_id": _deposit(client), "entries": [_REPLAY], "repeat": 2}
    for url in ("/api/runs/plan", "/api/runs"):
        assert client.post(url, json=request, headers=_CSRF).status_code == 403
