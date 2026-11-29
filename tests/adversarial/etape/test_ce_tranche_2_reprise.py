"""Tranche 2 · la reprise se fait par étape (F3 recherche et réutilisabilité, F4).

``CONTRATS.md`` § 2.2 : ``lookup_key(k) = H(partie DÉCLARÉE de la définition de
l'étape k, [(type, content_hash) des artefacts consommés, triés], [(nom, sha256)
des unit_inputs déclarés], repetition_id)`` ; ``RunMode = fresh | resume |
rescore`` ; en ``resume``, seuls ``ok`` et ``truncated`` sont réutilisés,
``partial`` et ``failed`` sont retentés, même après un réglage opérationnel
relevé ; ``rescore`` relit tout sans exécuter ; ``repetition_id`` entre dans la
clé, une répétition ne relit jamais une autre, chaque observation dit
``produced_in`` et ``reread``.

La partie **validation** de F3 (partie calculée de la définition, environnement,
résolution par nom) est de la tranche 3 : ici, la définition est la partie
**déclarée**. Comme ``H`` n'est pas fixée par le contrat, les clés se comparent
entre elles (égales ou différentes), jamais à une valeur : les enregistrements
sont **relus du disque** ; les appels des modules se comptent par les briques.

Origine : ``k3_reprise_record_non_ok.py`` (contre-expertise, porté et réécrit :
le script ne rejouait que la formule, ces tests exécutent des runs) ;
``echec_partiel__la_reprise_ne_repaie_pas_lamont`` (C12) ; le reste est nouveau.
"""

from __future__ import annotations

import importlib
import inspect
from pathlib import Path
from typing import Any, get_args

import pytest

from cinoc.adapters.extension import Param
from cinoc.app import run
from cinoc.domain.errors import CinocError
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.result import RunResult
from tests.adversarial._contrat import ContratNonImplemente
from tests.adversarial.applicabilite_echecs._kit import (
    corpus,
    per_document,
    spec,
    text_view,
)
from tests.adversarial.etape._etape import (
    Brique,
    T,
    avec_kwargs,
    avec_params,
    avec_run_id,
    cles,
    echoue,
    enregistrements,
    etape,
    lancer,
    lignes_d_execution,
    observations_de_ligne,
    pipeline,
    texte,
)

pytestmark = pytest.mark.tranche("2")

GT = "abcdefghijklmnopqrst"


# --------------------------------------------------------------------------
# RunMode et ses trois valeurs
# --------------------------------------------------------------------------


def test_run_mode__trois_valeurs_fresh_resume_rescore() -> None:
    """§ 2.2, précisions : ``RunMode = Literal["fresh", "resume", "rescore"]``
    vit en ``app``, dans ``cinoc.app.resume``."""
    module = importlib.import_module("cinoc.app.resume")
    if not hasattr(module, "RunMode"):
        raise ContratNonImplemente(
            "RunMode absent de cinoc.app.resume (CONTRATS.md § 2.2, précisions)"
        )
    assert get_args(module.RunMode) == ("fresh", "resume", "rescore")


def test_run_mode__run_a_mode_fresh_et_repetition_zero_par_defaut() -> None:
    """§ 2.2, précisions : ``run(..., mode: RunMode = "fresh", repetition_id: int
    = 0)`` — jamais déduit de la présence d'un cache."""
    parametres = inspect.signature(run).parameters
    assert "mode" in parametres, (
        f"run({', '.join(parametres)}) : aucun paramètre `mode` ; `offline=` "
        "n'exprime ni `fresh` ni `resume`"
    )
    assert parametres["mode"].default == "fresh"
    assert "repetition_id" in parametres, "run() n'a pas de `repetition_id`"
    assert parametres["repetition_id"].default == 0


def test_run_mode__resume_exige_un_cache(tmp_path: Path) -> None:
    """§ 2.2, précisions : ``resume`` (comme ``rescore``) exige un cache — un
    mode sans cache est une erreur typée, jamais un run silencieusement neuf."""
    run_spec, briques = _deux_etapes(tmp_path)
    with pytest.raises(CinocError):
        lancer(run_spec, briques, mode="resume")
    assert _appels(*briques) == [0, 0], "rien ne doit s'exécuter avant le refus"


