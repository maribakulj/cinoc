"""Tranche 1b — la quatrième revue de 1a + 1b, côté **page, rapport et source**
(``CONTRATS.md``, puce « Après la quatrième validation (29/11) » ; contre-exemples
``c_historique``, ``b1_variantes`` de ``revue-1ab-4/``).

Mêmes règles que les revues précédentes : « publié » veut dire **affiché**
(``CLAUDE.md`` § 5.3) ; une page ou un rapport se lit **comme un lecteur** (texte des
nœuds, sans ``<script>`` ni ``<style>``) et on y cherche des **valeurs**, recalculées
par un oracle indépendant (``Fraction``, ``scipy``, jamais ``cinoc.evaluation``). Le
contrat ne fixe pas les libellés qu'il ne cite pas : on ne les devine pas, et quand
un test doit en reconnaître un, il accepte les formulations naturelles (voir
``_POLITIQUE_DITE``).

Couvre : (1) la page ``/history`` et la sortie de variance (qualité et politique de
chaque série) ; (2) la valeur à côté d'un test de rangs sous grappes (mesures clés et
tableau détaillé de ``cross_engine``) et le macro publié, qui ne change pas ; (3)
la taille affichée du test de rangs de MER et cMER ; (4) la phrase « classes non
déclarées par l'archive » sous les analyses par défaut ; (5) le commentaire de
``compare.js`` sur ``7.0``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.templating import Jinja2Templates
from fastapi.testclient import TestClient

from cinoc.adapters.extension import AdapterStepError
from cinoc.adapters.storage.history_store import HistoryStore
from cinoc.app.history import record_run
from cinoc.app.variance import summarize_runs
from cinoc.domain.corpus import CorpusSpec
from cinoc.evaluation.result import RunResult
from cinoc.interfaces._correction_command import write_variance
from cinoc.interfaces.web.app import _TEMPLATES_DIR
from cinoc.interfaces.web.routers.home import build_home_router
from cinoc.reports.renderer import default_report_renderer
from cinoc.reports.section import SectionContext
from cinoc.reports.sections.cross_engine import CrossEngineSection
from cinoc.reports.sections.key_measures import KeyMeasuresSection
from tests.adversarial.applicabilite_echecs._kit import (
    corpus,
    execute,
    pipeline,
    registry_with,
    spec,
    step,
    text_view,
)
from tests.adversarial.applicabilite_echecs._kit_revue import (
    BriqueOctets,
    affiche,
    macro_sur_support,
    support_commun,
    texte_visible,
    verifie_agregat,
)
from tests.adversarial.applicabilite_echecs.test_ce_revue_1ab_4 import (
    METRIQUES_RANGS,
    PIPELINES_RANGS,
    POLITIQUES,
    SCENARIOS_STATUT,
    macro_attendu,
    run_historique,
    run_rangs,
    support_dm,
)

pytestmark = pytest.mark.tranche("1b")

LANGUES = ("fr", "en")
RACINE = Path(__file__).resolve().parents[3]

#: Le nom de la qualité principale écrit par le rapport, par politique et par langue
#: (``quality_names`` des sections, formulations établies depuis la seconde revue).
QUALITE_ECRITE = {
    "fr": {"exclude": "conditionnelle", "empty_page": "opérationnelle"},
    "en": {"exclude": "conditional", "empty_page": "operational"},
}
#: Comment une page ou une sortie peut **nommer** une politique : son identifiant, ou
#: son nom dans la langue (le contrat nomme ``failure_policy`` et ses deux valeurs, pas
#: leur libellé).
_POLITIQUE_DITE = {
    "fr": {
        "exclude": re.compile(r"exclude|exclu", re.IGNORECASE),
        "empty_page": re.compile(r"empty_page|page vide", re.IGNORECASE),
    },
    "en": {
        "exclude": re.compile(r"exclude|exclu", re.IGNORECASE),
        "empty_page": re.compile(r"empty_page|empty page", re.IGNORECASE),
    },
}


def _json(result: RunResult) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(result.model_dump_json())
    return data


# --------------------------------------------------------------------------
# (1) /history et la sortie de variance nomment la qualité et la politique.
# --------------------------------------------------------------------------


def _page_historique(tmp_path: Path, store: HistoryStore, lang: str) -> str:
    app = FastAPI()
    app.include_router(
        build_home_router(
            tmp_path / "reports",
            Jinja2Templates(directory=_TEMPLATES_DIR),
            statuses=lambda: (),
            third_party=lambda: (),
            history_store=store,
        )
    )
    return TestClient(app).get(f"/history?lang={lang}").text


def _cartes(page: str) -> list[str]:
    """Le texte lu de chaque carte de tendance (une par série) de la page."""
    morceaux = page.split('class="panel trend-card"')[1:]
    if morceaux:
        morceaux[-1] = morceaux[-1].split("</section>")[0]
    return [texte_visible(morceau) for morceau in morceaux]


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("politique", POLITIQUES)
def test_1__la_page_history_nomme_la_qualite_et_la_politique_de_chaque_serie(
    tmp_path: Path, politique: str, lang: str
) -> None:
    """(1) (« la page ``/history`` … nomme la qualité et la politique de chaque série
    (FR/EN) ») : la carte de tendance d'une série enregistrée sous ``politique`` écrit
    le nom de la qualité principale (« conditionnelle » / « conditional » sous
    ``exclude``, « opérationnelle » / « operational » sous ``empty_page ») **et** la
    politique, sans nommer l'autre. Une seule politique par base : le test ne dépend
    pas de la séparation des séries (voir le test suivant). ``c_historique`` : la carte
    ne disait ni l'une ni l'autre — un CER « 0,2111 » sans la qualité qu'il mesure."""
    store = HistoryStore(tmp_path / "h.sqlite")
    record_run(store, run_historique(tmp_path, politique, "r1", 1))
    record_run(store, run_historique(tmp_path, politique, "r2", 2, fautes=(2, 3, 4)))
    (carte,) = _cartes(_page_historique(tmp_path, store, lang))
    autre = "empty_page" if politique == "exclude" else "exclude"
    qualite = QUALITE_ECRITE[lang][politique]
    manques = []
    if qualite not in carte.lower():
        manques.append(f"la qualité « {qualite} » n'est pas nommée")
    if not _POLITIQUE_DITE[lang][politique].search(carte):
        manques.append(f"la politique {politique} n'est pas nommée")
    if autre in carte:
        manques.append(f"l'identifiant de l'autre politique ({autre}) est écrit")
    assert not manques, f"{manques} ; carte : {carte}"


