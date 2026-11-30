"""Tranche 1b — la quatrième revue indépendante de 1a + 1b, côté **données**.

Révision n° 7 de ``CONTRATS.md``, puce « Après la quatrième validation (29/11) »,
points (1), (3) et (4) ; contre-exemples de ``revue-1ab-4/`` (``c_historique``,
``b1_variantes``). Chaque test traduit **une** précision, citée en docstring. Les
points qui se lisent **dans une page, un rapport ou le source de ``compare.js``**
((1) la page ``/history`` et la sortie de variance, (2), (3) l'affichage, (4) la
phrase du rapport, (5)) sont dans
``tests/adversarial/rapports/test_ce_revue_1ab_4_rapport.py``, qui réutilise les
scénarios définis ici.

Ce module couvre : (1) ``HistoryRecord`` (politique d'échec et qualité), la clé de
série, la lecture d'une régression à politique égale et le refus d'une base
d'historique à l'ancien schéma ; (3) la taille et le résultat du test de rangs de
MER et cMER avec une page à référence vide ; (4)
``PipelineResult.line_outcomes_status``.

Ce que le contrat ne fixe pas, et que ces tests ne devinent donc pas : le **nom du
champ** de ``HistoryRecord`` qui porte la qualité (seul ``failure_policy`` est
nommé) et la **valeur** qu'il prend. Le test cherche un champ nouveau, autre que
``failure_policy``, dont la valeur nomme la qualité principale (« conditionnelle »
ou « conditional » sous ``exclude``, « opérationnelle » ou « operational » sous
``empty_page``).
"""

from __future__ import annotations

import dataclasses
import json
import math
import re
import sqlite3
from collections.abc import Callable, Mapping
from contextlib import closing
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from scipy import stats

from cinoc.adapters.extension import AdapterStepError
from cinoc.adapters.storage.history_store import HistoryRecord, HistoryStore
from cinoc.app.history import record_run, records_from_run
from cinoc.domain.errors import CinocError
from cinoc.domain.pipeline import PipelineStep
from cinoc.evaluation.result import RunResult

from . import _kit_revue as kit
from ._kit import (
    T,
    corpus,
    execute,
    pipeline,
    registry_with,
    spec,
    step,
    text_view,
)
from ._kit_revue import BriqueArchiveSansClasses, BriqueOctets

pytestmark = pytest.mark.tranche("1b")

POLITIQUES = ("exclude", "empty_page")

#: Ce que le nom de la qualité principale contient, par politique (« conditionnelle »
#: / « conditional » sous ``exclude`` ; « opérationnelle » / « operational » sous
#: ``empty_page``). Le contrat nomme ces deux qualités, pas le champ qui les porte.
QUALITE_DE = {
    "exclude": re.compile(r"condition", re.IGNORECASE),
    "empty_page": re.compile(r"op[ée]ration", re.IGNORECASE),
}


def _json(result: RunResult) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(result.model_dump_json())
    return data


# --------------------------------------------------------------------------
# Scénario de l'historique (point 1) : un pipeline dont une unité échoue, donc
# dont les deux qualités diffèrent.
# --------------------------------------------------------------------------

#: Quatre documents de dix caractères. ``A`` échoue sur ``d0`` ; sur ``d1`` à ``d3``
#: il se trompe de ``fautes`` caractères (de la fin). Conditionnel (``d1`` à ``d3``)
#: et opérationnel (``d0`` noté vide, dix suppressions en plus) diffèrent.
REFS_HISTORIQUE = {f"d{i}": "abcdefghij" for i in range(4)}


