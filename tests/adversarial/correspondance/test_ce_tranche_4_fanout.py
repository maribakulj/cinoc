"""Tranche 4 · le fan-out refuse un layout multipage à image unique (§ 2.4 « Autres »).

« Le fan-out refuse un layout multipage à image unique (décidé). » Le fan-out
(couche 4) reçoit **une** image de page ; un ``CanonicalLayout`` de deux pages
n'a pas deux images. Reconnaître les régions de la page 2 dans l'image de la
page 1 produit un texte juste de forme et faux de fond, sans aucun signal
(``test_la_reassembly``, ``fanout_multipage__une_page_n_est_pas_lue…``).

**Question remontée** (voir le rapport) : « ``_greffer`` ne filtre pas les
séparateurs d'une ``LAYOUT`` rendue par un reconnaisseur par région — vu en
tranche 4 » (§ 5, intégration des commits gelés). Le contrat constate le défaut
mais ne dit ni ce que doit devenir une ligne qui contient un séparateur (la
scinder en lignes, la refuser, la laisser) ni où cela se publie : aucun attendu
n'est fixé, donc aucun test n'est écrit.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.errors import CinocError
from cinoc.domain.layout import CanonicalLayout, LayoutPage
from cinoc.pipeline.fanout import run_region_fanout
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import RunContext, StepOutput
from tests.adversarial.correspondance._correspondance import region

pytestmark = pytest.mark.tranche("4")


class _Echo:
    """Reconnaisseur : rend, pour une région, son identifiant comme texte, et
    note l'image qu'il a reçue."""

    name = "echo"
    version = "1"
    input_types = frozenset({ArtifactType.IMAGE})
    output_types = frozenset({ArtifactType.RAW_TEXT})

    def __init__(self, dossier: Path) -> None:
        self._dossier = dossier
        self.images: list[tuple[str, str]] = []

    def execute(self, inputs, params, context, control) -> StepOutput:  # type: ignore[no-untyped-def]
        image = inputs[ArtifactType.IMAGE]
        self.images.append((image.region_id or "?", image.uri or "?"))
        chemin = self._dossier / f"{image.region_id}.txt"
        chemin.write_text(f"T_{image.region_id}", encoding="utf-8")
        return StepOutput(
            artifacts={
                ArtifactType.RAW_TEXT: Artifact(
                    id=f"d:echo:{image.region_id}",
                    document_id="d",
                    type=ArtifactType.RAW_TEXT,
                    uri=str(chemin),
                )
            }
        )


def _contexte(dossier: Path) -> RunContext:
    return RunContext(
        document_id="d", code_version="0", pipeline_name="p", workspace_uri=str(dossier)
    )


def _image(dossier: Path) -> Artifact:
    return Artifact(
        id="d:img",
        document_id="d",
        type=ArtifactType.IMAGE,
        uri=str(dossier / "p1.png"),
    )


def _page(*ids: str) -> LayoutPage:
    return LayoutPage(
        width=100,
        height=100,
        regions=tuple(
            region(i, (0, 10 * k, 40, 10 * k + 8)) for k, i in enumerate(ids)
        ),
    )


def test_fanout__un_layout_multipage_a_image_unique_est_refuse(tmp_path: Path) -> None:
    """Un ``LAYOUT`` de deux pages et **une seule** ``IMAGE`` : le fan-out lève une
    erreur typée (``CinocError``) au lieu de reconnaître les régions de la page 2
    dans l'image de la page 1, et ne fait **aucun** appel de reconnaissance —
    refuser après avoir payé la page 1 n'est pas refuser."""
    layout = CanonicalLayout(pages=(_page("p1a"), _page("p2a")))
    reconnaisseur = _Echo(tmp_path)
    with pytest.raises(CinocError):
        run_region_fanout(
            layout=layout,
            page_image=_image(tmp_path),
            recognizer=reconnaisseur,
            context=_contexte(tmp_path),
            control=RunControl(),
        )
    assert reconnaisseur.images == [], (
        f"le fan-out a lu {reconnaisseur.images} avant de refuser"
    )


def test_fanout__un_layout_d_une_page_reste_accepte(tmp_path: Path) -> None:
    """Contrôle (garde : vert avant et après) : une page, une image — le cas
    ordinaire — se reconnaît région par région, dans l'ordre déclaré."""
    layout = CanonicalLayout(pages=(_page("a", "b"),))
    reconnaisseur = _Echo(tmp_path)
    rempli, _ = run_region_fanout(
        layout=layout,
        page_image=_image(tmp_path),
        recognizer=reconnaisseur,
        context=_contexte(tmp_path),
        control=RunControl(),
    )
    assert [r for r, _ in reconnaisseur.images] == ["a", "b"]
    assert [r.lines[0].text for r in rempli.pages[0].regions] == ["T_a", "T_b"]
