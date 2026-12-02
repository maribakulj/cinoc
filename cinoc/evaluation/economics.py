"""Économie d'un run : coûts estimés, débit effectif, Pareto (couche 3).

Heuristique **maison** (héritée de l'analyse de l'implémentation source,
relue au port — règle D-068 : valeurs de test dérivées à la main,
jamais en exécutant la source). Modèle de coût simple et auditable :

- **temps machine** : durée mesurée (E1, wall-clock exécuteur) × taux horaire
  indicatif de la table — appliqué à tout pipeline (la machine est occupée) ;
- **jetons cloud** : jetons mesurés (E1, remontés par les adapters) × tarif
  €/MTok de la table, par (kind/modèle) ; la part de l'entrée **lue en
  cache** au tarif ``cache_read_eur_per_mtok`` du modèle — sans ce tarif, ou
  à la moindre écriture en cache, « jetons de cache non tarifés » et coût
  ``None`` ; le raisonnement est déjà dans la sortie, jamais recompté. Le
  modèle est celui que le fournisseur dit avoir **servi**, lu dans le record de
  chaque étape du préfixe (``DocumentUsage.steps``), quand il est connu, le
  modèle **demandé** sinon (réponse muette, « inconnu ») : un alias
  (``gpt-4o-mini``) peut désigner un autre modèle, à un autre prix, d'un mois à
  l'autre. Servi absent de la table mais **instantané daté de l'alias
  demandé** — l'alias exact suivi de ``-AAAA-MM-JJ`` (OpenAI :
  ``gpt-4o-mini-2024-07-18``) ou ``-AAAAMMJJ`` (Anthropic :
  ``claude-haiku-4-5-20251001``), date valide — → tarif de l'alias, et
  ``basis`` le dit. Jamais par simple préfixe (``gpt-4o`` demandé,
  ``gpt-4o-mini-…`` servi : inconnu). Sinon coût ``None`` + motif dans
  ``basis`` (jamais un zéro silencieux) ;
- **endpoint** : un tarif de la table vaut **à l'endpoint du fournisseur**
  (``endpoints`` de la table). Une étape dont le manifeste écrit un autre
  ``base_url`` (instance OpenAI-compatible : vLLM, SGLang, serveur local) n'en
  reçoit aucun : déclarée ``self_hosted``, elle coûte son temps machine et le
  rapport dit « auto-hébergé » ; sinon « tarif inconnu », l'hôte nommé —
  jamais le prix d'OpenAI pour un serveur qui n'est pas OpenAI, jamais un 0
  pour une passerelle qui facture peut-être ;
- **pages facturées** : la somme des ``billed_pages`` des unités — chaque
  tentative facturable (fan-out par région, tentative coupée après envoi) —,
  et une page par unité produite quand elle n'est pas comptée (JSON antérieur) ;
- **le coût d'une vue est celui de son préfixe** (A12) : les records des étapes
  jusqu'à celle que la vue note, comprise — la vue d'un OCR ne paie pas l'étage
  LLM qui le suit ;
- **ce qui a été payé n'est pas ce qui a été traité** : une unité dont l'étape
  notée a échoué (ou n'a pas été atteinte) ne compte ni comme page traitée ni
  dans la durée, mais ce que ses étapes ont fait facturer (jetons d'une réponse
  refusée, page soumise dont la sonde s'est perdue) entre dans le coût ;
- **engagé et historique, jamais sommés** : une ligne publie ce que **ce run** a
  engagé (les étapes qu'il a exécutées) ; le coût de production des étapes qu'il
  a **relues** est publié à part (``historical``), **par run d'origine**, jamais
  ajouté à l'engagé — pas même dans le préfixe d'une vue. Les unités reprises
  sont comptées (``n_resumed``) ;
- **débit** : pages/h des unités que **ce run** a entièrement exécutées ;
  **effectif** : corrigé du temps de relecture des erreurs résiduelles (Σ S+D+I des
  statistiques du CER × ``time_per_error_seconds``), publié sans unité relue ;
- **péremption** : ``valid_until`` de la table comparé à ``completed_at`` du
  manifeste — déterministe (aucune horloge au rendu).

La table vit dans ``pricing.json`` (JSON stdlib : ``yaml`` n'est pas dans la
whitelist archi de cette couche). C'est de la **donnée datée**, pas du code.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from importlib import resources
from typing import Any
from urllib.parse import urlsplit

from cinoc.domain.pipeline import PipelineSpec
from cinoc.domain.run import RunManifest
from cinoc.domain.usage import ResourceUsage
from cinoc.evaluation.analysis import (
    Analysis,
    EconomicsPayload,
    HistoricalEconomics,
    MarginalCost,
    PipelineEconomics,
)
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.result import DocumentUsage, MetricScore
from cinoc.evaluation.statistics import EditCounts


def load_pricing() -> dict[str, Any]:
    """Charge la table packagée — à l'appel, pas à l'import (zéro effet de bord)."""
    raw = (
        resources.files("cinoc.evaluation").joinpath("pricing.json").read_bytes()
    )
    table = json.loads(raw)
    if not isinstance(table, dict) or "meta" not in table:
        raise EvaluationError("pricing.json : table de tarifs invalide.")
    return table


def pareto_front(
    points: Sequence[tuple[str, float, float]],
) -> tuple[str, ...]:
    """Noms non dominés (deux axes **minimisés**) ; tri stable (x, y, nom).

    ``p`` est dominé s'il existe ``q`` au moins aussi bon sur les deux axes et
    strictement meilleur sur l'un.
    """
    front = [
        (name, x, y)
        for name, x, y in points
        if not any(
            (qx <= x and qy <= y) and (qx < x or qy < y)
            for _, qx, qy in points
        )
    ]
    return tuple(name for name, _, _ in sorted(front, key=lambda p: (p[1], p[2], p[0])))


def _page_rates(
    spec: PipelineSpec, pricing: Mapping[str, Any]
) -> list[float]:
    """Tarifs €/1000 pages des étages facturés à la page (un par ``kind``)."""
    table = pricing.get("cloud_page_kinds", {})
    return [
        float(table[kind]["eur_per_1k_pages"])
        for kind in sorted({step.adapter_name.split(":", 1)[0] for step in spec.steps})
        if kind in table
    ]


@dataclass(frozen=True)
class _Prefix:
    """Ce qu'une unité a coûté **jusqu'à l'étape que la vue note** (comprise) :
    ce que **ce run** a engagé, et, à part, le coût de production des étapes qu'il
    a relues — par run d'origine."""

    #: Les étapes que ce run a exécutées.
    usage: ResourceUsage
    #: Les étapes qu'il a relues, par ``produced_in`` (``(run_id, répétition)``).
    historical: Mapping[tuple[str, int], ResourceUsage]
    #: L'étape notée a produit : l'unité compte comme page traitée.
    produced: bool
    resumed: bool
    #: Ce run a exécuté au moins une étape du préfixe.
    executed: bool
    #: ``{adapter_name: modèles servis}`` lus dans les records du préfixe.
    served: Mapping[str, tuple[str, ...]]


