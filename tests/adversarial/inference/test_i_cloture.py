"""Tranche I · critère de fin : la prévision du Δ micro du CER E5 − E0 sur BNL
(``CONTRATS.md`` § 5, ligne « I · Inférence conditionnelle »).

« Prévision : Δ micro du CER E5 − E0 BNL par SF, par document (**37 unités**), p
et IC par inversion **calculés avant le correctif**. » Les statistiques par
document viennent de la campagne **commitée** (``campaigns/2026-11-26-reference``,
réévaluation v7 : ``stat`` = comptes d'édition, ``reference_length``) ; la p et
l'IC sont calculés **ici**, sans Cinoc :

- p(0) exacte par programmation dynamique sur les 37 erreurs entières :
  229 558 376 / 2^37 = 0,00167026 ;
- IC par inversion {δ : p(δ) > 0,05}, p(δ) exacte par rencontre au milieu,
  bornes par bissection : [−0,040516006 ; −0,008569259] (Δ = E5 − E0 ; point
  −0,0242569).

Le test vert vérifie que ces constantes sont bien celles de l'archive. Le test
rouge exige que la **dernière** campagne commitée (``v*``, plus grand numéro)
publie un résultat de SF pour (E5, E0) cohérent avec la prévision : en tirages
(37 > 16 unités), la p publiée est une estimation Monte-Carlo, comparée à la p
exacte avec le nombre de tirages **publié** ; chaque borne publiée est un point où
la p exacte vaut α à l'erreur Monte-Carlo près. Le chemin de la réévaluation
(``v8``…) n'est pas fixé par le contrat ; la convention de dossiers ``v6``, ``v7``
est celle des tranches 1a et 1b.
"""

from __future__ import annotations

import json
import math
import re
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from cinoc.domain.evaluation import EvaluationSpec
from tests.adversarial._contrat import ContratNonImplemente
from tests.adversarial.inference._inference import (
    ALPHA,
    enregistrement,
    p_sf_entiers,
    p_sf_grand_n,
)

pytestmark = pytest.mark.tranche("I")

RACINE = Path(__file__).resolve().parents[3] / "campaigns" / "2026-11-26-reference"
E5 = "E5 · qwen2.5vl:3b (local)"
E0 = "E0 · tesseract"

#: Prévision, calculée avant le correctif (voir la docstring du module).
P_PREVUE = Fraction(229_558_376, 2**37)
IC_PREVU = (-0.04051600576746184, -0.00856925910249482)
DELTA_PREVU = -537 / 22138
CLES_TIRAGES = ("n_resamples", "n_draws", "n_tirages", "B")


def _statistiques_v7() -> tuple[list[int], list[int]]:
    """(e_d, n_d) du Δ micro E5 − E0 (CER, vue ``texte``) : erreurs d'édition
    S + D + I de chaque pipeline, longueur de référence commune."""
    brut = json.loads((RACINE / "v7" / "bnl-sans-cle.run_result.json").read_text())
    comptes: dict[str, dict[str, tuple[int, int]]] = {}
    for entree in brut["documents"]:
        if entree["view"] != "texte" or entree["pipeline"] not in (E0, E5):
            continue
        for score in entree["scores"]:
            if score["metric"] == "cer":
                st = score["stat"]
                erreurs = st["substitutions"] + st["deletions"] + st["insertions"]
                comptes.setdefault(entree["document_id"], {})[entree["pipeline"]] = (
                    erreurs, st["reference_length"],
                )
    ids = sorted(comptes)
    assert len(ids) == 37 and all(len(comptes[i]) == 2 for i in ids)
    assert all(comptes[i][E0][1] == comptes[i][E5][1] for i in ids)
    return (
        [comptes[i][E5][0] - comptes[i][E0][0] for i in ids],
        [comptes[i][E0][1] for i in ids],
    )


