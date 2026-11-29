"""Tranche 2 · forme de l'exécution : l'étape est l'unité d'enregistrement (K3).

``CONTRATS.md`` § 2.2 : ``DocumentExecution(steps: tuple[StepRecord, ...])``,
issue, usage et pool **déduits** ; une étape en échec garde les records et les
artefacts de l'amont (F2) ; l'unité en échec garde la facture de l'étape fautive
(A12) ; ``step_not_reached`` pour l'aval d'un échec (§ 2.1 b) ; « produit ⊆
déclaré » vérifié à l'exécution (§ 2.1, N1).

Les tests qui lisent une ``DocumentExecution`` l'observent à la sortie de
``PipelineExecutor.execute_document`` (seul producteur public), pendant un vrai
``cinoc.app.run`` ; ceux qui lisent le ``RunResult`` passent par le run seul.
Origine : le port de ``test_ce_echecs_partiels.py`` (contre-expertise) et des
tests nouveaux ; le test vert qui figeait « échec ⇒ aucun artefact »
(``le_type_interdit_bien_les_artefacts_dune_unite_failed``, § 4.3) est inversé
par ``test_f2_etape_en_echec__...``.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest

from cinoc.domain.usage import LineOutcomes, ResourceUsage
from cinoc.pipeline.types import DocumentExecution
from tests.adversarial._contrat import axes, couverture
from tests.adversarial.applicabilite_echecs._kit import (
    corpus,
    levenshtein,
    per_document,
    spec,
    text_view,
)
from tests.adversarial.etape._etape import (
    CHAMPS_RECORD,
    Brique,
    T,
    echoue,
    espionner,
    etape,
    etapes,
    lancer,
    lire,
    par_document,
    pipeline,
    texte,
)

pytestmark = pytest.mark.tranche("2")

REF = "abcdefghijklmnopqrst"


def _usage(entree: int, sortie: int = 1) -> ResourceUsage:
    return ResourceUsage(tokens_in=entree, tokens_out=sortie)


def _chaine(tmp_path: Path, *briques: Brique, refs: dict[str, str] | None = None):  # type: ignore[no-untyped-def]
    """Un pipeline ``etape-1 → etape-2 → …`` (ids ``a``, ``b``, ``c``) sur un
    corpus d'un document ; aucune vue (seule l'exécution est en jeu)."""
    dossier = tmp_path / "corpus"
    dossier.mkdir(exist_ok=True)
    etapes = [etape(chr(ord("a") + i), b) for i, b in enumerate(briques)]
    return spec(corpus(dossier, refs or {"d1": REF}), [pipeline("p", *etapes)], [])


def _trois() -> tuple[Brique, Brique, Brique]:
    """``a`` (IMAGE → RAW), ``b`` (RAW → RAW), ``c`` (RAW → CORRECTED) : 10, 100
    et 1000 jetons d'entrée."""
    a = Brique("ce_a", texte("A"), usage=_usage(10))
    b = Brique("ce_b", texte("B"), in_type=T.RAW_TEXT, usage=_usage(100))
    c = Brique(
        "ce_c",
        texte("C"),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
        usage=_usage(1000),
    )
    return a, b, c


# --------------------------------------------------------------------------
# Forme : une suite de StepRecord, le reste est déduit
# --------------------------------------------------------------------------


def test_forme__document_execution_ne_stocke_que_les_steps() -> None:
    """§ 2.2 : ``DocumentExecution(steps)`` ; issue, usage et pool sont
    **déduits** (une structure, trois lectures) — aucun champ stocké ne les
    redouble."""
    champs = {
        f.name for f in getattr(DocumentExecution, "__dataclass_fields__", {}).values()
    } or set(getattr(DocumentExecution, "model_fields", {}))
    assert champs == {"steps"}, (
        f"DocumentExecution stocke {sorted(champs)} : l'issue, l'usage, la "
        "facture et les issues de lignes y sont des champs, pas des déductions "
        "de `steps` (CONTRATS.md § 2.2)"
    )
    for nom in ("outcome", "usage", "artifacts"):
        brut = inspect.getattr_static(DocumentExecution, nom, None)
        assert isinstance(brut, property), (
            f"DocumentExecution.{nom} doit se déduire des records (propriété), "
            f"pas se stocker : {type(brut).__name__}"
        )