# --------------------------------------------------------------------------
# lookup_key : ce qui y entre, ce qui n'y entre pas
# --------------------------------------------------------------------------


def _monter(
    tmp_path: Path,
    nom: str,
    *,
    version: str = "1.0",
    reglage: int = 1,
    reglage_etape: int = 1,
    modele: str = "m-a",
    annexe: str = "x",
    nom_annexe: str = "ocr.txt",
    pixels: bytes = b"\x89PNG pixels",
    timeout: int = 5,
    texte_a: str = "A",
    run_id: str = "r",
) -> tuple[RunSpec, list[Brique]]:
    """Deux étapes ``a`` (IMAGE → RAW_TEXT, réglages, ``unit_inputs``) puis ``b``
    (RAW_TEXT → CORRECTED_TEXT) sur un document, sous ``tmp_path/nom`` : deux
    montages ne diffèrent que par ce que l'appelant change — dossier compris."""
    racine = tmp_path / nom
    (racine / "corpus").mkdir(parents=True)
    (racine / "annexes").mkdir()
    fichier = racine / "annexes" / nom_annexe
    fichier.write_text(annexe, encoding="utf-8")
    corpus_spec = corpus(racine / "corpus", {"d1": GT})
    Path(str(corpus_spec.documents[0].image_uri)).write_bytes(pixels)
    classe = avec_params(
        Param("p", "int", "p", "p", default=1),
        Param("model", "str", "modèle", "model", default="m-a"),
        Param("timeout", "int", "délai", "timeout", default=5, affects_output=False),
    )
    a = classe("ce_a", texte(texte_a), version=version)
    a.fichiers_declares = lambda _doc: [fichier]
    b = Brique("ce_b", texte("B"), in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT)
    run_spec = spec(
        corpus_spec,
        [
            pipeline(
                "p",
                etape("a", a, params={"q": reglage_etape}),
                etape("b", b),
            )
        ],
        [],
    )
    run_spec = avec_kwargs(run_spec, "ce_a", p=reglage, model=modele, timeout=timeout)
    return avec_run_id(run_spec, run_id), [a, b]


def _cles(
    tmp_path: Path, nom: str, *, repetition: int | None = None, **changes: Any
) -> dict[str, str]:
    code = changes.pop("code_version", "ce")
    run_spec, briques = _monter(tmp_path, nom, **changes)
    cache = tmp_path / nom / "cache"
    lancer(run_spec, briques, cache=cache, repetition_id=repetition, code_version=code)
    return {etape_id: cle for (_, etape_id), cle in cles(cache).items()}


#: Chaque élément **déclaré** de la formule, et les étapes dont la clé change.
CHANGENT = [
    pytest.param({"version": "2.0"}, {"a"}, id="version-de-la-brique"),
    pytest.param({"reglage": 2}, {"a"}, id="reglage-envoye-du-module"),
    pytest.param({"reglage_etape": 2}, {"a"}, id="reglage-envoye-de-l-etape"),
    pytest.param({"modele": "m-b"}, {"a"}, id="modele-demande"),
    pytest.param({"annexe": "y"}, {"a"}, id="unit_inputs-contenu"),
    pytest.param({"nom_annexe": "autre.txt"}, {"a"}, id="unit_inputs-nom"),
    pytest.param({"pixels": b"\x89PNG autres"}, {"a"}, id="octets-de-l-image"),
    # Le contenu consommé par ``b`` change : la clé de ``b`` change, celle de
    # ``a`` (rien de déclaré n'a bougé) non.
    pytest.param({"texte_a": "Z"}, {"b"}, id="artefact-consomme-par-l-aval"),
]


