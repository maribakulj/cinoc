"""La page « Document » d'un rapport servi (couche 8) : l'image, les lignes de
VT où tombent des occurrences, chaque ligne face à ce que les chaînes y lisent, et
l'avis qu'on en donne. Tout est rendu par le serveur ; ``page.js`` n'ajoute que le
clavier, l'agrandissement et la ligne choisie.

Transport mince de ``cinoc.app.document_errors`` (D-409, D-440) : ce module
découpe les textes aux positions que l'index a rangées et pose les boîtes que
l'index a vérifiées ; il ne calcule ni ne devine rien. Une différence **tolérée** a ses
positions dans les textes **avant** le profil : elle est listée à part, jamais
marquée dans le texte comparé.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlencode

from cinoc.app.document_errors import DocumentErrors, UnitErrors, document_errors
from cinoc.app.error_index import ErrorIndexError, OccurrenceRow, index_path_for
from cinoc.app.layered_page import LayerQuery, Reading, layer_plan
from cinoc.app.notebook import RUN_STATUSES, Note, list_notes
from cinoc.app.results import RunResultError, load_run_result
from cinoc.app.run_pages import PageOrder, run_pages
from cinoc.interfaces.web.i18n import strings_for
from cinoc.interfaces.web.routers._errors_page import anchor, occurrence_anchor
from cinoc.interfaces.web.routers._runs_page import run_title

#: Une portion d'un texte : son texte, et l'ancre de l'occurrence qu'elle est
#: (``None`` : texte juste). Une portion vide marque une occurrence sans
#: caractère de ce côté (une insertion côté VT, une suppression côté sortie).
Segment = tuple[str, str | None]


@dataclass(frozen=True)
class PageChoice:
    """Ce que l'URL choisit : la vue, la chaîne lue, l'ordre des pages, et pour
    les calques le pipeline dessiné et sa lecture (D-429)."""

    view: str | None = None
    pipeline: str | None = None
    order: PageOrder = "page"
    layer: str | None = None
    reading: Reading = "status"


def document_page_context(
    name: str, origin: Path, document: str, choice: PageChoice, lang: str
) -> dict[str, object]:
    """Le contexte de ``document.html`` : la page et ses voisines, son carnet, et
    ce que l'index sait de ses lignes — sans index, l'image et le carnet restent."""
    t = strings_for(lang)
    base = f"/reports/{quote(name, safe='')}"
    page = f"{base}/document/{quote(document, safe='')}"
    context: dict[str, object] = {
        "report_name": name,
        "run_title": name,
        "report_href": f"{base}?lang={lang}",
        "document": document,
        "errors_href": f"{base}/errors?"
        + urlencode({"document": document, "lang": lang}),
        "kinds": {k: t[f"errors_kind_{k}"] for k in _KINDS},
        "problem": None,
        "missing": not index_path_for(origin).is_file(),
        "build_command": f"cinoc errors build {origin.name} "
        "--spec <config.yaml> --resume-dir <cache>",
        "units": [],
        "lines": [],
        "boxes": [],
        "view_links": {},
        "pipeline_links": {},
        "view": choice.view,
        "unknown": None,
        "seen": None,
        "layers": None,
    }
    try:
        result = load_run_result(origin)
    except RunResultError as exc:
        return {**context, "unknown": str(exc)}
    context["run_title"] = run_title(name, result.manifest.corpus_name)
    listed = run_pages(result, {}, view=choice.view, order=choice.order)
    at, before, after = listed.around(document)
    if at is None:
        return {**context, "unknown": t["doc_unknown"].format(document=document)}

    def link(target: str | None, **changes: str | None) -> str | None:
        """L'URL d'une page avec les choix en cours, ``changes`` appliqués."""
        if target is None:
            return None
        kept = {
            "view": choice.view,
            "pipeline": choice.pipeline,
            "order": choice.order if choice.order != "page" else None,
            "lang": lang,
            **changes,
        }
        return f"{base}/document/{quote(target, safe='')}?" + urlencode(
            {k: v for k, v in kept.items() if v}
        )

    context.update(
        position=t["doc_position"].format(at=at, total=len(listed.pages)),
        prev_href=link(before),
        next_href=link(after),
        pages_href=f"{base}/pages?"
        + urlencode({"order": choice.order, "lang": lang}),
        facsimile=f"{base}/facsimile/{quote(document, safe='')}",
        notes=_notes(origin, document, page, lang),
        statuses={k: t[f"note_status_{k}"] for k in RUN_STATUSES},
        notes_endpoint=f"/api/reports/{quote(name, safe='')}/notes",
    )
    if context["missing"]:
        return context
    context["layers"] = _layers(
        base, origin, document, lang, (choice.layer, choice.reading)
    )
    try:
        # Sans choix, la vue de la liste des pages : les deux montrent les mêmes
        # taux. Elle peut ne pas être indexée pour ce document.
        indexed = document_errors(origin, document, choice.view or None)
        seen = (
            document_errors(origin, document, listed.view)
            if not choice.view and listed.view in indexed.views
            else indexed
        )
    except ErrorIndexError as exc:
        context["problem"] = str(exc)
        return context
    names = [unit.pipeline for unit in seen.units]
    chosen = choice.pipeline if choice.pipeline in names else names[0]
    context.update(
        seen=seen,
        view=seen.view,
        pipeline=chosen,
        view_links={v: link(document, view=v, pipeline=None) for v in seen.views},
        pipeline_links={p: link(document, pipeline=p) for p in names},
        boxes=_boxes(seen),
        lines=_lines(base, seen, chosen),
        units=[_unit(unit) for unit in seen.units if unit.pipeline == chosen],
    )
    return context


def _unit(unit: UnitErrors) -> dict[str, object]:
    """La chaîne lue : ses comptes, ses deux textes entiers, ses différences."""
    return {
        "unit": unit,
        "counts": _counts(unit),
        "reference": _segments(
            unit.reference, [(o.ref_start, o.ref_end, o) for o in unit.occurrences]
        ),
        "hypothesis": _segments(
            unit.hypothesis, [(o.hyp_start, o.hyp_end, o) for o in unit.occurrences]
        ),
        "rows": [(o, anchor(o)) for o in (*unit.occurrences, *unit.tolerated)],
    }


def _lines(base: str, seen: DocumentErrors, chosen: str) -> list[dict[str, object]]:
    """Chaque ligne de la VT, et ce que chaque chaîne y lit. Seule ``chosen`` se
    montre dans la liste ; les autres se montrent sur la ligne choisie."""
    read = {u.pipeline: {row.line: row for row in u.lines} for u in seen.units}
    drawn = {u.pipeline for u in seen.units if u.lines_on_image}
    numbers = sorted({line for rows in read.values() for line in rows})
    out: list[dict[str, object]] = []
    for number in numbers:
        truth = next(rows[number] for rows in read.values() if number in rows)
        image = chosen if chosen in drawn else next(iter(sorted(drawn)), None)
        out.append(
            {
                "line": number,
                "truth": "".join(p.reference for p in truth.pieces).strip("\n"),
                "flagged": number in read[chosen]
                and any(p.rank is not None for p in read[chosen][number].pieces),
                "image": None
                if image is None
                else f"{base}/line/{quote(seen.document, safe='')}?"
                + urlencode({"view": seen.view, "pipeline": image, "line": number}),
                "readings": [
                    {
                        "pipeline": unit.pipeline,
                        "shown": unit.pipeline == chosen,
                        "pieces": [
                            (p, _visible(p.hypothesis), _visible(p.reference))
                            for p in read[unit.pipeline][number].pieces
                        ]
                        if number in read[unit.pipeline]
                        else None,
                        "tolerated": [
                            (_visible(o.reference), _visible(o.hypothesis), o.rule)
                            for o in unit.tolerated
                            if o.line == number
                        ],
                    }
                    for unit in seen.units
                ],
            }
        )
    return out


def _visible(text: str) -> str:
    """Un texte fait de blancs, montré : une espace ou un saut de ligne marqués
    comme erreur ne se verraient pas."""
    return text if text.strip() else text.replace(" ", "␣").replace("\n", "↵")


_KINDS = ("substitution", "deletion", "insertion", "mixed")
_READINGS: tuple[Reading, ...] = ("status", "category", "order")


def _layers(
    base: str,
    origin: Path,
    document: str,
    lang: str,
    chosen: tuple[str | None, Reading],
) -> dict[str, object] | None:
    """La page à calques du document : la VT et un pipeline, l'image servie par
    ``/layers``, la légende du plan, et les liens qui changent de pipeline ou de
    lecture. ``None`` quand l'index ne range aucune zone de ce document."""
    pipeline, reading = chosen
    try:
        probe = layer_plan(origin, document, LayerQuery(layers=("truth",)))
    except ErrorIndexError:
        return None
    shown = pipeline if pipeline in probe.available else probe.available[0]
    plan = layer_plan(
        origin, document, LayerQuery(layers=("truth", shown), reading=reading)
    )
    quoted = quote(document, safe="")
    page = f"{base}/document/{quoted}"
    src = [("layers", "truth"), ("layers", shown), ("reading", reading)]
    return {
        "plan": plan,
        "src": f"{base}/layers/{quoted}?" + urlencode([*src, ("view", plan.view)]),
        "pipelines": {
            p: f"{page}?" + urlencode({"layer": p, "reading": reading, "lang": lang})
            for p in plan.available
        },
        "readings": {
            r: f"{page}?" + urlencode({"layer": shown, "reading": r, "lang": lang})
            for r in _READINGS
        },
        "shown": shown,
    }


