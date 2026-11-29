"""Tranche 1b — la troisième revue de 1a + 1b, côté **rapport** (``CONTRATS.md``,
puce « Après la troisième validation (29/11 ; B1-B3, m1-m5) » ; contre-exemples
``n4_support_test``, ``n3_mixte``, ``n9_surfaces``, ``q8_hors_vue`` de
``revue-1ab-3/``).

Mêmes règles que les revues précédentes : « publié » veut dire **affiché**
(``CLAUDE.md`` § 5.3) ; le HTML est lu **comme un lecteur** (texte des nœuds, sans
``<script>`` ni ``<style>``) et on y cherche des **valeurs**, recalculées par un
oracle indépendant (``Fraction``, jamais ``cinoc.evaluation``). Le contrat ne fixe
pas les libellés qu'il ne cite pas : on ne les devine pas.

Couvre : (a) B1, la valeur écrite à côté d'un test de rangs ; (b) B2, les comptes de
lignes dans le rapport ; (c) B3, l'autre qualité dans la section structure et dans
le rapport ``cinoc compare`` ; (e) m3, le CSV ; (f) m5, le source de ``compare.js``.
"""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Any

import pytest

from cinoc.adapters.extension import AdapterStepError
from cinoc.evaluation.result import RunResult
from cinoc.reports.compare import render_comparison
from cinoc.reports.csv_export import run_result_csv
from cinoc.reports.section import SectionContext
from cinoc.reports.sections.decisions import DecisionsSection
from cinoc.reports.sections.key_measures import KeyMeasuresSection
from cinoc.reports.sections.structure import StructureSection
from tests.adversarial._contrat import politique_empty_page
from tests.adversarial.applicabilite_echecs._kit import (
    T,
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
    micro_sur_support,
    run_pipeline_mixte,
    support_commun,
    texte_visible,
)
from tests.adversarial.applicabilite_echecs.test_ce_tranche_1b import _partial_run

pytestmark = pytest.mark.tranche("1b")

LANGUES = ("fr", "en")
POLITIQUES = ("exclude", "empty_page")


def _json(result: RunResult) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(result.model_dump_json())
    return data


def _section(section: Any, result: RunResult, lang: str) -> str:
    """Le texte lu d'une section (vide si la section ne se rend pas)."""
    html = section.render(result, SectionContext(lang=lang))
    return "" if html is None else texte_visible(html)


def _lignes(html: str) -> list[str]:
    """Le texte lu de chaque ligne ``<tr>`` d'un fragment HTML."""
    return [
        texte_visible(bloc) for bloc in re.findall(r"<tr\b.*?</tr>", html, re.DOTALL)
    ]


# --------------------------------------------------------------------------
# (a) B1 : à côté d'un test de rangs, le macro sur D^M du test, avec sa taille.
# --------------------------------------------------------------------------

_ALPHABET = "abcdefghijklmnopqrstuvwxyz" * 3
#: Huit documents de longueurs différentes (20 à 41 caractères) et **une page à
#: référence vide** : elle est dans D^μ (ses insertions comptent au micro) et hors de
#: D^M (aucun taux par document). Aucune valeur ne tombe sur un chiffre rond.
REFS_B1 = {f"d{i}": _ALPHABET[: 20 + 3 * i] for i in range(8)} | {"blanc": ""}


def _sortie(document: str, k: int) -> bytes:
    """La référence dont les ``k`` premiers caractères sont faux ; sur la page
    blanche, ``2(k+1)`` caractères inventés."""
    reference = REFS_B1[document]
    if not reference:
        return ("zz" * (k + 1)).encode()
    return ("#" * k + reference[k:]).encode()


def _run_b1(tmp_path: Path, politique: str, noms: str) -> RunResult:
    """``A`` : ``d0`` en échec, ``d1`` partielle (ses dix premiers caractères),
    peu d'erreurs ailleurs ; ``B`` et ``C`` complets, de plus en plus fautifs. Sous
    ``exclude``, le test porte sur six documents (d2 à d7) : D^M_F ; D^μ_F en a un de
    plus, la page blanche. Sous ``empty_page``, huit contre neuf."""
    taux = {"A": 0, "B": 2, "C": 5}
    briques = []
    for nom in noms:
        sorties: dict[str, Any] = {
            d: _sortie(d, taux[nom] + int(d[1:]) % 3 if d != "blanc" else taux[nom])
            for d in REFS_B1
        }
        partielle: frozenset[str] = frozenset()
        if nom == "A":
            sorties["d0"] = AdapterStepError("panne")
            sorties["d1"] = REFS_B1["d1"][:10].encode()
            partielle = frozenset({"d1"})
        briques.append(BriqueOctets(f"ce_{nom.lower()}", sorties, partial=partielle))
    return execute(
        spec(
            corpus(tmp_path, REFS_B1),
            [pipeline(nom, step("ocr", f"ce_{nom.lower()}")) for nom in noms],
            [text_view()],
            failure_policy=politique,
        ),
        registry_with(*briques),
    )