@pytest.mark.parametrize(("changement", "attendues"), CHANGENT)
def test_f3_cle__un_element_declare_change_la_cle_de_son_etape(
    tmp_path: Path, changement: dict[str, Any], attendues: set[str]
) -> None:
    """F3, § 2.2 (recherche) : chaque élément de la formule — brique, version,
    réglages envoyés, modèle demandé, ``unit_inputs`` (nom **et** empreinte),
    octets de l'image, artefacts consommés (type, ``content_hash``) — change la
    clé de l'étape qui en dépend, et d'elle seule : changer la **version** de
    ``a`` sans changer sa sortie ne change pas la clé de ``b`` (la clé lit le
    contenu consommé, pas la clé de l'amont)."""
    base = _cles(tmp_path, "base")
    variante = _cles(tmp_path, "variante", **changement)
    changees = {s for s in base if base[s] != variante[s]}
    assert changees == attendues, (
        f"clés changées : {sorted(changees)}, attendues : {sorted(attendues)}"
    )


EGALES = [
    pytest.param({}, id="meme-montage-autre-dossier"),
    pytest.param({"timeout": 60}, id="reglage-operationnel-releve"),
    pytest.param({"code_version": "autre-version-du-paquet"}, id="version-du-paquet"),
    pytest.param({"run_id": "un-autre-run"}, id="identifiant-du-run"),
]


@pytest.mark.parametrize("changement", EGALES)
def test_f3_cle__ce_qui_n_entre_pas_dans_la_formule_laisse_la_cle_egale(
    tmp_path: Path, changement: dict[str, Any]
) -> None:
    """F3, I1, § 2.2 : un réglage **opérationnel** (``affects_output=False``), la
    version du paquet, l'identifiant du run et l'emplacement du corpus ou des
    annexes (seul le nom d'un ``unit_inputs`` compte) n'entrent pas dans la
    clé : les relever ne fait réexécuter aucune étape."""
    assert _cles(tmp_path, "base") == _cles(tmp_path, "variante", **changement)


def test_f3_cle__deux_etapes_deux_cles_distinctes(tmp_path: Path) -> None:
    """§ 2.2 : la clé est par **étape** — ``a`` et ``b`` ne partagent pas la leur
    (le record d'une étape ne se retrouve pas sous la clé d'une autre)."""
    cles_du_run = _cles(tmp_path, "base")
    assert set(cles_du_run) == {"a", "b"}
    assert len(set(cles_du_run.values())) == 2


def test_f4_cle__l_identifiant_de_repetition_entre_dans_la_cle(
    tmp_path: Path,
) -> None:
    """F4, § 2.2 : ``repetition_id`` entre dans la clé de **chaque** étape —
    même brique, mêmes entrées, répétition 0 ou 1 : deux clés différentes."""
    zero = _cles(tmp_path, "r0", repetition=0)
    un = _cles(tmp_path, "r1", repetition=1)
    assert all(zero[s] != un[s] for s in zero), (zero, un)


# --------------------------------------------------------------------------
# F3 · en resume, ok et truncated sont réutilisés, partial et failed retentés
# --------------------------------------------------------------------------


def _abc(
    tmp_path: Path, *, avec_vues: bool = False
) -> tuple[RunSpec, tuple[Brique, Brique, Brique], dict[str, Any]]:
    """``a`` (IMAGE → RAW) → ``b`` (RAW → CORRECTED) → ``c`` (CORRECTED →
    CORRECTED), un document. Le comportement de ``b`` et ``c`` se règle dans
    ``etat`` entre deux runs : ``b_troncature``, ``b_partielle``, ``b_texte``,
    ``c_echoue`` (les briques lisent ``etat`` à chaque appel)."""
    etat: dict[str, Any] = {
        "b_troncature": None,
        "b_partielle": None,
        "b_texte": "B",
        "c_echoue": False,
    }
    a = Brique("ce_a", texte("A"))
    b = Brique(
        "ce_b",
        lambda _appel: str(etat["b_texte"]),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
        troncature=lambda _appel: etat["b_troncature"],
        partielle=lambda _appel: etat["b_partielle"],
    )
    c = Brique(
        "ce_c",
        lambda _appel: echoue("quota dépassé")(_appel) if etat["c_echoue"] else "C",
        in_type=T.CORRECTED_TEXT,
        out_type=T.CORRECTED_TEXT,
    )
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    vues = (
        [
            text_view("va", candidates=(T.RAW_TEXT,), target_step="a"),
            text_view("vb", candidates=(T.CORRECTED_TEXT,), target_step="b"),
        ]
        if avec_vues
        else []
    )
    run_spec: RunSpec = spec(
        corpus(dossier, {"d1": GT}),
        [pipeline("p", etape("a", a), etape("b", b), etape("c", c))],
        vues,
    )
    return run_spec, (a, b, c), etat


