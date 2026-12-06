"""La mise en page d'une page, dessinée dans sa fiche (D-335) — couche 7, lecture
pure du payload ``layout_views``.

Sur l'image de la page, un SVG : les régions de la vérité terrain et celles du
pipeline choisi. Trois lectures, au choix (``report.js`` ; sans JS, la première) :

- **erreurs** : chaque région de la VT colorée par ce que la sortie en fait
  (appariée, fusionnée, découpée, mal délimitée, manquée), et chaque région de la
  sortie par ce qu'elle est (appariée, fusionne, fragment, mal délimitée, en trop)
  — la bijection et les relations des métriques, jamais recalculées ici ;
- **types** : la typologie déclarée de chaque région, en vocabulaire commun ; un
  pipeline qui ne déclare aucun type le dit ;
- **ordre et articles** : la couleur de l'article (groupe ordonné) de chaque
  région, son rang de lecture dans l'article, et le chemin de lecture.

Sous l'image, la **description logique** : l'ordre de lecture de la VT et de la
sortie, en listes emboîtées (articles, régions, types, début du texte de la VT).
Aucune prose générée : des libellés fixes et les données du payload.
"""

from __future__ import annotations

from collections.abc import Iterator

from cinoc.evaluation.layout_views import TEXT_TYPES
from cinoc.evaluation.qc_payloads import (
    LayoutLayerView,
    LayoutPageView,
    LayoutViewsPayload,
    OutlineGroup,
)
from cinoc.evaluation.result import RunResult
from cinoc.reports._numbers import fmt_pct
from cinoc.reports.html import escape, localized

#: Libellés des catégories (``evaluation.region_types.CATEGORIES``).
CATEGORY_LABELS: dict[str, tuple[str, str]] = {
    "main_text": ("texte principal", "main text"),
    "text": ("texte, sans type", "text, untyped"),
    "title": ("titre", "title"),
    "running_title": ("titre courant", "running title"),
    "page_number": ("numéro de page", "page number"),
    "note": ("note", "note"),
    "caption": ("légende", "caption"),
    "signature": ("signature", "signature"),
    "table": ("tableau", "table"),
    "illustration": ("illustration", "illustration"),
    "decoration": ("décor", "decoration"),
    "advertisement": ("publicité", "advertisement"),
    "other": ("autre", "other"),
    "untyped": ("sans type", "untyped"),
}
_TRUTH_STATUS = {
    "a": ("appariée", "matched"),
    "f": ("fusionnée avec une voisine", "merged with a neighbour"),
    "d": ("découpée", "split"),
    "i": ("mal délimitée", "misaligned"),
    "m": ("manquée", "missed"),
}
_OUTPUT_STATUS = {
    "a": ("appariée", "matched"),
    "f": ("fusionne plusieurs zones", "merges several regions"),
    "d": ("fragment d'une zone découpée", "fragment of a split region"),
    "i": ("mal délimitée", "misaligned"),
    "e": ("en trop", "spurious"),
}
#: Couleurs d'article : ``g0`` … ``g7`` (``report.css``), cycliques.
_GROUP_COLOURS = 8


def layout_views(result: RunResult) -> LayoutViewsPayload | None:
    """Le payload ``layout_views`` du run, s'il y en a un."""
    return next(
        (
            a.payload
            for a in result.analyses
            if isinstance(a.payload, LayoutViewsPayload)
        ),
        None,
    )


def _label(table: dict[str, tuple[str, str]], key: str, lang: str) -> str:
    return localized(lang, *table.get(key, (key, key)))


def _letters(k: int) -> str:
    """A, B, …, Z, AA, AB… : le nom du ``k``-ième article."""
    name = ""
    k += 1
    while k:
        k, rest = divmod(k - 1, 26)
        name = chr(65 + rest) + name
    return name


def _flat(items: tuple[int | OutlineGroup, ...]) -> Iterator[int]:
    for item in items:
        if isinstance(item, int):
            yield item
        else:
            yield from _flat(item.members)