@pytest.mark.parametrize("lang", LANGUES)
def test_1__la_page_history_ne_melange_pas_deux_politiques_dans_une_carte(
    tmp_path: Path, lang: str
) -> None:
    """(1) (« deux politiques ne sont **jamais** dans la même série ») : un run sous
    ``exclude`` puis un run sous ``empty_page`` du même pipeline donnent **deux** cartes
    de tendance, chacune nommant sa politique, et aucune ligne de régression : la
    page ne trace pas une « pente » entre deux qualités. ``c_historique`` : une carte,
    deux points, et la régression ``0,0571 → 0,2111``."""
    store = HistoryStore(tmp_path / "h.sqlite")
    record_run(store, run_historique(tmp_path, "exclude", "r-exclude", 1))
    record_run(store, run_historique(tmp_path, "empty_page", "r-empty", 2))
    page = _page_historique(tmp_path, store, lang)
    cartes = _cartes(page)
    assert len(cartes) == 2, f"{len(cartes)} carte(s) de tendance : {cartes}"
    nomme = {
        politique: {
            i
            for i, carte in enumerate(cartes)
            if _POLITIQUE_DITE[lang][politique].search(carte)
        }
        for politique in POLITIQUES
    }
    assert nomme["exclude"] and nomme["empty_page"], (
        f"une politique n'est nommée par aucune carte : {nomme} ; {cartes}"
    )
    assert any(i != j for i in nomme["exclude"] for j in nomme["empty_page"]), (
        f"une même carte porte les deux politiques : {nomme} ; {cartes}"
    )
    assert "dot off" not in page, "une régression est signalée entre deux politiques"


def _variance(tmp_path: Path, politique: str) -> Any:
    runs = [
        run_historique(tmp_path, politique, "v1", 1),
        run_historique(tmp_path, politique, "v2", 2, fautes=(2, 3, 4)),
    ]
    return summarize_runs(runs)