def _notes(
    origin: Path, document: str, page: str, lang: str
) -> list[dict[str, object]]:
    """Les notes du document, chaque constat d'agent avec le lien de chacune de
    ses preuves et les verdicts qui lui répondent."""
    notes = list_notes(origin, document)
    verdicts: dict[int, list[Note]] = {}
    for note in notes:
        if note.answers is not None:
            verdicts.setdefault(note.answers, []).append(note)
    shown: list[dict[str, object]] = []
    for note in notes:
        if note.answers is not None:
            continue
        links = []
        for proof in note.evidence:
            target = (
                occurrence_anchor(proof.pipeline, proof.rank)
                if proof.pipeline is not None and proof.rank is not None
                else f"l{proof.line}"
                if proof.line is not None
                else ""
            )
            view = {"view": proof.view} if proof.view else {}
            href = (
                f"{page.rsplit('/', 1)[0]}/{quote(proof.document, safe='')}?"
                + urlencode({**view, "lang": lang})
                + (f"#{target}" if target else "")
            )
            label = ":".join(
                str(x)
                for x in (proof.document, proof.view, proof.pipeline, proof.line)
                if x is not None
            )
            links.append(
                (label + ("" if proof.rank is None else f" #{proof.rank}"), href)
            )
        shown.append(
            {"note": note, "links": links, "verdicts": verdicts.get(note.id, [])}
        )
    return shown


