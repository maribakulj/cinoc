"""Tranche 3 · l'archive est cohérente sur **toute la chaîne** (D2-bis, A1, limites).

``CONTRATS.md``, bloc « Après la seconde passe de la tranche 3 » :

- **D2-bis.** Chaque ``StepLine`` publie ``record_sha256``, l'empreinte canonique du
  record de l'étape que le run a produit ou relu ; ``seal`` vérifie, pour **chaque**
  étape de chaque unité (notée ou non), que le record archivé a cette empreinte, et
  refuse tout écart. Un ``RunResult`` auquel il manque ce qu'il faut pour cette
  vérification (protocole, ligne d'étape, vue) est **refusé**, jamais sauté.
- **A1.** Deux runs de la même spec publient le même JSON hors horodatages **et hors
  ``environment_sha256``**.
- **Limites écrites.** Trois limites de l'identité d'une brique sont dites dans
  ``docs/PLUGINS.md`` (ou le guide).

Contre-exemple : ``revue-3b/s/a6_amont_reecrit.py``. Pipeline ``ocr → corr`` ; la vue
note ``CORRECTED_TEXT`` ; le correcteur écrase la casse, donc la sortie notée ne
change pas quand l'OCR amont change de casse. Un second run ``fresh`` sur le même
cache réécrit le record **amont** sous la **même clé** avec une autre sortie : le
record de l'étape notée est intact, ``ObservationId`` inchangé (D2 ne voit rien), et
pourtant ``seal(R1)`` archivait une sortie amont que R1 n'a pas consommée ; l'analyse
``correction`` (qui compare la sortie brute amont à la sortie corrigée) change après
``rescore`` de l'archive.

**Forme canonique de ``record_sha256``** (réponse du 30/11, ``CONTRATS.md``, puce
« Forme canonique de `record_sha256` ») : SHA-256 du JSON canonique (clés triées, sans
espaces, UTF-8) du **contenu** du record, hors champs de qualification (durées,
horodatages, référence d'environnement, ``produced_in``). ``test_record_sha256__
recalcule_depuis_le_fichier_du_record`` la recalcule avec ``hashlib`` et ``json`` ;
les autres tests en fixent les propriétés (invariance par re-sérialisation,
sensibilité au contenu, égalité d'un run à l'autre).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.errors import CinocError
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.result import RunResult
from tests.adversarial._contrat import ContratNonImplemente
from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view
from tests.adversarial.etape._etape import enregistrements
from tests.adversarial.identite._identite import (
    Brique,
    Scenario,
    canon,
    ecrire_paquet,
    etape,
    json_sans_horodatage,
    lancer,
    pipeline,
    reevaluer,
    sceller,
)

pytestmark = pytest.mark.tranche("3")

T = ArtifactType
RACINE = Path(__file__).resolve().parents[3]


# --------------------------------------------------------------------------
# La chaîne ocr -> corr du contre-exemple
# --------------------------------------------------------------------------


@dataclass
class Chaine:
    spec: RunSpec
    briques: list[Brique]
    cache: Path
    sortie: dict[str, str]
    dossier: Path

    def run(self, mode: str = "fresh") -> RunResult:
        return lancer(self.spec, self.briques, cache=self.cache, mode=mode)


def _chaine(tmp_path: Path) -> Chaine:
    """``ocr`` (sortie modifiable) puis ``corr`` (met en minuscules) ; vue sur
    ``CORRECTED_TEXT``, analyse ``correction``."""
    sortie = {"v": "LE CHAT"}
    ocr = Brique("ce_ocr", lambda appel: sortie["v"])
    corr = Brique(
        "ce_corr",
        lambda appel: appel.entree(T.RAW_TEXT).decode().lower(),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
    )
    (tmp_path / "c").mkdir()
    run_spec = spec(
        corpus(tmp_path / "c", {"d1": "le chat"}),
        [pipeline("P", etape("o", ocr), etape("c", corr))],
        [text_view("v", candidates=(T.CORRECTED_TEXT,))],
        analyses=("correction",),
    )
    return Chaine(run_spec, [ocr, corr], tmp_path / "cache", sortie, tmp_path)


def _donnees(resultat: RunResult) -> dict[str, Any]:
    return json.loads(resultat.model_dump_json())  # type: ignore[no-any-return]


def _lignes_d_etapes(resultat: RunResult) -> dict[str, dict[str, Any]]:
    """``{step_id : StepLine}`` de l'unique unité (``P`` × ``d1``)."""
    (ligne,) = _donnees(resultat)["usage"]
    return {etape_["step_id"]: etape_ for etape_ in ligne["steps"]}