def test_forme__chaque_etape_laisse_un_step_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§ 2.2 : une exécution est la suite des ``StepRecord`` des étapes du
    pipeline, dans l'ordre, chacun avec les champs du contrat (tranche 2 :
    ``environment`` relève de la tranche 3, il n'est pas lu)."""
    espion = espionner(monkeypatch)
    a, b, c = _trois()
    lancer(_chaine(tmp_path, a, b, c), [a, b, c])
    execution = espion.une()
    steps = lire(execution, "steps", "§ 2.2, DocumentExecution(steps)")
    assert isinstance(steps, tuple), type(steps)
    records = etapes(execution)
    assert [r.step_id for r in records] == ["a", "b", "c"]
    for record in records:
        for champ in CHAMPS_RECORD:
            lire(record, champ, "§ 2.2, StepRecord")
        assert record.outcome == "ok"
    attendu = {"a": T.RAW_TEXT, "b": T.RAW_TEXT, "c": T.CORRECTED_TEXT}
    for record in records:
        assert set(record.artifacts) == {attendu[record.step_id]}
    assert [r.usage.tokens_in for r in records] == [10, 100, 1000]


@pytest.mark.parametrize(
    ("drapeaux", "issue"),
    [
        pytest.param({}, "ok", id="complete"),
        pytest.param({"b": "truncated"}, "truncated", id="coupee"),
        pytest.param({"c": "partial"}, "partial", id="partielle"),
        pytest.param(
            {"b": "truncated", "c": "partial"}, "partial", id="partielle-l-emporte"
        ),
    ],
)
def test_forme__issue_de_lunite_deduite_des_records(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    drapeaux: dict[str, str],
    issue: str,
) -> None:
    """§ 2.2 (issue déduite) et § 2.1 f : l'issue de l'unité est lue sur les
    records — ``partial`` l'emporte sur ``truncated`` ; chaque record porte
    l'issue de **son** étape."""
    espion = espionner(monkeypatch)
    a, b, c = _trois()
    if drapeaux.get("b") == "truncated":
        b.troncature = lambda _appel: "max_tokens"
    if drapeaux.get("c") == "partial":
        c.partielle = lambda _appel: "repli"
    lancer(_chaine(tmp_path, a, b, c), [a, b, c])
    execution = espion.une()
    records = etapes(execution)
    assert execution.outcome == issue
    assert [r.outcome for r in records] == [
        "ok",
        "truncated" if "b" in drapeaux else "ok",
        "partial" if "c" in drapeaux else "ok",
    ]


def test_forme__issues_d_etape_et_lignes_portees_par_le_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§ 2.1 f, D12 : ``step_issues`` (l'ensemble trié des issues de l'étape) et
    ``line_outcomes`` sont **déplacés dans le StepRecord** sans changer de
    sémantique : une étape à la fois coupée et partielle reste typée des deux
    côtés, et ses comptes de lignes sont les siens."""
    espion = espionner(monkeypatch)
    a, b, c = _trois()
    b.troncature = lambda _appel: "max_tokens"
    b.partielle = lambda _appel: "repli"
    b.lignes = LineOutcomes(corrected=2, abstained=1, refused={"rejected": 1})
    lancer(_chaine(tmp_path, a, b, c), [a, b, c])
    records = etapes(espion.une())
    deuxieme = records[1]
    assert deuxieme.outcome == "partial"  # l'issue d'un record est unique
    assert lire(deuxieme, "step_issues", "§ 2.1 f, D12") == ("partial", "truncated")
    assert lire(deuxieme, "line_outcomes", "§ 2.1 f") == b.lignes
    assert lire(records[0], "step_issues", "§ 2.1 f, D12") == ()
    assert lire(records[0], "line_outcomes", "§ 2.1 f") is None


def test_forme__usage_de_lunite_somme_des_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§ 2.2 (usage déduit) : la consommation de l'unité est la somme des
    consommations de ses records (jetons 10 + 100 + 1000)."""
    espion = espionner(monkeypatch)
    a, b, c = _trois()
    lancer(_chaine(tmp_path, a, b, c), [a, b, c])
    execution = espion.une()
    records = etapes(execution)
    assert execution.usage.tokens_in == 1110
    assert execution.usage.tokens_out == 3
    assert execution.usage.duration_seconds == pytest.approx(
        sum(r.usage.duration_seconds or 0.0 for r in records)
    )


