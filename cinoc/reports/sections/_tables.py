"""Helpers de rendu **tabulaire** partagés par les sections (couche 7).

Mutualise (DRY) ce dont ``overview`` et ``by_document`` ont besoin : ordre stable
des vues, échelle de colonne et cellule **data-bar** dont la largeur est
**relative au max de sa colonne** (comparaison intra-métrique). Tout est
**déterministe** (division flottante IEEE-754 + ``round`` → même octet partout),
donc le rapport reste octet-stable.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from cinoc.evaluation.comparison import ComparisonPayload, GlobalSupport
from cinoc.evaluation.result import MetricScore, PipelineResult, RunResult
from cinoc.evaluation.statistics import ErrorCounts
from cinoc.reports._numbers import localize_decimal
from cinoc.reports.glossary import load_glossary
from cinoc.reports.html import escape, localized
from cinoc.reports.metric_categories import category_mark


def ordered_unique(values: Iterable[str]) -> tuple[str, ...]:
    """Valeurs distinctes dans leur **ordre de première apparition**."""
    seen: list[str] = []
    for value in values:
        if value not in seen:
            seen.append(value)
    return tuple(seen)


def global_support(result: RunResult, view: str, metric: str) -> GlobalSupport | None:
    """Le **support global** publié de ``(vue, métrique)`` (supports D^μ et D^M de
    toute la famille, leurs valeurs micro et macro), ou ``None`` si la vue n'a
    pas de comparaison."""
    for analysis in result.analyses:
        payload = analysis.payload
        if (
            analysis.view == view
            and isinstance(payload, ComparisonPayload)
            and payload.metric == metric
        ):
            return payload.global_support
    return None


def global_ranking(result: RunResult, view: str, metric: str) -> tuple[str, ...]:
    """Le **tri global** publié de ``(vue, métrique)`` : le seul ordre
    multi-pipelines (B7), calculé sur le support de toute la famille. Vide si
    la vue n'a pas de comparaison (un seul pipeline), ou aucun support commun."""
    support = global_support(result, view, metric)
    return () if support is None else support.ranking


def in_ranking_order(
    pipelines: Sequence[PipelineResult], ranking: Sequence[str]
) -> list[PipelineResult]:
    """``pipelines`` dans l'ordre du tri global ; ceux qu'il ne classe pas
    (valeur indéfinie, ou pas de support commun) suivent, dans l'ordre du run."""
    position = {name: index for index, name in enumerate(ranking)}
    return sorted(pipelines, key=lambda p: position.get(p.pipeline, len(position)))


def format_value(score: MetricScore, lang: str) -> str:
    """Valeur formatée, séparateur décimal localisé (virgule en français).

    Sans statistique (non mesuré) → tiret. Statistique sans scalaire (page à
    référence vide…) → « indéfini », qui n'est pas un « non mesuré » : la
    statistique entre au total du corpus (K1). Une exactitude bornée à 0 dit
    son taux d'erreur non tronqué et ses comptes à côté (B1)."""
    if score.value is None:
        if score.scalar_reason == "zero_denominator":
            title = localized(
                lang,
                "Scalaire indéfini : dénominateur nul (référence vide). Ses "
                "comptes existent et entrent au total du corpus.",
                "Undefined scalar: zero denominator (empty reference). Its "
                "counts exist and enter the corpus total.",
            )
            label = localized(lang, "indéfini", "undefined")
            return f'<span class="muted" title="{escape(title)}">{label}</span>'
        return "—"
    return localize_decimal(f"{score.value:.4f}", lang) + _untruncated(score, lang)


def _untruncated(score: MetricScore, lang: str) -> str:
    """Taux d'erreur non tronqué et comptes d'une exactitude **bornée à 0**.

    Rien quand le plancher n'est pas atteint : la valeur vaut alors 1 − e/n
    et ne cache rien. Au-delà, 0 ne distingue plus un taux de 1,2 d'un taux
    de 4,4 : le rapport l'écrit à côté."""
    rate = score.untruncated_error_rate
    stat = score.stat
    if rate is None or rate <= 1 or not isinstance(stat, ErrorCounts):
        return ""
    shown = localize_decimal(f"{rate:.4f}", lang)
    counts = f"{stat.errors}/{stat.reference_length}"
    title = localized(
        lang,
        f"Exactitude bornée à 0 : {stat.errors} erreurs pour "
        f"{stat.reference_length} unités de référence, soit un taux d'erreur "
        "non tronqué de " + shown + ".",
        f"Accuracy floored at 0: {stat.errors} errors for "
        f"{stat.reference_length} reference units, an untruncated error "
        "rate of " + shown + ".",
    )
    label = localized(lang, "erreurs", "errors")
    return (
        f' <span class="muted untruncated" title="{escape(title)}">'
        f"({label} {shown} · {counts})</span>"
    )