def _paragraphe_du_test(html: str) -> str:
    """Le paragraphe des mesures clés qui écrit le résultat du test (« … p = … »)."""
    for fragment in re.findall(r"<p[^>]*>(.*?)</p>", html, re.DOTALL):
        texte = texte_visible(fragment)
        if re.search(r"\bp = ", texte):
            return texte
    raise AssertionError("aucun paragraphe de test dans les mesures clés")


def _tailles_ecrites(texte: str) -> set[int]:
    """Les tailles écrites à côté du mot « observations » (« 6 observations
    complètes », « 6 complete observations »)."""
    return {
        int(n)
        for n in re.findall(
            r"\b(\d+)\s+(?:complete\s+|operational\s+)?observations?\b", texte
        )
    }


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("politique", POLITIQUES)
@pytest.mark.parametrize("noms", ["AB", "ABC"], ids=["wilcoxon", "friedman"])
def test_b1__a_cote_d_un_test_de_rangs_la_valeur_est_le_macro_sur_dm_avec_sa_taille(
    tmp_path: Path, noms: str, politique: str, lang: str
) -> None:
    """B1 (« **la valeur suit l'estimande du test** : à côté d'un test de rangs
    (Wilcoxon, Friedman, sur D^M), la valeur écrite est le **macro sur D^M** du test,
    avec sa taille » ; N4, « les valeurs affichées à côté d'un test sont calculées
    sur le support de ce test, avec sa taille ») : une page à référence vide est dans
    D^μ_F, pas dans D^M_F. Le paragraphe du test écrit, pour chaque pipeline, le CER
    **macro** exact sur D^M_F (moyenne en ``Fraction`` des taux par document, six
    documents sous ``exclude``, huit sous ``empty_page``), la taille de D^M_F à côté
    du mot « observations » et aucune autre taille ; il n'écrit pas le **micro** de
    D^μ_F (sept ou neuf observations), qui n'est pas ce que les rangs comparent.
    ``n4_support_test`` : le test portait sur 6 observations, les valeurs voisines
    étaient le micro de 7. La moitié « Δ micro sur D^μ » du contrat n'a pas de test à
    accompagner en 1b (SF est de la tranche I)."""
    result = _run_b1(tmp_path, politique, noms)
    data = _json(result)
    qualite = "conditionnelle" if politique == "exclude" else "operationnelle"
    pipelines = list(noms)
    dm = support_commun(data, "texte", REFS_B1, qualite, pipelines, macro=True)
    dmu = support_commun(data, "texte", REFS_B1, qualite, pipelines, macro=False)
    attendu_dm, attendu_dmu = (6, 7) if politique == "exclude" else (8, 9)
    assert (len(dm), len(dmu)) == (attendu_dm, attendu_dmu), "contrôle du banc"
    assert dmu - dm == {"blanc"}, "contrôle du banc : la page blanche est hors de D^M"
    macros = {
        nom: macro_sur_support(data, nom, "texte", REFS_B1, qualite, dm)
        for nom in pipelines
    }
    micros = {
        nom: micro_sur_support(data, nom, "texte", REFS_B1, qualite, dmu)
        for nom in pipelines
    }
    valeurs = [v for v in (*macros.values(), *micros.values()) if v is not None]
    assert len(valeurs) == 2 * len(pipelines), "contrôle du banc : valeurs définies"
    assert len({f"{v:.4f}" for v in valeurs}) == len(valeurs), "banc : collisions"
    html = KeyMeasuresSection().render(result, SectionContext(lang=lang))
    assert html is not None
    paragraphe = _paragraphe_du_test(html)
    absentes = [
        f"{nom} macro ({macros[nom]:.4f})"
        for nom in pipelines
        if not affiche(paragraphe, macros[nom])  # type: ignore[arg-type]
    ]
    assert not absentes, (
        f"macro sur D^M absent du paragraphe du test : {absentes} ; {paragraphe}"
    )
    assert re.search(r"\bmacro\b", paragraphe, re.IGNORECASE), (
        "les valeurs ne sont pas nommées « macro »"
    )
    ecrites = _tailles_ecrites(paragraphe)
    assert ecrites == {attendu_dm}, (
        f"tailles écrites {sorted(ecrites)}, attendu {{{attendu_dm}}} (D^M) : "
        f"{paragraphe}"
    )
    micro_ecrits = [
        f"{nom} micro ({micros[nom]:.4f})"
        for nom in pipelines
        if affiche(paragraphe, micros[nom])  # type: ignore[arg-type]
    ]
    assert not micro_ecrits, (
        f"micro sur D^μ écrit à côté d'un test de rangs : {micro_ecrits}"
    )