def test_forme__pool_deduit_du_dernier_artefact_par_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§ 2.2 (pool déduit) : le pool est le dernier artefact **par type** des
    records, dans l'ordre d'exécution (``b`` écrase ``a`` pour RAW_TEXT) ; les
    deux restent lisibles dans leurs records."""
    espion = espionner(monkeypatch)
    a, b, c = _trois()
    lancer(_chaine(tmp_path, a, b, c), [a, b, c])
    execution = espion.une()
    pool = execution.artifacts
    assert espion.texte(pool[T.RAW_TEXT]) == "B"
    assert espion.texte(pool[T.CORRECTED_TEXT]) == "C"
    records = etapes(execution)
    assert espion.texte(records[0].artifacts[T.RAW_TEXT]) == "A"


# --------------------------------------------------------------------------
# F2 · conservation de l'amont ; A12 · facture de l'étape fautive
# --------------------------------------------------------------------------


def test_f2_etape_en_echec__lamont_est_conserve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F2 (§ 2.2) : l'étape ``b`` échoue, l'exécuteur **rend** les records de
    l'amont et celui de l'échec — ``a`` garde son artefact, ``c`` n'est ni
    exécutée ni enregistrée (« pas de record sautée »). Inverse le test vert
    qui exigeait « échec ⇒ aucun artefact » (§ 4.3)."""
    espion = espionner(monkeypatch)
    a, b, c = _trois()
    b.contenu = echoue("réponse refusée", billed=_usage(300, 0))
    lancer(_chaine(tmp_path, a, b, c), [a, b, c])
    execution = espion.une()
    records = etapes(execution)
    assert [r.step_id for r in records] == ["a", "b"]
    amont, fautive = records
    assert amont.outcome == "ok"
    assert espion.texte(amont.artifacts[T.RAW_TEXT]) == "A"
    assert fautive.outcome == "failed"
    assert fautive.reason == "engine"
    assert "réponse refusée" in (fautive.message or "")
    assert execution.outcome == "failed"
    assert T.RAW_TEXT in execution.artifacts  # le pool garde l'amont
    assert c.appels == []  # l'aval n'a rien reçu à lire


def test_a12_unite_en_echec__le_record_garde_la_facture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A12 (§ 2.2) : la facture de l'étape fautive est dans **son** record ;
    l'usage de l'unité est la somme de l'amont payé (10) et du refus (300)."""
    espion = espionner(monkeypatch)
    a, b, c = _trois()
    b.contenu = echoue(billed=_usage(300, 7))
    lancer(_chaine(tmp_path, a, b, c), [a, b, c])
    execution = espion.une()
    records = etapes(execution)
    assert (records[1].outcome, records[1].usage.tokens_in) == ("failed", 300)
    assert records[1].usage.tokens_out == 7
    assert (execution.usage.tokens_in, execution.usage.tokens_out) == (310, 8)


@pytest.mark.valide
def test_a12_unite_en_echec__le_run_result_porte_les_deux_factures(
    tmp_path: Path,
) -> None:
    """A12 (port de ``echec_partiel__le_cout_amont_reste_compte_a_lunite``) :
    l'unité ``b`` a payé l'OCR (500/200, 1 page) puis le refus du correcteur
    (300) ; sa ligne d'usage du ``RunResult`` porte les deux."""
    ocr = Brique(
        "ce_ocr",
        par_document({"a": "x", "b": "y"}),
        usage=ResourceUsage(tokens_in=500, tokens_out=200, billed_pages=1),
    )
    llm = Brique(
        "ce_llm",
        echoue(
            billed=ResourceUsage(tokens_in=300), documents=frozenset({"b"}), sinon=REF
        ),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
        usage=ResourceUsage(tokens_in=300, tokens_out=100),
    )
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"a": REF, "b": REF}),
        [pipeline("ocr_llm", etape("ocr", ocr), etape("llm", llm))],
        [],
    )
    resultat = lancer(run_spec, [ocr, llm])
    unite = next(u for u in resultat.usage if u.document_id == "b")
    assert unite.outcome == "failed"
    assert (unite.usage.tokens_in, unite.usage.tokens_out) == (800, 200)
    assert unite.usage.billed_pages == 1


