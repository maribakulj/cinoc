"""Ce que l'installation sait faire, en données (couche 6) — la capacité que
``cinoc list`` imprime et que l'agent lit par MCP (I1, D-424).

Les sondes vivent déjà ici (``engines``, ``recipe_catalog``) ; ce module les
**regroupe** une fois, dans l'ordre et sous les catégories que montre
``cinoc list engines`` : moteurs, segmenteurs, briques de pré- et
post-traitement, modules tiers. La CLI rend ces groupes en texte, le serveur MCP
en JSON : aucun des deux transports ne compose la liste lui-même.

Rien n'est lancé, rien ne joint le réseau : les sondes sont celles de
``engines`` (binaire, SDK sans import, clé). Les modules tiers ne sont jamais
dits en mode public, comme sur le web (fail-closed).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from cinoc.app.engines import (
    EngineStatus,
    correction_status,
    engine_statuses,
    ner_status,
    preprocess_status,
    segmenter_statuses,
    third_party_statuses,
)
from cinoc.app.recipe_catalog import recipe_catalog

StatusGroupName = Literal["engines", "segmenters", "processing", "third_party"]


class StatusGroup(BaseModel):
    """Une catégorie de briques et l'état de chacune (disponible, et sinon
    pourquoi)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    group: StatusGroupName
    bricks: tuple[EngineStatus, ...]


def status_groups(*, public_mode: bool = False) -> tuple[StatusGroup, ...]:
    """Les briques de l'installation par catégorie ; un groupe tiers vide (ou
    le mode public) n'est pas rendu."""
    groups = [
        StatusGroup(group="engines", bricks=engine_statuses()),
        StatusGroup(group="segmenters", bricks=segmenter_statuses()),
        StatusGroup(
            group="processing",
            bricks=(preprocess_status(), correction_status(), ner_status()),
        ),
    ]
    tiers = third_party_statuses(enabled=not public_mode)
    if tiers:
        groups.append(StatusGroup(group="third_party", bricks=tiers))
    return tuple(groups)


def recipes(lang: str = "fr", *, public_mode: bool = False) -> list[dict[str, object]]:
    """Le catalogue des recettes avec la disponibilité de chaque brique — celui
    de ``GET /api/recipes``, avec les mêmes sondes."""
    return recipe_catalog(
        lang,
        statuses=engine_statuses() + segmenter_statuses(),
        public_mode=public_mode,
    )


__all__ = ["StatusGroup", "StatusGroupName", "recipes", "status_groups"]
