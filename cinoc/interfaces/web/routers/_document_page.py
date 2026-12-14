"""La page « Document » d'un rapport servi (couche 8) : l'image, les lignes de
VT où tombent des occurrences, les deux textes comparés par moteur, chaque
occurrence à sa place — sans script.

Transport mince de ``cinoc.app.document_errors`` (D-409) : ce module découpe
les textes aux positions que l'index a rangées et pose les boîtes que l'index a
vérifiées ; il ne calcule ni ne devine rien. Une différence **tolérée** a ses
positions dans les textes **avant** le profil : elle est listée à part, jamais
marquée dans le texte comparé.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote, urlencode

from cinoc.app.document_errors import DocumentErrors, UnitErrors, document_errors
from cinoc.app.error_index import ErrorIndexError, OccurrenceRow, index_path_for
from cinoc.app.layered_page import LayerQuery, Reading, layer_plan
from cinoc.app.notebook import RUN_STATUSES, Note, list_notes
from cinoc.interfaces.web.i18n import strings_for
from cinoc.interfaces.web.routers._errors_page import anchor, occurrence_anchor

#: Une portion d'un texte : son texte, et l'ancre de l'occurrence qu'elle est
#: (``None`` : texte juste). Une portion vide marque une occurrence sans
#: caractère de ce côté (une insertion côté VT, une suppression côté sortie).
Segment = tuple[str, str | None]


def document_page_context(
    name: str,
    origin: Path,
    document: str,
    view: str | None,
    lang: str,
    layers: tuple[str | None, Reading] = (None, "status"),
) -> dict[str, object]:
    """Le contexte de ``document.html`` ; ``layers`` : le pipeline dont dessiner
    les zones sur la page (le premier si ``None``) et la lecture (D-429)."""
    t = strings_for(lang)
    base = f"/reports/{quote(name, safe='')}"
    quoted = quote(document, safe="")
    context: dict[str, object] = {
        "report_name": name,
        "report_href": f"{base}?lang={lang}",
        "document": document,
        "errors_href": f"{base}/errors?"
        + urlencode({"document": document, "lang": lang}),
        "kinds": {k: t[f"errors_kind_{k}"] for k in _KINDS},
        "problem": None,
        "missing": not index_path_for(origin).is_file(),
        "build_command": f"cinoc errors build {origin.name} "
        "--spec <config.yaml> --resume-dir <cache>",
    }
    if context["missing"]:
        return context
    context["layers"] = _layers(base, origin, document, lang, layers)
    try:
        seen = document_errors(origin, document, view or None)
    except ErrorIndexError as exc:
        context["problem"] = str(exc)
        return context
    page = f"{base}/document/{quoted}"
    context["notes"] = _notes(origin, document, page, lang)
    context["statuses"] = {k: t[f"note_status_{k}"] for k in RUN_STATUSES}
    context["notes_endpoint"] = f"/api/reports/{quote(name, safe='')}/notes"
    context["seen"] = seen
    context["view_links"] = {
        v: f"{page}?{urlencode({'view': v, 'lang': lang})}" for v in seen.views
    }
    context["facsimile"] = f"{base}/facsimile/{quoted}"
    context["boxes"] = _boxes(seen)
    context["units"] = [
        {
            "unit": unit,
            "counts": _counts(unit),
            "reference": _segments(
                unit.reference, [(o.ref_start, o.ref_end, o) for o in unit.occurrences]
            ),
            "hypothesis": _segments(
                unit.hypothesis,
                [(o.hyp_start, o.hyp_end, o) for o in unit.occurrences],
            ),
            "rows": [(o, anchor(o)) for o in (*unit.occurrences, *unit.tolerated)],
        }
        for unit in seen.units
    ]
    return context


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


__all__ = ["document_page_context"]