def _prefix_of(
    unit: DocumentUsage, spec: PipelineSpec, scored_step: str | None
) -> _Prefix:
    """Le préfixe d'une unité : les records des étapes jusqu'à celle qui est notée
    (A12), l'engagé d'un côté, l'historique par run d'origine de l'autre. Sans
    cible, l'unité entière."""
    lines = []
    produced = unit.outcome != "failed"
    for line in unit.steps:
        lines.append(line)
        if line.step_id == scored_step:
            produced = line.outcome != "failed"
            break
    usage = ResourceUsage()
    historical: dict[tuple[str, int], ResourceUsage] = {}
    served: dict[str, set[str]] = {}
    for line in lines:
        if line.reread:
            origin = line.produced_in
            historical[origin] = historical.get(origin, ResourceUsage()).merged_with(
                line.usage
            )
        else:
            usage = usage.merged_with(line.usage)
        step = spec.step_by_id(line.step_id)
        if step is not None and line.served_models:
            served.setdefault(step.adapter_name, set()).update(line.served_models)
    return _Prefix(
        usage,
        dict(sorted(historical.items())),
        produced,
        any(line.reread for line in lines),
        any(not line.reread for line in lines),
        {name: tuple(sorted(models)) for name, models in served.items()},
    )


def _billed_pages(parts: Sequence[tuple[ResourceUsage, bool]]) -> int:
    """Pages facturées : les ``billed_pages`` comptés, sinon une par unité
    **produite** (l'ancien compte, pour un JSON qui ne les portait pas). ``parts`` :
    ``(consommation, l'unité a produit)`` — une unité sans consommation à compter
    n'y figure pas."""
    return sum(
        usage.billed_pages
        if usage.billed_pages is not None
        else (1 if produced else 0)
        for usage, produced in parts
    )