def coverage(score: MetricScore, lang: str) -> str:
    """« n notés / n attendus » d'un **agrégat**, s'il lui manque des unités.

    Rien quand l'agrégat est complet (ou antérieur au schéma 3, qui ne le dit
    pas) : la marque n'apparaît que là où la moyenne porte sur moins d'unités
    qu'attendu — c'est-à-dire là où un échec a été retiré (arbitrage A3).
    """
    if score.expected is None or score.support is None:
        return ""
    if score.support >= score.expected:
        return ""
    title = localized(
        lang,
        f"{score.support} documents notés sur {score.expected} attendus : les "
        "unités en échec sont hors de la moyenne (motifs : « Unités en échec »).",
        f"{score.support} documents scored out of {score.expected} expected: "
        "failed units are left out of the mean (reasons: “Failed units”).",
    )
    return (
        f' <span class="muted" title="{escape(title)}">'
        f"{score.support}/{score.expected}</span>"
    )


def quality_names(result: RunResult, lang: str) -> tuple[str, str]:
    """``(principale, autre)`` : le nom de la qualité que mesure l'agrégat
    principal du run (conditionnelle sous ``exclude``, opérationnelle sous
    ``empty_page``) et celui de l'autre."""
    conditional = localized(lang, "conditionnelle", "conditional")
    operational = localized(lang, "opérationnelle", "operational")
    if result.manifest.failure_policy == "empty_page":
        return operational, conditional
    return conditional, operational


def other_quality(
    result: RunResult,
    pipeline: PipelineResult,
    metric: str,
    lang: str,
    value_text: str | None = None,
) -> str:
    """L'**autre** qualité d'une métrique, à côté de l'agrégat principal : sa
    valeur et sa couverture « notées / attendues » (N9 ; « publié veut dire
    affiché »).

    Rien quand elle coïncide avec le principal (même valeur, même support) : les
    deux qualités ne se distinguent que là où une unité a échoué ou n'est que
    partielle, comme dans « Deux qualités de lecture ». ``value_text`` : la
    valeur déjà formatée par l'appelant (un pourcentage dans les fiches, le
    format à quatre décimales sinon)."""
    principal = next(
        (s for s in result.principal_aggregate(pipeline) if s.metric == metric), None
    )
    other = next(
        (s for s in result.other_aggregate(pipeline) if s.metric == metric), None
    )
    if principal is None or other is None:
        return ""
    if (principal.value, principal.support) == (other.value, other.support):
        return ""
    name = quality_names(result, lang)[1]
    shown = value_text if value_text is not None else format_value(other, lang)
    expected = other.expected if other.expected is not None else 0
    title = localized(
        lang,
        f"Qualité {name} : {other.support} notées sur {expected} attendues.",
        f"{name.capitalize()} quality: {other.support} scored out of {expected} "
        "expected.",
    )
    return (
        f' <span class="muted other-quality" title="{escape(title)}">'
        f"· {name} {shown} {other.support}/{expected}</span>"
    )


def other_quality_legend(result: RunResult, lang: str) -> str:
    """La phrase qui explique le second chiffre des cellules (N9)."""
    principal, other = quality_names(result, lang)
    return quality_legend(principal, other, lang)


def quality_legend(principal: str, other: str, lang: str) -> str:
    """La légende de l'autre qualité pour un principal et un autre donnés (le
    widget de comparaison l'écrit pour chacun des deux runs, qui peuvent avoir des
    politiques différentes)."""
    return localized(
        lang,
        f"Chaque valeur est celle de la qualité <b>{principal}</b> ; quand "
        f"l'autre qualité (<b>{other}</b>) diffère, elle est écrite à côté avec "
        "sa couverture « notées/attendues » ; sans second chiffre, les deux "
        "qualités sont égales.",
        f"Each value is the <b>{principal}</b> quality; when the other quality "
        f"(<b>{other}</b>) differs, it is written next to it with its coverage "
        "“scored/expected”; with no second figure, the two qualities are equal.",
    )


def col_max(rows: list[tuple[MetricScore, ...]], index: int) -> float:
    """Plus grande valeur (non ``None``) de la colonne → échelle des barres."""
    values = [v for r in rows if (v := r[index].value) is not None]
    return max(values) if values else 0.0