def _record_sha(ligne: Mapping[str, Any], etape_: str) -> str:
    """``StepLine.record_sha256`` (CONTRATS.md, D2-bis) ; son absence échoue ici."""
    if "record_sha256" not in ligne:
        raise ContratNonImplemente(
            f"StepLine.record_sha256 absent de l'étape {etape_!r} (CONTRATS.md, "
            f"D2-bis) ; champs publiés : {sorted(ligne)}"
        )
    valeur = ligne["record_sha256"]
    assert isinstance(valeur, str) and re.fullmatch(r"[0-9a-f]{64}", valeur), (
        f"record_sha256 de l'étape {etape_!r} n'est pas un SHA-256 hexadécimal : "
        f"{valeur!r}"
    )
    return valeur


def _record_shas(resultat: RunResult) -> dict[str, str]:
    return {
        nom: _record_sha(ligne, nom)
        for nom, ligne in _lignes_d_etapes(resultat).items()
    }


def _analyse(resultat: RunResult, nature: str) -> str:
    (analyse,) = [a for a in resultat.analyses if a.payload.kind == nature]
    return canon(analyse.payload)


def _fichier_du_record(cache: Path, cle: str) -> Path:
    (trouve,) = [e.fichier for e in enregistrements(cache) if e.cle == cle]
    return trouve


def _cles(resultat: RunResult) -> dict[str, str]:
    return {
        nom: ligne["lookup_key"] for nom, ligne in _lignes_d_etapes(resultat).items()
    }


# --------------------------------------------------------------------------
# D2-bis · le contre-exemple et son témoin
# --------------------------------------------------------------------------


def test_d2_bis__seal_refuse_un_resultat_dont_le_record_amont_a_ete_reecrit(
    tmp_path: Path,
) -> None:
    """D2-bis, ``a6_amont_reecrit.py`` : R1 consomme la sortie amont ``LE CHAT`` ; un
    second run ``fresh`` réécrit le record amont **sous la même clé** avec ``Le
    Chat`` (la sortie notée, elle, est inchangée : ``le chat``, donc D2 ne voit
    rien). ``seal(R1)`` est **refusé** (``CinocError``) : l'archive contiendrait une
    sortie amont que R1 n'a pas consommée."""
    chaine = _chaine(tmp_path)
    r1 = chaine.run()
    chaine.sortie["v"] = "Le Chat"
    r2 = chaine.run()
    amont_1, amont_2 = _lignes_d_etapes(r1)["o"], _lignes_d_etapes(r2)["o"]
    assert amont_1["lookup_key"] == amont_2["lookup_key"], (
        "précondition : le record amont est réécrit sous la même clé"
    )
    destination = tmp_path / "archive"
    try:
        sceller(
            cache=chaine.cache, spec=chaine.spec, resultat=r1, destination=destination
        )
    except CinocError:
        return
    amont = next(destination.glob("data/objects/*"), None)
    pytest.fail(
        "seal(R1) a ACCEPTÉ de sceller un résultat dont le record amont a été réécrit "
        "sous la même clé : l'archive contient la sortie amont du second run, que "
        "R1 n'a pas consommée (D2-bis). Premier objet archivé : "
        f"{amont and amont.name}"
    )