#: Suffixes de date d'un instantané, **attestés** : ``-AAAA-MM-JJ`` (SDK openai
#: 3.59, ``gpt-4o-mini`` / ``gpt-4o-mini-2024-07-18``) et ``-AAAAMMJJ`` (SDK
#: anthropic 2.14, ``claude-haiku-4-5`` / ``claude-haiku-4-5-20251001``). Pas
#: ``-AAMM`` de Mistral : seule la cassette synthétique le sert pour
#: ``…-latest``, le SDK mistralai 1.12.4 montre la réponse qui reprend l'alias,
#: et ``-AAMM`` y **remplace** ``-latest`` au lieu de le suivre.
_DATE_SUFFIX = re.compile(r"-(\d{4})-?(\d{2})-?(\d{2})")


def _is_dated_snapshot(served: str, alias: str) -> bool:
    """``served`` = exactement ``alias`` + un suffixe de date valide."""
    if not alias or not served.startswith(alias):
        return False
    match = _DATE_SUFFIX.fullmatch(served[len(alias):])
    if match is None or match.group(0).count("-") not in (1, 3):
        return False
    try:
        date(*(int(part) for part in match.groups()))
    except ValueError:
        return False
    return True


def _off_table_endpoint(
    kind: str, kwargs: Mapping[str, object], pricing: Mapping[str, Any]
) -> str | None:
    """``hôte:port`` d'un endpoint que la table ne tarife pas, sinon ``None``.

    Un manifeste sans ``base_url`` (fournisseur à endpoint fixe, JSON
    antérieur) reste à l'endpoint du fournisseur. Un kind sans endpoint dans la
    table n'en a aucun de tarifé : tout ``base_url`` y est hors table.
    """
    base_url = kwargs.get("base_url")
    if not isinstance(base_url, str):
        return None
    official = str(pricing.get("endpoints", {}).get(kind, ""))
    if official and base_url.rstrip("/") == official.rstrip("/"):
        return None
    return urlsplit(base_url).netloc or base_url


def _cloud_model_keys(
    spec: PipelineSpec,
    adapter_kwargs: Mapping[str, Mapping[str, object]],
    pricing: Mapping[str, Any],
    served_models: Mapping[str, Sequence[str]] | None = None,
) -> tuple[dict[str, str], tuple[str, ...]]:
    """Clés ``kind/modèle`` des étages cloud du pipeline → clé **demandée**, et
    les modèles servis par un serveur **auto-hébergé** déclaré.

    La valeur est la clé du modèle demandé (saisi) : elle ne sert qu'à
    reconnaître un servi qui en est l'instantané daté.

    Un *kind cloud* (facturé au jeton) = un fournisseur listé dans
    ``token_kinds`` de la table — la source datée fait foi (pas de liste
    codée en dur qui dériverait quand la table gagne un fournisseur). Les kinds
    **à la page** vivent dans ``cloud_page_kinds`` (cf. ``_page_rates``) ; tout
    autre kind : temps machine seul.

    Modèle : le(s) **servi(s)** quand les records les connaissent — plusieurs si un
    alias a changé de cible en cours de run, et le coût devient alors non
    ventilable —, sinon le **demandé** ; aucun défaut (D-268) : un manifeste
    sans modèle donne « tarif inconnu ». Une étape
    à un endpoint hors table : auto-hébergée déclarée → second élément (aucun
    tarif) ; sinon une clé ``kind/modèle @ hôte:port``, absente de la table.
    """
    token_kinds = set(pricing.get("token_kinds", ()))
    served = served_models or {}
    keys: dict[str, str] = {}
    self_hosted: set[str] = set()
    for step in spec.steps:
        kind = step.adapter_name.split(":", 1)[0]
        if kind not in token_kinds:
            continue
        kwargs = adapter_kwargs.get(step.adapter_name, {})
        model = kwargs.get("model")
        if not isinstance(model, str) or not model:
            model = ""
        requested = f"{kind}/{model}"
        host = _off_table_endpoint(kind, kwargs, pricing)
        for servi in served.get(step.adapter_name) or (model,):
            if host is None:
                keys.setdefault(f"{kind}/{servi}", requested)
            elif kwargs.get("self_hosted") is True:
                self_hosted.add(f"{kind}/{servi}")
            else:
                keys.setdefault(f"{kind}/{servi} @ {host}", requested)
    return dict(sorted(keys.items())), tuple(sorted(self_hosted))


