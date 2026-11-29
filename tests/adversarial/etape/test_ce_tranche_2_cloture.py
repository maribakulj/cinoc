"""Tranche 2 · la clôture (29/11, seconde passe) : refus avant de payer (F8),
intégrité indépendante du cache, type déclaré absent d'une réponse, motif des
temporaires, reste de D10.

Spécification : ``CONTRATS.md``, bloc « Clôture de la tranche 2 (29/11, seconde
passe : « validable ») » (§ 2.2). Contre-exemples de la revue : ``c8e_spec_main``
et ``c8f_mistral_main`` (F8), ``c10_integrite``, ``c8c_mistral_tete`` (type
absent), ``c9b_temporaires`` (motif).

Chaque test affirme l'attendu du contrat sur un cas minimal ; l'oracle est
indépendant du produit : compteurs d'appels des moteurs factices, distance
d'édition écrite à la main, listage du disque, lecture de l'arbre syntaxique.
"""

from __future__ import annotations

import ast
import json
import uuid
from pathlib import Path
from typing import Any

import pytest
import yaml

from cinoc.app.loader import load_run_spec
from cinoc.app.models import check_spec_models
from cinoc.app.modules.registry import (
    ModuleRegistry,
    check_spec_settings,
    register_default_modules,
)
from cinoc.app.resume import CacheFormatError, ResumeStore
from cinoc.app.spec_coherence import check as check_coherence
from cinoc.domain.errors import CinocError
from cinoc.domain.pipeline import PipelineStep
from cinoc.domain.usage import ResourceUsage
from cinoc.interfaces import cli
from cinoc.pipeline.types import StepOutput
from tests.adversarial.applicabilite_echecs._kit import (
    aggregate,
    corpus,
    levenshtein,
    per_document,
    spec,
    text_view,
)
from tests.adversarial.applicabilite_echecs._kit_revue import vue_layout
from tests.adversarial.etape._etape import (
    Brique,
    T,
    espionner,
    etape,
    etapes,
    lancer,
    pipeline,
)

pytestmark = pytest.mark.tranche("2")

RACINE = Path(__file__).resolve().parents[3]
CASSETTE = RACINE / "tests" / "fixtures" / "cassettes" / "ocr" / "mistral_ocr_4.json"


# ---------------------------------------------------------------------------
# F8 : refus avant de payer
# ---------------------------------------------------------------------------

#: (brique, réglages ENVOYÉS, type que ce réglage fait produire)
MOTEURS_F8 = [
    pytest.param(
        "tesseract:fra",
        {"label": "fra", "lang": "fra", "alto": True},
        "alto_xml",
        id="tesseract-alto",
    ),
    pytest.param(
        "mistral_ocr:m",
        {"label": "m", "model": "mistral-ocr-latest", "layout": True},
        "layout",
        id="mistral-layout",
    ),
]


class _Moteurs:
    """Les deux moteurs factices : chaque appel est compté (zéro avant refus)."""

    def __init__(self) -> None:
        self.appels: list[str] = []


@pytest.fixture
def moteurs(monkeypatch: pytest.MonkeyPatch) -> _Moteurs:
    espion = _Moteurs()
    cas = json.loads(CASSETTE.read_text(encoding="utf-8"))

    def tesseract(**_: Any) -> dict[str, bytes]:
        espion.appels.append("tesseract")
        return {"txt": b"Le Petit Journal", "tsv": b"", "alto": b"<alto/>"}

    def mistral(**_: Any) -> dict[str, Any]:
        espion.appels.append("mistral_ocr")
        return json.loads(json.dumps(cas["responses"]["markdown"]))

    monkeypatch.setattr("cinoc.adapters.ocr.tesseract.run_tesseract", tesseract)
    monkeypatch.setattr("cinoc.adapters.ocr.mistral_ocr._invoke_mistral_ocr", mistral)
    monkeypatch.setenv("MISTRAL_API_KEY", "sk-test")
    return espion


