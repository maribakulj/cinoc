"""Mappages figés : ce qu'un modèle ``frozen=True`` porte ne change plus.

``ConfigDict(frozen=True)`` interdit de réassigner un champ, pas de modifier le
dictionnaire qu'il contient : un réglage d'étape ou un ``adapter_kwargs`` pouvait
changer après validation, alors que l'identité d'un run en dérive (D-404, F5).
``FrozenDict`` est un ``dict`` — la sérialisation, l'égalité, la copie et le
pickle restent ceux d'un dictionnaire — dont toute méthode qui le modifierait
lève ``TypeError``. ``frozen_mapping`` l'applique, imbrications comprises, au
sortir de la validation d'un champ.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, NoReturn


class FrozenDict(dict[Any, Any]):
    """Un ``dict`` qui refuse toute modification après sa construction."""

    def _refuse(self, *_args: object, **_kwargs: object) -> NoReturn:
        raise TypeError(
            "mappage figé : il porte l'identité d'un run et ne se modifie pas "
            "après validation — construisez-en un nouveau."
        )

    __setitem__ = _refuse
    __delitem__ = _refuse
    __ior__ = _refuse  # type: ignore[assignment]
    clear = _refuse
    pop = _refuse
    popitem = _refuse
    setdefault = _refuse
    update = _refuse

    def __reduce__(self) -> tuple[type[FrozenDict], tuple[dict[Any, Any]]]:
        return (type(self), (dict(self),))

    def __copy__(self) -> FrozenDict:
        return self

    def __deepcopy__(self, _memo: object) -> FrozenDict:
        return self


def frozen_mapping(value: Mapping[Any, Any]) -> FrozenDict:
    """``value`` figé, et chaque mappage qu'il contient avec lui."""
    return FrozenDict(
        {
            key: frozen_mapping(item) if isinstance(item, Mapping) else item
            for key, item in value.items()
        }
    )


__all__ = ["FrozenDict", "frozen_mapping"]