def test_d2_bis_temoin__sans_reecriture_seal_reussit_et_rescore_redonne_l_analyse(
    tmp_path: Path,
) -> None:
    """Témoin de D2-bis : sur le même pipeline, **sans** réécriture du cache, ``seal``
    réussit et ``rescore`` de l'archive redonne **exactement** l'analyse
    ``correction`` de R1 (le refus ci-dessus n'est donc pas un refus de tout)."""
    chaine = _chaine(tmp_path)
    r1 = chaine.run()
    archive = sceller(
        cache=chaine.cache,
        spec=chaine.spec,
        resultat=r1,
        destination=tmp_path / "archive",
    )
    rescore = reevaluer(archive)
    assert _analyse(rescore, "correction") == _analyse(r1, "correction"), (
        "rescore de l'archive ne redonne pas l'analyse `correction` de R1"
    )


# --------------------------------------------------------------------------
# record_sha256 : ce que le contrat en fixe, sans en fixer la forme
# --------------------------------------------------------------------------


def test_record_sha256__chaque_ligne_d_etape_le_publie_et_chaque_record_a_le_sien(
    tmp_path: Path,
) -> None:
    """D2-bis : chaque ``StepLine`` (l'amont comme l'aval, notée ou non) publie un
    ``record_sha256`` SHA-256 hexadécimal ; deux records différents (l'OCR et le
    correcteur) n'ont pas la même empreinte."""
    chaine = _chaine(tmp_path)
    empreintes = _record_shas(chaine.run())
    assert set(empreintes) == {"o", "c"}
    assert empreintes["o"] != empreintes["c"], (
        "deux records différents publient la même empreinte"
    )


#: Champs du record que la forme canonique retient tels quels (CONTRATS.md, puce
#: « Forme canonique de `record_sha256` »).
CHAMPS_RETENUS = (
    "step_id",
    "lookup_key",
    "definition",
    "outcome",
    "reason",
    "step_issues",
    "missing_outputs",
    "line_outcomes",
    "served_models",
)


def _empreinte_attendue(fichier: Path) -> str:
    """Oracle indépendant : le contenu du record lu **dans son fichier**, réduit
    (consommation sans durée, artefacts réduits aux couples ``(type,
    content_hash)`` triés ; ni durées, ni horodatages, ni référence d'environnement,
    ni ``produced_in``), en JSON canonique, haché avec ``hashlib``."""
    record = json.loads(fichier.read_text("utf-8"))
    contenu = {nom: record[nom] for nom in CHAMPS_RETENUS}
    contenu["usage"] = {
        nom: valeur
        for nom, valeur in record["usage"].items()
        if nom != "duration_seconds"
    }
    contenu["artifacts"] = sorted(
        [type_, artefact["content_hash"]]
        for type_, artefact in record["artifacts"].items()
    )
    canonique = json.dumps(
        contenu, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonique.encode("utf-8")).hexdigest()


def test_record_sha256__recalcule_depuis_le_fichier_du_record(tmp_path: Path) -> None:
    """D2-bis, forme canonique du 30/11 : pour chaque étape, ``record_sha256`` égale
    le SHA-256 du JSON canonique (clés triées, ``separators=(",", ":")``,
    ``ensure_ascii=False``) du contenu réduit du record **relu du cache** — au run
    qui l'a produit comme au run ``resume`` qui le relit."""
    chaine = _chaine(tmp_path)
    for resultat in (chaine.run(), chaine.run("resume")):
        for nom, ligne in _lignes_d_etapes(resultat).items():
            publie = _record_sha(ligne, nom)
            attendu = _empreinte_attendue(
                _fichier_du_record(chaine.cache, ligne["lookup_key"])
            )
            assert publie == attendu, (
                f"étape {nom!r} (relue : {ligne['reread']}) : record_sha256 publié "
                f"{publie[:12]}… ≠ {attendu[:12]}… recalculé depuis le fichier"
            )


def test_record_sha256__un_record_reecrit_avec_une_autre_sortie_change_d_empreinte(
    tmp_path: Path,
) -> None:
    """D2-bis, contre-exemple : le record amont réécrit sous la **même clé** avec une
    autre sortie n'a plus la même empreinte (c'est ce qui permet à ``seal`` de voir
    la réécriture) ; l'étape aval, qui n'a pas changé de sortie, ne bouge pas de
    clé."""
    chaine = _chaine(tmp_path)
    r1 = chaine.run()
    chaine.sortie["v"] = "Le Chat"
    r2 = chaine.run()
    assert _cles(r1)["o"] == _cles(r2)["o"]
    assert _record_shas(r1)["o"] != _record_shas(r2)["o"], (
        "le record amont a une autre sortie sous la même clé, et la même empreinte"
    )


