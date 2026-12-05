"""Fichier de **zones exclues** d'une vérité terrain (QC segmentation, Q3b, D-322) —
couche 2.

Un format Cinoc, générique, en JSON : il ne dit rien de qui a produit la VT. Il
déclare, dans le **repère de la VT** (``width`` × ``height``), ce que son producteur
a laissé de côté — une zone non transcrite, une illustration, un ornement — ou la
page entière (``refused``) :

.. code-block:: json

    {"width": 2480, "height": 3508,
     "zones": [{"box": [0, 3100, 2480, 3508], "reason": "illustration"},
               {"polygon": [[10, 20], [400, 20], [400, 90]], "reason": "ornement"}]}

Une zone est une boîte ``[x0, y0, x1, y1]`` **ou** un polygone ; un polygone est
ramené à sa boîte englobante (limite assumée : une zone exclut au plus ce que sa
boîte couvre). ``reason`` est libre. Tout écart à cette forme est refusé
(:class:`ExclusionsError`) : un fichier mal lu exclurait en silence.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from cinoc.domain.errors import FormatError

#: Taille maximale lue : un fichier de zones tient en quelques kilo-octets.
_MAX_BYTES = 1_000_000


class ExclusionsError(FormatError):
    """Fichier de zones exclues illisible ou mal formé."""


class _Zone(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    box: tuple[int, int, int, int] | None = None
    polygon: tuple[tuple[int, int], ...] | None = None
    reason: str = Field(default="", max_length=256)

    @model_validator(mode="after")
    def _one_shape(self) -> _Zone:
        if (self.box is None) == (self.polygon is None):
            raise ValueError("une zone est une boîte « box » ou un « polygon ».")
        x0, y0, x1, y1 = self.bounds()
        if x1 <= x0 or y1 <= y0:
            raise ValueError(f"zone d'aire nulle : {[x0, y0, x1, y1]}.")
        return self

    def bounds(self) -> tuple[int, int, int, int]:
        if self.box is not None:
            return self.box
        points = self.polygon or ()
        if not points:
            return (0, 0, 0, 0)
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        return (min(xs), min(ys), max(xs), max(ys))


class ExclusionZones(BaseModel):
    """Les zones exclues d'une page de VT, dans son repère."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    width: int = Field(gt=0)
    height: int = Field(gt=0)
    #: La page entière est refusée : elle n'est pas mesurée (``gt_refused``).
    refused: bool = False
    zones: tuple[_Zone, ...] = ()

    def boxes(self) -> tuple[tuple[int, int, int, int], ...]:
        """Les boîtes des zones, ``(x0, y0, x1, y1)`` dans le repère de la VT."""
        return tuple(zone.bounds() for zone in self.zones)


def read_exclusions(path: str | Path) -> ExclusionZones:
    """Lit et valide un fichier de zones (voir le module)."""
    source = Path(path)
    try:
        if source.stat().st_size > _MAX_BYTES:
            raise ExclusionsError(f"{source.name} : fichier de zones trop gros.")
        payload = json.loads(source.read_bytes())
    except (OSError, ValueError) as exc:
        raise ExclusionsError(f"{source.name} : zones illisibles ({exc}).") from exc
    try:
        return ExclusionZones.model_validate(payload)
    except ValidationError as exc:
        detail = "; ".join(e["msg"] for e in exc.errors()[:3])
        raise ExclusionsError(f"{source.name} : zones mal formées ({detail}).") from exc


__all__ = ["ExclusionZones", "ExclusionsError", "read_exclusions"]