def _appels(*briques: Brique) -> list[int]:
    return [len(b.appels) for b in briques]


def test_p9_resume__ok_et_truncated_reutilises_failed_retente(tmp_path: Path) -> None:
    """P9, F3 (§ 2.2, « Ce qui est réutilisable ») : ``a`` ok, ``b`` coupée
    (``max_tokens``), ``c`` en échec au premier run. En ``resume``, ``a`` et
    ``b`` ne sont **pas** réexécutées (``ok`` et ``truncated`` se réutilisent),
    ``c`` l'est (``failed`` se retente) ; l'unité est alors ``truncated``."""
    run_spec, (a, b, c), etat = _abc(tmp_path)
    cache = tmp_path / "cache"
    etat.update(b_troncature="max_tokens", c_echoue=True)
    lancer(run_spec, [a, b, c], cache=cache)
    assert _appels(a, b, c) == [1, 1, 1]
    etat["c_echoue"] = False
    relance = lancer(run_spec, [a, b, c], cache=cache, mode="resume")
    assert _appels(a, b, c) == [1, 1, 2], (
        "reprise : appels (a, b, c) = " + str(_appels(a, b, c)) + " ; l'amont "
        "payé et réussi est réexécuté"
    )
    assert [u.outcome for u in relance.usage] == ["truncated"]
    lancer(run_spec, [a, b, c], cache=cache, mode="resume")
    assert _appels(a, b, c) == [1, 1, 2]  # tout est désormais réutilisé


def test_p9_resume__partial_retente_et_son_aval_avec_lui(tmp_path: Path) -> None:
    """P9, F3 : ``b`` partielle au premier run (« repli »). En ``resume``, ``a``
    est réutilisée, ``b`` est **retentée** ; sa nouvelle sortie diffère, donc
    l'artefact que ``c`` consomme change et ``c`` est réexécutée avec elle ; le
    troisième run ne réexécute plus rien (le record retenté a remplacé l'autre)."""
    run_spec, (a, b, c), etat = _abc(tmp_path)
    cache = tmp_path / "cache"
    etat.update(b_partielle="repli", b_texte="B-partiel")
    premier = lancer(run_spec, [a, b, c], cache=cache)
    assert [u.outcome for u in premier.usage] == ["partial"]
    etat.update(b_partielle=None, b_texte="B-complet")
    second = lancer(run_spec, [a, b, c], cache=cache, mode="resume")
    assert _appels(a, b, c) == [1, 2, 2]
    assert [u.outcome for u in second.usage] == ["ok"]
    lancer(run_spec, [a, b, c], cache=cache, mode="resume")
    assert _appels(a, b, c) == [1, 2, 2]


def _spec_operationnel(tmp_path: Path):  # type: ignore[no-untyped-def]
    """``a`` → ``b`` dont ``b`` déclare un réglage opérationnel ``timeout`` (hors
    de l'identité) et se déclare partielle tant que ``etat["delai_court"]``."""
    etat = {"delai_court": True}
    a = Brique("ce_a", texte("A"))
    classe = avec_params(
        Param("timeout", "int", "délai", "timeout", default=5, affects_output=False)
    )
    b = classe(
        "ce_b",
        texte("B"),  # même sortie, complète ou partielle : seul l'état change
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
        partielle=lambda _appel: "délai dépassé" if etat["delai_court"] else None,
    )
    c = Brique("ce_c", texte("C"), in_type=T.CORRECTED_TEXT, out_type=T.CORRECTED_TEXT)
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"d1": GT}),
        [pipeline("p", etape("a", a), etape("b", b), etape("c", c))],
        [],
    )
    return run_spec, (a, b, c), etat