def test_record_sha256__un_record_relu_publie_l_empreinte_du_record_relu(
    tmp_path: Path,
) -> None:
    """D2-bis : « le record de l'étape que le run a produit **ou relu** ». Un run
    ``resume`` qui relit les deux records publie les mêmes empreintes que le run qui
    les a produits (aucun fichier n'a changé)."""
    chaine = _chaine(tmp_path)
    r1 = chaine.run()
    r2 = chaine.run("resume")
    assert all(ligne["reread"] for ligne in _lignes_d_etapes(r2).values()), (
        "précondition : les deux étapes sont relues"
    )
    assert _record_shas(r2) == _record_shas(r1)


def test_record_sha256__empreinte_canonique_independante_de_la_serialisation(
    tmp_path: Path,
) -> None:
    """D2-bis : l'empreinte est **canonique** — elle porte sur le contenu du record,
    pas sur la mise en forme du fichier. Le fichier du record amont est ré-écrit
    indenté, clés dans l'ordre inverse, accents échappés (même contenu JSON) ; le run
    ``resume`` qui le relit publie la même empreinte."""
    chaine = _chaine(tmp_path)
    r1 = chaine.run()
    fichier = _fichier_du_record(chaine.cache, _cles(r1)["o"])
    contenu = json.loads(fichier.read_text("utf-8"))
    inverse = dict(reversed(list(contenu.items())))
    fichier.write_text(json.dumps(inverse, indent=4, ensure_ascii=True), "utf-8")
    r2 = chaine.run("resume")
    assert _lignes_d_etapes(r2)["o"]["reread"], "précondition : l'amont est relu"
    assert _record_shas(r2)["o"] == _record_shas(r1)["o"], (
        "l'empreinte du record dépend de la mise en forme du fichier, pas de son "
        "contenu : elle n'est pas canonique"
    )


def test_record_sha256__empreinte_sensible_au_contenu_du_record(tmp_path: Path) -> None:
    """D2-bis : un champ du record changé dans le cache (``served_models`` : ``[]`` →
    ``["m"]``, sans toucher à la clé ni aux sorties) change l'empreinte du record
    relu ; celle de l'étape voisine, intacte, ne bouge pas."""
    chaine = _chaine(tmp_path)
    r1 = chaine.run()
    fichier = _fichier_du_record(chaine.cache, _cles(r1)["o"])
    contenu = json.loads(fichier.read_text("utf-8"))
    contenu["served_models"] = ["m"]
    fichier.write_text(json.dumps(contenu, sort_keys=True), "utf-8")
    r2 = chaine.run("resume")
    assert _lignes_d_etapes(r2)["o"]["reread"], "précondition : l'amont est relu"
    avant, apres = _record_shas(r1), _record_shas(r2)
    assert apres["o"] != avant["o"], (
        "un champ du record a changé : l'empreinte du record relu est la même"
    )
    assert apres["c"] == avant["c"]


# --------------------------------------------------------------------------
# D2-bis · un résultat incomplet est refusé, jamais sauté
# --------------------------------------------------------------------------


def _sans_protocole(
    resultat: RunResult, run_spec: RunSpec
) -> tuple[RunResult, RunSpec]:
    manifeste = resultat.manifest.model_copy(update={"protocol": None})
    return resultat.model_copy(update={"manifest": manifeste}), run_spec


def _sans_ligne(
    index: int,
) -> Callable[[RunResult, RunSpec], tuple[RunResult, RunSpec]]:
    def retoucher(resultat: RunResult, run_spec: RunSpec) -> tuple[RunResult, RunSpec]:
        ligne = resultat.usage[0]
        etapes = tuple(e for i, e in enumerate(ligne.steps) if i != index)
        usage = (ligne.model_copy(update={"steps": etapes}), *resultat.usage[1:])
        return resultat.model_copy(update={"usage": usage}), run_spec

    return retoucher