def _token_cost(
    keys: Mapping[str, str],
    tokens: ResourceUsage,
    pricing: Mapping[str, Any],
) -> tuple[float | None, str, str | None, tuple[str, ...]]:
    """``(coût jetons, basis, note, non tarifés)`` — ``None`` si un modèle est
    hors table, ou si des jetons de cache rendus n'y ont pas de tarif.

    ``note`` nomme l'alias dont le tarif a été appliqué à un instantané daté.
    ``tokens_in`` est toute l'entrée : la part lue en cache prend le tarif
    ``cache_read_eur_per_mtok`` du modèle, le reste le tarif d'entrée. Une
    lecture sans ce tarif, ou **toute** écriture en cache — son prix dépend
    d'une durée de vie (5 min, 1 h…) que le compte ne dit pas, et la table n'en
    porte aucun —, rend le coût ``None`` et le dit (quatrième élément) : ni le
    tarif plein, ni l'oubli. Le raisonnement est dans ``tokens_out``.
    """
    if not keys:
        return 0.0, "machine", None, ()
    models = pricing.get("cloud_models", {})
    priced: dict[str, str] = {}
    for key, requested in keys.items():
        if key in models:
            priced[key] = key
        elif requested in models and _is_dated_snapshot(key, requested):
            priced[key] = requested
    unknown = [key for key in keys if key not in priced]
    if unknown:
        return None, f"tarif inconnu : {', '.join(unknown)}", None, ()
    if len(keys) > 1:
        # Les jetons E1 sont agrégés par document : à plusieurs étages cloud
        # on ne peut pas les ventiler par modèle → coût non attribuable.
        return None, f"jetons non ventilables : {', '.join(keys)}", None, ()
    ((key, tarif),) = priced.items()
    entry = models[tarif]
    read = tokens.tokens_cache_read or 0
    write = tokens.tokens_cache_write or 0
    if write > 0 or (read > 0 and "cache_read_eur_per_mtok" not in entry):
        return None, f"jetons de cache non tarifés : {key}", None, (key,)
    uncached = max((tokens.tokens_in or 0) - read, 0)
    cost = (
        uncached * float(entry["input_eur_per_mtok"])
        + read * float(entry.get("cache_read_eur_per_mtok", 0.0))
        + (tokens.tokens_out or 0) * float(entry["output_eur_per_mtok"])
    ) / 1e6
    note = (
        None
        if tarif == key
        else f"tarif de l'alias demandé : {tarif} pour {key.split('/', 1)[1]}"
    )
    return cost, "machine+jetons", note, ()


def _edit_totals(scores: Sequence[MetricScore]) -> tuple[int, int] | None:
    """(Σ S+D+I, Σ n_réf) des statistiques du CER — pages blanches comprises
    (leurs insertions sont des erreurs à corriger) ; ``None`` sans statistique."""
    stats = [s.stat for s in scores if isinstance(s.stat, EditCounts)]
    if not stats:
        return None
    return sum(s.edits for s in stats), sum(s.reference_length for s in stats)


@dataclass(frozen=True)
class _Costed:
    """Ce qu'une consommation a coûté : durée, jetons, pages, coût et sa base."""

    duration: float
    #: Jetons d'entrée et de sortie **sommés** (``None`` : aucun), les autres parties.
    tokens: ResourceUsage
    parts: ResourceUsage
    unpriced: tuple[str, ...]
    pages: int | None
    cost: float | None
    basis: str


def _engaged(
    usages: Sequence[ResourceUsage],
    page_parts: Sequence[tuple[ResourceUsage, bool]],
    duration: float,
    keys: Mapping[str, str],
    rates: Sequence[float],
    table: Mapping[str, Any],
    hourly_rate: float,
) -> _Costed:
    """Le coût de ``usages`` : temps machine + jetons au tarif de la table + pages
    à la page. ``None`` plutôt qu'un zéro silencieux (``basis`` dit pourquoi)."""
    tokens_in = sum(u.tokens_in or 0 for u in usages) or None
    tokens_out = sum(u.tokens_out or 0 for u in usages) or None
    # Les parties : somme ``None``-tolérante (un 0 rendu reste 0).
    parts = ResourceUsage()
    for usage in usages:
        parts = parts.merged_with(usage)
    tokens = parts.model_copy(update={"tokens_in": tokens_in, "tokens_out": tokens_out})
    token_cost, basis, note, unpriced = _token_cost(keys, tokens, table)
    pages = _billed_pages(page_parts) if rates else None
    page_cost: float | None = 0.0
    if len(rates) > 1:
        # Les pages comptées sont réunies par unité : à plusieurs étages
        # facturés à la page, on ne sait pas lesquelles vont à quel tarif.
        page_cost = None
        basis = f"pages non ventilables : {len(rates)} étages à la page"
    elif rates and pages is not None:
        page_cost = pages / 1000.0 * rates[0]
        basis = basis + "+pages" if token_cost is not None else basis
    if note is not None:
        basis = f"{basis} — {note}"
    cost = (
        duration / 3600.0 * hourly_rate + token_cost + page_cost
        if token_cost is not None and page_cost is not None
        else None
    )
    return _Costed(duration, tokens, parts, unpriced, pages, cost, basis)


