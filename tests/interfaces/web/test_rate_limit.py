"""Ce qu'une page charge d'elle-même ne prend pas la place des requêtes d'un
visiteur, et reste borné (D-420)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from cinoc.interfaces.web.app import create_app


def test_the_images_of_a_page_have_their_own_larger_limit(tmp_path: Path) -> None:
    client = TestClient(
        create_app(reports_dir=tmp_path, data_dir=tmp_path / "data", rate_limit=3)
    )
    line = "/api/reports/r/line/p1?view=texte&pipeline=a&line=1"
    codes = [client.get(line).status_code for _ in range(31)]
    assert codes == [404] * 30 + [429]  # dix fois la limite, pas sans limite
    codes = [client.get("/api/reports/absent/query").status_code for _ in range(4)]
    assert codes[:3] != [429] * 3 and codes[3] == 429