def _sans_vue(resultat: RunResult, run_spec: RunSpec) -> tuple[RunResult, RunSpec]:
    manifeste = resultat.manifest.model_copy(update={"view_specs": ()})
    return resultat.model_copy(update={"manifest": manifeste}), run_spec


def _sans_pipeline(resultat: RunResult, run_spec: RunSpec) -> tuple[RunResult, RunSpec]:
    manifeste = resultat.manifest.model_copy(update={"pipeline_specs": ()})
    return resultat.model_copy(update={"manifest": manifeste}), run_spec


def _sans_document(resultat: RunResult, run_spec: RunSpec) -> tuple[RunResult, RunSpec]:
    corpus_sans = run_spec.corpus.model_copy(update={"documents": ()})
    return resultat, run_spec.model_copy(update={"corpus": corpus_sans})


RETOUCHES = [
    pytest.param(_sans_protocole, id="sans-manifest.protocol"),
    pytest.param(_sans_ligne(0), id="sans-la-ligne-de-l-etape-amont"),
    pytest.param(_sans_ligne(1), id="sans-la-ligne-de-l-etape-notee"),
    pytest.param(_sans_vue, id="vue-disparue"),
    pytest.param(_sans_pipeline, id="pipeline-disparu"),
    pytest.param(_sans_document, id="document-disparu"),
]


@pytest.mark.parametrize(("retoucher",), RETOUCHES)
def test_seal__refuse_un_resultat_auquel_il_manque_de_quoi_verifier(
    tmp_path: Path,
    retoucher: Callable[[RunResult, RunSpec], tuple[RunResult, RunSpec]],
) -> None:
    """D2-bis : un ``RunResult`` retouché auquel il manque le protocole, une ligne
    d'étape, ou dont une vue, un pipeline ou un document a disparu est **refusé**
    (``CinocError``) et rien n'est scellé : le contrôle n'est pas sauté (aujourd'hui
    ``seal`` ``continue`` sur ce qu'il ne retrouve pas)."""
    chaine = _chaine(tmp_path)
    resultat, run_spec = retoucher(chaine.run(), chaine.spec)
    destination = tmp_path / "archive"
    try:
        sceller(
            cache=chaine.cache,
            spec=run_spec,
            resultat=resultat,
            destination=destination,
        )
    except CinocError:
        assert not destination.exists(), "un refus ne laisse pas d'archive à moitié"
        return
    pytest.fail(
        "seal a ACCEPTÉ un résultat retouché auquel il manque de quoi vérifier la "
        "cohérence de l'archive : le contrôle a été sauté (D2-bis)"
    )


# --------------------------------------------------------------------------
# A1 · le déterminisme du JSON, hors horodatages et hors environment_sha256
# --------------------------------------------------------------------------


def _sans_mesures_de_temps(resultat: Mapping[str, Any]) -> dict[str, Any]:
    """``json_sans_horodatage`` + les **durées mesurées** (``duration_seconds``) et
    les horodatages d'artefacts + ``environment_sha256`` : ce que ``CONTRATS.md``,
    puce « Déterminisme du JSON (A1) », exclut (« hors horodatages, durées mesurées
    et `environment_sha256` : une qualification, pas une identité »)."""
    copie = json.loads(json_sans_horodatage(resultat))
    copie["manifest"].pop("environment_sha256", None)

    def nettoyer(valeur: Any) -> None:
        if isinstance(valeur, dict):
            valeur.pop("duration_seconds", None)
            valeur.pop("timestamp", None)
            for sous in valeur.values():
                nettoyer(sous)
        elif isinstance(valeur, list):
            for sous in valeur:
                nettoyer(sous)

    nettoyer(copie)
    return copie  # type: ignore[no-any-return]