@pytest.mark.parametrize("politique", POLITIQUES)
def test_1__la_sortie_de_variance_nomme_la_qualite_et_la_politique(
    tmp_path: Path, politique: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """(1) (« … la sortie de variance nomment la qualité et la politique de chaque
    série ») : ``write_variance`` imprime la fourchette de chaque métrique ; chaque
    ligne se rapporte à une qualité et à une politique, et la sortie les nomme (en
    français, la langue de la console). Sans cela, « 0,2000 – 0,3000 » ne dit pas quelle
    quantité varie d'un run à l'autre. ``c_historique`` : la sortie ne portait ni l'une
    ni l'autre."""
    variance = _variance(tmp_path, politique)
    write_variance(tmp_path / "rapport.html", variance)
    sortie = capsys.readouterr().out
    assert "cer" in sortie, f"contrôle du banc : la fourchette est imprimée : {sortie}"
    manques = []
    if QUALITE_ECRITE["fr"][politique] not in sortie.lower():
        manques.append(f"la qualité « {QUALITE_ECRITE['fr'][politique]} »")
    if not _POLITIQUE_DITE["fr"][politique].search(sortie):
        manques.append(f"la politique {politique}")
    assert not manques, f"la sortie de variance ne nomme pas {manques} : {sortie}"


@pytest.mark.parametrize("politique", POLITIQUES)
def test_1__le_bilan_de_variance_ecrit_nomme_la_qualite_et_la_politique(
    tmp_path: Path, politique: str
) -> None:
    """(1) (même règle, le fichier ``<sortie>.variance.json`` que ``cinoc run --repeat``
    écrit à côté du rapport) : le bilan écrit nomme la politique d'échec et la qualité
    de ses fourchettes. Le contrat ne fixe pas la forme (identifiant ou nom) : le test
    accepte « conditional »/« conditionnelle » et « operational »/« opérationnelle »."""
    variance = _variance(tmp_path, politique)
    sortie = tmp_path / "rapport.html"
    write_variance(sortie, variance)
    ecrit = (tmp_path / "rapport.html.variance.json").read_text(encoding="utf-8")
    qualite = {"exclude": r"condition", "empty_page": r"op[ée]ration"}[politique]
    manques = []
    if not re.search(qualite, ecrit, re.IGNORECASE):
        manques.append("la qualité")
    if not _POLITIQUE_DITE["en"][politique].search(ecrit):
        manques.append(f"la politique {politique}")
    assert not manques, f"le bilan de variance écrit ne nomme pas {manques}"


# --------------------------------------------------------------------------
# (2) Sous cluster_weighting="cluster", la valeur à côté du test est le macro par
# document sur le support du test.
# --------------------------------------------------------------------------

_ALPHA = "abcdefghijklmnopqrst"
#: Neuf documents de 20 caractères et une **page à référence vide**, répartis en trois
#: grappes de tailles inégales (``g1`` : six documents ; ``g2`` : un ; ``g3`` : deux
#: et la page blanche) : la moyenne par document et la moyenne par grappe diffèrent.
REFS_GRAPPES = {f"d{i}": _ALPHA for i in range(9)} | {"blanc": ""}
GRAPPES = {
    **dict.fromkeys(("d0", "d1", "d2", "d3", "d4", "d5"), "g1"),
    "d6": "g2",
    "d7": "g3",
    "d8": "g3",
    "blanc": "g3",
}


def _sorties_grappes(k: int) -> dict[str, bytes | AdapterStepError]:
    """Le pipeline de rang ``k`` : ``e = k·(i+1) mod 9`` caractères faux en fin de
    ``d{i}`` ; ``2(k+1)`` caractères inventés sur la page blanche."""
    sorties: dict[str, bytes | AdapterStepError] = {}
    for i, document in enumerate(REFS_GRAPPES):
        if document == "blanc":
            sorties[document] = b"zz" * (k + 1)
        else:
            e = (k * (i + 1)) % 9
            sorties[document] = (_ALPHA[: 20 - e] + "#" * e).encode()
    return sorties


def run_grappes(
    tmp_path: Path, politique: str, ponderation: str = "cluster"
) -> RunResult:
    """``A`` perd ``d0`` et n'a de ``d1`` que ses dix premiers caractères ; ``B`` et
    ``C`` sont complets. Corpus à grappes déclarées, pondération ``ponderation``,
    analyses détaillées."""
    base = corpus(tmp_path, REFS_GRAPPES)
    declare = CorpusSpec(
        name=base.name,
        documents=tuple(
            d.model_copy(update={"cluster": GRAPPES[d.id]}) for d in base.documents
        ),
        cluster_weighting=ponderation,  # type: ignore[arg-type]
    )
    sorties_a = _sorties_grappes(1)
    sorties_a["d0"] = AdapterStepError("panne")
    sorties_a["d1"] = b"abcdefghij"
    return execute(
        spec(
            declare,
            [pipeline(nom, step("ocr", nom)) for nom in PIPELINES_RANGS],
            [text_view()],
            failure_policy=politique,
            analyses="toutes",
        ),
        registry_with(
            BriqueOctets("A", sorties_a, partial=frozenset({"d1"})),
            BriqueOctets("B", _sorties_grappes(2)),
            BriqueOctets("C", _sorties_grappes(4)),
        ),
    )


def _qualite_de(politique: str) -> str:
    return "conditionnelle" if politique == "exclude" else "operationnelle"


def _valeurs_du_test(
    result: RunResult, politique: str
) -> tuple[dict[str, float], dict[str, float], int]:
    """``(par document, par grappe, taille)`` : le macro **par document** de chaque
    pipeline sur D^M_F (la valeur que le contrat attend à côté du test), le macro publié
    par grappe sur le même support (celle que le rapport écrit aujourd'hui), et |D^M_F|.
    Oracle : ``macro_sur_support`` et ``support_commun`` de l'outillage de revue
    (``Fraction``, lus dans le JSON seul)."""
    data = _json(result)
    qualite = _qualite_de(politique)
    documents = support_commun(
        data, "texte", REFS_GRAPPES, qualite, list(PIPELINES_RANGS), macro=True
    )
    par_document = {
        nom: macro_sur_support(data, nom, "texte", REFS_GRAPPES, qualite, documents)
        for nom in PIPELINES_RANGS
    }
    (comparaison,) = [
        a["payload"]
        for a in data["analyses"]
        if a["payload"]["kind"] == "comparison" and a["payload"]["metric"] == "cer"
    ]
    par_grappe = comparaison["global_support"]["macro"]
    assert all(v is not None for v in par_document.values())
    return (
        {nom: float(v) for nom, v in par_document.items() if v is not None},
        {nom: float(v) for nom, v in par_grappe.items()},
        len(documents),
    )


#: Le libellé attendu : « moyenne par document (unité du test) » et son équivalent
#: anglais (le contrat ne fixe que le français).
_UNITE_DU_TEST = {
    "fr": re.compile(r"moyenne par document \(unité du test\)", re.IGNORECASE),
    "en": re.compile(
        r"(?:per-document|per document) (?:mean|average) "
        r"\((?:the )?(?:test(?:'s)? unit|unit of (?:the )?test)\)",
        re.IGNORECASE,
    ),
}


#: Tranche I (M1, § 2.1 d, « Rangs sous grappes déclarées ») : sous grappes déclarées,
#: l'unité du test de rangs est la **grappe** ; la valeur écrite à côté est le macro
#: par grappe selon la pondération déclarée, libellé « macro par grappe (unité du
#: test) ».
_UNITE_GRAPPE = {
    "fr": re.compile(r"macro par grappe \(unité du test\)", re.IGNORECASE),
    "en": re.compile(r"per-cluster macro \(test unit\)", re.IGNORECASE),
}


def _unites_du_test(result: RunResult) -> int:
    """Le nombre d'unités (grappes) du Friedman du CER, tel que le JSON le publie."""
    (ligne,) = [
        ligne
        for a in _json(result)["analyses"]
        if a["payload"]["kind"] == "rank_analyses"
        for ligne in a["payload"]["rows"]
        if ligne["metric"] == "cer" and ligne["test"] == "friedman"
    ]
    return int(ligne["n_documents"])


def _valeurs_distinctes(
    par_document: dict[str, float], par_grappe: dict[str, float]
) -> None:
    """Contrôle du banc : aucune moyenne par document ne s'écrit comme une moyenne par
    grappe (à quatre décimales), sans quoi le test ne distinguerait pas les deux."""
    documents = {f"{v:.4f}" for v in par_document.values()}
    grappes = {f"{v:.4f}" for v in par_grappe.values()}
    assert not documents & grappes, (
        "contrôle du banc : la moyenne par document et la moyenne par grappe "
        f"doivent différer : {par_document} / {par_grappe}"
    )


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("politique", POLITIQUES)
def test_2__les_mesures_cles_ecrivent_a_cote_du_test_le_macro_par_grappe(
    tmp_path: Path, politique: str, lang: str
) -> None:
    """(2), inversé par la tranche I (M1) : sous grappes déclarées, Wilcoxon, Friedman
    et Nemenyi portent sur les agrégats **par grappe** (§ 2.1 d, « Rangs sous grappes
    déclarées »). Le paragraphe des mesures clés écrit donc, pour chaque pipeline, le
    macro **par grappe** (pondération ``cluster``), nomme « macro par grappe (unité du
    test) », et n'écrit pas la moyenne par document. Avant la tranche I, l'unité était
    le document, et ce test exigeait l'inverse (``b1_variantes``)."""
    from tests.adversarial.rapports.test_ce_revue_1ab_3_rapport import (  # noqa: PLC0415
        _paragraphe_du_test,
    )

    result = run_grappes(tmp_path, politique)
    par_document, par_grappe, taille = _valeurs_du_test(result, politique)
    assert taille == (7 if politique == "exclude" else 9), "contrôle du banc"
    _valeurs_distinctes(par_document, par_grappe)
    html = KeyMeasuresSection().render(result, SectionContext(lang=lang))
    assert html is not None
    paragraphe = _paragraphe_du_test(html)
    manques = [
        f"{nom} par grappe ({par_grappe[nom]:.4f})"
        for nom in PIPELINES_RANGS
        if not affiche(paragraphe, par_grappe[nom])
    ]
    ecrits = [
        f"{nom} par document ({par_document[nom]:.4f})"
        for nom in PIPELINES_RANGS
        if affiche(paragraphe, par_document[nom])
    ]
    assert not ecrits, f"moyenne par document écrite à côté du test : {ecrits}"
    assert not manques, f"macro par grappe absent : {manques} ; {paragraphe}"
    assert _UNITE_GRAPPE[lang].search(paragraphe), paragraphe


def _tableau_des_rangs(html: str, metrique: str) -> str:
    """Le tableau des rangs d'une métrique : de son titre à la fin de son tableau."""
    trouve = re.search(
        rf"<h3>[^<]*{metrique} — (?:rangs|ranks).*?</table>", html, re.DOTALL
    )
    assert trouve, f"aucun tableau des rangs de {metrique}"
    return trouve.group(0)


def _colonne_macro(tableau: str) -> tuple[str, dict[str, str]]:
    """``(en-tête, {pipeline: cellule})`` de la colonne « macro » (la troisième :
    moteur, rang moyen, macro) du tableau des rangs."""
    entetes = [
        texte_visible(h) for h in re.findall(r"<th[^>]*>(.*?)</th>", tableau, re.DOTALL)
    ]
    cellules: dict[str, str] = {}
    for ligne in re.findall(r"<tr>.*?</tr>", tableau, re.DOTALL)[1:]:
        tds = re.findall(r"<td[^>]*>(.*?)</td>", ligne, re.DOTALL)
        moteur = texte_visible(tds[0]).split()[0]
        cellules[moteur] = texte_visible(tds[2])
    return entetes[2], cellules


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("politique", POLITIQUES)
def test_2__le_tableau_detaille_des_rangs_ecrit_le_macro_par_grappe(
    tmp_path: Path, politique: str, lang: str
) -> None:
    """(2), inversé par la tranche I (M1) : dans le tableau « cer — rangs », la colonne
    macro de chaque pipeline porte le macro **par grappe** (pondération déclarée) et son
    en-tête le libellé « macro par grappe (unité du test) » avec le **nombre de
    grappes** du test. ``b1_variantes`` : l'en-tête disait « moyenne par document »."""
    result = run_grappes(tmp_path, politique)
    par_document, par_grappe, _ = _valeurs_du_test(result, politique)
    _valeurs_distinctes(par_document, par_grappe)
    html = CrossEngineSection().render(result, SectionContext(lang=lang))
    assert html is not None
    entete, cellules = _colonne_macro(_tableau_des_rangs(html, "cer"))
    ecarts = [
        f"{nom} : cellule « {cellules[nom]} », attendu {par_grappe[nom]:.4f}"
        for nom in PIPELINES_RANGS
        if not affiche(cellules[nom], par_grappe[nom])
    ]
    assert not ecarts, f"colonne macro ≠ macro par grappe : {ecarts}"
    assert _UNITE_GRAPPE[lang].search(entete), entete
    unites = _unites_du_test(result)
    assert re.search(rf"\bn={unites}\b", entete), (unites, entete)


@pytest.mark.parametrize("politique", POLITIQUES)
def test_2__le_macro_publie_selon_la_ponderation_declaree_ne_change_pas(
    tmp_path: Path, politique: str
) -> None:
    """(2) (« le macro publié selon la pondération déclarée reste dans le tableau des
    moteurs ») : l'agrégat de chaque pipeline reste, dans le ``RunResult``, le macro
    **par grappe** (moyenne en ``Fraction`` des moyennes par grappe), recalculé depuis
    le seul JSON, sous les deux qualités ; le tableau des moteurs publié est celui-là,
    pas la moyenne par document des tests ci-dessus. Contrôle de non-régression : il
    passe avant la correction, et elle ne doit pas le casser. (Le HTML de la section
    moteurs n'écrit aujourd'hui que le micro : la valeur publiée vit dans le JSON.)"""
    result = run_grappes(tmp_path, politique)
    data = _json(result)
    for nom in PIPELINES_RANGS:
        for qualite in ("conditionnelle", "operationnelle"):
            verifie_agregat(data, nom, "texte", REFS_GRAPPES, qualite, "cluster")


# --------------------------------------------------------------------------
# (3) La taille affichée du test de rangs de MER et cMER est |D^M|.
# --------------------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("metrique", METRIQUES_RANGS)
@pytest.mark.parametrize("politique", POLITIQUES)
def test_3__le_tableau_des_rangs_de_mer_et_cmer_ecrit_dm_et_le_macro_sur_dm(
    tmp_path: Path, politique: str, metrique: str, lang: str
) -> None:
    """(3) (« n du test = |D^M| (la page vide exclue), valeur = macro sur ce D^M ») :
    le titre du tableau des rangs (« mer — rangs (n=…) ») et les phrases du test
    écrivent |D^M_F| (six documents sous ``exclude``, huit sous ``empty_page``), non
    |D^M_F| + 1 ;
    la colonne macro porte le macro exact de chaque pipeline sur ce même D^M_F.
    ``b1_variantes`` : « mer — rangs (n=8) » au-dessus d'un macro « n=7 »."""
    result = run_rangs(tmp_path, politique, metrique)
    documents = support_dm(politique, metrique)
    attendu = macro_attendu(politique, metrique)
    html = CrossEngineSection().render(result, SectionContext(lang=lang))
    assert html is not None
    tableau = _tableau_des_rangs(html, metrique)
    titre = re.search(r"\(n=(\d+)\)", tableau)
    assert titre, f"le titre ne porte pas de taille : {tableau[:200]}"
    assert int(titre.group(1)) == len(documents), (
        f"le titre écrit n={titre.group(1)}, D^M_F en a {len(documents)} : la page à "
        "référence vide est comptée dans le test"
    )
    phrases = {
        int(n)
        for n in re.findall(
            r"\b(\d+) (?:complete|operational|observations)", texte_visible(tableau)
        )
    }
    assert phrases <= {len(documents)}, (
        f"tailles écrites dans le texte du test : {sorted(phrases)}, attendu "
        f"{{{len(documents)}}}"
    )
    entete, cellules = _colonne_macro(tableau)
    ecarts = [
        f"{nom} : cellule « {cellules[nom]} », attendu {attendu[nom]:.4f}"
        for nom in PIPELINES_RANGS
        if not affiche(cellules[nom], attendu[nom])
    ]
    assert not ecarts, f"colonne macro ≠ macro sur D^M_F : {ecarts}"
    assert re.search(rf"\b{len(documents)}\b", entete), (
        f"l'en-tête de la colonne n'écrit pas |D^M_F| = {len(documents)} : {entete}"
    )


# --------------------------------------------------------------------------
# (4) Le rapport écrit « classes non déclarées par l'archive » sous les analyses
# par défaut.
# --------------------------------------------------------------------------

_NON_DECLAREES = {
    "fr": "classes non déclarées par l'archive",
    "en": "line classes not declared by the archive",
}


def _texte_rapport(result: RunResult, lang: str) -> str:
    html = default_report_renderer().render(result, lang=lang)
    return texte_visible(html).replace("’", "'")


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("scenario", ["mixte", "archive_defaut"])
def test_4__le_rapport_dit_les_classes_non_declarees_sous_les_analyses_par_defaut(
    tmp_path: Path, scenario: str, lang: str
) -> None:
    """(4) (« avec les analyses par défaut, le rapport écrit « classes non déclarées par
    l'archive » pour un pipeline ``not_declared`` ») : pour un pipeline dont une unité
    ne déclare pas ses classes (``mixte``) et pour une archive sans ``line_class``
    (``archive_defaut``), le rapport rendu sous les analyses par défaut écrit « classes
    non déclarées par l'archive » (EN : « line classes not declared by the archive »).
    Contre-épreuve : un correcteur dont chaque unité déclare, et un pipeline OCR, ne
    l'écrivent pas. ``n3_mixte`` : sans l'analyse des décisions, le rapport se taisait
    (``PipelineResult.line_outcomes`` seul ne distingue pas « non déclaré » de « rien à
    déclarer »)."""
    construire, statut = SCENARIOS_STATUT[scenario]
    assert statut == "not_declared", "contrôle du banc"
    (tmp_path / "nd").mkdir()
    texte = _texte_rapport(construire(tmp_path / "nd"), lang)
    assert _NON_DECLAREES[lang] in texte, (
        f"le rapport {lang} n'écrit pas « {_NON_DECLAREES[lang]} »"
    )
    for contre in ("declare", "sans_classes"):
        (tmp_path / contre).mkdir()
        autre = _texte_rapport(SCENARIOS_STATUT[contre][0](tmp_path / contre), lang)
        assert _NON_DECLAREES[lang] not in autre, (
            f"le rapport du scénario {contre} écrit « {_NON_DECLAREES[lang]} »"
        )


# --------------------------------------------------------------------------
# (5) compare.js dit sa limite sur 7.0.
# --------------------------------------------------------------------------


def _commentaires(source: str) -> list[str]:
    """Les commentaires du script : les blocs ``/* … */`` et les suites de lignes
    ``//`` consécutives (un commentaire sur plusieurs lignes est un seul bloc)."""
    blocs = re.findall(r"/\*.*?\*/", source, re.DOTALL)
    courant: list[str] = []
    for ligne in source.splitlines():
        reste = ligne.strip()
        if reste.startswith("//"):
            courant.append(reste[2:])
            continue
        if courant:
            blocs.append("\n".join(courant))
            courant = []
    if courant:
        blocs.append("\n".join(courant))
    return blocs


def test_5__le_source_de_compare_js_dit_la_limite_de_json_parse_sur_7_0() -> None:
    """(5) (« **``7.0`` dans ``compare.js``** : limite acceptée : ``JSON.parse`` ne
    distingue pas ``7.0`` de ``7`` ; le chargeur Python, qui fait foi, le refuse. Le
    source le dit en commentaire ») : un commentaire de ``compare.js`` nomme
    ``JSON.parse`` **et** ``7.0``. Test léger de **présence** : le dépôt n'a pas de
    banc d'exécution de ``compare.js`` (N10), et la limite elle-même (un JSON ``7.0``
    relu comme ``7``) ne s'y teste pas ; il garde seulement qu'elle ne soit pas
    silencieuse."""
    from cinoc.reports.embedded import asset_text  # noqa: PLC0415

    source = asset_text("compare.js")
    dits = [
        c
        for c in _commentaires(source)
        if "JSON.parse" in c and re.search(r"\b7\.0\b", c)
    ]
    assert dits, (
        "aucun commentaire de compare.js ne dit que JSON.parse confond 7.0 et 7"
    )