class _Structure:
    """La lecture d'un ``outline`` : ses articles (les groupes ordonnés, sous les
    groupes non ordonnés qui les réunissent), le libellé de chaque région (lettre
    de l'article et rang, ou rang à la racine) et les chemins de lecture."""

    def __init__(self, outline: tuple[int | OutlineGroup, ...]) -> None:
        self.label: dict[int, str] = {}
        self.group: dict[int, int] = {}
        self.chains: list[tuple[int, list[int]]] = []
        self.articles: list[tuple[int, list[int]]] = []
        root: list[int] = []
        self._walk(outline, root, ordered=True)
        for rank, unit in enumerate(root, start=1):
            self.label[unit] = str(rank)
        if len(root) > 1:
            self.chains.append((-1, root))

    def _walk(
        self, items: tuple[int | OutlineGroup, ...], root: list[int], *, ordered: bool
    ) -> None:
        for item in items:
            if isinstance(item, int):
                if ordered:
                    root.append(item)
                else:
                    self.label[item] = ""
            elif item.ordered:
                k = len(self.articles)
                units = list(_flat(item.members))
                self.articles.append((k, units))
                for rank, unit in enumerate(units, start=1):
                    self.label[unit] = f"{_letters(k)}{rank}"
                    self.group[unit] = k
                if len(units) > 1:
                    self.chains.append((k, units))
            else:
                self._walk(item.members, root, ordered=False)


def _rect(box: tuple[int, int, int, int], cls: str, title: str = "") -> str:
    x0, y0, x1, y1 = box
    head = (
        f'<rect x="{x0}" y="{y0}" width="{max(1, x1 - x0)}" '
        f'height="{max(1, y1 - y0)}" class="{cls}"'
    )
    return f"{head}><title>{escape(title)}</title></rect>" if title else head + "/>"


def _gclass(structure: _Structure, unit: int) -> str:
    k = structure.group.get(unit)
    return "" if k is None else f" g{k % _GROUP_COLOURS}"


def _order_layer(layer: LayoutLayerView, structure: _Structure, attrs: str) -> str:
    """Chemins de lecture et rangs d'un calque (lecture « ordre et articles »)."""
    n = len(layer.boxes)
    parts = []
    for k, units in structure.chains:
        points = " ".join(
            f"{(b[0] + b[2]) // 2},{(b[1] + b[3]) // 2}"
            for b in (layer.boxes[u] for u in units if u < n)
        )
        cls = "seg-path" + ("" if k < 0 else f" g{k % _GROUP_COLOURS}")
        parts.append(f'<polyline points="{points}" class="{cls}"/>')
    for unit, label in sorted(structure.label.items()):
        if label and unit < n:
            x0, y0 = layer.boxes[unit][:2]
            parts.append(
                f'<text x="{x0 + 3}" y="{y0 + 14}" class="seg-num">'
                f"{escape(label)}</text>"
            )
    return f'<g class="seg-ord"{attrs}>{"".join(parts)}</g>'


def _show(name: str, first: str) -> tuple[str, str]:
    """Les attributs d'un élément propre au pipeline ``name`` : SVG et HTML ;
    caché tant qu'un autre pipeline est choisi (``first`` sans JS)."""
    hidden = name != first
    return (
        f' data-for="{escape(name)}"' + (' display="none"' if hidden else ""),
        f' data-for="{escape(name)}"' + (" hidden" if hidden else ""),
    )