def test_determinisme__deux_processus_d_histoires_differentes_meme_json(
    tmp_path: Path,
) -> None:
    """A1, précise Q4 : la même spec, lancée dans deux processus d'**histoires**
    différentes (le second a chargé ``scipy.signal`` et ``sqlite3``, a une autre
    graine de hachage, un autre cache), publie le même JSON hors horodatages et hors
    ``environment_sha256`` — ``record_sha256`` compris : l'empreinte d'un record ne
    peut pas porter ce qu'un processus fait varier (la référence à son
    environnement, les durées). ``environment_sha256`` peut différer, il n'est pas
    comparé."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    un = scenario.lancer(cache=tmp_path / "c1")
    deux = scenario.lancer(
        cache=tmp_path / "c2",
        precharge=["scipy.signal", "sqlite3"],
        env={"PYTHONHASHSEED": "7"},
    )
    for nom, execution in (("premier", un), ("second", deux)):
        for ligne in execution.resultat["usage"]:
            for etape_ in ligne["steps"]:
                _record_sha(
                    etape_, f"{nom} run, {ligne['document_id']}:{etape_['step_id']}"
                )
    assert canon(_sans_mesures_de_temps(un.resultat)) == canon(
        _sans_mesures_de_temps(deux.resultat)
    ), (
        "le JSON publié dépend de l'histoire du processus "
        "(hors horodatages et environment_sha256)"
    )


# --------------------------------------------------------------------------
# Limites écrites
# --------------------------------------------------------------------------

DOCUMENTS = [RACINE / "docs" / "PLUGINS.md", RACINE / "docs" / "guide.md"]

#: Chaque limite : des groupes de formulations ; une **fenêtre** (une phrase, ou deux
#: phrases voisines) doit contenir au moins une formulation de **chaque** groupe.
LIMITES: list[tuple[str, tuple[tuple[str, ...], ...]]] = [
    (
        "un import dynamique non déclaré d'un nom de la bibliothèque standard "
        "échappe à la détection d'un homonyme apparu après le record",
        (
            ("dynamic",),
            (
                "undeclared",
                "not declared",
                "not declare",
                "unless declared",
                "without declaring",
            ),
            ("standard library", "standard-library", "stdlib"),
            ("homonym", "shadow", "same name", "same-named"),
            (
                "escape",
                "miss",
                "not detect",
                "undetected",
                "not caught",
                "cannot detect",
            ),
        ),
    ),
    (
        "un binaire identique résolu ailleurs dans le PATH est réexécuté",
        (
            ("path",),
            ("identical",),
            ("re-run", "rerun", "re-executed", "executed again", "run again"),
            ("limit", "caution"),
        ),
    ),
    (
        "un interpréteur installé sous un chemin contenant site-packages voit sa "
        "bibliothèque standard traitée comme locale",
        (
            ("site-packages",),
            ("standard library", "standard-library", "stdlib"),
            ("local",),
            ("interpreter",),
        ),
    ),
]


def _fenetres(texte: str) -> list[str]:
    propre = re.sub(r"[`*_]", "", texte)
    phrases = [
        p.strip() for p in re.split(r"(?<=[.;!?])\s+|\n\s*\n", propre) if p.strip()
    ]
    phrases = [re.sub(r"\s+", " ", p).lower() for p in phrases]
    return phrases + [f"{a} {b}" for a, b in zip(phrases, phrases[1:], strict=False)]


@pytest.mark.parametrize(
    ("limite", "groupes"),
    LIMITES,
    ids=["homonyme-stdlib", "binaire-path", "site-packages"],
)
def test_limites_ecrites__la_documentation_dit_la_limite(
    limite: str, groupes: tuple[tuple[str, ...], ...]
) -> None:
    """Bloc « seconde passe », « Limites écrites » : ``docs/PLUGINS.md`` (ou le guide)
    écrit chacune des trois limites. Oracle : une phrase (ou deux voisines) qui porte
    toutes les notions de la limite ; une documentation qui se tait, ou qui n'en dit
    qu'un morceau dans une autre phrase, échoue."""
    fenetres = [
        fenetre
        for document in DOCUMENTS
        if document.is_file()
        for fenetre in _fenetres(document.read_text("utf-8"))
    ]
    assert any(
        all(any(forme in fenetre for forme in groupe) for groupe in groupes)
        for fenetre in fenetres
    ), (
        f"ni docs/PLUGINS.md ni docs/guide.md n'écrit la limite : {limite} "
        f"(notions attendues dans une même phrase : {[g[0] for g in groupes]})"
    )
