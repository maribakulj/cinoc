"""Les variantes d'une spec (couche 6, I8, D-431) : ce qu'une personne permet de
faire varier, et rien d'autre.

À côté d'une spec ``bench.yaml``, la personne pose ``bench.variants.yaml`` — une
**liste blanche** : pour chaque réglage permis, ``pipeline.étape.réglage`` et ses
valeurs (une liste) ou ses bornes (``{min: …, max: …}``, un nombre)::

    tess.ocr.psm: [3, 6, 11]
    tess.ocr.dpi: {min: 150, max: 600}

Le fichier est **vérifié à la lecture**, contre la spec et contre la déclaration
``PARAMS`` de la brique de l'étape (``app.modules.params``) : pipeline, étape ou
réglage inconnus, valeur ou borne que la brique refuserait, réglage secret
(il irait au nom du run et au journal), réglage d'une brique qu'une autre étape
emploie aussi (les réglages d'une brique valent pour chacune de ses étapes : en
faire varier une ferait varier l'autre en silence) — tout est refusé en le nommant.

Une variante (:func:`apply_variant`) ne pose que des réglages de la liste, dans
leurs valeurs ou leurs bornes ; elle change les ``adapter_kwargs`` de la brique de
l'étape et donne au run un nom qui porte un **condensé** des réglages : deux
variantes, deux noms. Le budget d'appels n'est pas un réglage : aucune variante
ne le touche (H2). Un seul chemin pour l'agent (``run_plan``/``run_launch`` avec
``settings``) et la ligne de commande (``cinoc run --variant``).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

from cinoc.app.modules.params import ModuleSettingsError, check_settings, closest_hint
from cinoc.app.modules.registry import ModuleRegistry
from cinoc.domain.errors import CinocError
from cinoc.domain.run_spec import RunSpec
from cinoc.formats import safe_load_yaml
from cinoc.pipeline.params import Param, declared_params, value_matches

#: Le suffixe du fichier de variantes, posé à côté de la spec.
VARIANTS_SUFFIX = ".variants.yaml"

VariantValue = str | int | float | bool


class VariantError(CinocError):
    """Une liste de variantes mal formée, ou une variante qui en sort."""


@dataclass(frozen=True)
class Allowed:
    """Un réglage permis : son étape, sa brique, ses valeurs ou ses bornes."""

    key: str
    adapter_name: str
    param: Param
    values: tuple[VariantValue, ...] = ()
    minimum: float | None = None
    maximum: float | None = None

    def describe(self) -> dict[str, object]:
        """Ce qu'un agent lit pour choisir : le réglage, son type, ses choix."""
        bounds = {"min": self.minimum, "max": self.maximum}
        return {
            "key": self.key,
            "type": self.param.type,
            "label": self.param.label_fr,
            **({"values": list(self.values)} if self.values else bounds),
        }


@dataclass(frozen=True)
class Variants:
    """La liste blanche d'une spec, vérifiée."""

    allowed: Mapping[str, Allowed]

    def keys(self) -> tuple[str, ...]:
        return tuple(sorted(self.allowed))

    def describe(self) -> list[dict[str, object]]:
        return [self.allowed[key].describe() for key in self.keys()]


def variants_path_for(spec_path: str | Path) -> Path:
    """Le fichier de variantes de la spec ``spec_path`` (``bench.yaml`` →
    ``bench.variants.yaml``)."""
    path = Path(spec_path)
    return path.with_name(f"{path.stem}{VARIANTS_SUFFIX}")


def is_variants_file(path: str | Path) -> bool:
    """``path`` est-il un fichier de variantes (et non une spec) ?"""
    return Path(path).name.endswith(VARIANTS_SUFFIX)