#: Métriques **calculées mais masquées de l'affichage** (toujours dans le JSON).
#: ``mer`` (Match Error Rate) : redondant avec ``wer`` (aucun signal nouveau).
_HIDDEN_METRICS: frozenset[str] = frozenset({"mer"})


def is_displayed(metric: str) -> bool:
    """Faux pour une métrique calculée mais masquée des tables (``mer``)."""
    return metric not in _HIDDEN_METRICS


def nonempty_metric_indices(rows: list[tuple[MetricScore, ...]]) -> list[int]:
    """Indices de colonnes ayant **au moins une** valeur non ``None``, hors
    métriques masquées (``_HIDDEN_METRICS``).

    Une colonne tout-``None`` (métrique non applicable au corpus, ex. AIR/HCPR sur
    de la presse) n'apporte que des « — » : on la **masque** pour désencombrer.
    On distingue bien « tout None » (masqué) de « tout zéro » (gardé : c'est une
    vraie valeur). Les métriques masquées d'affichage (``mer``) sont retirées des
    colonnes — la donnée reste dans le ``RunResult``/JSON."""
    if not rows:
        return []
    return [
        i
        for i in range(len(rows[0]))
        if rows[0][i].metric not in _HIDDEN_METRICS
        and any(r[i].value is not None for r in rows)
    ]


def bar_cell(
    score: MetricScore,
    column_max: float,
    *,
    lang: str,
    sortable: bool = False,
    other: str = "",
) -> str:
    """Cellule ``td.databar`` : **teinte de fond** ∝ position sur l'axe de la
    colonne (échelle commune par colonne, façon canon) + valeur. Plus de barre
    pleine : deux valeurs proches donnent une teinte proche — lecture honnête
    (la barre normalisée saturait toute la cellule dès que les valeurs étaient
    voisines).

    ``sortable`` ajoute ``data-sort`` (valeur brute) → le tri client de
    ``report.js`` réordonne le DOM par cette clé (aucune donnée reconstruite).
    ``other`` : l'autre qualité (``other_quality``), écrite à côté."""
    text = format_value(score, lang) + coverage(score, lang) + other
    sort = (
        f' data-sort="{score.value:.6f}"'
        if sortable and score.value is not None
        else ""
    )
    if score.value is None or column_max <= 0:
        return f'<td class="databar"{sort}><span class="db-num">{text}</span></td>'
    intensity = round(min(1.0, max(0.0, score.value / column_max)), 3)
    return (
        f'<td class="databar" style="--t:{intensity}"{sort}>'
        f'<span class="db-num">{text}</span></td>'
    )


#: Groupes thématiques de métriques (ordre = ordre d'affichage canonique).
#: ``(clé, (libellé FR, EN), {métriques})`` — calque « Par moteur » du design.
_METRIC_GROUPS: tuple[tuple[str, tuple[str, str], frozenset[str]], ...] = (
    ("char", ("Erreur · caractère", "Character error"),
     frozenset({"cer", "cer_diplo", "cmer"})),
    ("accuracy", ("Exactitude", "Accuracy"),
     frozenset({"char_accuracy", "word_accuracy", "fca"})),
    ("word", ("Erreur · mot", "Word error"),
     frozenset({"wer", "mer", "wil"})),
    ("search", ("Recherche · sac de mots", "Bag-of-words search"),
     frozenset({"bow_precision", "bow_recall", "bow_f1"})),
    ("philo", ("Philologique", "Philological"),
     frozenset({"diacritic_err", "mufi_err"})),
    ("trust", ("Fiabilité documentaire", "Document reliability"),
     frozenset({"searchability", "unanchored_trigrams", "air", "hcpr"})),
    ("struct", ("Structuré", "Structured"),
     frozenset({"numseq_strict", "numseq_value", "region_cer", "region_detection"})),
)
_GROUP_OF: dict[str, tuple[str, tuple[str, str]]] = {
    metric: (key, label)
    for key, label, members in _METRIC_GROUPS
    for metric in members
}


def is_agreement_view(result: RunResult, view: str) -> bool:
    """La vue compare-t-elle à une référence OCR, d'après le manifeste (D-438) ?"""
    return any(
        v.name == view and v.against_ocr_reference for v in result.manifest.view_specs
    )


#: Les mêmes groupes contre une **référence OCR** : un écart, pas une erreur (D-438).
_AGREEMENT_GROUPS: dict[str, tuple[str, str]] = {
    "char": ("Écart · caractère", "Character distance"),
    "word": ("Écart · mot", "Word distance"),
}