def test_prevision_bnl__constantes_egales_a_l_archive_commitee() -> None:
    """Vert dès aujourd'hui (oracle seul) : la prévision écrite ci-dessus est
    celle que l'archive v7 donne, en arithmétique exacte pour p(0) et à 10⁻⁷ près
    pour les bornes (p(δ) passe de > α à ≤ α à chaque borne)."""
    e, n = _statistiques_v7()
    assert p_sf_entiers(e) == P_PREVUE
    assert sum(e) / sum(n) == pytest.approx(DELTA_PREVU, abs=1e-15)
    ev, nv = np.asarray(e, float), np.asarray(n, float)
    bas, haut = IC_PREVU
    assert p_sf_grand_n(ev - (bas + 1e-7) * nv) > ALPHA
    assert p_sf_grand_n(ev - (bas - 1e-7) * nv) <= ALPHA
    assert p_sf_grand_n(ev - (haut - 1e-7) * nv) > ALPHA
    assert p_sf_grand_n(ev - (haut + 1e-7) * nv) <= ALPHA


def _derniere_campagne() -> tuple[str, dict[str, Any]]:
    dossiers = sorted(
        (d for d in RACINE.iterdir() if re.fullmatch(r"v\d+", d.name)),
        key=lambda d: int(d.name[1:]),
    )
    derniere = dossiers[-1]
    brut = json.loads((derniere / "bnl-sans-cle.run_result.json").read_text())
    return derniere.name, brut


def test_prevision_bnl__publiee_par_la_derniere_campagne_commitee() -> None:
    """§ 5, critère de fin de la tranche I : re-notée sous le code final, la
    campagne BNL publie, pour (E5, E0) sur le CER, un résultat de SF **par
    document** (37 unités) cohérent avec la prévision. Rouge tant que la dernière
    campagne commitée (v7) ne porte que l'ancienne inférence."""
    nom, campagne = _derniere_campagne()
    try:
        rec = enregistrement(campagne, "texte", "cer", "micro", E5, E0)
    except ContratNonImplemente as exc:
        raise ContratNonImplemente(
            f"campagne {nom} : {exc} (la réévaluation sous le code de la tranche I "
            "doit être commitée dans un dossier v* de numéro supérieur)"
        ) from None
    assert rec.unites() == 37
    tirages = rec.exiger(CLES_TIRAGES, "§ 2.1 d : B publié avec la graine")
    sigma = math.sqrt(float(P_PREVUE) * (1 - float(P_PREVUE)) / tirages)
    assert abs(rec.p() - float(P_PREVUE)) <= 5 * sigma + 1 / (tirages + 1)  # type: ignore[operator]
    ic = rec.ic()
    assert ic is not None
    e, n = _statistiques_v7()
    ev, nv = np.asarray(e, float), np.asarray(n, float)
    sens = 1.0 if ic[1] < 0 else -1.0  # Δ = E5 − E0 ou E0 − E5 : non fixé (micro)
    sigma_alpha = math.sqrt(ALPHA * (1 - ALPHA) / tirages)
    for borne in ic:
        assert math.isfinite(borne)
        assert abs(p_sf_grand_n(ev - sens * borne * nv) - ALPHA) <= 5 * sigma_alpha


def test_chaque_spec_de_campagne_declare_sa_famille() -> None:
    """§ 5, critère de fin : « chaque spec de campagne déclare sa famille » (B4).
    Les spécifications de la campagne de référence (``bnl*.yaml``,
    ``dresden*.yaml``) déclarent, dans leur section ``evaluation``, leurs
    hypothèses principales (et secondaires) ; aujourd'hui elles n'en déclarent
    aucune, donc aucune inférence confirmatoire ne leur est publiable (la
    famille exhaustive de ``dresden.yaml`` compterait 720 tests)."""
    connus = {"views", "analyses", "failure_policy"}
    champs = set(EvaluationSpec.model_fields) - connus
    if not champs:
        raise ContratNonImplemente(
            "EvaluationSpec ne porte aucun champ de déclaration de famille "
            "(CONTRATS.md § 5, I : « chaque spec de campagne déclare sa famille »)"
        )
    specs = sorted(RACINE.glob("*.yaml"))
    assert len(specs) == 7
    sans_famille = [
        s.name
        for s in specs
        if not any(yaml.safe_load(s.read_text())["evaluation"].get(c) for c in champs)
    ]
    assert not sans_famille, f"specs sans famille déclarée : {sans_famille}"
