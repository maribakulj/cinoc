"""Intégration · M3, modèle servi (I7) (§ 5, 02/12).

« Une étape qui a facturé (jetons ou coût) sans déclarer ``served_models`` publie
``None`` (inconnu), en succès comme en échec ; ``()`` (local) exige une étape qui ne
facture rien. ``docs/PLUGINS.md`` documente ``served_models``, ``partial`` et
``line_outcomes`` du ``StepOutput``. » Script : ``ce_i7_servi_par_defaut.py``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.run_spec import RunSpec
from cinoc.domain.usage import ResourceUsage
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.etape._etape import (
    Brique,
    echoue,
    etape,
    lancer,
    pipeline,
    texte,
)
from tests.adversarial.integration._integration import RACINE

pytestmark = pytest.mark.tranche("integration")

FACTURE = ResourceUsage(tokens_in=1200, tokens_out=300)


def _modele_servi(dossier: Path, brique: Brique):  # type: ignore[no-untyped-def]
    """``served_models`` publié pour l'étape unique de ``brique``."""
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "d1.png").write_bytes(b"\x89PNG")
    (dossier / "d1.gt.txt").write_text("bonjour")
    spec = RunSpec(
        run_id="i7",
        corpus=CorpusSpec(
            name="c",
            documents=(
                DocumentRef(
                    id="d1",
                    image_uri=str(dossier / "d1.png"),
                    ground_truths=(
                        GroundTruthRef(type=T.RAW_TEXT, uri=str(dossier / "d1.gt.txt")),
                    ),
                ),
            ),
        ),
        pipelines=(pipeline("p", etape("lecture", brique)),),
        evaluation=EvaluationSpec(
            views=(
                EvaluationView(
                    name="v",
                    candidate_types=frozenset({T.RAW_TEXT}),
                    metric_names=("cer",),
                ),
            )
        ),
    )
    resultat = lancer(spec, [brique])
    (etapes,) = [u.steps for u in resultat.usage]
    (etape_unique,) = etapes
    return etape_unique


def test_m3__une_brique_qui_facture_sans_declarer_publie_inconnu_en_succes(
    tmp_path: Path,
) -> None:
    """Une brique distante tierce écrite sans nommer ``served_models`` facture des
    jetons et réussit : le modèle servi est **inconnu** (``None``), jamais « moteur
    local » (aujourd'hui ``()``)."""
    etape_ = _modele_servi(
        tmp_path,
        Brique(name="vlm_distant_ok", contenu=texte("bonjour"), usage=FACTURE),
    )
    assert etape_.outcome == "ok"
    assert etape_.served_models is None


def test_m3__une_brique_qui_facture_sans_declarer_publie_inconnu_en_echec(
    tmp_path: Path,
) -> None:
    """Même appel, en échec : ``None`` (garde : vert avant et après) — les deux
    provenances ne se contredisent plus."""
    etape_ = _modele_servi(
        tmp_path,
        Brique(name="vlm_distant_ko", contenu=echoue(billed=FACTURE)),
    )
    assert etape_.outcome == "failed"
    assert etape_.served_models is None


def test_m3__une_brique_qui_declare_local_mais_facture_publie_inconnu(
    tmp_path: Path,
) -> None:
    """Passe de clôture (§ 5) : une étape qui **déclare** ``served_models = ()`` (local)
    mais facture des jetons : la facture contredit la déclaration, l'inconnu
    (``None``) est publié — en succès comme en échec."""
    reussie = _modele_servi(
        tmp_path / "ok",
        Brique(
            name="local_qui_facture",
            contenu=texte("bonjour"),
            usage=FACTURE,
            servi=lambda _a: (),
        ),
    )
    assert reussie.outcome == "ok"
    assert reussie.served_models is None
    ratee = _modele_servi(
        tmp_path / "ko",
        Brique(
            name="local_qui_facture_et_echoue",
            contenu=echoue(billed=FACTURE),
            servi=lambda _a: (),
        ),
    )
    assert ratee.outcome == "failed"
    assert ratee.served_models is None


def test_m3__une_brique_qui_ne_facture_rien_est_locale(tmp_path: Path) -> None:
    """``()`` — moteur local, aucun modèle servi — exige une étape qui ne facture
    rien (garde : vert avant et après)."""
    etape_ = _modele_servi(
        tmp_path, Brique(name="moteur_local", contenu=texte("bonjour"))
    )
    assert etape_.served_models == ()


@pytest.mark.parametrize("champ", ["served_models", "partial", "line_outcomes"])
def test_m3__plugins_md_documente_les_champs_du_step_output(champ: str) -> None:
    """``docs/PLUGINS.md`` nomme ``StepOutput.served_models``, ``partial`` et
    ``line_outcomes`` : un auteur de brique tierce ne les découvre pas dans le code."""
    doc = (RACINE / "docs" / "PLUGINS.md").read_text(encoding="utf-8")
    assert re.search(rf"`[^`\n]*\b{champ}\b[^`\n]*`", doc), (
        f"docs/PLUGINS.md ne documente pas `{champ}`"
    )
