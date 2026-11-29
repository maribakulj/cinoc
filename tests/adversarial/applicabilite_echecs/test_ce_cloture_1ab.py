"""Tranche 1b — la clôture de 1a + 1b (cinquième passe : « validables »).

``CONTRATS.md`` § 2.1 f, puce « Clôture de 1a + 1b (29/11, cinquième passe :
« validables »). » ; contre-exemples de ``revue-1ab-5/`` (``m1_air_ordre``,
``m2_record_incoherent``). Trois mineurs, un groupe de tests chacun :

- **m1** — pour une métrique sans macro (§ 2.1 c : précisions,
  ``unanchored_trigrams``, ``air``, τ), le support macro n'est **pas défini** :
  ``macro_documents is None`` dans le support global, jamais un ensemble calculé
  sur le *premier* pipeline de la spec. Il ne dépend donc jamais de l'ordre des
  pipelines. Pour ``cer`` (macro publié), D^M reste l'ensemble attendu ;
- **m2** — ``HistoryRecord`` refuse une ``principal_quality`` hors domaine ou
  contraire à sa ``failure_policy`` (``principal_quality(failure_policy)`` fait
  foi : ``exclude`` → ``conditional``, ``empty_page`` → ``operational``) ;
- **m3** — la console de ``cinoc history`` suit le français (« qualité
  opérationnelle / conditionnelle », jamais le nom d'enum anglais) et l'aide
  CLI ne décrit plus la clé de série à quatre champs.

Ce que le contrat ne fixe pas, et que ces tests ne devinent donc pas : le **type**
de l'erreur de ``HistoryRecord`` (« erreur de validation » : ``ValidationError``,
``CinocError`` ou ``ValueError`` conviennent) et la **formulation** exacte de
l'aide ; celle-ci doit seulement ne plus nommer la clé à quatre champs et nommer
la politique et la qualité.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from cinoc.adapters.storage.history_store import HistoryRecord, HistoryStore
from cinoc.domain.errors import CinocError
from cinoc.interfaces.cli import main

from ._kit import corpus, execute, pipeline, registry_with, spec, step, text_view
from ._kit_revue import BriqueOctets

pytestmark = pytest.mark.tranche("1b")

# --------------------------------------------------------------------------
# m1 — D^M d'une métrique sans macro : non défini, indépendant de l'ordre.
# --------------------------------------------------------------------------

#: Deux documents à référence non vide.
REFS_M1 = {"d0": "Froissart chronique", "d1": "abcdefghij klm"}
#: ``A`` rend sur ``d0`` deux « ſ » (caractères archaïques insérés, absents de la
#: référence) et sur ``d1`` un texte de deux caractères ; ``B`` rend la référence
#: modernisée sur ``d0`` et la référence exacte sur ``d1``. Les dénominateurs
#: d'hypothèse (caractères archaïques de la sortie pour ``air``, trigrammes de la
#: sortie pour ``unanchored_trigrams``) sont donc :
#:
#: - ``air`` : ``A`` → (d0 : 2, d1 : 0), ``B`` → (d0 : 0, d1 : 0) ;
#: - ``unanchored_trigrams`` : ``A`` → (d0 : 17, d1 : 0), ``B`` → (d0 : 17, d1 : 12).
#:
#: Un D^M « premier pipeline » vaut donc ``(d0,)`` avec ``A`` en tête, ``()`` (air)
#: ou ``(d0, d1)`` (trigrammes) avec ``B`` en tête : il suit l'ordre de la spec.
SORTIES_M1 = {
    "A": {"d0": "Froiſſart chronique".encode(), "d1": b"ab"},
    "B": {"d0": b"Froissart chronique", "d1": b"abcdefghij klm"},
}
#: ``cer`` (macro publié) et trois métriques à dénominateur d'hypothèse : ``air``,
#: ``unanchored_trigrams`` et ``bow_precision`` (une précision).
SANS_MACRO = ("air", "unanchored_trigrams", "bow_precision")


def macro_documents_par_ordre(
    tmp_path: Path, ordre: str
) -> dict[str, tuple[str, ...] | None]:
    """``{métrique : macro_documents du support global}`` d'un run dont les
    pipelines figurent dans la spec dans l'``ordre`` donné (« AB » ou « BA »)."""
    dossier = tmp_path / ordre
    dossier.mkdir()
    result = execute(
        spec(
            corpus(dossier, REFS_M1),
            [pipeline(nom, step("ocr", nom)) for nom in ordre],
            [text_view(metrics=("cer", *SANS_MACRO))],
        ),
        registry_with(*(BriqueOctets(nom, SORTIES_M1[nom]) for nom in "AB")),
    )
    supports: dict[str, tuple[str, ...] | None] = {}
    for analyse in result.analyses:
        payload = analyse.payload
        if getattr(payload, "kind", None) == "comparison":
            supports[payload.metric] = payload.global_support.macro_documents
    assert set(supports) >= {"cer", *SANS_MACRO}, (
        f"le support global manque pour {set(('cer', *SANS_MACRO)) - set(supports)}"
    )
    return supports