def group_header_row(
    metrics: list[str],
    lang: str,
    *,
    lead: int = 0,
    trail: int = 0,
    agreement: bool = False,
) -> str:
    """Rangée de **super-en-têtes** thématiques au-dessus des colonnes de métriques.

    Fusionne les métriques **consécutives** d'un même groupe en une cellule
    ``colspan`` (les profils sont déjà ordonnés par thème). ``lead``/``trail`` =
    nombre de colonnes hors-métrique à gauche/droite (#, moteur, dispersion…) →
    cellules vides de cadrage. Une métrique hors groupe connu → cellule vide."""
    cells: list[str] = []
    if lead:
        cells.append(f'<th colspan="{lead}"></th>')
    i = 0
    while i < len(metrics):
        entry = _GROUP_OF.get(metrics[i])
        if entry is None:
            cells.append("<th></th>")
            i += 1
            continue
        key, label = entry
        span = 1
        while i + span < len(metrics):
            nxt = _GROUP_OF.get(metrics[i + span])
            if nxt is None or nxt[0] != key:
                break
            span += 1
        if agreement:
            label = _AGREEMENT_GROUPS.get(key, label)
        text = label[1] if lang == "en" else label[0]
        cells.append(
            f'<th class="grp-head" colspan="{span}">{escape(text)}</th>'
        )
        i += span
    if trail:
        cells.append(f'<th colspan="{trail}"></th>')
    return f'<tr class="grp-row">{"".join(cells)}</tr>'


def bar_legend(lang: str) -> str:
    """Légende de la **teinte** des cellules (position sur l'axe de la métrique).

    Le canon teinte chaque cellule à **échelle commune par colonne** — sans
    légende, le lecteur ne sait pas ce que code l'intensité."""
    fr = (
        '<p class="muted bar-legend">La teinte de chaque cellule indique sa '
        "position sur l'axe de la métrique — échelle commune par colonne.</p>\n"
    )
    en = (
        '<p class="muted bar-legend">Each cell\'s tint shows its position '
        "on the metric's axis — common scale per column.</p>\n"
    )
    return en if lang == "en" else fr


#: Libellés **courts** d'en-tête de colonne — le super-en-tête de groupe porte le
#: contexte (« Recherche · sac de mots » → P/R/F1), le nom complet reste au survol
#: (glossaire). Réduit fortement la largeur des colonnes (cf. L2-a). Métrique
#: absente = clé brute (les noms déjà courts : cer/wer/mer/air…).
_METRIC_SHORT: dict[str, str] = {
    "cer_diplo": "cer·d",
    "char_accuracy": "car.",
    "word_accuracy": "mot",
    "bow_precision": "P",
    "bow_recall": "R",
    "bow_f1": "F1",
    "searchability": "rappel·ft",
    "unanchored_trigrams": "non-ancré",
    "diacritic_err": "diacr.",
    "mufi_err": "MUFI",
    "region_cer": "CER rég.",
    "region_detection": "F1 rég.",
    "numseq_strict": "num·s",
    "numseq_value": "num·v",
}


def metric_short_label(metric: str) -> str:
    """Libellé court d'affichage d'une métrique (clé brute si non répertoriée)."""
    return _METRIC_SHORT.get(metric, metric)


def metric_th(metric: str, lang: str, *, sortable: bool = False) -> str:
    """En-tête de colonne de métrique : libellé + **définition au survol** (E1,
    depuis le glossaire) + **affordance de tri** (si ``sortable``) + la marque
    d'une métrique adaptée ou exploratoire (D-289).

    Le tri est câblé client-side par ``report.js`` (réordonne des lignes déjà
    rendues) ; sans JS, l'en-tête reste un libellé avec son ``title``."""
    entry = load_glossary(lang).get(metric)
    title = ""
    if entry:
        title = f"{entry.get('title', '')} — {entry.get('definition', '')}".strip(" —")
    title_attr = f' title="{escape(title)}"' if title else ""
    cls = "num-cell" + (" has-def" if title else "") + (" sortable" if sortable else "")
    arrow = ' <span class="th-sort" aria-hidden="true">↕</span>' if sortable else ""
    sort_attr = ' aria-sort="none"' if sortable else ""
    label = escape(metric_short_label(metric)) + category_mark(metric, lang)
    return f'<th class="{cls}"{title_attr}{sort_attr}>{label}{arrow}</th>'


__all__ = [
    "bar_cell",
    "bar_legend",
    "col_max",
    "format_value",
    "global_ranking",
    "global_support",
    "group_header_row",
    "is_displayed",
    "metric_short_label",
    "metric_th",
    "nonempty_metric_indices",
    "ordered_unique",
    "other_quality",
    "other_quality_legend",
    "quality_legend",
    "quality_names",
]