def _historical(
    origin: tuple[str, int],
    paid: Sequence[_Prefix],
    entries: Sequence[_Prefix],
    keys: Mapping[str, str],
    rates: Sequence[float],
    table: Mapping[str, Any],
    hourly_rate: float,
) -> HistoricalEconomics:
    """Le coût de production, par le run ``origin``, des étapes que ce run a relues."""
    units = [p for p in paid if origin in p.historical]
    costed = _engaged(
        [p.historical[origin] for p in units],
        [(p.historical[origin], p.produced) for p in units],
        sum(
            p.historical[origin].duration_seconds or 0.0
            for p in entries
            if origin in p.historical
        ),
        keys,
        rates,
        table,
        hourly_rate,
    )
    return HistoricalEconomics(
        produced_in=origin,
        n_documents=len(units),
        duration_seconds=costed.duration,
        tokens_in=costed.tokens.tokens_in,
        tokens_out=costed.tokens.tokens_out,
        billed_pages=costed.pages,
        cost_eur=costed.cost,
        basis=costed.basis,
    )


#: Pourquoi Pareto et coût marginal manquent sur un run qui a relu des étapes.
NOT_COMPUTED = (
    "non calculé : coûts répartis sur plusieurs runs — voir le coût de "
    "production par run d'origine"
)