# --------------------------------------------------------------------------
# F2 / § 2.1 b · ce que voient les vues d'un pipeline dont une étape a échoué
# --------------------------------------------------------------------------


def _trois_vues(tmp_path: Path):  # type: ignore[no-untyped-def]
    """``a`` (RAW, une erreur sur ``a-y``) → ``b`` (CORRECTED, échoue sur ``y``)
    → ``c`` (CORRECTED) ; une vue par étape, deux documents."""
    a = Brique("ce_a", par_document({"x": REF[:-1] + "X", "y": REF[:-1] + "Y"}))
    b = Brique(
        "ce_b",
        echoue(documents=frozenset({"y"}), sinon=REF),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
    )
    c = Brique("ce_c", texte(REF), in_type=T.CORRECTED_TEXT, out_type=T.CORRECTED_TEXT)
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    vues = [
        text_view("va", candidates=(T.RAW_TEXT,), target_step="a"),
        text_view("vb", candidates=(T.CORRECTED_TEXT,), target_step="b"),
        text_view("vc", candidates=(T.CORRECTED_TEXT,), target_step="c"),
    ]
    run_spec = spec(
        corpus(dossier, {"x": REF, "y": REF}),
        [pipeline("p", etape("a", a), etape("b", b), etape("c", c))],
        vues,
    )
    return lancer(run_spec, [a, b, c])


@pytest.mark.discutable("C12-granularite-etape")
def test_f2_vue_de_lamont__reste_notee_sur_la_sortie_produite(tmp_path: Path) -> None:
    """F2 (port de ``echec_partiel__lamont_reussi_reste_observable``, C12) :
    ``b`` échoue sur ``y`` ; la vue qui cible ``a`` note le texte que ``a`` a
    produit (et payé) pour ``y`` : CER = d(REF, texte)/|REF| = 1/20."""
    resultat = _trois_vues(tmp_path)
    attendu = levenshtein(REF, REF[:-1] + "Y") / len(REF)
    note = per_document(resultat, "p", "y", view="va")
    assert axes(note) == ("applicable", "available", "valid")
    assert note.value == pytest.approx(attendu)
    assert attendu == pytest.approx(0.05)


def test_k3_vue_en_aval_d_un_echec__step_not_reached(tmp_path: Path) -> None:
    """§ 2.1 b, tranche 2 : ``b`` échoue sur ``y`` ; la vue qui cible ``b`` dit
    ``step_failed``, celle qui cible ``c`` (en aval de l'échec, jamais atteinte)
    dit ``step_not_reached`` — deux causes d'exécution distinctes, et la
    couverture les ventile."""
    resultat = _trois_vues(tmp_path)
    assert axes(per_document(resultat, "p", "y", view="vb"))[1] == "step_failed"
    assert axes(per_document(resultat, "p", "y", view="vc"))[1] == "step_not_reached"
    for vue in ("vb", "vc"):
        assert axes(per_document(resultat, "p", "x", view=vue))[1] == "available"
    couvertures = {}
    for entree in resultat.pipelines:
        score = next(s for s in entree.conditional_aggregate if s.metric == "cer")
        couvertures[entree.view] = dict(couverture(score))
    assert couvertures == {
        "va": {},
        "vb": {"step_failed": 1},
        "vc": {"step_not_reached": 1},
    }


def test_k3_vue_sans_cible__etape_finale_en_echec_ou_en_aval_d_un_echec(
    tmp_path: Path,
) -> None:
    """§ 2.2, précisions (cible d'une vue) : une vue sans ``target_step`` lit
    l'étape **finale** du pipeline. Sur le pipeline ``long`` (``a → b → c``,
    ``b`` échoue sur ``y``) l'étape finale ``c`` est en aval de l'échec :
    ``step_not_reached`` ; sur ``court`` (``a → b``) l'étape finale **est**
    l'étape en échec : ``step_failed``. ``step_not_reached`` reste réservé aux
    étapes en aval d'une étape en échec."""
    a = Brique("ce_a", texte(REF))
    b = Brique(
        "ce_b",
        echoue(documents=frozenset({"y"}), sinon=REF),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
    )
    c = Brique("ce_c", texte(REF), in_type=T.CORRECTED_TEXT, out_type=T.CORRECTED_TEXT)
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"x": REF, "y": REF}),
        [
            pipeline("long", etape("a", a), etape("b", b), etape("c", c)),
            pipeline("court", etape("a", a), etape("b", b)),
        ],
        [text_view("final", candidates=(T.CORRECTED_TEXT,))],
    )
    resultat = lancer(run_spec, [a, b, c])
    assert axes(per_document(resultat, "long", "y", view="final"))[1] == (
        "step_not_reached"
    )
    assert axes(per_document(resultat, "court", "y", view="final"))[1] == "step_failed"
    for nom in ("long", "court"):
        assert axes(per_document(resultat, nom, "x", view="final"))[1] == "available"


