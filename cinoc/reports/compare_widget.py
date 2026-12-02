"""Widget « comparer un run » (couche 7) — **client-side, autonome, déterministe**.

Trois morceaux insérés en fin de ``<body>`` du rapport :

1. un **bouton** + un ``<input type=file>`` caché ;
2. les **données CER du run courant**, sa politique d'échec (qui dit quelle
   qualité mesure ce CER) et, là où elle diffère du principal, **l'autre
   qualité** avec sa couverture (B3 : toute surface qui affiche un principal ;
   les noms et la légende de chaque qualité sont ceux de la section), dans un
   bloc ``type="application/json"`` **inerte** (non exécuté → hors
   ``script-src``), échappé contre toute rupture de ``</script>`` ;
3. le **script statique** ``_assets/compare.js`` inliné (autonomie : il voyage
   dans le document).

Le script étant **constant**, son empreinte ``sha256`` (``compare_script_hash``)
est ajoutée à la CSP des seules réponses ``/reports/`` (l'inline reste interdit
partout ailleurs — la CSP reste un contrat). Le visiteur charge un second
``RunResult`` JSON depuis son disque : tout se passe **dans le navigateur**, zéro
réseau (cf. invariant d'autonomie du rapport).
"""

from __future__ import annotations

import json

from cinoc.evaluation.result import RunResult
from cinoc.reports.embedded import inline_script, script_hash
from cinoc.reports.html import localized
from cinoc.reports.section import Html
from cinoc.reports.sections._tables import quality_legend


def compare_script_hash() -> str:
    """Empreinte CSP du script de comparaison (délègue à ``embedded``)."""
    return script_hash("compare.js")


def _cer_by_key(result: RunResult) -> dict[str, float]:
    """CER agrégé par ``"<pipeline> · <view>"`` (clé de jointure entre deux runs)."""
    out: dict[str, float] = {}
    for pipeline in result.pipelines:
        for score in result.principal_aggregate(pipeline):
            if score.metric == "cer" and score.value is not None:
                out[f"{pipeline.pipeline} · {pipeline.view}"] = score.value
    return out


def _other_by_key(result: RunResult) -> dict[str, dict[str, float | int | None]]:
    """L'**autre** qualité du CER par ``"<pipeline> · <view>"``, seulement là où
    elle diffère du principal (même valeur et même support : rien à ajouter)."""
    out: dict[str, dict[str, float | int | None]] = {}
    for pipeline in result.pipelines:
        principal = next(
            (s for s in result.principal_aggregate(pipeline) if s.metric == "cer"),
            None,
        )
        other = next(
            (s for s in result.other_aggregate(pipeline) if s.metric == "cer"), None
        )
        if principal is None or other is None or other.value is None:
            continue
        if (principal.value, principal.support) == (other.value, other.support):
            continue
        out[f"{pipeline.pipeline} · {pipeline.view}"] = {
            "value": other.value,
            "support": other.support,
            "expected": other.expected,
        }
    return out


def _plain(html: str) -> str:
    """La légende sans son gras : le script n'écrit que du texte (``textContent``)."""
    return html.replace("<b>", "").replace("</b>", "")


def _safe_json(data: object) -> str:
    """JSON ASCII avec ``<``/``>``/``&`` échappés (anti-rupture de ``</script>``)."""
    return (
        json.dumps(data, ensure_ascii=True, sort_keys=True)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def compare_widget(result: RunResult, lang: str = "fr") -> Html:
    """Bouton + données du run courant + script — à insérer en fin de ``<body>``.

    ``lang`` : la langue des noms de qualités et de la légende de l'autre qualité,
    écrits **pour chaque politique** : les deux runs comparés peuvent ne pas avoir
    la même."""
    conditional = localized(lang, "conditionnelle", "conditional")
    operational = localized(lang, "opérationnelle", "operational")
    payload = _safe_json(
        {
            "cer": _cer_by_key(result),
            "failure_policy": result.manifest.failure_policy,
            "other_quality": _other_by_key(result),
            "qualities": {"exclude": conditional, "empty_page": operational},
            "legends": {
                "exclude": _plain(quality_legend(conditional, operational, lang)),
                "empty_page": _plain(quality_legend(operational, conditional, lang)),
            },
        }
    )
    return Html(
        '<div class="compare-bar">'
        '<button id="cinoc-compare-btn" class="compare-btn" type="button">'
        "⇄ Comparer un run</button>"
        '<input id="cinoc-compare-file" type="file" '
        'accept=".json,application/json" hidden>'
        "</div>"
        f'<script id="cinoc-compare-data" type="application/json">{payload}</script>'
        f"{inline_script('compare.js')}"
    )


__all__ = ["compare_script_hash", "compare_widget"]