def _svg(page: LayoutPageView, image: str | None, first: str, lang: str) -> str:
    truth, outputs = page.layers[0], page.layers[1:]
    height = truth.height
    background = (
        f'<image href="{escape(image)}" width="1000" height="{height}" '
        'preserveAspectRatio="none"/>'
        if image
        else ""
    )
    t_structure = _Structure(truth.outline)
    truth_rects = "".join(
        _rect(
            box,
            f"c-{truth.categories[i]}{_gclass(t_structure, i)}",
            " · ".join(
                x
                for x in (
                    _label(CATEGORY_LABELS, truth.categories[i], lang),
                    t_structure.label.get(i, ""),
                    f"« {truth.excerpts[i]} »"
                    if truth.excerpts and truth.excerpts[i]
                    else "",
                )
                if x
            ),
        )
        for i, box in enumerate(truth.boxes)
    )
    layers = [
        f'<g class="seg-truth">{truth_rects}</g>',
        _order_layer(truth, t_structure, ' data-truth=""'),
    ]
    for layer in outputs:
        svg_attrs, _ = _show(layer.name, first)
        statuses = "".join(
            _rect(truth.boxes[i], f"s-{s}")
            for i, s in enumerate(layer.truth_status)
            if i < len(truth.boxes)
        )
        structure = _Structure(layer.outline)
        rects = "".join(
            _rect(
                box,
                f"s-{layer.status[j]} c-{layer.categories[j]}{_gclass(structure, j)}",
                f"{layer.name} · "
                f"{_label(CATEGORY_LABELS, layer.categories[j], lang)} · "
                f"{_label(_OUTPUT_STATUS, layer.status[j], lang)}",
            )
            for j, box in enumerate(layer.boxes)
        )
        layers += [
            f'<g class="seg-tstat"{svg_attrs}>{statuses}</g>',
            f'<g class="seg-out"{svg_attrs}>{rects}</g>',
            _order_layer(layer, structure, svg_attrs),
        ]
    return (
        f'<svg class="dd-fac-img seg-svg" viewBox="0 0 1000 {height}" role="img" '
        f'aria-label="{escape(page.document_id)}">{background}{"".join(layers)}</svg>'
    )


def _chip(category: str, lang: str) -> str:
    return (
        f'<span class="seg-chip c-{category}">'
        f"{_label(CATEGORY_LABELS, category, lang)}</span>"
    )


def _legends(page: LayoutPageView, first: str, lang: str) -> str:
    truth_items = "".join(
        f'<span class="seg-key t-{k}"></span>{_label(_TRUTH_STATUS, k, lang)}'
        for k in "afdim"
    )
    out_items = "".join(
        f'<span class="seg-key o-{k}"></span>{_label(_OUTPUT_STATUS, k, lang)}'
        for k in "afdie"
    )
    present = sorted(
        {c for layer in page.layers for c in layer.categories},
        key=lambda c: list(CATEGORY_LABELS).index(c) if c in CATEGORY_LABELS else 99,
    )
    notes = []
    for layer in page.layers[1:]:
        _, html_attrs = _show(layer.name, first)
        if not layer.typed:
            notes.append(
                f'<p class="seg-note only-types"{html_attrs}>'
                + localized(
                    lang,
                    f"<code>{escape(layer.name)}</code> ne déclare aucun type de "
                    "zone de texte (titre, texte principal…) : pas d'OLR.",
                    f"<code>{escape(layer.name)}</code> declares no text region "
                    "type (title, main text…): no OLR.",
                )
                + "</p>"
            )
        if not any(isinstance(m, OutlineGroup) for m in layer.outline):
            notes.append(
                f'<p class="seg-note only-order"{html_attrs}>'
                + localized(
                    lang,
                    f"<code>{escape(layer.name)}</code> ne déclare aucun article : "
                    "son ordre de lecture est à plat.",
                    f"<code>{escape(layer.name)}</code> declares no article: its "
                    "reading order is flat.",
                )
                + "</p>"
            )
    return (
        '<div class="seg-legend">'
        '<div class="only-errors"><b>'
        f"{localized(lang, 'Vérité terrain', 'Ground truth')}"
        f"</b> {truth_items}</div>"
        f'<div class="only-errors"><b>{localized(lang, "Sortie", "Output")}</b> '
        f"{out_items}</div>"
        f'<div class="only-types">{"".join(_chip(c, lang) for c in present)}</div>'
        '<div class="only-order">'
        + localized(
            lang,
            "Couleur : l'article (groupe ordonné de l'ordre de lecture) ; A3 : "
            "troisième zone de l'article A ; trait : le chemin de lecture — celui "
            "de la vérité terrain quand elle est affichée, sinon celui de la sortie.",
            "Colour: the article (ordered group of the reading order); A3: third "
            "region of article A; line: the reading path — the ground truth's when "
            "it is shown, otherwise the output's.",
        )
        + f"</div>{''.join(notes)}</div>"
    )