def test_p9_resume__partial_retente_meme_apres_un_reglage_operationnel_releve(
    tmp_path: Path,
) -> None:
    """Port de ``k3_reprise_record_non_ok.py`` (§ 1.3, I1, P9). ``b`` est
    partielle sous un délai de 5 s ; on relève le délai à 60 s — réglage
    **opérationnel**, hors de l'identité, donc **même** clé. ``--resume`` ne
    relit pas la sortie dégradée : ``b`` est retentée (sortie identique, donc
    ``c``, qui consomme le même contenu, n'est pas réexécutée), et le record
    ``ok`` remplace le ``partial`` **sous la même clé**."""
    run_spec, (a, b, c), etat = _spec_operationnel(tmp_path)
    cache = tmp_path / "cache"
    premier = lancer(avec_kwargs(run_spec, "ce_b", timeout=5), [a, b, c], cache=cache)
    assert [u.outcome for u in premier.usage] == ["partial"]
    etat["delai_court"] = False
    second = lancer(
        avec_kwargs(run_spec, "ce_b", timeout=60),
        [a, b, c],
        cache=cache,
        mode="resume",
    )
    assert _appels(a, b, c) == [1, 2, 1], "a, b, c devraient être appelées 1, 2, 1 fois"
    assert [u.outcome for u in second.usage] == ["ok"]
    de_b = [e for e in enregistrements(cache) if e.step_id == "b"]
    assert [e.issue for e in de_b] == ["ok"], "le record partial n'a pas été remplacé"


def test_p9_resume__truncated_max_tokens_releve_change_la_cle_et_reexecute(
    tmp_path: Path,
) -> None:
    """P9, § 2.2 : la cause d'une troncature, ``max_tokens``, est un réglage
    **envoyé**, donc dans la clé. ``b`` est coupée à 10 : un ``resume`` à
    l'identique la réutilise ; à 100, la clé change et seule ``b`` est
    réexécutée (``a`` est réutilisée)."""
    a = Brique("ce_a", texte("A"))
    b = Brique(
        "ce_b",
        texte("B"),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
        troncature=lambda appel: (
            "max_tokens" if int(str(appel.params["max_tokens"])) < 50 else None
        ),
    )

    def montage(max_tokens: int) -> RunSpec:
        dossier = tmp_path / "corpus"
        dossier.mkdir(exist_ok=True)
        return spec(
            corpus(dossier, {"d1": GT}),
            [
                pipeline(
                    "p",
                    etape("a", a),
                    etape("b", b, params={"max_tokens": max_tokens}),
                )
            ],
            [],
        )

    cache = tmp_path / "cache"
    premier = lancer(montage(10), [a, b], cache=cache)
    assert [u.outcome for u in premier.usage] == ["truncated"]
    lancer(montage(10), [a, b], cache=cache, mode="resume")
    assert _appels(a, b) == [1, 1], "un record truncated n'est pas réutilisé"
    relevee = lancer(montage(100), [a, b], cache=cache, mode="resume")
    assert _appels(a, b) == [1, 2], (
        f"appels (a, b) = {_appels(a, b)} : ni l'amont réutilisé, ni l'étape "
        "à la clé changée réexécutée"
    )
    assert [u.outcome for u in relevee.usage] == ["ok"]


def test_p9_rescore__relit_tout_sans_executer_meme_un_record_en_echec(
    tmp_path: Path,
) -> None:
    """P9, F3 : ``rescore`` relit **tout**, sans rien exécuter — y compris le
    record ``failed`` de ``c`` et les artefacts de l'amont : la vue qui cible
    ``a`` est notée sur la sortie de ``a`` comme au premier run, l'unité reste
    ``failed``."""
    run_spec, (a, b, c), etat = _abc(tmp_path, avec_vues=True)
    cache = tmp_path / "cache"
    etat["c_echoue"] = True
    premier = lancer(run_spec, [a, b, c], cache=cache)
    muets = [
        Brique("ce_a", echoue("exécuté en rescore")),
        Brique(
            "ce_b",
            echoue("exécuté en rescore"),
            in_type=T.RAW_TEXT,
            out_type=T.CORRECTED_TEXT,
        ),
        Brique(
            "ce_c",
            echoue("exécuté en rescore"),
            in_type=T.CORRECTED_TEXT,
            out_type=T.CORRECTED_TEXT,
        ),
    ]
    relu = lancer(run_spec, muets, cache=cache, mode="rescore")
    assert [len(m.appels) for m in muets] == [0, 0, 0]
    for vue in ("va", "vb"):
        avant = per_document(premier, "p", "d1", view=vue)
        apres = per_document(relu, "p", "d1", view=vue)
        assert apres.value == avant.value, (vue, apres.value, avant.value)
        assert apres.value is not None
    assert [u.outcome for u in relu.usage] == ["failed"]