def economics_analysis(
    view: str,
    metric: str,
    series: Mapping[str, Sequence[MetricScore]],
    usage: Sequence[DocumentUsage],
    manifest: RunManifest,
    pricing: Mapping[str, Any] | None = None,
    scored: Mapping[str, str | None] | None = None,
) -> Analysis | None:
    """``Analysis`` économie pour une vue ; ``None`` sans mesures E1.

    ``series`` : scores par-document de la métrique phare, par pipeline (les
    mêmes que l'agrégat). ``usage`` : mesures par (pipeline × document).
    ``scored`` : l'étape que la vue note, par pipeline — le coût de la vue est
    celui de son préfixe (A12) ; sans elle, ou sans ligne par étape, l'unité
    entière.
    """
    if not usage:
        return None
    table = pricing if pricing is not None else load_pricing()
    meta = table["meta"]
    rate = float(meta["hourly_rate_local_cpu_eur"])
    time_per_error = float(meta["time_per_error_seconds"])
    valid_until = str(meta["valid_until"])
    stale = manifest.completed_at.date() > date.fromisoformat(valid_until)

    specs = {spec.name: spec for spec in manifest.pipeline_specs}
    rows: list[PipelineEconomics] = []
    for name in sorted(specs):
        # Une unité en échec n'a rien produit ni rien mesuré : la compter
        # gonflerait le débit (des pages « traitées » en zéro seconde). Ce
        # qu'elle a fait facturer, en revanche, est payé (``paid``).
        step_id = (scored or {}).get(name)
        paid = [
            _prefix_of(u, specs[name], step_id) for u in usage if u.pipeline == name
        ]
        entries = [p for p in paid if p.produced]
        if not paid:
            continue
        served: dict[str, set[str]] = {}
        for prefix in paid:
            for adapter, models in prefix.served.items():
                served.setdefault(adapter, set()).update(models)
        keys, self_hosted = _cloud_model_keys(
            specs[name],
            manifest.adapter_kwargs,
            table,
            {adapter: tuple(sorted(models)) for adapter, models in served.items()},
        )
        rates = _page_rates(specs[name], table)
        # Ce que CE run a engagé : les étapes qu'il a exécutées.
        engaged = _engaged(
            [p.usage for p in paid],
            [(p.usage, p.produced) for p in paid if p.executed],
            sum(p.usage.duration_seconds or 0.0 for p in entries),
            keys,
            rates,
            table,
            rate,
        )
        n_documents = len(entries)
        # Le coût de production des étapes relues, par run d'origine : une autre
        # grandeur, jamais ajoutée à la précédente.
        historical = tuple(
            _historical(origin, paid, entries, keys, rates, table, rate)
            for origin in sorted({o for p in paid for o in p.historical})
        )
        # Le débit est celui des unités que ce run a **entièrement** exécutées ; le
        # débit effectif exige les erreurs de ces unités seules, que la série ne
        # ventile pas : il n'est publié que sans unité relue.
        fresh = [p for p in entries if not p.resumed]
        fresh_duration = sum(p.usage.duration_seconds or 0.0 for p in fresh)
        scores = series.get(name, ())
        totals = _edit_totals(scores)
        errors = None if totals is None else totals[0]
        # Le CER micro affiché : la même finalisation des comptes cumulés.
        cer = totals[0] / totals[1] if totals is not None and totals[1] else None
        pages_per_hour = (
            len(fresh) / (fresh_duration / 3600.0) if fresh_duration > 0 else None
        )
        effective = (
            n_documents / ((engaged.duration + errors * time_per_error) / 3600.0)
            if errors is not None
            and not any(p.resumed for p in entries)
            and engaged.duration + errors * time_per_error > 0
            else None
        )
        rows.append(
            PipelineEconomics(
                pipeline=name,
                n_documents=n_documents,
                duration_seconds=engaged.duration,
                tokens_in=engaged.tokens.tokens_in,
                tokens_out=engaged.tokens.tokens_out,
                tokens_cache_read=engaged.parts.tokens_cache_read,
                tokens_cache_write=engaged.parts.tokens_cache_write,
                tokens_reasoning=engaged.parts.tokens_reasoning,
                unpriced_cache=engaged.unpriced,
                billed_pages=engaged.pages,
                n_resumed=sum(p.resumed for p in paid),
                self_hosted=self_hosted,
                cost_eur=engaged.cost,
                basis=engaged.basis,
                historical=historical,
                cer=cer,
                estimated_errors=errors,
                pages_per_hour=pages_per_hour,
                pages_per_hour_effective=effective,
            )
        )
    if not rows:
        return None

    cost_points = [
        (r.pipeline, r.cer, r.cost_eur)
        for r in rows
        if r.cer is not None and r.cost_eur is not None
    ]
    speed_points = [
        (r.pipeline, r.cer, r.duration_seconds)
        for r in rows
        if r.cer is not None and r.duration_seconds is not None
    ]
    priced = [r for r in rows if r.cost_eur is not None]
    marginal: list[MarginalCost] = []
    if len(priced) >= 2:
        baseline = min(priced, key=lambda r: (r.cost_eur or 0.0, r.pipeline))
        for row in priced:
            if row.pipeline == baseline.pipeline:
                continue
            if row.estimated_errors is None or baseline.estimated_errors is None:
                continue
            avoided = baseline.estimated_errors - row.estimated_errors
            delta = (row.cost_eur or 0.0) - (baseline.cost_eur or 0.0)
            marginal.append(
                MarginalCost(
                    pipeline=row.pipeline,
                    baseline=baseline.pipeline,
                    cost_delta_eur=delta,
                    errors_avoided=avoided,
                    eur_per_avoided_error=(
                        delta / avoided if avoided > 0 and delta >= 0 else None
                    ),
                )
            )

    # Un run qui relit répartit le coût de production sur plusieurs runs : comparer
    # l'engagé ferait paraître gratuit un pipeline relu.
    split = any(row.historical for row in rows)
    if split:
        cost_points, speed_points, marginal = [], [], []
    payload = EconomicsPayload(
        metric=metric,
        currency=str(meta["currency"]),
        hourly_rate_eur=rate,
        time_per_error_seconds=time_per_error,
        pricing_valid_until=valid_until,
        pricing_stale=stale,
        pipelines=tuple(rows),
        pareto_cost=pareto_front(
            [(n, x, y) for n, x, y in cost_points if x is not None and y is not None]
        ),
        pareto_speed=pareto_front(
            [(n, x, y) for n, x, y in speed_points if x is not None and y is not None]
        ),
        marginal=tuple(marginal),
        not_computed=NOT_COMPUTED if split else None,
    )
    return Analysis(scope="corpus", view=view, payload=payload)


__all__ = ["economics_analysis", "load_pricing", "pareto_front"]