def run_historique(
    tmp_path: Path,
    politique: str,
    run_id: str,
    jour: int,
    fautes: tuple[int, int, int] = (1, 2, 3),
) -> RunResult:
    """Un run du pipeline ``A`` sous ``politique``, identifié par ``run_id`` et
    daté du ``jour`` de novembre 2026 (ses valeurs d'historique sont celles du
    ``RunResult``, rien n'est écrit à la main)."""
    dossier = tmp_path / run_id
    dossier.mkdir()
    sorties: dict[str, bytes | AdapterStepError] = {"d0": AdapterStepError("panne")}
    for i, e in enumerate(fautes, 1):
        sorties[f"d{i}"] = ("abcdefghij"[: 10 - e] + "#" * e).encode()
    result = execute(
        spec(
            corpus(dossier, REFS_HISTORIQUE),
            [pipeline("A", step("ocr", "A"))],
            [text_view()],
            failure_policy=politique,
        ),
        registry_with(BriqueOctets("A", sorties)),
    )
    manifeste = result.manifest.model_copy(
        update={
            "run_id": run_id,
            "completed_at": datetime(2026, 11, jour, 12, tzinfo=UTC),
        }
    )
    return result.model_copy(update={"manifest": manifeste})


def _valeur(result: RunResult) -> float:
    (record,) = [r for r in records_from_run(result) if r.metric == "cer"]
    return record.value


# --------------------------------------------------------------------------
# (1) Historique : politique d'échec et qualité dans l'enregistrement et la clé.
# --------------------------------------------------------------------------

#: Les champs de ``HistoryRecord`` avant la quatrième validation.
CHAMPS_ANCIENS = frozenset(
    {
        "run_id",
        "completed_at",
        "corpus_name",
        "normalization_profile",
        "code_version",
        "pipeline",
        "view",
        "metric",
        "value",
    }
)


@pytest.mark.parametrize("politique", POLITIQUES)
def test_1__history_record_porte_la_politique_d_echec(
    tmp_path: Path, politique: str
) -> None:
    """(1) (« ``HistoryRecord`` porte la politique d'échec (``failure_policy``) ») :
    la ligne d'historique d'un run sous ``exclude`` (``empty_page``) porte
    ``failure_policy == "exclude"`` (``"empty_page"``). ``c_historique`` : les
    champs étaient ceux d'avant — rien ne disait sous quelle politique la valeur
    avait été calculée."""
    noms = {champ.name for champ in dataclasses.fields(HistoryRecord)}
    assert "failure_policy" in noms, (
        f"HistoryRecord n'a pas de champ failure_policy : {sorted(noms)}"
    )
    result = run_historique(tmp_path, politique, "r", 1)
    for record in records_from_run(result):
        assert getattr(record, "failure_policy") == politique, record  # noqa: B009


@pytest.mark.parametrize("politique", POLITIQUES)
def test_1__history_record_porte_la_qualite_principale(
    tmp_path: Path, politique: str
) -> None:
    """(1) (« ``HistoryRecord`` porte … le nom de la qualité principale ») : la ligne
    d'historique porte, en plus de ``failure_policy``, un champ dont la valeur nomme la
    qualité que mesure la valeur enregistrée (conditionnelle sous ``exclude``,
    opérationnelle sous ``empty_page``). Le contrat ne nomme pas ce champ : le test
    cherche parmi les champs nouveaux (voir la docstring du module)."""
    nouveaux = {champ.name for champ in dataclasses.fields(HistoryRecord)}
    nouveaux -= CHAMPS_ANCIENS | {"failure_policy"}
    assert nouveaux, (
        "HistoryRecord n'a aucun champ nouveau qui porte la qualité principale : "
        f"{sorted(f.name for f in dataclasses.fields(HistoryRecord))}"
    )
    result = run_historique(tmp_path, politique, "r", 1)
    for record in records_from_run(result):
        valeurs = {nom: str(getattr(record, nom)) for nom in sorted(nouveaux)}
        assert any(QUALITE_DE[politique].search(v) for v in valeurs.values()), (
            f"aucun champ ne nomme la qualité principale de {politique} : {valeurs}"
        )


def test_1__deux_politiques_ne_sont_jamais_dans_la_meme_serie(
    tmp_path: Path,
) -> None:
    """(1) (« la clé de série les inclut : deux politiques ne sont **jamais** dans la
    même série ») : deux runs du même corpus, du même pipeline et de la même vue, l'un
    sous ``exclude`` et l'autre sous ``empty_page``, donnent **deux** séries d'un point
    chacune. ``c_historique`` : une seule série ``[(run0-exclude, 0,0571),
    (run1-empty_page, 0,2111)]``, dont la « tendance » mesurait le changement de
    politique."""
    store = HistoryStore(tmp_path / "h.sqlite")
    exclu = run_historique(tmp_path, "exclude", "r-exclude", 1)
    vide = run_historique(tmp_path, "empty_page", "r-empty", 2)
    assert _valeur(vide) > _valeur(exclu), "contrôle du banc : les qualités diffèrent"
    record_run(store, exclu)
    record_run(store, vide)
    series = store.series("texte", "cer", pipeline="A")
    contenu = sorted(tuple(r.run_id for r in records) for _, records in series)
    assert contenu == [("r-empty",), ("r-exclude",)], (
        f"séries : {contenu} — deux politiques dans une même série"
    )