# --------------------------------------------------------------------------
# (b) B2 : aucun compte de lignes dans le rapport pour un pipeline non déclaré.
# --------------------------------------------------------------------------

ANALYSES = {"defaut": None, "toutes": "toutes"}


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("analyses", ANALYSES.values(), ids=ANALYSES.keys())
def test_b2__le_rapport_ne_chiffre_pas_les_lignes_d_un_pipeline_a_unite_non_declaree(
    tmp_path: Path, analyses: Any, lang: str
) -> None:
    """B2 (« un pipeline qui a une telle unité ne publie **aucun** compte de lignes,
    ni dans ``PipelineResult.line_outcomes`` ni **dans le rapport** » ; N3, « jamais
    un zéro », donc jamais la moitié) : ``d1`` déclare sa correction et son
    abstention, ``d2`` ne déclare aucune issue de ligne et son sidecar est à
    l'ancienne forme. Sous les analyses par défaut et ``toutes``, la
    section des décisions n'a, pour le pipeline, aucune ligne chiffrée : ni ``2``
    lignes, ni ``1 (50,0 %)``. ``n3_mixte`` (c) : sans l'analyse des décisions, la
    section lisait ``PipelineResult.line_outcomes`` et écrivait
    « 2 · 1 (50 %) · 0 · 1 (50 %) » pour deux unités dont l'une ne déclarait rien."""
    result = run_pipeline_mixte(tmp_path, analyses)
    html = DecisionsSection().render(result, SectionContext(lang=lang))
    if html is None:  # aucune section : aucun compte publié
        return
    lignes = re.findall(r'<tr><td class="eng-cell">.*?</tr>', html, re.DOTALL)
    chiffrees = []
    for ligne in lignes:
        cellules = re.findall(r"<td[^>]*>(.*?)</td>", ligne, re.DOTALL)[1:]
        lues = texte_visible(" ".join(cellules))
        if re.search(r"\d", lues):
            chiffrees.append(lues)
    assert not chiffrees, f"lignes chiffrées pour un pipeline non déclaré : {chiffrees}"


# --------------------------------------------------------------------------
# (c) B3 : l'autre qualité à côté du principal, partout où un principal est affiché.
# --------------------------------------------------------------------------