def _outline_items(
    layer: LayoutLayerView,
    truth: LayoutLayerView,
    items: tuple[int | OutlineGroup, ...],
    structure: _Structure,
    lang: str,
) -> str:
    out = []
    for item in items:
        if isinstance(item, OutlineGroup):
            inner = _outline_items(layer, truth, item.members, structure, lang)
            first = next(_flat(item.members), None)
            k = None if first is None else structure.group.get(first)
            head = (
                localized(lang, "sans ordre déclaré", "no declared order")
                if not item.ordered or k is None
                else localized(lang, f"article {_letters(k)}", f"article {_letters(k)}")
            )
            cls = "" if k is None or not item.ordered else f" g{k % _GROUP_COLOURS}"
            tag = "ol" if item.ordered else "ul"
            out.append(
                f'<li><span class="seg-art{cls}">{head}</span>'
                f"<{tag}>{inner}</{tag}></li>"
            )
            continue
        if item >= len(layer.categories):
            continue
        text = ""
        if layer is truth and truth.excerpts:
            text = truth.excerpts[item]
        elif layer.pairs and layer.pairs[item] >= 0 and truth.excerpts:
            if layer.pairs[item] < len(truth.excerpts):
                paired = truth.excerpts[layer.pairs[item]]
                text = "≈ " + paired if paired else ""
        status = (
            ' <span class="muted">'
            f"{_label(_OUTPUT_STATUS, layer.status[item], lang)}</span>"
            if layer.status
            else ""
        )
        label = structure.label.get(item, "")
        out.append(
            f"<li>{_chip(layer.categories[item], lang)}"
            + (f" <b>{escape(label)}</b>" if label else "")
            + (f" « {escape(text)} »" if text else "")
            + f"{status}</li>"
        )
    return "".join(out)


def _top(outline: tuple[int | OutlineGroup, ...]) -> tuple[int | OutlineGroup, ...]:
    """Le niveau montré d'un ordre : un groupe non ordonné de premier niveau qui
    réunit d'autres groupes (la racine d'un PAGE, qui tient les articles) est
    déplié ; un groupe de zones seules (un bandeau, les zones hors de l'ordre)
    reste un groupe."""
    out: list[int | OutlineGroup] = []
    for item in outline:
        if (
            isinstance(item, OutlineGroup)
            and not item.ordered
            and any(isinstance(m, OutlineGroup) for m in item.members)
        ):
            out.extend(item.members)
        else:
            out.append(item)
    return tuple(out)


def _outline(page: LayoutPageView, first: str, lang: str) -> str:
    truth = page.layers[0]
    columns = [
        '<div class="seg-ocol"><div class="drill-caption">'
        f"{localized(lang, 'Vérité terrain', 'Ground truth')}</div>"
        f'<ol class="seg-ol">'
        + _outline_items(
            truth, truth, _top(truth.outline), _Structure(truth.outline), lang
        )
        + "</ol></div>"
    ]
    for layer in page.layers[1:]:
        _, html_attrs = _show(layer.name, first)
        items = _outline_items(
            layer, truth, _top(layer.outline), _Structure(layer.outline), lang
        )
        columns.append(
            f'<div class="seg-ocol"{html_attrs}><div class="drill-caption">'
            f"<code>{escape(layer.name)}</code></div>"
            f'<ol class="seg-ol">{items}</ol></div>'
        )
    summary = localized(
        lang,
        "Description logique (ordre de lecture, articles, types)",
        "Logical description (reading order, articles, types)",
    )
    return (
        f'<details class="seg-outline"><summary>{summary}</summary>'
        f'<div class="seg-ocols">{"".join(columns)}</div></details>'
    )