def test_1__aucune_regression_n_est_signalee_a_travers_deux_politiques(
    tmp_path: Path,
) -> None:
    """(1) (« une régression ne se lit qu'à politique égale ») : deux runs identiques
    sous ``exclude`` puis ``empty_page`` ne signalent **aucune** régression : le CER
    opérationnel est plus haut que le conditionnel, ce qui n'est pas une dégradation
    du pipeline. ``c_historique`` : la régression ``run0-exclude → run1-empty_page``
    était signalée."""
    store = HistoryStore(tmp_path / "h.sqlite")
    exclu = run_historique(tmp_path, "exclude", "a", 1)
    vide = run_historique(tmp_path, "empty_page", "b", 2)
    assert _valeur(exclu) < _valeur(vide), "contrôle du banc : les qualités diffèrent"
    record_run(store, exclu)
    record_run(store, vide)
    signalees = [
        (g.previous_run_id, g.latest_run_id) for g in store.regressions("texte", "cer")
    ]
    assert signalees == [], f"régression à travers deux politiques : {signalees}"


def test_1__une_regression_se_lit_dans_la_serie_de_sa_politique(
    tmp_path: Path,
) -> None:
    """(1) (même règle, contrôle positif) : ``r0`` puis ``r1`` (plus fautif) sous
    ``exclude``, puis ``r2`` sous ``empty_page`` (plus haut que ``r1``, par le seul
    effet de la qualité). La seule régression est ``r0 → r1``, celle de la série
    ``exclude`` ; ``r1 → r2`` mêlait deux politiques, et ``r0 → r1`` n'était plus lue
    comme la dernière paire de sa série."""
    store = HistoryStore(tmp_path / "h.sqlite")
    r0 = run_historique(tmp_path, "exclude", "r0", 1)
    r1 = run_historique(tmp_path, "exclude", "r1", 2, fautes=(2, 3, 4))
    r2 = run_historique(tmp_path, "empty_page", "r2", 3)
    assert _valeur(r0) < _valeur(r1) < _valeur(r2), (
        "contrôle du banc : r1 plus fautif que r0, r2 plus haut que r1"
    )
    for run in (r0, r1, r2):
        record_run(store, run)
    signalees = [
        (g.previous_run_id, g.latest_run_id) for g in store.regressions("texte", "cer")
    ]
    assert signalees == [("r0", "r1")], (
        f"régressions : {signalees}, attendu seulement r0 → r1 (même politique)"
    )


# L'ancien schéma, tel que le store l'écrivait avant la quatrième validation : la
# clé (corpus, profil), sans ``failure_policy`` ni qualité.
_SCHEMA_ANTERIEUR = """
CREATE TABLE run_metrics (
    run_id       TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    corpus_name  TEXT NOT NULL,
    normalization_profile TEXT,
    code_version TEXT NOT NULL,
    pipeline     TEXT NOT NULL,
    view         TEXT NOT NULL,
    metric       TEXT NOT NULL,
    value        REAL NOT NULL,
    PRIMARY KEY (run_id, pipeline, view, metric)
);
"""

_REBATIR = re.compile(
    r"reconstr|rebuil|recr[ée]|nouveau|nouvelle|commencer|start (?:a )?new|move",
    re.IGNORECASE,
)

#: Les lectures et écritures du store : chacune doit refuser la base ancienne.
OPERATIONS: dict[str, Callable[[HistoryStore, RunResult], object]] = {
    "all_records": lambda store, run: store.all_records(),
    "series": lambda store, run: store.series("texte", "cer"),
    "regressions": lambda store, run: store.regressions("texte", "cer"),
    "add": lambda store, run: store.add(records_from_run(run)),
}