def _qualites(
    data: dict[str, Any], pipeline_nom: str, metrique: str, politique: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(principal, autre)`` : les deux agrégats stockés d'un pipeline pour une
    métrique, rangés d'après la politique du run."""
    (entree,) = (p for p in data["pipelines"] if p["pipeline"] == pipeline_nom)
    conditionnel = next(
        s for s in entree["conditional_aggregate"] if s["metric"] == metrique
    )
    operationnel = next(
        s for s in entree["operational_aggregate"] if s["metric"] == metrique
    )
    return (
        (conditionnel, operationnel)
        if politique == "exclude"
        else (operationnel, conditionnel)
    )


def _couverture(score: dict[str, Any]) -> str:
    return rf"\b{score['support']}\s*/\s*{score['expected']}\b"


def _legende(texte: str, lang: str, principale: str, autre: str) -> bool:
    """Une légende dit la qualité des valeurs, nomme l'autre qualité, et dit que
    l'absence de second chiffre signifie l'égalité des deux (``CONTRATS.md``, après
    l'implémentation N1-N12, (c))."""
    motif = r"autre qualité" if lang == "fr" else r"other quality"
    egal = r"égal" if lang == "fr" else r"equal"
    for m in re.finditer(motif, texte, re.IGNORECASE):
        fenetre = texte[max(0, m.start() - 250) : m.end() + 350]
        if (
            principale in fenetre
            and autre in fenetre
            and re.search(egal, texte[m.end() : m.end() + 350], re.IGNORECASE)
        ):
            return True
    return False


def _noms_qualites(politique: str, lang: str) -> tuple[str, str]:
    conditionnelle, operationnelle = (
        ("conditionnelle", "opérationnelle")
        if lang == "fr"
        else ("conditional", "operational")
    )
    return (
        (conditionnelle, operationnelle)
        if politique == "exclude"
        else (operationnelle, conditionnelle)
    )


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("politique", POLITIQUES)
def test_b3__la_section_structure_ecrit_l_autre_qualite_avec_sa_couverture(
    tmp_path: Path, politique: str, lang: str
) -> None:
    """B3 (« la règle « l'autre qualité à côté du principal » vaut pour **toute**
    surface qui affiche un principal : section structure … compris » ; N9, « avec sa
    couverture » ; « une légende sous chaque tableau concerné dit que son absence
    signifie l'égalité ») : ``P`` perd la région ``r2`` de ``p2`` et ``Q`` les deux, le
    ``region_cer`` conditionnel (page ``p1`` seule : 0, couverture 1/2) diffère de
    l'opérationnel (P : 0,25 ; Q : 0,5 ; couverture 2/2). Dans la ligne de chaque
    pipeline, la valeur de **l'autre** qualité est écrite avec sa couverture, et la
    section porte la légende (FR et EN). ``n9_surfaces`` : la section n'écrivait que le
    principal, sans le dire, sous les deux politiques."""
    evaluation = (
        {} if politique == "exclude" else {"failure_policy": politique_empty_page()}
    )
    result = _partial_run(tmp_path, **evaluation)
    assert result.manifest.failure_policy == politique, "contrôle du banc"
    data = _json(result)
    html = StructureSection().render(result, SectionContext(lang=lang))
    assert html is not None
    lignes = _lignes(html)
    manques: list[str] = []
    for nom in ("P", "Q"):
        principal, autre = _qualites(data, nom, "region_cer", politique)
        assert (principal["value"], principal["support"]) != (
            autre["value"],
            autre["support"],
        ), "contrôle du banc : les deux qualités diffèrent"
        (ligne,) = [
            t for t in lignes if re.search(rf"\b{nom}\b", t) and "Pipeline" not in t
        ]
        assert affiche(ligne, principal["value"]), f"contrôle : le principal de {nom}"
        if not affiche(ligne, autre["value"]):
            manques.append(f"{nom} : valeur de l'autre qualité ({autre['value']:.4f})")
        if not re.search(_couverture(autre), ligne):
            manques.append(f"{nom} : couverture {autre['support']}/{autre['expected']}")
    assert not manques, f"{manques} ; lignes : {lignes}"
    principale, secondaire = _noms_qualites(politique, lang)
    assert _legende(texte_visible(html), lang, principale, secondaire), (
        f"légende absente ({principale} / {secondaire}) : {texte_visible(html)[-400:]}"
    )


_MOTS = "le ſoleil luit sur la seine et les ponts de paris"
REFS_COMPARE = {f"d{i}": _MOTS for i in range(8)}
METRIQUES_COMPARE = ("cer", "wer", "char_accuracy")
_SORTIES_COMPARE = (
    (
        "le soleil luit sur la seine et les ponts de paris",
        "le ſoleil luit sur sur la seine et les ponts de pari",
        "le ſoleil luit sur la seine et les pont de paris encore",
    ),
    (
        "le ſoleil luit sur la seine et ses ponts de paris",
        "le ſoleil luit sur la sein et les ponts de paris x",
        "lé ſoleil luit sur la seine et les ponts de pari tout",
    ),
)


def _run_compare(tmp_path: Path, politique: str, variante: int) -> RunResult:
    """Un pipeline ``A`` dont les deux qualités diffèrent pour chaque métrique :
    ``d0`` en échec, ``d1`` partielle (le début de la phrase, plus ou moins long selon
    la variante), les autres plus ou moins fautives. Deux variantes : deux runs dont
    les valeurs ne se recouvrent pas."""
    sorties: dict[str, Any] = {
        d: _SORTIES_COMPARE[variante][i % 3].encode()
        for i, d in enumerate(REFS_COMPARE)
    }
    sorties["d0"] = AdapterStepError("panne")
    sorties["d1"] = _MOTS[: 14 + 16 * variante].encode()
    return execute(
        spec(
            corpus(tmp_path, REFS_COMPARE),
            [pipeline("A", step("ocr", "ce_a"))],
            [text_view(metrics=METRIQUES_COMPARE)],
            failure_policy=politique,
        ),
        registry_with(BriqueOctets("ce_a", sorties, partial=frozenset({"d1"}))),
    )


def _verifie_compare(
    html: str, runs: tuple[RunResult, RunResult], politiques: tuple[str, str]
) -> list[str]:
    """Pour chaque métrique et chaque côté dont les deux qualités diffèrent : la
    valeur de l'autre qualité et sa couverture sont écrites dans la ligne."""
    lignes = _lignes(html)
    manques: list[str] = []
    for metrique in METRIQUES_COMPARE:
        candidates = [t for t in lignes if re.match(rf"A texte {metrique}\b", t)]
        assert len(candidates) == 1, f"ligne de {metrique} : {lignes}"
        ligne = candidates[0]
        valeurs: list[float] = []
        for cote, run, politique in zip("AB", runs, politiques, strict=True):
            principal, autre = _qualites(_json(run), "A", metrique, politique)
            valeurs.extend([principal["value"], autre["value"]])
            if (principal["value"], principal["support"]) == (
                autre["value"],
                autre["support"],
            ):
                continue
            if not affiche(ligne, autre["value"]):
                manques.append(
                    f"{metrique}, run {cote} : autre qualité "
                    f"({autre['value']:.4f}) absente"
                )
            if not re.search(_couverture(autre), ligne):
                manques.append(
                    f"{metrique}, run {cote} : couverture "
                    f"{autre['support']}/{autre['expected']}"
                )
        assert len({f"{v:.4f}" for v in valeurs}) == len(valeurs), (
            f"contrôle du banc : valeurs de {metrique} qui se recouvrent"
        )
    return manques


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("politique", POLITIQUES)
def test_b3__le_rapport_compare_ecrit_l_autre_qualite_de_chaque_run_avec_la_legende(
    tmp_path: Path, politique: str, lang: str
) -> None:
    """B3 (« la règle … vaut pour **toute** surface qui affiche un principal : …
    rapport ``cinoc compare`` compris » ; N9 ; N11, « qualité et politique de chaque
    run ») : deux runs de même politique dont le pipeline ``A`` a une unité en échec et
    une partielle, donc deux qualités qui diffèrent pour chaque métrique (CER, WER,
    exactitude de caractères). Dans la ligne de chaque métrique, la valeur de l'autre
    qualité de **chacun** des deux runs et sa couverture sont écrites à côté des
    principaux, et le rapport porte la légende. ``n9_surfaces`` : ``render_comparison``
    n'écrivait que le principal de chaque run."""
    runs = []
    for variante in (0, 1):
        (tmp_path / str(variante)).mkdir()
        runs.append(_run_compare(tmp_path / str(variante), politique, variante))
    html = render_comparison(runs[0], runs[1], lang=lang)
    manques = _verifie_compare(html, (runs[0], runs[1]), (politique, politique))
    assert not manques, "\n".join(manques)
    principale, autre = _noms_qualites(politique, lang)
    assert _legende(texte_visible(html), lang, principale, autre), (
        f"légende absente ({principale} / {autre}) : {texte_visible(html)[-400:]}"
    )


@pytest.mark.parametrize("lang", LANGUES)
def test_b3__le_rapport_compare_ecrit_l_autre_qualite_quand_les_politiques_different(
    tmp_path: Path, lang: str
) -> None:
    """B3, N11 : un run sous ``exclude`` et un run sous ``empty_page``. Chaque côté
    écrit l'autre qualité **de son run** (l'opérationnelle à côté du conditionnel du
    premier, le conditionnel à côté de l'opérationnelle du second), avec sa couverture
    : sans cela, le Δ d'un principal avec un autre passerait pour un écart de
    pipeline sans que rien ne montre ce que mesurait chaque côté."""
    runs = []
    for variante, politique in enumerate(POLITIQUES):
        (tmp_path / politique).mkdir()
        runs.append(_run_compare(tmp_path / politique, politique, variante))
    html = render_comparison(runs[0], runs[1], lang=lang)
    manques = _verifie_compare(html, (runs[0], runs[1]), POLITIQUES)
    assert not manques, "\n".join(manques)


# --------------------------------------------------------------------------
# (e) m3 : le CSV n'a aucune ligne de document pour un pipeline hors vue.
# --------------------------------------------------------------------------

REF_M3 = "abcdefghij"


def _hors_vue_deux_vues(tmp_path: Path, politique: str) -> RunResult:
    """``Phors`` (un OCR seul, ``RAW_TEXT``) ne produit aucun type que la vue
    « corrige » note, et échoue sur ``d1`` ; ``Qdans`` (OCR puis correction) est vu
    dans les deux vues. ``Phors`` est dans la vue « texte »."""
    refs = {"d1": REF_M3, "d2": REF_M3, "d3": REF_M3}
    p = BriqueOctets(
        "ce_ocr_p",
        {"d1": AdapterStepError("panne"), "d2": REF_M3.encode(), "d3": REF_M3.encode()},
    )
    q_ocr = BriqueOctets("ce_ocr_q", dict.fromkeys(refs, b"abcdefghiX"))
    q_corr = BriqueOctets(
        "ce_corr_q",
        dict.fromkeys(refs, REF_M3.encode()),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
    )
    chaine = pipeline(
        "Qdans",
        step("ocr", "ce_ocr_q"),
        step("corr", "ce_corr_q", in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT),
    )
    return execute(
        spec(
            corpus(tmp_path, refs),
            [pipeline("Phors", step("ocr", "ce_ocr_p")), chaine],
            [text_view("texte"), text_view("corrige", candidates=(T.CORRECTED_TEXT,))],
            failure_policy=politique,
        ),
        registry_with(p, q_ocr, q_corr),
    )


@pytest.mark.parametrize("politique", POLITIQUES)
def test_m3__le_csv_n_a_aucune_ligne_de_document_pour_un_pipeline_hors_vue(
    tmp_path: Path, politique: str
) -> None:
    """m3 (« le CSV suit la règle des tableaux de vue : aucune ligne de document pour
    un pipeline hors vue » ; question 8, D1 ; « un pipeline hors vue n'a aucune
    ligne dans les tableaux d'une vue où il est hors vue ») : ``Phors`` ne produit
    aucun texte corrigé, la vue « corrige » ne le voit pas : le CSV n'a aucune ligne
    ``document`` pour ``(corrige, Phors)`` — alors qu'il en garde pour ``(texte,
    Phors)`` et ``(corrige, Qdans)``, où ils sont vus. ``q8_hors_vue`` : seize lignes
    ``document`` d'un pipeline hors vue, avec son CER vide."""
    result = _hors_vue_deux_vues(tmp_path, politique)
    lignes = [
        ligne
        for ligne in csv.DictReader(io.StringIO(run_result_csv(result)))
        if ligne["scope"] == "document"
    ]
    par_couple = {(ligne["view"], ligne["pipeline"]) for ligne in lignes}
    assert ("texte", "Phors") in par_couple, "contrôle : Phors est vu dans « texte »"
    assert ("corrige", "Qdans") in par_couple, (
        "contrôle : Qdans est vu dans « corrige »"
    )
    hors = sorted(
        (ligne["document_id"], ligne["metric"])
        for ligne in lignes
        if (ligne["view"], ligne["pipeline"]) == ("corrige", "Phors")
    )
    assert not hors, f"lignes de document de Phors dans la vue « corrige » : {hors}"


# --------------------------------------------------------------------------
# (f) m5 : compare.js traite un schema_version qui n'est pas un entier.
# --------------------------------------------------------------------------


def test_m5__compare_js_traite_un_schema_version_qui_n_est_pas_un_entier() -> None:
    """m5 (« un ``schema_version`` qui n'est pas un entier est refusé avec un message
    qui le dit (Python ; et le source de ``compare.js`` le traite) »). **Limite**, la
    même que pour N10 : le dépôt n'a aucun banc d'exécution de ``compare.js`` ; ce test
    lit son source. Il doit tester que ``schema_version`` est un entier
    (``Number.isInteger`` ou ``Number.isSafeInteger``) et porter le message qui dit
    que ce n'est pas le cas. Le source ne comparait que ``!== SCHEMA`` : la chaîne
    ``"7"`` était refusée par « schema_version 7, attendu 7 »."""
    from cinoc.reports.embedded import asset_text

    source = asset_text("compare.js")
    manques = []
    if not re.search(r"Number\.is(?:Safe)?Integer\(", source):
        manques.append("le script ne teste pas que schema_version est un entier")
    if not re.search(r"pas un entier|not an integer", source, re.IGNORECASE):
        manques.append("le script n'a pas de message « n'est pas un entier »")
    assert not manques, manques