@pytest.mark.parametrize("ordre", ["AB", "BA"])
@pytest.mark.parametrize("metrique", SANS_MACRO)
def test_m1__une_metrique_sans_macro_n_a_pas_de_support_macro(
    tmp_path: Path, metrique: str, ordre: str
) -> None:
    """m1, § 2.1 c et clôture du 29/11 : ``air``, ``unanchored_trigrams`` et les
    précisions n'ont pas de macro ; leur ``macro_documents`` n'est donc **pas défini**
    (``None``), et non un ensemble calculé sur un pipeline particulier."""
    support = macro_documents_par_ordre(tmp_path, ordre)[metrique]
    assert support is None, (
        f"{metrique}, pipelines dans l'ordre {ordre} : macro_documents = {support!r} "
        "au lieu de None (métrique sans macro)"
    )


@pytest.mark.parametrize("metrique", SANS_MACRO)
def test_m1__le_support_macro_ne_depend_pas_de_l_ordre_des_pipelines(
    tmp_path: Path, metrique: str
) -> None:
    """m1 : « il ne dépend jamais de l'ordre des pipelines » — la même spec, ses
    deux pipelines permutés, donne le même ``macro_documents``."""
    direct = macro_documents_par_ordre(tmp_path, "AB")[metrique]
    inverse = macro_documents_par_ordre(tmp_path, "BA")[metrique]
    assert direct == inverse, (
        f"{metrique} : macro_documents = {direct!r} (A, B) mais {inverse!r} (B, A)"
    )


@pytest.mark.parametrize("ordre", ["AB", "BA"])
def test_m1__cer_garde_le_support_macro_d_m(tmp_path: Path, ordre: str) -> None:
    """m1 : pour ``cer`` (macro publié), D^M reste l'ensemble des documents à
    référence non vide que **tous** les pipelines ont notés, soit ici ``d0`` et
    ``d1``, dans l'ordre du corpus et quel que soit l'ordre des pipelines."""
    assert macro_documents_par_ordre(tmp_path, ordre)["cer"] == ("d0", "d1")


# --------------------------------------------------------------------------
# m2 — HistoryRecord cohérent : politique, qualité et domaine.
# --------------------------------------------------------------------------

REFUS = (ValidationError, CinocError, ValueError)


def enregistrement(politique: str, qualite: str) -> HistoryRecord:
    return HistoryRecord(
        run_id="r",
        completed_at="2026-01-01T00:00:00+00:00",
        corpus_name="c",
        normalization_profile=None,
        failure_policy=politique,
        principal_quality=qualite,
        code_version="1",
        pipeline="p",
        view="texte",
        metric="cer",
        value=0.1,
    )


@pytest.mark.parametrize(
    ("politique", "qualite"),
    [("exclude", "operational"), ("empty_page", "conditional")],
)
def test_m2__une_qualite_contraire_a_la_politique_est_refusee(
    politique: str, qualite: str
) -> None:
    """m2 : la qualité principale est celle que désigne la politique
    (``principal_quality(failure_policy)`` fait foi) ; le couple contraire est une
    ligne d'historique incohérente, refusée à la construction."""
    with pytest.raises(REFUS):
        enregistrement(politique, qualite)


@pytest.mark.parametrize("politique", ["exclude", "empty_page"])
@pytest.mark.parametrize("qualite", ["inconnue", "", "operationnelle"])
def test_m2__une_qualite_hors_domaine_est_refusee(politique: str, qualite: str) -> None:
    """m2 : une ``principal_quality`` autre que ``conditional`` ou ``operational``
    est refusée, sous l'une et l'autre politique (sinon la page ``/history``
    plante sur la ligne : ``StrictUndefined``, 500)."""
    with pytest.raises(REFUS):
        enregistrement(politique, qualite)