@pytest.mark.parametrize("operation", OPERATIONS)
def test_1__une_base_d_historique_a_l_ancien_schema_leve_une_erreur_typee(
    tmp_path: Path, operation: str
) -> None:
    """(1) (« une base d'historique dont le schéma n'a pas ces colonnes n'est pas
    relue : erreur typée qui dit de la reconstruire, aucune valeur par défaut ») : une
    base au schéma d'avant (corpus et profil, sans politique ni qualité), qui contient
    une ligne, lève une ``CinocError`` — pour la lecture des lignes, des séries, des
    régressions comme pour une écriture — au lieu d'être relue avec une politique
    inventée. Le message dit de la rebâtir (ou de commencer une base neuve).
    ``c_historique`` : la base était relue, ses valeurs rangées sous une politique que
    rien n'avait enregistrée."""
    chemin = tmp_path / "ancienne.sqlite"
    with closing(sqlite3.connect(chemin)) as conn:
        conn.executescript(_SCHEMA_ANTERIEUR)
        conn.execute(
            "INSERT INTO run_metrics VALUES "
            "('vieux', '2026-11-01T12:00:00+00:00', 'ce', 'flat_text', '1.0', "
            "'A', 'texte', 'cer', 0.1)"
        )
        conn.commit()
    run = run_historique(tmp_path, "exclude", "neuf", 2)
    store = HistoryStore(chemin)
    with pytest.raises(CinocError) as erreur:
        OPERATIONS[operation](store, run)
    assert _REBATIR.search(str(erreur.value)), (
        f"le message ne dit pas de reconstruire la base : {erreur.value}"
    )


# --------------------------------------------------------------------------
# (3) Support du test de rangs de MER et cMER : D^M, la page vide exclue.
# --------------------------------------------------------------------------

_LETTRES = "abcdefghij"
#: Huit documents de 6 à 10 mots (une lettre chacun) et **une page à référence vide**,
#: dont le scalaire MER (ou cMER) est défini — chaque pipeline y invente — mais qui est
#: hors de D^M : la référence ne définit rien.
REFS_RANGS = {
    **{f"d{i}": " ".join(_LETTRES[: 6 + (i * 3) % 5]) for i in range(8)},
    "blanc": "",
}
PIPELINES_RANGS = "ABC"
METRIQUES_RANGS = ("mer", "cmer")


def _plan(nom: str, i: int, document: str) -> tuple[str, int]:
    """Ce que produit le pipeline ``nom`` sur ``document`` (rang ``i``) :
    ``("remplace", e)`` — les ``e`` derniers mots remplacés par ``z`` — ou ``("mots",
    m)`` sur la page vide (``m`` mots inventés)."""
    base = {"A": 1, "B": 2, "C": 4}[nom]
    n_mots = len(REFS_RANGS[document].split())
    if n_mots == 0:
        return ("mots", 2 * base)
    return ("remplace", (base * (i + 2)) % (n_mots - 1))


def _sortie_rangs(nom: str, i: int, document: str) -> bytes:
    genre, k = _plan(nom, i, document)
    if genre == "mots":
        return " ".join(["z"] * k).encode()
    mots = REFS_RANGS[document].split()
    return " ".join(mots[: len(mots) - k] + ["z"] * k).encode()


