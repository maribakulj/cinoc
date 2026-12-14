"""Ce que l'installation sait faire, en données (I1, D-424)."""

from __future__ import annotations

import pytest

from cinoc.app import install_catalog
from cinoc.app.engines import EngineStatus

_TIERS = (EngineStatus(kind="mon_ocr", label="pkg", available=True, detail="prêt"),)


def test_groups_follow_the_order_cinoc_list_prints() -> None:
    groups = install_catalog.status_groups()
    assert [g.group for g in groups][:3] == ["engines", "segmenters", "processing"]
    assert {b.kind for b in groups[2].bricks} == {
        "preprocess",
        "structured_correction",
        "ner",
    }


def test_third_party_modules_are_said_unless_public(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        install_catalog,
        "third_party_statuses",
        lambda *, enabled: _TIERS if enabled else (),
    )
    assert install_catalog.status_groups()[-1].bricks == _TIERS
    assert "third_party" not in {
        g.group for g in install_catalog.status_groups(public_mode=True)
    }


def test_recipes_carry_the_availability_of_each_brick() -> None:
    catalog = install_catalog.recipes("fr")
    assert catalog, "aucune recette livrée"
    for recipe in catalog:
        for step in recipe["steps"]:  # type: ignore[attr-defined]
            for brick in step["bricks"]:
                assert "available" in brick