@pytest.mark.parametrize(
    ("politique", "qualite"),
    [("exclude", "conditional"), ("empty_page", "operational")],
)
def test_m2__les_deux_couples_coherents_sont_acceptes(
    tmp_path: Path, politique: str, qualite: str
) -> None:
    """m2 : le refus ne touche que l'incohérence ; les deux couples cohérents
    s'enregistrent et se relisent dans leur série."""
    record = enregistrement(politique, qualite)
    store = HistoryStore(tmp_path / "h.db")
    store.add([record])
    ((cle, valeurs),) = store.series("texte", "cer")
    assert (cle.failure_policy, cle.principal_quality) == (politique, qualite)
    assert [v.run_id for v in valeurs] == ["r"]


# --------------------------------------------------------------------------
# m3 — la console de ``cinoc history`` en français ; l'aide à six champs.
# --------------------------------------------------------------------------


def _store_deux_politiques(tmp_path: Path) -> str:
    """Un historique à deux séries (une par politique), chacune de deux runs dont
    la valeur se dégrade : la liste des séries et celle des régressions les
    impriment toutes deux."""
    store = HistoryStore(tmp_path / "h.db")
    lignes = []
    for politique, qualite in (
        ("exclude", "conditional"),
        ("empty_page", "operational"),
    ):
        for run_id, jour, valeur in (("r1", "01", 0.1), ("r2", "02", 0.2)):
            lignes.append(
                HistoryRecord(
                    run_id=f"{politique}-{run_id}",
                    completed_at=f"2026-06-{jour}T00:00:00+00:00",
                    corpus_name="c",
                    normalization_profile=None,
                    failure_policy=politique,
                    principal_quality=qualite,
                    code_version="1",
                    pipeline="tess",
                    view="texte",
                    metric="cer",
                    value=valeur,
                )
            )
    store.add(lignes)
    return str(tmp_path / "h.db")


@pytest.mark.parametrize("commande", ["serie", "regressions"])
def test_m3__la_console_dit_la_qualite_en_francais(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], commande: str
) -> None:
    """m3 : « qualité opérationnelle » / « qualité conditionnelle », comme la
    console de la variance — jamais « qualité operational » ni « qualité
    conditional » (le nom d'enum anglais dans une phrase française)."""
    db = _store_deux_politiques(tmp_path)
    argv = ["history", db] + (["--pipeline", "tess"] if commande == "serie" else [])
    assert main(argv) == 0
    sortie = capsys.readouterr().out
    assert "qualité operational" not in sortie, sortie
    assert "qualité conditional" not in sortie, sortie
    assert "qualité opérationnelle" in sortie, sortie
    assert "qualité conditionnelle" in sortie, sortie


def _aide_de_history(capsys: pytest.CaptureFixture[str]) -> str:
    """Le texte d'aide de la sous-commande ``history`` : il s'affiche dans la liste
    des sous-commandes de ``cinoc --help``, replié sur plusieurs lignes."""
    with pytest.raises(SystemExit):
        main(["--help"])
    aide = " ".join(capsys.readouterr().out.split())
    trouve = re.search(r"history (Historique longitudinal.*?régressions\.)", aide)
    assert trouve, f"l'aide de la sous-commande history est introuvable : {aide!r}"
    return trouve.group(1)


def test_m3__l_aide_ne_decrit_plus_la_cle_a_quatre_champs(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """m3 : la série est indexée par six champs (corpus, profil, politique d'échec,
    qualité, pipeline, vue) depuis D-288 / D-313 ; l'aide ne décrit plus la clé à
    quatre champs « (corpus, profil, pipeline, vue) »."""
    aide = _aide_de_history(capsys)
    assert "(corpus, profil, pipeline, vue)" not in aide, aide


def test_m3__l_aide_nomme_la_politique_et_la_qualite_de_la_cle(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """m3 : l'aide décrit la clé de série à six champs, donc nomme la politique
    d'échec et la qualité (formulation libre)."""
    aide = _aide_de_history(capsys)
    assert "politique" in aide and "qualité" in aide, aide