def valeur_attendue(
    metrique: str, nom: str, document: str, politique: str
) -> Fraction | None:
    """Le scalaire exact du document pour ``metrique``, **calculé à la main** d'après
    ce que le pipeline a produit (aucun appel à ``cinoc.evaluation``), ou ``None`` si
    la référence est vide (hors de D^M) ou si le document n'a pas d'observation notée
    sous ``politique`` : l'unité en échec
    (``A`` sur ``d0``) et la partielle (``A`` sur ``d1``, ses trois premiers mots)
    n'en ont pas sous ``exclude`` ; sous ``empty_page`` l'échec est noté vide
    (taux 1) et la partielle telle que produite.

    MER : erreurs / (erreurs + correspondances) au mot ; cMER : la même formule au
    caractère. Mots de une lettre : la référence de ``N`` mots a ``2N − 1``
    caractères."""
    n = len(REFS_RANGS[document].split())
    if n == 0:  # la référence ne définit aucun scalaire : hors de D^M
        return None
    longueur = 2 * n - 1
    echec = (nom, document) == ("A", "d0")
    partielle = (nom, document) == ("A", "d1")
    if echec or partielle:
        if politique == "exclude":
            return None
        if echec:
            return Fraction(1)
        # Trois premiers mots gardés, le reste supprimé (« a b c » : 5 caractères).
        return (
            Fraction(n - 3, n)
            if metrique == "mer"
            else Fraction(longueur - 5, longueur)
        )
    _, e = _plan(nom, list(REFS_RANGS).index(document), document)
    return Fraction(e, n) if metrique == "mer" else Fraction(e, longueur)


def run_rangs(tmp_path: Path, politique: str, metrique: str) -> RunResult:
    """Trois pipelines ``A``, ``B``, ``C`` sur ``REFS_RANGS`` ; ``A`` perd ``d0`` et
    n'a de ``d1`` que ses trois premiers mots. Analyses détaillées (le tableau des
    rangs porte alors le macro et l'intervalle du micro)."""
    briques = []
    for nom in PIPELINES_RANGS:
        sorties: dict[str, bytes | AdapterStepError] = {
            d: _sortie_rangs(nom, i, d) for i, d in enumerate(REFS_RANGS)
        }
        partielle: frozenset[str] = frozenset()
        if nom == "A":
            sorties["d0"] = AdapterStepError("panne")
            sorties["d1"] = b"a b c"
            partielle = frozenset({"d1"})
        briques.append(BriqueOctets(nom, sorties, partial=partielle))
    return execute(
        spec(
            corpus(tmp_path, REFS_RANGS),
            [pipeline(nom, step("ocr", nom)) for nom in PIPELINES_RANGS],
            [text_view(metrics=(metrique,))],
            failure_policy=politique,
            analyses="toutes",
        ),
        registry_with(*briques),
    )


def support_dm(politique: str, metrique: str) -> tuple[str, ...]:
    """D^M_F du test : les documents à référence non vide que **tous** les pipelines
    ont notés sous ``politique`` (§ 2.1 c : D^M est le même pour tous, D^μ_P les
    restreint)."""
    return tuple(
        d
        for d in REFS_RANGS
        if REFS_RANGS[d]
        and all(
            valeur_attendue(metrique, nom, d, politique) is not None
            for nom in PIPELINES_RANGS
        )
    )


def macro_attendu(politique: str, metrique: str) -> dict[str, float]:
    """Le macro exact (moyenne en ``Fraction``, une conversion flottante) de chaque
    pipeline sur D^M_F — pondération par document (aucune grappe déclarée)."""
    documents = support_dm(politique, metrique)
    resultat: dict[str, float] = {}
    for nom in PIPELINES_RANGS:
        valeurs = [valeur_attendue(metrique, nom, d, politique) for d in documents]
        assert all(v is not None for v in valeurs)
        resultat[nom] = float(sum(v for v in valeurs if v is not None) / len(valeurs))
    return resultat


def _inference(data: Mapping[str, Any], metrique: str) -> dict[str, Any]:
    """La ligne Friedman du payload ``rank_analyses`` de ``metrique`` (tranche I :
    elle remplace le payload ``inference``)."""
    (ligne,) = [
        ligne
        for a in data["analyses"]
        if a["payload"]["kind"] == "rank_analyses"
        for ligne in a["payload"]["rows"]
        if ligne["metric"] == metrique and ligne["test"] == "friedman"
    ]
    assert isinstance(ligne, dict)
    return ligne