def layout_block(page: LayoutPageView, image: str | None, full: str, lang: str) -> str:
    """La mise en page de ``page`` dans sa fiche : commandes, SVG zoomable sur
    l'image (``image``, ou aucune), légendes et description logique. ``full`` : le
    lien vers l'image entière, déjà rendu (ou vide)."""
    if not page.layers:
        return ""
    outputs = page.layers[1:]
    first = outputs[0].name if outputs else ""
    on = ' class="on"'
    engines = "".join(
        f'<button type="button" data-seg-engine="{escape(layer.name)}"'
        f"{on if layer.name == first else ''}>{escape(layer.name)}</button>"
        for layer in outputs
    )
    modes = "".join(
        f'<button type="button" data-seg-mode="{mode}"'
        f"{on if mode == 'errors' else ''}>{localized(lang, fr, en)}</button>"
        for mode, fr, en in (
            ("errors", "Erreurs", "Errors"),
            ("types", "Types de zones", "Region types"),
            ("order", "Ordre et articles", "Order and articles"),
        )
    )
    truth_btn = localized(lang, "Vérité terrain", "Ground truth")
    truncated = any(layer.truncated for layer in page.layers)
    caption = localized(lang, "Mise en page", "Layout")
    zin = localized(lang, "Zoom avant", "Zoom in")
    zout = localized(lang, "Zoom arrière", "Zoom out")
    zreset = localized(lang, "Réinitialiser le zoom", "Reset zoom")
    return (
        '<div class="dd-fac-top seg-view" data-mode="errors" '
        f'data-engine="{escape(first)}">'
        f'<div class="drill-caption">{caption}{full}'
        + (localized(lang, " — tronquée", " — truncated") if truncated else "")
        + "</div>"
        f'<div class="seg-ctl"><span>{localized(lang, "Sortie", "Output")}</span>'
        f"{engines}<span>{localized(lang, 'Lecture', 'Reading')}</span>{modes}"
        f'<button type="button" data-seg-truth aria-pressed="true" class="on">'
        f"{truth_btn}</button></div>"
        f'<div class="dd-fac-zoom">{_svg(page, image, first, lang)}'
        '<div class="dd-zoom-ctl">'
        f'<button type="button" data-zoom="out" aria-label="{zout}">−</button>'
        f'<button type="button" data-zoom="reset" aria-label="{zreset}">⤢</button>'
        f'<button type="button" data-zoom="in" aria-label="{zin}">+</button>'
        "</div></div>"
        f"{_legends(page, first, lang)}{_outline(page, first, lang)}</div>"
    )


def type_agreement(payload: LayoutViewsPayload, lang: str) -> str:
    """Le tableau de la typologie des paires : par pipeline, les paires, la part
    dont le type de la sortie est celui de la VT, et les confusions les plus
    fréquentes. Un pipeline qui ne déclare aucun type le dit."""
    by_pipeline: dict[str, list[tuple[str, str, int]]] = {}
    for row in payload.types:
        by_pipeline.setdefault(row.pipeline, []).append(
            (row.truth, row.output, row.count)
        )
    if not by_pipeline:
        return ""
    head = (
        localized(lang, "Pipeline", "Pipeline"),
        localized(lang, "Paires", "Pairs"),
        localized(lang, "Même type", "Same type"),
        localized(lang, "Confusions les plus fréquentes", "Most frequent confusions"),
    )
    rows = []
    for pipeline, cells in sorted(by_pipeline.items()):
        total = sum(n for _, _, n in cells)
        untyped = not any(o in TEXT_TYPES for _, o, _ in cells)
        same = sum(n for t, o, n in cells if t == o)
        confusions = sorted(
            ((n, t, o) for t, o, n in cells if t != o),
            key=lambda x: (-x[0], x[1], x[2]),
        )[:4]
        if untyped:
            share = localized(
                lang, "aucun type de zone de texte", "no text region type"
            )
            detail = ""
        else:
            share = f"{same} ({fmt_pct(same / total, lang)})"
            detail = " ; ".join(
                f"{_label(CATEGORY_LABELS, t, lang)} → "
                f"{_label(CATEGORY_LABELS, o, lang)} ({n})"
                for n, t, o in confusions
            )
        rows.append(
            f"<tr><td><code>{escape(pipeline)}</code></td><td>{total}</td>"
            f"<td>{share}</td><td>{detail}</td></tr>"
        )
    return (
        '<table class="data"><thead><tr>'
        + "".join(f"<th>{escape(h)}</th>" for h in head)
        + f"</tr></thead><tbody>{''.join(rows)}</tbody></table>\n"
    )


__all__ = ["CATEGORY_LABELS", "layout_block", "layout_views", "type_agreement"]