def test_p9_fresh__reexecute_tout_malgre_le_cache(tmp_path: Path) -> None:
    """§ 2.2 : ``fresh`` ne lit pas le cache — chaque étape est exécutée de
    nouveau, même quand un record ``ok`` existe."""
    run_spec, (a, b, c), _ = _abc(tmp_path)
    cache = tmp_path / "cache"
    lancer(run_spec, [a, b, c], cache=cache, mode="resume")
    lancer(run_spec, [a, b, c], cache=cache, mode="fresh")
    assert _appels(a, b, c) == [2, 2, 2]


@pytest.mark.discutable("C12-granularite-etape")
def test_f3_la_reprise_ne_repaie_pas_l_amont(tmp_path: Path) -> None:
    """F3, C12 (port de ``echec_partiel__la_reprise_ne_repaie_pas_lamont``) :
    panne transitoire du correcteur sur ``b`` ; on relance sur la même archive.
    Seule l'étape aval est rejouée : l'OCR de ``b``, déjà produit et facturé, n'est
    pas rappelé ; l'unité ``a``, réussie, non plus."""
    ocr = Brique("ce_ocr", texte("abcdefghijklmnopqrsX"))
    llm = Brique(
        "ce_llm",
        echoue(
            "réponse refusée",
            documents=frozenset({"b"}),
            cette_fois=lambda appel: appel.rang == 1,
            sinon=GT,
        ),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
    )
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"a": GT, "b": GT}),
        [pipeline("p", etape("ocr", ocr), etape("llm", llm))],
        [],
    )
    cache = tmp_path / "cache"
    premier = lancer(run_spec, [ocr, llm], cache=cache)
    assert {u.document_id: u.outcome for u in premier.usage} == {
        "a": "ok",
        "b": "failed",
    }
    second = lancer(run_spec, [ocr, llm], cache=cache, mode="resume")
    assert {u.document_id: u.outcome for u in second.usage} == {"a": "ok", "b": "ok"}
    assert ocr.documents.count("a") == 1
    assert ocr.documents.count("b") == 1, (
        f"OCR de b exécuté {ocr.documents.count('b')} fois : l'amont est repayé"
    )
    assert llm.documents.count("b") == 2


# --------------------------------------------------------------------------
# F4 · répétitions indépendantes
# --------------------------------------------------------------------------


def _deux_etapes(tmp_path: Path) -> tuple[RunSpec, list[Brique]]:
    a = Brique("ce_a", texte("A"))
    b = Brique("ce_b", texte("B"), in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT)
    dossier = tmp_path / "corpus"
    dossier.mkdir(exist_ok=True)
    run_spec = spec(
        corpus(dossier, {"d1": GT}),
        [pipeline("p", etape("a", a), etape("b", b))],
        [],
    )
    return run_spec, [a, b]


def test_f4_repetition__ne_relit_jamais_une_autre_meme_dans_le_meme_dossier(
    tmp_path: Path,
) -> None:
    """F4 (§ 2.2) : trois runs dans **un seul** dossier de cache. La répétition 1
    n'est pas servie par les records de la répétition 0 (toutes les étapes sont
    exécutées), la répétition 0 rejouée est relue sans rien exécuter, et le
    dossier garde **deux** clés par étape — ``repetition_dir`` n'est plus le
    seul garde-fou."""
    run_spec, briques = _deux_etapes(tmp_path)
    cache = tmp_path / "cache"
    lancer(run_spec, briques, cache=cache, repetition_id=0)
    lancer(run_spec, briques, cache=cache, repetition_id=1)
    assert _appels(*briques) == [2, 2], (
        f"appels (a, b) = {_appels(*briques)} : la répétition 1 a relu la 0"
    )
    lancer(run_spec, briques, cache=cache, repetition_id=0, mode="resume")
    assert _appels(*briques) == [2, 2], "la répétition 0 rejouée n'a pas été relue"
    par_etape: dict[str, set[str]] = {}
    for enr in enregistrements(cache):
        par_etape.setdefault(enr.step_id, set()).add(enr.cle)
    assert {s: len(k) for s, k in par_etape.items()} == {"a": 2, "b": 2}


