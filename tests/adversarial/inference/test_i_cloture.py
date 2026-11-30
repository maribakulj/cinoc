"""Tranche I · critère de fin : la prévision du Δ micro du CER E5 − E0 sur BNL
(``CONTRATS.md`` § 5, ligne « I · Inférence conditionnelle » ; § 2.1 d,
Précisions : « prévision BNL lue sur la campagne de référence relancée sous le
code final (S30, **v8**), dont le corpus déclare les 5 grappes et la spec sa
famille »).

Deux prévisions, toutes deux calculées **ici**, sans Cinoc, sur les statistiques
par document de la réévaluation v7 commitée (``stat`` : comptes d'édition,
``reference_length``) :

- **par document** (37 unités) : p(0) exacte par programmation dynamique,
  229 558 376 / 2^37 = 0,00167026 ; IC par inversion [−0,040516006 ; −0,008569259]
  (Δ = E5 − E0 ; point −0,0242569). Le test vert vérifie ces constantes contre
  l'archive ;
- **par grappe** (5 unités) : « aucun rejet possible ; IC non borné ». Le test
  rouge lit ``campaigns/2026-11-26-reference/v8/bnl-sans-cle.run_result.json`` et
  compare la ligne publiée pour (E5, E0) à l'énumération exacte des 2^5 échanges
  sur les sommes par grappe (grappes lues dans ``documents[].cluster`` de v8).

La ligne par document n'est pas vérifiable dans v8 : un corpus à grappes déclarées
rééchantillonne la grappe. Chemin explicite : ``v8``.
"""

from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
import yaml

from cinoc.domain.evaluation import EvaluationSpec
from tests.adversarial._contrat import ContratNonImplemente
from tests.adversarial.inference._inference import (
    ALPHA,
    aucun_rejet,
    enregistrement,
    famille_publiee,
    p_sf,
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
V8 = RACINE / "v8" / "bnl-sans-cle.run_result.json"


def _statistiques_v7() -> tuple[list[int], list[int]]:
    """(e_d, n_d) du Δ micro E5 − E0 (CER, vue ``texte``) : erreurs d'édition
    S + D + I de chaque pipeline, longueur de référence commune."""
    brut = json.loads(
        (RACINE / "v7" / "bnl-sans-cle.run_result.json").read_text(encoding="utf-8")
    )
    comptes: dict[str, dict[str, tuple[int, int]]] = {}
    for entree in brut["documents"]:
        if entree["view"] != "texte" or entree["pipeline"] not in (E0, E5):
            continue
        for score in entree["scores"]:
            if score["metric"] == "cer":
                st = score["stat"]
                erreurs = st["substitutions"] + st["deletions"] + st["insertions"]
                comptes.setdefault(entree["document_id"], {})[entree["pipeline"]] = (
                    erreurs,
                    st["reference_length"],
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


def test_prevision_bnl__v8_par_grappe_aucun_rejet_possible_ic_non_borne() -> None:
    """§ 5, critère de fin de la tranche I, par grappe : la campagne v8 (relance
    S30 sous le code final, grappes déclarées par le corpus, famille déclarée par
    la spec) publie, pour (E5, E0) sur le CER, une ligne de SF dont l'unité est la
    **grappe** (5 unités), de p exacte (énumération des 2^5 échanges : ≥ 1/16),
    d'IC non borné, avec ``n_nonzero`` = 5 : 2^(1−5) > α/m. Rouge tant que v8 n'est
    pas commitée."""
    if not V8.exists():
        raise ContratNonImplemente(
            f"{V8.relative_to(RACINE.parents[1])} absent : relance S30 sous le code "
            "final (CONTRATS.md § 2.1 d, Précisions : prévision BNL lue sur v8)"
        )
    campagne = json.loads(V8.read_text(encoding="utf-8"))
    premier_id: dict[str, str] = {}
    comptes: dict[str, dict[str, int]] = {}
    for entree in campagne["documents"]:
        if entree["view"] != "texte" or entree["pipeline"] not in (E0, E5):
            continue
        if "cluster" not in entree:
            raise ContratNonImplemente("documents[].cluster absent de v8 (§ 2.1 d)")
        grappe = entree["cluster"]
        for score in entree["scores"]:
            if score["metric"] == "cer":
                st = score["stat"]
                e = st["substitutions"] + st["deletions"] + st["insertions"]
                comptes.setdefault(entree["document_id"], {})[entree["pipeline"]] = e
                premier_id[grappe] = min(
                    premier_id.get(grappe, entree["document_id"]), entree["document_id"]
                )
    # sommes par grappe de e_{E5} − e_{E0} et de n
    delta_e: dict[str, int] = {}
    n_ref: dict[str, int] = {}
    for entree in campagne["documents"]:
        if entree["view"] != "texte" or entree["pipeline"] != E0:
            continue
        grappe = entree["cluster"]
        doc = entree["document_id"]
        for score in entree["scores"]:
            if score["metric"] == "cer":
                n_ref[grappe] = n_ref.get(grappe, 0) + score["stat"]["reference_length"]
                delta_e[grappe] = delta_e.get(grappe, 0) + (
                    comptes[doc][E5] - comptes[doc][E0]
                )
    assert len(delta_e) == 5, (
        f"v8 doit déclarer les 5 grappes de BNL : {sorted(delta_e)}"
    )
    ordre = sorted(delta_e, key=lambda g: premier_id[g])
    e_g = [float(delta_e[g]) for g in ordre]
    n_g = [float(n_ref[g]) for g in ordre]
    rec = enregistrement(campagne, "texte", "cer", "micro", E5, E0)
    assert (rec.unite(), rec.n_units()) == ("cluster", 5)
    assert rec.n_nonzero() == sum(1 for x in e_g if x != 0)
    assert rec.n_draws() is None  # 2^5 échanges : énumération
    assert rec.p() == pytest.approx(p_sf(e_g), abs=1e-12) and rec.p() >= 0.0625 - 1e-12  # type: ignore[operator]
    assert rec.ic_non_borne(), f"IC publié {rec.ic()}"
    assert rec.delta() == pytest.approx(sum(e_g) / sum(n_g), abs=1e-12)
    assert aucun_rejet(rec.n_nonzero(), famille_publiee(campagne, "primary")[0])


def test_chaque_spec_de_campagne_declare_sa_famille() -> None:
    """§ 5, critère de fin : « chaque spec de campagne déclare sa famille » (B4).
    Les spécifications de la campagne de référence (``bnl*.yaml``,
    ``dresden*.yaml``) déclarent, dans ``evaluation.hypotheses``, au moins une
    hypothèse principale ; aujourd'hui elles n'en déclarent aucune, donc aucune
    inférence confirmatoire ne leur est publiable (la famille exhaustive de
    ``dresden.yaml`` compterait 720 tests)."""
    if "hypotheses" not in EvaluationSpec.model_fields:
        raise ContratNonImplemente(
            "EvaluationSpec.hypotheses absent (CONTRATS.md § 2.1 d, Précisions "
            "tranche I ; § 5, I : « chaque spec de campagne déclare sa famille »)"
        )
    specs = sorted(RACINE.glob("*.yaml"))
    assert len(specs) == 7
    sans_famille = [
        s.name
        for s in specs
        if not (
            yaml.safe_load(s.read_text(encoding="utf-8"))["evaluation"].get(
                "hypotheses"
            )
            or {}
        ).get("primary")
    ]
    assert not sans_famille, f"specs sans famille déclarée : {sans_famille}"
