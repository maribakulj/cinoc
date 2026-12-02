"""``preserves_region_ids`` fait partie de la définition **calculée** (§ 2.4 d).

Un record relu du cache ne garde pas la déclaration d'un module qui n'est plus la
sienne : la filiation d'une mise en page se lit dans la définition du record
(``StepDefinition.preserves_region_ids``), et une étape dont la déclaration a changé
depuis (même brique, mêmes sources, attribut autre) est **refusée** à la reprise et
réexécutée — comme l'est un record dont les sources ont changé.
"""

from __future__ import annotations

from pathlib import Path

from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.result import RunResult
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance._correspondance import (
    alto,
    brique_layout,
    chaine_filiale,
)
from tests.adversarial.etape._etape import Appel, Brique, lancer

VT = alto([("r1", (0, 0, 100, 50), "alpha"), ("r2", (0, 60, 100, 100), "beta")])


def _spec(dossier: Path, brique: Brique) -> RunSpec:
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "d1.png").write_bytes(b"\x89PNG stub d1")
    (dossier / "d1.xml").write_bytes(VT)
    document = DocumentRef(
        id="d1",
        image_uri=str(dossier / "d1.png"),
        ground_truths=(GroundTruthRef(type=T.LAYOUT, uri=str(dossier / "d1.xml")),),
    )
    return RunSpec(
        run_id="ce-reprise",
        corpus=CorpusSpec(name="ce", documents=(document,)),
        pipelines=(chaine_filiale(brique),),
        evaluation=EvaluationSpec(
            views=(
                EvaluationView(
                    name="structure",
                    candidate_types=frozenset({T.LAYOUT}),
                    metric_names=("region_detection",),
                ),
            )
        ),
    )


def _lancer(
    dossier: Path, cache: Path, *, declare: bool, mode: str, appels: list[int]
) -> RunResult:
    def contenu(appel: Appel) -> bytes:
        appels.append(1)
        return appel.entree(T.LAYOUT)

    brique = brique_layout("ce_decl", contenu, entree=T.LAYOUT, declare=declare)
    return lancer(_spec(dossier, brique), [brique], cache=cache, mode=mode)


def _applicabilite(resultat: RunResult) -> str | None:
    (entree,) = resultat.documents
    return entree.scores[0].applicability


def test_une_declaration_changee_refuse_le_record_du_cache(tmp_path: Path) -> None:
    cache, appels = tmp_path / "cache", []  # type: ignore[var-annotated]
    premier = _lancer(tmp_path / "c", cache, declare=True, mode="fresh", appels=appels)
    assert _applicabilite(premier) == "regions_inherited"
    assert len(appels) == 1
    # Même brique, mêmes sources, mais la déclaration n'est plus la même : le record
    # de la reprise ne garde pas l'ancienne — il est refusé, l'étape réexécutée.
    second = _lancer(tmp_path / "c", cache, declare=False, mode="resume", appels=appels)
    assert len(appels) == 2
    assert _applicabilite(second) == "applicable"
    # Témoin : même déclaration, le record est relu.
    _lancer(tmp_path / "c", cache, declare=False, mode="resume", appels=appels)
    assert len(appels) == 2