def _lignes(resultat: RunResult) -> list[dict[str, dict[str, Any]]]:
    """Par ligne d'exécution (document × pipeline) : ``{step_id : observation}``
    où l'observation est l'objet qui porte ``reread`` **et** ``produced_in`` et
    désigne l'étape qu'elle lit (``step_id``)."""
    lignes = []
    for ligne in lignes_d_execution(resultat):
        observees = observations_de_ligne(ligne, "reread")
        assert observees, f"aucune observation `reread` dans la ligne {ligne}"
        par_etape: dict[str, dict[str, Any]] = {}
        for objet in observees:
            assert "produced_in" in objet, f"`produced_in` absent de {objet}"
            assert "step_id" in objet, (
                f"l'observation ne désigne aucune étape : {objet}"
            )
            par_etape[objet["step_id"]] = objet
        assert len(par_etape) == len(observees), "deux observations pour une étape"
        lignes.append(par_etape)
    return lignes


def test_f4_observation__dit_produced_in_et_reread_par_etape(tmp_path: Path) -> None:
    """F4, § 2.2 et précisions : chaque ligne d'exécution (document × pipeline)
    porte, **par étape**, ``reread`` et ``produced_in``, et chaque observation
    désigne l'étape lue. Run A (``run-A``, répétition 0) exécute : rien n'est
    relu, ``produced_in = (run-A, 0)``. Run B (``run-B``, répétition 0) relit :
    tout est relu, ``produced_in`` reste ``(run-A, 0)``. Run C (``run-C``,
    répétition 1) exécute : ``produced_in = (run-C, 1)``."""
    run_spec, briques = _deux_etapes(tmp_path)
    cache = tmp_path / "cache"
    attendu = [
        ("run-A", 0, "fresh", False, ["run-A", 0]),
        ("run-B", 0, "resume", True, ["run-A", 0]),
        ("run-C", 1, "resume", False, ["run-C", 1]),
    ]
    for identifiant, repetition, mode, relu, origine in attendu:
        resultat = lancer(
            avec_run_id(run_spec, identifiant),
            briques,
            cache=cache,
            repetition_id=repetition,
            mode=mode,
        )
        (ligne,) = _lignes(resultat)
        assert set(ligne) == {"a", "b"}, set(ligne)
        for observation in ligne.values():
            assert observation["reread"] is relu, (identifiant, observation)
            assert list(observation["produced_in"]) == origine, observation


def test_f4_observation__reread_se_decide_etape_par_etape(tmp_path: Path) -> None:
    """F4, F3 : dans une même ligne d'exécution, l'étape ``a`` (record ``ok``)
    est relue et ``b`` (record ``partial``, retentée) est exécutée par le run
    suivant : ``a`` dit ``reread`` et ``produced_in = (run-A, 0)``, ``b`` dit
    ``reread`` faux et ``produced_in = (run-B, 0)``."""
    etat = {"partielle": "repli"}
    a = Brique("ce_a", texte("A"))
    b = Brique(
        "ce_b",
        texte("B"),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
        partielle=lambda _appel: etat["partielle"],
    )
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"d1": GT}),
        [pipeline("p", etape("a", a), etape("b", b))],
        [],
    )
    cache = tmp_path / "cache"
    lancer(avec_run_id(run_spec, "run-A"), [a, b], cache=cache)
    etat["partielle"] = None
    resultat = lancer(
        avec_run_id(run_spec, "run-B"), [a, b], cache=cache, mode="resume"
    )
    (ligne,) = _lignes(resultat)
    assert (ligne["a"]["reread"], list(ligne["a"]["produced_in"])) == (
        True,
        ["run-A", 0],
    )
    assert (ligne["b"]["reread"], list(ligne["b"]["produced_in"])) == (
        False,
        ["run-B", 0],
    )
