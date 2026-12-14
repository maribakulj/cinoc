"""Les outils de catalogue du serveur MCP (couche 8) : ce que l'installation sait
faire — moteurs, segmenteurs et briques avec la raison d'une indisponibilité,
recettes, profils de normalisation et leur effet sur un texte (I1, D-424).

Un agent qui ne sait pas ce qu'il pourrait essayer ne peut proposer aucune
expérience. Chaque outil transporte une fonction ``app`` que ``cinoc list``
appelle déjà (``install_catalog``, ``normalization_preview``) ; aucun ne lance
un moteur ni ne joint le réseau (les sondes ne regardent qu'un binaire, un SDK
non importé ou une clé). En mode public, les modules tiers ne sont pas dits.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from cinoc.app.engines import normalization_profiles
from cinoc.app.install_catalog import recipes, status_groups
from cinoc.app.normalization_preview import preview_normalization

if TYPE_CHECKING:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP

#: Les outils de catalogue, déclarés au garde-fou de parité (table ``MCP``).
CATALOG_TOOLS: tuple[str, ...] = (
    "engines_list",
    "recipes_list",
    "profiles_list",
    "profile_preview",
)


def register_catalog(server: FastMCP, *, public_mode: bool) -> None:
    """Pose les outils de catalogue sur ``server``."""

    @server.tool()
    def engines_list() -> list[dict[str, Any]]:
        """Les briques de cette installation par groupe (moteurs, segmenteurs,
        pré- et post-traitement, modules tiers) : chacune ``available`` ou non,
        et ``detail`` dit ce qui lui manque (extra, binaire, clé)."""
        groups = status_groups(public_mode=public_mode)
        return [group.model_dump(mode="json") for group in groups]

    @server.tool()
    def recipes_list(lang: Literal["fr", "en"] = "fr") -> list[dict[str, object]]:
        """Les recettes livrées : intention, forme, et pour chaque étape la
        brique par défaut et celles qu'on peut lui substituer, avec leur
        disponibilité et leurs réglages déclarés."""
        return recipes(lang, public_mode=public_mode)

    @server.tool()
    def profiles_list() -> list[str]:
        """Les profils de normalisation : chacun dit ce qu'une vue tolère
        (ſ, ligatures, apostrophes…) avant de compter une erreur."""
        return list(normalization_profiles())

    @server.tool()
    def profile_preview(text: str, profile: str) -> dict[str, str]:
        """Ce que ``profile`` fait de ``text`` : la forme sous laquelle une vue
        de ce profil le compare. Rien n'est enregistré."""
        return {
            "profile": profile,
            "before": text,
            "after": preview_normalization(text, profile=profile),
        }


__all__ = ["CATALOG_TOOLS", "register_catalog"]