def _boxes(seen: DocumentErrors) -> list[dict[str, object]]:
    """Les lignes de VT sur l'image, en pourcentages, marquées quand une
    occurrence comptée d'une unité dessinable y tombe."""
    flagged = {
        o.line for unit in seen.units if unit.lines_on_image for o in unit.occurrences
    }
    return [
        {
            "line": box.line,
            "flagged": box.line in flagged,
            "style": (
                f"left:{100 * box.left:.3f}%;top:{100 * box.top:.3f}%;"
                f"width:{100 * box.width:.3f}%;height:{100 * box.height:.3f}%"
            ),
        }
        for box in seen.lines
    ]


def _segments(text: str, spans: list[tuple[int, int, OccurrenceRow]]) -> list[Segment]:
    """``text`` découpé aux occurrences (disjointes, dans l'ordre du texte)."""
    out: list[Segment] = []
    cursor = 0
    for start, end, row in sorted(spans, key=lambda s: (s[0], s[1])):
        if start > cursor:
            out.append((text[cursor:start], None))
        out.append((text[start:end], anchor(row)))
        cursor = max(cursor, end)
    if cursor < len(text):
        out.append((text[cursor:], None))
    return out


def _counts(unit: UnitErrors) -> str:
    """S, D, I et la longueur de la VT : la statistique publiée de l'unité."""
    return (
        f"S {unit.substitutions} · D {unit.deletions} · I {unit.insertions} "
        f"/ n {unit.reference_length}"
    )


__all__ = ["PageChoice", "document_page_context"]