def load_variants(path: Path, spec: RunSpec, registry: ModuleRegistry) -> Variants:
    """La liste de ``path``, vérifiée contre ``spec`` et les ``PARAMS`` de ses
    briques ; :class:`VariantError` au premier manquement, nommé."""
    try:
        raw = safe_load_yaml(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise VariantError(f"{path.name} : illisible — {exc}") from exc
    if not isinstance(raw, dict) or not raw:
        raise VariantError(
            f"{path.name} : une table pipeline.étape.réglage → valeurs est attendue."
        )
    allowed = {}
    for key, declared in raw.items():
        adapter_name, param = _setting(str(key), spec, registry)
        allowed[str(key)] = _allowed(str(key), adapter_name, param, declared)
    return Variants(allowed)


def apply_variant(
    spec: RunSpec, variants: Variants, settings: Mapping[str, VariantValue]
) -> RunSpec:
    """``spec`` sous les réglages ``settings``, tous pris dans ``variants`` ;
    sans réglage, ``spec`` inchangée."""
    if not settings:
        return spec
    kwargs = {name: dict(values) for name, values in spec.adapter_kwargs.items()}
    for key in sorted(settings):
        value = settings[key]
        allowed = variants.allowed.get(key)
        if allowed is None:
            raise VariantError(
                f"réglage {key!r} hors de la liste des variantes"
                f"{closest_hint(key, list(variants.allowed)) or '.'} "
                f"Permis : {', '.join(variants.keys())}."
            )
        _check(allowed, value)
        kwargs.setdefault(allowed.adapter_name, {})[allowed.param.name] = value
    digest = hashlib.sha256(
        json.dumps(dict(settings), sort_keys=True).encode("utf-8")
    ).hexdigest()[:10]
    return spec.model_copy(
        update={
            "adapter_kwargs": kwargs,
            "run_id": f"{(spec.run_id or 'run')[:200]}-v{digest}",
        }
    )


def vary_spec(
    spec: RunSpec,
    spec_path: str | Path,
    registry: ModuleRegistry,
    settings: Mapping[str, VariantValue],
) -> tuple[RunSpec, Variants | None]:
    """La spec lue à ``spec_path``, sous ``settings`` pris dans sa liste de
    variantes ; et cette liste, s'il y en a une. Le chemin unique de l'agent
    (``run_plan``, ``run_launch``) et de ``cinoc run --variant``."""
    listed = variants_path_for(spec_path)
    variants = load_variants(listed, spec, registry) if listed.is_file() else None
    if settings:
        if variants is None:
            raise VariantError(
                f"aucune liste de variantes pour {Path(spec_path).name!r} "
                f"({listed.name}) : la spec se lance telle qu'une personne l'a écrite."
            )
        spec = apply_variant(spec, variants, settings)
    return spec, variants


def describe_settings(settings: Mapping[str, object]) -> str:
    """Les réglages d'une variante, en une ligne (journal, nom de tâche)."""
    return ", ".join(f"{key}={settings[key]}" for key in sorted(settings))


def parse_assignments(texts: Sequence[str]) -> dict[str, VariantValue]:
    """``clé=valeur`` de la ligne de commande, chaque valeur lue comme en YAML
    (``--set`` des recettes)."""
    settings: dict[str, VariantValue] = {}
    for text in texts:
        key, equal, raw = text.partition("=")
        if not equal or not key.strip():
            raise VariantError(f"--variant {text!r} : forme attendue clé=valeur.")
        value = yaml.safe_load(raw) if raw.strip() else ""
        if not isinstance(value, (str, int, float, bool)):
            raise VariantError(f"--variant {text!r} : une valeur simple est attendue.")
        if key.strip() in settings:
            raise VariantError(f"--variant : {key.strip()!r} posé deux fois.")
        settings[key.strip()] = value
    return settings


def _setting(key: str, spec: RunSpec, registry: ModuleRegistry) -> tuple[str, Param]:
    """La brique de l'étape que nomme ``key`` et la déclaration du réglage."""
    rest, _, name = key.rpartition(".")
    pipeline_name, _, step_id = rest.rpartition(".")
    if not pipeline_name or not step_id or not name:
        raise VariantError(f"{key!r} : forme attendue pipeline.étape.réglage.")
    pipeline = next((p for p in spec.pipelines if p.name == pipeline_name), None)
    if pipeline is None:
        raise VariantError(f"{key!r} : pipeline {pipeline_name!r} absent de la spec.")
    step = next((s for s in pipeline.steps if s.id == step_id), None)
    if step is None:
        raise VariantError(
            f"{key!r} : étape {step_id!r} absente du pipeline {pipeline_name!r}."
        )
    adapter_name = step.adapter_name
    for other in spec.pipelines:
        for shared in other.steps:
            if shared.adapter_name == adapter_name and (other, shared) != (
                pipeline,
                step,
            ):
                raise VariantError(
                    f"{key!r} : la brique {adapter_name!r} sert aussi l'étape "
                    f"{shared.id!r} du pipeline {other.name!r} ; la faire varier "
                    "ferait varier les deux."
                )
    params = registry.declared_params(adapter_name.split(":", 1)[0])
    if params is None:
        module = registry.build(adapter_name, spec.adapter_kwargs.get(adapter_name, {}))
        params = declared_params(module)
    if params is None:
        raise VariantError(
            f"{key!r} : {adapter_name!r} ne déclare pas ses réglages ; une "
            "variante ne s'y vérifierait pas."
        )
    declared = {p.name: p for p in params}
    if name not in declared:
        raise VariantError(
            f"{key!r} : réglage inconnu {name!r} de {adapter_name!r}"
            f"{closest_hint(name, sorted(declared)) or '.'}"
        )
    param = declared[name]
    if param.secret:
        raise VariantError(
            f"{key!r} : réglage secret — il irait au nom du run et au journal."
        )
    return adapter_name, param


def _allowed(key: str, adapter_name: str, param: Param, declared: object) -> Allowed:
    """Les valeurs ou les bornes déclarées pour ``key``, que la brique accepte."""
    if isinstance(declared, list):
        if not declared:
            raise VariantError(f"{key!r} : au moins une valeur est attendue.")
        for value in declared:
            _declared_by_brick(key, adapter_name, param, value)
        return Allowed(key, adapter_name, param, values=tuple(declared))
    if isinstance(declared, dict) and set(declared) == {"min", "max"}:
        if param.type not in ("int", "float"):
            raise VariantError(f"{key!r} : des bornes sur un réglage {param.type}.")
        low, high = declared["min"], declared["max"]
        for value in (low, high):
            _declared_by_brick(key, adapter_name, param, value)
        if low > high:
            raise VariantError(f"{key!r} : min > max ({low} > {high}).")
        return Allowed(key, adapter_name, param, minimum=low, maximum=high)
    raise VariantError(
        f"{key!r} : une liste de valeurs ou des bornes {{min: …, max: …}} "
        "sont attendues."
    )


def _declared_by_brick(
    key: str, adapter_name: str, param: Param, value: object
) -> None:
    try:
        check_settings(adapter_name, (param,), {param.name: value})
    except ModuleSettingsError as exc:
        raise VariantError(f"{key!r} : {exc}") from exc


def _check(allowed: Allowed, value: VariantValue) -> None:
    """``value`` est-elle dans la liste ou les bornes de ``allowed`` ?"""
    if not value_matches(allowed.param.type, value):
        raise VariantError(
            f"{allowed.key!r} : {allowed.param.type} attendu, reçu {value!r}."
        )
    if allowed.values:
        # Valeur et valeurs déclarées sont du type du réglage (``value_matches``,
        # qui ne prend jamais un booléen pour un nombre) : l'égalité suffit.
        if value not in allowed.values:
            shown = ", ".join(repr(v) for v in allowed.values)
            raise VariantError(
                f"{allowed.key!r} : {value!r} hors des valeurs déclarées ({shown})."
            )
        return
    assert allowed.minimum is not None and allowed.maximum is not None
    number = float(value)  # un nombre : vérifié par value_matches
    if not allowed.minimum <= number <= allowed.maximum:
        raise VariantError(
            f"{allowed.key!r} : {value!r} hors des bornes "
            f"[{allowed.minimum:g}, {allowed.maximum:g}]."
        )


__all__ = [
    "VARIANTS_SUFFIX",
    "Allowed",
    "VariantError",
    "VariantValue",
    "Variants",
    "apply_variant",
    "describe_settings",
    "is_variants_file",
    "load_variants",
    "parse_assignments",
    "variants_path_for",
    "vary_spec",
]