def _p_friedman_par_permutation(colonnes: list[list[Fraction]]) -> float:
    """p de Friedman par permutation des rangs dans chaque document, **sans** Cinoc :
    énumérée si (k!)^n ≤ 2^16, sinon estimée par 200 000 tirages indépendants
    (l'écart à la p publiée est borné par l'erreur Monte-Carlo)."""

    import numpy as np  # noqa: PLC0415

    from tests.adversarial.inference._inference import (  # noqa: PLC0415
        friedman_exact,
        rangs_moyens,
    )

    lignes = [list(ligne) for ligne in zip(*colonnes, strict=True)]
    k = len(colonnes)
    if math.factorial(k) ** len(lignes) <= 2**16:
        return friedman_exact(lignes)
    blocs = [[float(r) for r in rangs_moyens(ligne)] for ligne in lignes]
    observe = sum(sum(b[j] for b in blocs) ** 2 for j in range(k))
    rng = np.random.default_rng(123)
    somme = np.zeros((200_000, k))
    for bloc in blocs:
        somme += rng.permuted(np.tile(bloc, (200_000, 1)), axis=1)
    return float(np.mean((somme**2).sum(axis=1) >= observe - 1e-9))


@pytest.mark.parametrize("metrique", METRIQUES_RANGS)
@pytest.mark.parametrize("politique", POLITIQUES)
def test_3__le_test_de_rangs_de_mer_et_cmer_porte_sur_dm_la_page_vide_exclue(
    tmp_path: Path, politique: str, metrique: str
) -> None:
    """(3) (« le test de rangs porte sur D^M (tableau du § 2.1 d), pour **toutes** les
    métriques, MER et cMER compris : les pages hors de D^M (référence vide) en
    sortent ») : la page à référence vide, dont le scalaire MER (cMER) est défini
    pour chaque pipeline, est **hors** du test de rangs. ``n_documents`` vaut |D^M_F|
    (six documents sous ``exclude``, huit sous ``empty_page``), non |D^M_F| + 1 ; la
    p du Friedman (permutation des rangs, tranche I : jamais le χ² de ``scipy``) et
    les rangs moyens sont ceux d'un calcul indépendant sur les scalaires exacts
    de D^M_F, calculés à la main d'après les sorties. ``b1_variantes`` (MER) : le test
    portait sur 8 observations, la page vide dedans, alors que le macro écrit à côté en
    avait 7."""
    result = run_rangs(tmp_path, politique, metrique)
    data = _json(result)
    documents = support_dm(politique, metrique)
    assert len(documents) == (6 if politique == "exclude" else 8), "contrôle du banc"
    # Contrôle : les scalaires calculés à la main sont ceux que publie le run, sur
    # chaque document noté, donc l'oracle mesure bien ce que le test porte.
    for entree in data["documents"]:
        attendu = valeur_attendue(
            metrique, entree["pipeline"], entree["document_id"], politique
        )
        score = entree["scores"][0]
        if attendu is not None:
            assert score["value"] == pytest.approx(float(attendu), abs=1e-12), (
                f"contrôle du banc : {entree['pipeline']}/{entree['document_id']}"
            )
    charge = _inference(data, metrique)
    assert charge["n_documents"] == len(documents), (
        f"le test de rangs porte sur {charge['n_documents']} observations, "
        f"D^M_F en a {len(documents)} : la page à référence vide est dedans"
    )
    colonnes = [
        [valeur_attendue(metrique, nom, d, politique) for d in documents]
        for nom in PIPELINES_RANGS
    ]
    attendu_p = _p_friedman_par_permutation(colonnes)  # type: ignore[arg-type]
    # Tranche I : loi de permutation (jamais le χ² de ``friedmanchisquare``) ; énumérée
    # à six documents, tirée à huit (erreur Monte-Carlo du B publié).
    marge = 1e-12
    if charge["n_draws"] is not None:
        b = charge["n_draws"]
        marge = 5 * (attendu_p * (1 - attendu_p) / b) ** 0.5 + 2 / (b + 1) + 0.003
    assert charge["p"] == pytest.approx(attendu_p, abs=marge), (
        f"p = {charge['p']!r}, permutation sur D^M_F : {attendu_p!r}"
    )
    flottants = [[float(x) for x in col] for col in colonnes]
    rangs = stats.rankdata(list(zip(*flottants, strict=True)), axis=1).mean(axis=0)
    publies = {r["pipeline"]: r["mean_rank"] for r in charge["mean_ranks"]}
    for nom, rang in zip(PIPELINES_RANGS, rangs, strict=True):
        assert publies[nom] == pytest.approx(float(rang), rel=1e-9), (
            f"rang moyen de {nom} : {publies[nom]!r}, attendu {float(rang)!r}"
        )