# --------------------------------------------------------------------------
# « produit ⊆ déclaré » vérifié à l'exécution (§ 2.1, N1)
# --------------------------------------------------------------------------


def _produit_trop() -> tuple[Brique, Brique]:
    """Un module qui **peut** produire RAW_TEXT et CORRECTED_TEXT, rendu par une
    étape qui ne déclare que RAW_TEXT : il rend les deux."""
    trop = Brique(
        "ce_trop",
        texte("brut"),
        extras={T.CORRECTED_TEXT: lambda _appel: "corrigé"},
    )
    aval = Brique("ce_aval", texte("suite"), in_type=T.RAW_TEXT)
    return trop, aval


def test_k3_produit_inclus_dans_declare__etape_en_echec_typee(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§ 2.1 (N1) : un module qui rend un type que **son étape** ne déclare pas
    met l'étape en échec typé — record ``failed`` de motif
    ``undeclared_output_type`` et un message qui nomme l'étape et le type ;
    rien n'est publié du type non déclaré, et l'aval n'est pas exécuté."""
    espion = espionner(monkeypatch)
    trop, aval = _produit_trop()
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"d1": REF}),
        [
            pipeline(
                "p",
                etape("a", trop, sorties=(T.RAW_TEXT,)),
                etape("b", aval),
            )
        ],
        [],
    )
    lancer(run_spec, [trop, aval])
    execution = espion.une()
    records = etapes(execution)
    assert [(r.step_id, r.outcome) for r in records] == [("a", "failed")]
    assert records[0].reason == "undeclared_output_type"
    message = (records[0].message or "").lower()
    assert "corrected_text" in message
    assert re.search(r"\ba\b", message), f"le message ne nomme pas l'étape : {message}"
    assert T.CORRECTED_TEXT not in execution.artifacts
    assert aval.appels == []


def test_k3_produit_inclus_dans_declare__l_unite_n_est_pas_ok(
    tmp_path: Path,
) -> None:
    """§ 2.1 (N1), vu du ``RunResult`` : l'unité dont une étape a rendu un type
    non déclaré est ``failed`` avec son motif et son message, jamais ``ok``."""
    trop, aval = _produit_trop()
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"d1": REF}),
        [pipeline("p", etape("a", trop, sorties=(T.RAW_TEXT,)), etape("b", aval))],
        [],
    )
    resultat = lancer(run_spec, [trop, aval])
    (unite,) = resultat.usage
    assert unite.outcome == "failed", (
        f"unité {unite.outcome!r} : un type non déclaré est passé sous silence"
    )
    assert unite.reason == "undeclared_output_type"
    assert "corrected_text" in (unite.message or "").lower()


# --------------------------------------------------------------------------
# Un module qui ne rend rien d'inattendu : témoin d'ordre des records
# --------------------------------------------------------------------------


def test_forme__les_records_suivent_l_ordre_du_pipeline_pas_celui_des_types(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§ 2.2 : deux étapes qui produisent le même type donnent **deux** records,
    dans l'ordre du pipeline (le pool n'en garde qu'un, les records tous)."""
    espion = espionner(monkeypatch)
    premiere = Brique("ce_p1", texte("premier"))
    seconde = Brique("ce_p2", texte("second"))
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"d1": REF}),
        [
            pipeline(
                "p",
                etape("lecture1", premiere),
                etape("lecture2", seconde, inputs_from={T.IMAGE: "__initial__"}),
            )
        ],
        [],
    )
    lancer(run_spec, [premiere, seconde])
    execution = espion.une()
    records = etapes(execution)
    lus = [espion.texte(r.artifacts[T.RAW_TEXT]) for r in records]
    assert lus == ["premier", "second"]
