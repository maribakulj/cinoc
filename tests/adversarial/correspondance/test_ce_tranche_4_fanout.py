"""Tranche 4 · le fan-out refuse un layout multipage à image unique (§ 2.4 « Autres »).

« Le fan-out refuse un layout multipage à image unique (décidé). » Le fan-out
(couche 4) reçoit **une** image de page ; un ``CanonicalLayout`` de deux pages
n'a pas deux images. Reconnaître les régions de la page 2 dans l'image de la
page 1 produit un texte juste de forme et faux de fond, sans aucun signal
(``test_la_reassembly``, ``fanout_multipage__une_page_n_est_pas_lue…``).

``_greffer`` (§ 2.4 d) : une ligne de sous-layout à séparateur est scindée, l'étape
porte l'issue ``line_split`` (dernier test).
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


# --------------------------------------------------------------------------
# § 2.4 d : une ligne à séparateur, rendue par un reconnaisseur à LAYOUT
# --------------------------------------------------------------------------


def test_fanout__une_ligne_a_separateur_est_scindee_et_l_etape_le_dit(
    tmp_path: Path,
) -> None:
    """§ 2.4 d (``_greffer``) : une ligne d'un sous-layout dont le texte contient un
    séparateur (``str.splitlines``) est **scindée** en une ligne par partie non
    blanche, ids ``<id de ligne>.<k>``, **sans géométrie ni mots** (la géométrie
    par ligne est inconnue), et l'étape porte l'issue ``line_split``. La vue texte
    est inchangée (``region_cer`` 0 contre la VT) : la ligne reste une ligne pour
    les consommateurs dont le contrat est la ligne.

    Run complet : segmenteur (une région) → reconnaisseur par région qui rend un
    ``LAYOUT`` dont la ligne ``l0`` vaut « ab\\ncd\\nef » ; l'état est relu **du
    disque** (cache). Le rang ``k`` n'est pas fixé par le contrat : le test exige
    des suffixes numériques distincts, dans l'ordre du texte."""
    from cinoc.domain.layout import Line
    from cinoc.domain.pipeline import PipelineSpec, PipelineStep
    from tests.adversarial.applicabilite_echecs._kit import T
    from tests.adversarial.correspondance._correspondance import (
        brique_layout,
        mise_en_page_json,
        monter,
        page,
    )
    from tests.adversarial.etape._etape import empreintes, enregistrements

    texte = "ab\ncd\nef"
    segmentation = CanonicalLayout(
        pages=(page([region("r1", (0, 0, 100, 100))], 100, 100),)
    )
    sous_layout = CanonicalLayout(
        pages=(
            page(
                [
                    region("b", None).model_copy(
                        update={"lines": (Line(id="l0", text=texte),)}
                    )
                ],
                100,
                100,
            ),
        )
    )
    verite = CanonicalLayout(
        pages=(page([region("r1", (0, 0, 100, 100), texte)], 100, 100),)
    )
    segmenteur = brique_layout(
        "ce_segmenteur", lambda _a: mise_en_page_json(segmentation), entree=T.IMAGE
    )
    reconnaisseur = brique_layout(
        "ce_reconnaisseur", lambda _a: mise_en_page_json(sous_layout), entree=T.IMAGE
    )
    chaine = PipelineSpec(
        name="p",
        initial_inputs=(T.IMAGE,),
        steps=(
            PipelineStep(
                id="segment",
                kind="segmentation",
                adapter_name=segmenteur.name,
                input_types=(T.IMAGE,),
                output_types=(T.LAYOUT,),
            ),
            PipelineStep(
                id="recognize",
                kind="recognition",
                adapter_name=reconnaisseur.name,
                input_types=(T.LAYOUT, T.IMAGE),
                output_types=(T.LAYOUT,),
                inputs_from={T.LAYOUT: "segment"},
                fanout=True,
            ),
        ),
    )
    cache = tmp_path / "cache"
    campagne = monter(
        tmp_path / "run",
        verite=mise_en_page_json(verite),
        pipeline_=chaine,
        briques=[segmenteur, reconnaisseur],
        metriques=("region_cer",),
        nom_vt="d1.gt.json",
        cache=cache,
    )
    # la vue texte est inchangée
    assert campagne.comptes_region_cer() == (0, len(texte))

    (record,) = [
        r for r in enregistrements(cache) if r.step_id == "recognize" and r.artefacts
    ]
    assert "line_split" in (record.brut.get("step_issues") or []), record.brut.get(
        "step_issues"
    )
    (layout_brut,) = [a for a in record.artefacts if a.get("type") == "layout"]
    (fichier,) = empreintes(cache)[layout_brut["content_hash"]][:1]
    rempli = CanonicalLayout.model_validate_json(fichier.read_bytes())
    (region_r1,) = rempli.pages[0].regions
    lignes = region_r1.lines
    assert [ligne.text for ligne in lignes] == ["ab", "cd", "ef"]
    assert all(ligne.geometry is None and ligne.words == () for ligne in lignes)
    prefixe = "r1.l0."
    suffixes = [ligne.id[len(prefixe) :] for ligne in lignes if ligne.id]
    assert len(suffixes) == 3 and all(
        ligne.id and ligne.id.startswith(prefixe) for ligne in lignes
    )
    assert all(x.isdigit() for x in suffixes) and len(set(suffixes)) == 3
    assert suffixes == sorted(suffixes, key=int)