# --------------------------------------------------------------------------
# (4) PipelineResult.line_outcomes_status.
# --------------------------------------------------------------------------


def run_archive_defaut(tmp_path: Path) -> RunResult:
    """Comme ``run_archive_sans_classes`` (sidecar sans ``line_class``), mais sous les
    analyses **par défaut** : la section des décisions ne lit alors que le
    ``PipelineResult``."""
    brique = BriqueArchiveSansClasses(
        "ce_archive", "le soleil luit", kit.LIGNES_SANS_CLASSE
    )
    chaine = pipeline(
        "archive",
        PipelineStep(
            id="corr",
            kind="correction",
            adapter_name="ce_archive",
            input_types=(T.IMAGE,),
            output_types=(T.CORRECTED_TEXT, T.DECISIONS),
        ),
    )
    return execute(
        spec(
            corpus(tmp_path, {"d1": "le soleil luit", "d2": "le soleil luit"}),
            [chaine],
            [text_view(candidates=(T.CORRECTED_TEXT,))],
        ),
        registry_with(brique),
    )


def run_ocr_simple(tmp_path: Path) -> RunResult:
    """Un pipeline OCR sans étape qui déclare des classes de lignes."""
    return execute(
        spec(
            corpus(tmp_path, {"d1": "le soleil luit", "d2": "le soleil luit"}),
            [pipeline("ocr", step("ocr", "ce_ocr"))],
            [text_view()],
        ),
        registry_with(
            BriqueOctets(
                "ce_ocr",
                {"d1": b"le soleil luit", "d2": b"le soleil lui"},
            )
        ),
    )


#: ``(construction du run, statut attendu)`` : un correcteur dont chaque unité déclare
#: ses classes, trois pipelines dont des unités ne déclarent rien, un pipeline sans
#: correction.
SCENARIOS_STATUT: dict[str, tuple[Callable[[Path], RunResult], str | None]] = {
    "declare": (lambda p: kit.run_decisions(p, None), "declared"),
    "mixte": (lambda p: kit.run_pipeline_mixte(p, None), "not_declared"),
    "archive_defaut": (run_archive_defaut, "not_declared"),
    "archive_decisions": (kit.run_archive_sans_classes, "not_declared"),
    "sans_classes": (run_ocr_simple, None),
}


@pytest.mark.parametrize("scenario", SCENARIOS_STATUT)
def test_4__le_pipeline_porte_le_statut_de_declaration_de_ses_lignes(
    tmp_path: Path, scenario: str
) -> None:
    """(4) (« ``PipelineResult`` porte ``line_outcomes_status`` : ``"declared"``,
    ``"not_declared"``, ou ``None`` pour un pipeline sans étape qui déclare des classes
    de lignes ») : ``declared`` pour le correcteur dont chaque unité déclare ses
    classes ; ``not_declared`` pour une archive sans ``line_class`` et pour un pipeline
    dont une unité qui a produit une sortie ne déclare rien (sous les analyses par
    défaut comme avec l'analyse des décisions) ; ``None`` pour un pipeline OCR. Les
    comptes suivent le statut : présents sous ``declared``, absents sinon (B2 : jamais
    la moitié des lignes, jamais un zéro). Avant, ``line_outcomes`` était ``None`` dans
    les trois derniers cas, sans que rien distingue « rien à déclarer » de « non
    déclaré » : le rapport, sous les analyses par défaut, se taisait."""
    construire, attendu = SCENARIOS_STATUT[scenario]
    data = _json(construire(tmp_path))
    (entree,) = data["pipelines"]
    assert "line_outcomes_status" in entree, (
        f"PipelineResult n'a pas de champ line_outcomes_status : {sorted(entree)}"
    )
    assert entree["line_outcomes_status"] == attendu, (
        f"statut {entree['line_outcomes_status']!r}, attendu {attendu!r}"
    )
    assert (entree["line_outcomes"] is not None) == (attendu == "declared"), (
        f"comptes de lignes {entree['line_outcomes']!r} pour le statut {attendu!r}"
    )