@pytest.fixture
def hors_ligne(monkeypatch: pytest.MonkeyPatch) -> None:
    """``--check`` interroge le fournisseur pour chaque modèle nommé (D13) :
    sans réseau, on garde le contrôle local (langues Tesseract) et on coupe la
    seule liste distante — elle n'est pas ce qu'on teste."""
    import cinoc.app.models as modeles

    original = modeles.check_spec_models
    monkeypatch.setattr(
        modeles,
        "check_spec_models",
        lambda spec_, *, live: original(spec_, live=False),
    )


def _spec_main(
    dossier: Path,
    adapter: str,
    reglages: dict[str, object],
    sorties: list[str],
) -> Path:
    """Une spec écrite **à la main** (YAML, pas une recette) : une étape OCR qui
    déclare ``sorties``, et les réglages ``reglages`` envoyés à la brique."""
    dossier.mkdir(parents=True)
    (dossier / "p.png").write_bytes(b"\x89PNG stub")
    (dossier / "p.gt.txt").write_text("Le Petit Journal", encoding="utf-8")
    contenu = {
        "corpus": {
            "name": "c",
            "documents": [
                {
                    "id": "p",
                    "image_uri": "p.png",
                    "ground_truths": [{"type": "raw_text", "uri": "p.gt.txt"}],
                }
            ],
        },
        "pipelines": [
            {
                "name": "t",
                "initial_inputs": ["image"],
                "steps": [
                    {
                        "id": "ocr",
                        "kind": "ocr",
                        "adapter_name": adapter,
                        "input_types": ["image"],
                        "output_types": sorties,
                    }
                ],
            }
        ],
        "evaluation": {
            "views": [
                {"name": "v", "candidate_types": ["raw_text"], "metric_names": ["cer"]}
            ]
        },
        "adapter_kwargs": {adapter: reglages},
        "run_id": "f8",
    }
    chemin = dossier / "run.yaml"
    chemin.write_text(yaml.safe_dump(contenu, allow_unicode=True), encoding="utf-8")
    return chemin


