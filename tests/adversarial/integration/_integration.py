"""Outillage de la validation d'intégration (§ 5, « Validation d'intégration »).

Ce que le contrat fixe (CONTRATS.md § 5, 02/12) et que les tests lisent par son nom :
``level_absent`` (axe 1, niveau absent d'un document) distinct de ``not_in_view``
(propriété du pipeline) ; les qualificatifs ``unlocalized_reference``,
``unlocalized_hypothesis``, ``order_by_id`` ; ``served_models`` (``None`` inconnu,
``()`` local) ; la section « Limites connues » de ``docs/guide.md``.

Ce qu'il ne fixe pas : le balisage HTML du rapport. ``elements_courts`` lit le texte
**visible** du rapport par éléments courts (un élément qui regroupe tout un
document ne prouve rien) et les tests y cherchent un élément qui porte à la fois
le pipeline, le motif ou le qualificatif, et son nombre.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from html.parser import HTMLParser
from pathlib import Path
from typing import get_args

from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.pipeline import PipelineSpec
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.result import Applicability, RunResult
from tests.adversarial._contrat import ContratNonImplemente
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.etape._etape import Brique, lancer

RACINE = Path(__file__).resolve().parents[3]


def exiger_level_absent() -> None:
    """``level_absent`` est une valeur de l'axe 1 (§ 5, validation d'intégration)."""
    if "level_absent" not in get_args(Applicability):
        raise ContratNonImplemente(
            f"Applicability = {get_args(Applicability)} sans 'level_absent' "
            "(CONTRATS.md § 5, vocabulaire de l'axe 1)"
        )


class _Texte(HTMLParser):
    """Le texte visible d'un document HTML, élément par élément."""

    _IGNORES = {"script", "style", "template"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.pile: list[list[str]] = []
        self.ignore = 0
        self.elements: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:  # type: ignore[type-arg]
        if tag in self._IGNORES:
            self.ignore += 1
        self.pile.append([])

    def handle_endtag(self, tag: str) -> None:
        if tag in self._IGNORES:
            self.ignore -= 1
        if self.pile:
            morceaux = self.pile.pop()
            texte = " ".join(" ".join(morceaux).split())
            if texte:
                self.elements.append(texte)
                if self.pile:
                    self.pile[-1].append(texte)

    def handle_data(self, data: str) -> None:
        if not self.ignore and self.pile:
            self.pile[-1].append(data)


def elements_courts(html: str, maximum: int = 600) -> list[str]:
    """Textes visibles des éléments de moins de ``maximum`` caractères."""
    analyseur = _Texte()
    analyseur.feed(html)
    return [e for e in analyseur.elements if len(e) <= maximum]


def un_element_porte(elements: Sequence[str], *motifs: str) -> bool:
    """Vrai si un élément court contient **chaque** motif (expressions régulières)."""
    return any(all(re.search(m, e) for m in motifs) for e in elements)


def lancer_vue(
    dossier: Path,
    *,
    pipelines: Sequence[PipelineSpec],
    briques: Sequence[Brique],
    verite: bytes,
    type_verite=T.LAYOUT,  # type: ignore[no-untyped-def]
    nom_verite: str = "d1.gt.json",
    candidats: frozenset = frozenset({T.LAYOUT}),  # type: ignore[type-arg]
    metriques: Sequence[str] = ("region_cer", "region_detection"),
    vue: str = "structure",
    adapter_kwargs: dict | None = None,  # type: ignore[type-arg]
) -> RunResult:
    """Un document ``d1`` (vérité terrain ``verite`` de type ``type_verite``) et des
    pipelines ; une vue sur ``candidats``."""
    dossier.mkdir(parents=True, exist_ok=True)
    image = dossier / "d1.png"
    image.write_bytes(b"\x89PNG stub d1")
    gt = dossier / nom_verite
    gt.write_bytes(verite)
    document = DocumentRef(
        id="d1",
        image_uri=str(image),
        ground_truths=(GroundTruthRef(type=type_verite, uri=str(gt)),),
    )
    spec = RunSpec(
        run_id="ce-integration",
        corpus=CorpusSpec(name="ce", documents=(document,)),
        pipelines=tuple(pipelines),
        adapter_kwargs=adapter_kwargs or {},
        evaluation=EvaluationSpec(
            views=(
                EvaluationView(
                    name=vue, candidate_types=candidats, metric_names=tuple(metriques)
                ),
            )
        ),
    )
    return lancer(spec, list(briques))


def scores(resultat: RunResult, pipeline: str, vue: str = "structure") -> dict:  # type: ignore[type-arg]
    """``{métrique : MetricScore}`` du document d1 pour ``pipeline`` sous ``vue``."""
    (entree,) = [
        e
        for e in resultat.documents
        if (e.pipeline, e.view, e.document_id) == (pipeline, vue, "d1")
    ]
    return {s.metric: s for s in entree.scores}