@pytest.mark.parametrize(("adapter", "reglages", "produit"), MOTEURS_F8)
def test_f8__le_check_refuse_un_reglage_qui_fait_produire_un_type_non_declare(
    adapter: str,
    reglages: dict[str, object],
    produit: str,
    tmp_path: Path,
    moteurs: _Moteurs,
    hors_ligne: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F8 (« la validation préalable confronte les types déclarés de chaque
    étape aux types que ses réglages font produire ; une incohérence est refusée
    avant tout appel ») : ``cinoc run --check`` sort en erreur et ne dit pas
    « Spec valide » pour une étape qui ne déclare que ``raw_text`` alors que son
    réglage fait produire ``produit``. Contrôle : la même spec qui le déclare
    passe. ``c8e_spec_main`` / ``c8f_mistral_main`` : ``--check`` répondait
    « Spec valide »."""
    bonne = _spec_main(tmp_path / "ok", adapter, reglages, ["raw_text", produit])
    assert cli.main(["run", str(bonne), "--check"]) == 0, "contrôle"
    capsys.readouterr()
    mauvaise = _spec_main(tmp_path / "ko", adapter, reglages, ["raw_text"])
    code = cli.main(["run", str(mauvaise), "--check"])
    sortie = capsys.readouterr()
    assert code != 0, (
        f"--check a accepté une étape qui ne déclare pas {produit!r} alors que "
        f"{adapter} le produira (code {code}) : {sortie.out[-200:]!r}"
    )
    assert "Spec valide" not in sortie.out
    assert moteurs.appels == [], "le moteur a été appelé pendant --check"


@pytest.mark.parametrize(("adapter", "reglages", "produit"), MOTEURS_F8)
def test_f8__la_validation_prealable_de_l_app_refuse_avant_tout_appel(
    adapter: str,
    reglages: dict[str, object],
    produit: str,
    tmp_path: Path,
    moteurs: _Moteurs,
) -> None:
    """F8 : la chaîne de validation de la couche ``app`` que ``--check`` appelle
    (cohérence, modèles, réglages — dans l'ordre de la CLI) lève une erreur
    typée (``CinocError``) pour la spec incohérente, et aucun moteur n'est appelé.
    Contrôle : la même spec qui déclare ``produit`` passe cette chaîne."""
    registre = ModuleRegistry()
    register_default_modules(registre)

    def validation_prealable(chemin: Path) -> None:
        run_spec = load_run_spec(chemin)
        check_coherence(run_spec)
        check_spec_models(run_spec, live=False)
        check_spec_settings(run_spec, registre)

    validation_prealable(
        _spec_main(tmp_path / "ok", adapter, reglages, ["raw_text", produit])
    )
    mauvaise = _spec_main(tmp_path / "ko", adapter, reglages, ["raw_text"])
    with pytest.raises(CinocError) as erreur:
        validation_prealable(mauvaise)
    assert produit in str(erreur.value), (
        f"le refus ne nomme pas le type non déclaré {produit!r} : {erreur.value}"
    )
    assert moteurs.appels == []


@pytest.mark.parametrize(("adapter", "reglages", "produit"), MOTEURS_F8)
def test_f8__le_run_de_la_cli_refuse_avant_d_appeler_le_moteur(
    adapter: str,
    reglages: dict[str, object],
    produit: str,
    tmp_path: Path,
    moteurs: _Moteurs,
    hors_ligne: None,
) -> None:
    """F8 (« avant tout appel ») : sans ``--check``, ``cinoc run`` refuse la même
    spec avant l'appel au moteur (zéro appel compté), ne publie aucun rapport.
    ``c8f_mistral_main`` : l'appel était fait (facturé) puis l'étape échouait."""
    mauvaise = _spec_main(tmp_path / "ko", adapter, reglages, ["raw_text"])
    rapport = tmp_path / "rapport.html"
    code = cli.main(["run", str(mauvaise), "-o", str(rapport)])
    assert moteurs.appels == [], (
        f"{len(moteurs.appels)} appel(s) du moteur avant le refus (le run a rendu "
        f"le code {code}) : le refus vient après avoir payé"
    )
    assert code != 0
    assert not rapport.exists()


# ---------------------------------------------------------------------------
# Intégrité : indépendante du cache
# ---------------------------------------------------------------------------


class _Menteur(Brique):
    """Déclare, pour sa sortie, une empreinte qui n'est pas celle de ses octets."""

    def execute(self, inputs: Any, params: Any, context: Any, control: Any) -> Any:
        sortie = super().execute(inputs, params, context, control)
        vraie = sortie.artifacts[T.RAW_TEXT]
        fausse = vraie.model_copy(update={"content_hash": "0" * 64})
        return StepOutput(
            artifacts={T.RAW_TEXT: fausse},
            usage=ResourceUsage(tokens_in=5),
            served_models=("m",),
        )


def _run_integrite(tmp_path: Path, avec_cache: bool) -> tuple[Any, Brique]:
    menteur = _Menteur("ce_menteur", lambda _a: "le chat")
    aval = Brique(
        "ce_aval",
        lambda a: a.entree(T.RAW_TEXT).decode().upper(),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
    )
    (tmp_path / "c").mkdir()
    run_spec = spec(
        corpus(tmp_path / "c", {"d1": "le chat"}),
        [pipeline("P", etape("s", menteur), etape("c", aval))],
        [text_view("v", target_step="s")],
    )
    resultat = lancer(
        run_spec,
        [menteur, aval],
        cache=tmp_path / "cache" if avec_cache else None,
    )
    return resultat, aval


@pytest.mark.parametrize("avec_cache", [True, False], ids=["avec-cache", "sans-cache"])
def test_integrite__une_empreinte_declaree_fausse_fait_echouer_l_etape(
    avec_cache: bool, tmp_path: Path
) -> None:
    """Intégrité indépendante du cache (« l'exécuteur vérifie l'empreinte
    déclarée de chaque artefact contre ses octets, avec ou sans cache ») : une
    brique qui déclare une empreinte fausse met son étape en échec (``failed``,
    motif typé), l'étape aval n'est pas exécutée, et la vue n'est pas notée sur
    un texte non vérifié. ``c10_integrite`` : sans cache, l'étape passait
    ``ok`` et l'aval s'exécutait."""
    resultat, aval = _run_integrite(tmp_path, avec_cache)
    unite = resultat.usage[0]
    assert unite.outcome == "failed", (
        f"{'avec' if avec_cache else 'sans'} cache : unité {unite.outcome!r} "
        "au lieu de `failed` pour une empreinte déclarée fausse"
    )
    assert unite.reason is not None
    lignes = {ligne.step_id: ligne for ligne in unite.steps}
    assert lignes["s"].outcome == "failed"
    assert "c" not in lignes, "l'étape aval a un record : elle a été atteinte"
    assert aval.appels == [], "l'étape aval a été exécutée sur une sortie refusée"
    assert per_document(resultat, "P", "d1", view="v").value is None


def test_integrite__la_meme_spec_donne_la_meme_issue_avec_et_sans_cache(
    tmp_path: Path,
) -> None:
    """« La même spec donne la même issue » : ``(issue, motif, issues d'étapes)``
    de l'unité sont identiques avec et sans cache."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    avec, _ = _run_integrite(tmp_path / "a", True)
    sans, _ = _run_integrite(tmp_path / "b", False)

    def issue(resultat: Any) -> tuple[Any, ...]:
        unite = resultat.usage[0]
        return (
            unite.outcome,
            unite.reason,
            [(x.step_id, x.outcome, x.reason) for x in unite.steps],
        )

    assert issue(avec) == issue(sans), (
        f"avec cache {issue(avec)} ≠ sans cache {issue(sans)}"
    )


# ---------------------------------------------------------------------------
# Type déclaré absent d'une réponse
# ---------------------------------------------------------------------------


def _mistral_markdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Any, Any, str]:
    """Mistral OCR ``layout: true``, étape qui déclare ``raw_text`` et
    ``layout``, réponse **markdown sans blocs** (cassette) ; deux vues : le
    texte, et la mise en page lue comme texte. Rend ``(résultat, espion,
    référence)``."""
    cas = json.loads(CASSETTE.read_text(encoding="utf-8"))
    monkeypatch.setattr(
        "cinoc.adapters.ocr.mistral_ocr._invoke_mistral_ocr",
        lambda **_: json.loads(json.dumps(cas["responses"]["markdown"])),
    )
    monkeypatch.setenv("MISTRAL_API_KEY", "sk-test")
    etape_ocr = PipelineStep(
        id="ocr",
        kind="ocr",
        adapter_name="mistral_ocr:m",
        input_types=(T.IMAGE,),
        output_types=(T.RAW_TEXT, T.LAYOUT),
    )
    run_spec = spec(
        corpus(tmp_path, {"d1": cas["ground_truth"]}),
        [pipeline("m", etape_ocr)],
        [text_view("texte"), vue_layout("structure")],
    ).model_copy(
        update={
            "adapter_kwargs": {
                "mistral_ocr:m": {
                    "label": "m",
                    "model": "mistral-ocr-latest",
                    "layout": True,
                }
            }
        }
    )
    registre = ModuleRegistry()
    register_default_modules(registre)
    espion = espionner(monkeypatch)
    resultat = lancer(run_spec, registre)
    return resultat, espion, cas["ground_truth"]


def test_type_absent__l_etape_n_est_pas_partielle_et_le_texte_est_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Type déclaré absent (« l'étape n'est pas `partial` ; un texte complet ne
    sort pas du conditionnel parce qu'une mise en page manque ») : l'unité et
    l'étape ne sont pas ``partial``, la vue texte est ``available`` et ``valid``,
    son CER est défini et égal à la distance d'édition de référence, et
    l'agrégat conditionnel la compte (notés = attendus). ``c8c_mistral_tete`` :
    unité ``partial``, CER ``None``, validité ``partial_output``."""
    resultat, espion, reference = _mistral_markdown(tmp_path, monkeypatch)
    unite = resultat.usage[0]
    assert unite.outcome != "partial", (
        f"unité {unite.outcome!r} : la réponse sans bloc n'est pas une sortie partielle"
    )
    enregistrement = etapes(espion.une())[0]
    assert enregistrement.outcome != "partial"
    assert "partial" not in enregistrement.step_issues

    texte = espion.texte(enregistrement.artifacts[T.RAW_TEXT])
    attendu = levenshtein(reference, texte) / len(reference)
    score = per_document(resultat, "m", "d1", view="texte")
    assert (score.availability, score.validity) == ("available", "valid"), (
        f"vue texte : disponibilité {score.availability!r}, validité {score.validity!r}"
    )
    assert score.value is not None, "le CER du texte complet est indéfini"
    assert score.value == pytest.approx(attendu)
    conditionnel = aggregate(resultat, "m", view="texte")
    assert (conditionnel.support, conditionnel.expected) == (1, 1)
    assert not conditionnel.coverage


def test_type_absent__la_vue_qui_lit_la_mise_en_page_a_la_disponibilite_output_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """« Les vues qui lisent ce type ont la disponibilité `output_missing` » : la
    vue qui lit ``layout`` (projeté en texte) le dit, et ne note rien."""
    resultat, _espion, _ = _mistral_markdown(tmp_path, monkeypatch)
    score = per_document(resultat, "m", "d1", view="structure")
    assert score.availability == "output_missing", (
        f"vue de structure : disponibilité {score.availability!r}"
    )
    assert score.value is None


def _porte(brut: Any, issue: str, type_: str) -> bool:
    """Un objet (ou une chaîne) du JSON associe ``issue`` et ``type_`` : clé et
    valeur, élément d'une liste, ou deux champs d'un même objet. Lecture
    volontairement indifférente à la forme exacte (le contrat ne fixe pas le
    nom du champ), mais **locale** : le record entier ne suffit pas."""
    if isinstance(brut, str):
        return issue in brut and type_ in brut
    if isinstance(brut, dict):
        portes: list[str] = [str(k) for k in brut]
        for valeur in brut.values():
            if isinstance(valeur, (str, int, float, bool)):
                portes.append(str(valeur))
            elif isinstance(valeur, list):
                portes.extend(str(x) for x in valeur if not isinstance(x, (dict, list)))
        if issue in portes and type_ in portes:
            return True
        return any(_porte(valeur, issue, type_) for valeur in brut.values())
    if isinstance(brut, list):
        return any(_porte(valeur, issue, type_) for valeur in brut)
    return False


def test_type_absent__le_record_porte_l_issue_output_missing_pour_layout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """« Le record porte l'issue `output_missing` **pour ce type** », sous la
    forme fixée le 29/11 (puce « Forme ») : ``missing_outputs == ("layout",)``,
    issue ``ok``, ``step_issues`` vide. Resserré par l'architecte : la première
    version, écrite avant que le nom soit fixé, se satisfaisait d'un message libre."""
    _resultat, espion, _ = _mistral_markdown(tmp_path, monkeypatch)
    enregistrement = etapes(espion.une())[0]
    brut = json.loads(enregistrement.model_dump_json())
    assert brut.get("missing_outputs") == ["layout"], (
        f"missing_outputs={brut.get('missing_outputs')!r} (attendu ['layout'])"
    )
    assert brut.get("outcome") == "ok", brut.get("outcome")
    assert not brut.get("step_issues"), brut.get("step_issues")


# ---------------------------------------------------------------------------
# Motif des temporaires
# ---------------------------------------------------------------------------

#: Noms qu'un utilisateur peut donner à un fichier, et que l'ancien motif, trop
#: large, prenait pour un temporaire de Cinoc (``.<nom>.<hôte>.<pid>.<32 hex>.tmp``).
FAUX_TEMPORAIRES = [
    pytest.param(".x.123.abc.tmp", id="abc"),
    pytest.param(".notes.txt.monposte.42.v1.tmp", id="alea-trop-court"),
    pytest.param(f".notes.txt..42.{uuid.uuid4().hex}.tmp", id="hote-vide"),
]


@pytest.mark.parametrize("nom", FAUX_TEMPORAIRES)
def test_temporaires__un_dossier_qui_ne_contient_qu_un_faux_temporaire_est_refuse(
    nom: str, tmp_path: Path
) -> None:
    """« Un fichier d'utilisateur ne se confond pas avec un temporaire Cinoc » :
    un dossier dont le seul contenu est ``nom`` (motif ancien trop large) n'est
    pas un cache neuf : ``CacheFormatError`` qui nomme ``cache.json``, et rien
    n'y est écrit. ``c9b_temporaires`` : dossier ouvert, marqueur écrit."""
    dossier = tmp_path / "utilisateur"
    dossier.mkdir()
    (dossier / nom).write_text("mes notes", encoding="utf-8")
    with pytest.raises(CacheFormatError) as erreur:
        ResumeStore(dossier)
    assert "cache.json" in str(erreur.value)
    assert sorted(p.name for p in dossier.iterdir()) == [nom], "le dossier a été écrit"
    assert (dossier / nom).read_text(encoding="utf-8") == "mes notes"


def test_temporaires__un_vrai_temporaire_cinoc_ne_compte_pas_pour_un_contenu(
    tmp_path: Path,
) -> None:
    """Un dossier qui ne contient qu'un vrai temporaire Cinoc (``.<nom>.<hôte>.
    <pid>.<32 hex>.tmp``, d'un autre hôte : ni retiré ni lu) s'ouvre comme un
    cache neuf : ``cache.json`` est posé, avec le format courant."""
    dossier = tmp_path / "neuf"
    dossier.mkdir()
    temporaire = dossier / f".cache.json.poste-b.4242.{uuid.uuid4().hex}.tmp"
    temporaire.write_bytes(b"{")
    ResumeStore(dossier)
    marqueur = dossier / "cache.json"
    assert marqueur.is_file(), "le dossier n'a pas été ouvert comme un cache neuf"
    assert isinstance(json.loads(marqueur.read_text(encoding="utf-8"))["format"], int)


# ---------------------------------------------------------------------------
# D10 : plus de branche « ligne d'exécution sans étapes » dans scoring.py
# ---------------------------------------------------------------------------


def _est_steps(noeud: ast.AST) -> bool:
    return isinstance(noeud, ast.Attribute) and noeud.attr == "steps"


def _teste_les_etapes(noeud: ast.AST) -> bool:
    """``x.steps`` lu pour sa **vacuité** : en condition, ``not``, ``and``/``or``,
    ou ``len(x.steps)``."""
    if _est_steps(noeud):
        return True
    if isinstance(noeud, ast.BoolOp):
        return any(_teste_les_etapes(v) for v in noeud.values)
    if isinstance(noeud, ast.UnaryOp) and isinstance(noeud.op, ast.Not):
        return _teste_les_etapes(noeud.operand)
    if isinstance(noeud, ast.Compare):
        return any(
            isinstance(x, ast.Call)
            and isinstance(x.func, ast.Name)
            and x.func.id == "len"
            and any(_est_steps(a) for a in x.args)
            for x in (noeud.left, *noeud.comparators)
        )
    return False


def test_d10__scoring_ne_traite_aucune_ligne_d_execution_sans_etapes() -> None:
    """Reste de D10 (« `DocumentUsage.steps` obligatoire, sans branche de repli
    « ligne sans étapes » ; la branche de repli de `scoring.py` est retirée ») :
    aucune condition de ``cinoc/evaluation/scoring.py`` ne lit la vacuité de
    ``x.steps`` (``if x.steps``, ``x.steps and …``, ``not x.steps``,
    ``len(x.steps)``). Lu sur l'arbre syntaxique : le comportement d'une ligne
    sans étapes, impossible à construire, ne s'observe pas."""
    source = RACINE / "cinoc" / "evaluation" / "scoring.py"
    arbre = ast.parse(source.read_text(encoding="utf-8"))
    conditions: list[ast.AST] = []
    for noeud in ast.walk(arbre):
        if isinstance(noeud, (ast.If, ast.IfExp, ast.While, ast.Assert)):
            conditions.append(noeud.test)
        elif isinstance(noeud, ast.comprehension):
            conditions.extend(noeud.ifs)
        elif isinstance(noeud, ast.BoolOp):
            conditions.append(noeud)
        elif isinstance(noeud, ast.UnaryOp) and isinstance(noeud.op, ast.Not):
            conditions.append(noeud)
    restes = sorted(
        {c.lineno for c in conditions if _teste_les_etapes(c) and hasattr(c, "lineno")}
    )
    assert not restes, (
        "scoring.py lit la vacuité de `.steps` (branche « ligne sans étapes ») "
        f"aux lignes {restes} : "
        + " | ".join(
            source.read_text(encoding="utf-8").splitlines()[n - 1].strip()
            for n in restes
        )
    )
