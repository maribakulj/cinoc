"""Tranche 3 · contre-expertise du 29/11 (première passe : non validable).

``CONTRATS.md`` § 2.3, bloc « Après la contre-expertise de la tranche 3 » : chaque
test traduit **un** point arbitré (D1 à D9, Q1, Q2, Q4) sur le contre-exemple minimal
de la revue (``revue-3/s/``), refait avec l'outillage de la tranche (``_identite``).
Aucun n'importe de fonction de Cinoc pour calculer son attendu : les empreintes sont
celles de ``hashlib``, les chemins ceux du disque, la version de la bibliothèque
standard celle de ``sysconfig``.

=========  ===============================================================  ==========
Point      Ce que le test affirme                                           Origine
=========  ===============================================================  ==========
D1         un blob du cache altéré (mêmes taille et date) est refusé en     ``b1``
           ``resume`` et en ``rescore`` : ``CinocError``
D1         ``ObservationId`` ne dérive jamais d'une empreinte **déclarée**  ``b1,b2``
           (sortie notée, vérité terrain)
D1b        une vérité terrain modifiée, relue en ``rescore`` sous son       ``b2``
           empreinte déclarée : refus (le texte suit « refus »)
D2         ``seal`` d'un résultat dont le cache a été réécrit : refus       ``a5``
D3         résolution par nom d'un module d'espace de noms imbriqué dont    ``c4``
           le parent n'est pas importé : un verdict, pas un ``KeyError`` ;
           reprise d'un cache écrit par un processus qui l'avait importé
D4         un homonyme d'un module stdlib, placé plus tôt dans ``sys.path``  ``c2``
           : la réutilisation est interdite (réexécution)
D5         tags altérés (octet par octet) : ``CinocError``, jamais une      ``a3,a4``
           autre exception ; la CLI sort sans traceback
D6         ``data/run_result.json`` = les octets que le run a écrits        ``e2``
D7         un module paresseux (``LazyLoader``) à effet de bord n'est pas   (bloc)
           exécuté par l'instantané d'environnement
D8         un module local hors du paquet de la brique entre dans la        (bloc)
           définition par ses sources (import statique, ``dynamic_modules``)
D9         ``RunManifest.environment_sha256`` = blob d'environnement du     (bloc)
           run ; le contenu n'est pas dans le ``RunResult``
Q4         deux runs de la même spec, l'un après préchargement de          ``g1``
           bibliothèques, publient le même ``protocol_environment``
Q2         ``.gitattributes`` : ``eol=lf`` pour les ``.py`` et les profils  (bloc)
Q1         méthodologie FR/EN : empreintes abrégées du protocole et du     (bloc)
           corpus, ``derived_from``, ``modified_during_run``
=========  ===============================================================  ==========

Non écrit, et remonté : le **verdict d'intégrité / d'authenticité** de Q1 pour un
résultat relu d'une archive. Le contrat n'énonce pas par quel canal le rendu le reçoit
(un ``RunResult`` relu d'une archive ne porte aucune trace de l'ancre fournie à
``open``), donc aucun attendu ne s'écrit sans inventer une convention.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path
from typing import Any

import pytest

from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.errors import CinocError
from cinoc.domain.evaluation import EvaluationView
from tests.adversarial._contrat import ContratNonImplemente
from tests.adversarial.etape._etape import par_document
from tests.adversarial.identite._identite import (
    SORTIES_1,
    SORTIES_2,
    Brique,
    Scenario,
    canon,
    contient_empreinte,
    ecrire_module_partage,
    ecrire_paquet,
    exiger,
    feuilles,
    lancer,
    modifier,
    monter_campagne,
    ouvrir,
    publie,
    sceller,
    sha_fichier,
)

pytestmark = pytest.mark.tranche("3")

RACINE_DEPOT = Path(__file__).resolve().parents[3]
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _briques() -> list[Brique]:
    return [
        Brique("ce_moteur_1", par_document(SORTIES_1)),
        Brique("ce_moteur_2", par_document(SORTIES_2)),
    ]


def _octets_du_cache(cache: Path, contenu: bytes) -> Path:
    """Le fichier du cache dont les octets sont exactement ``contenu`` (oracle :
    on lit le disque, on ne suppose pas la disposition du cache)."""
    trouves = [
        p for p in sorted(cache.rglob("*")) if p.is_file() and p.read_bytes() == contenu
    ]
    assert len(trouves) == 1, (
        f"mise en scène : {len(trouves)} fichier(s) de {contenu!r}"
    )
    return trouves[0]


def _alterer_en_place(chemin: Path, nouveau: bytes) -> None:
    """Remplace les octets en gardant la **taille** et la **date** : seul un
    re-hachage voit l'écart (ni ``size`` ni ``mtime_ns`` ne le trahissent)."""
    avant = chemin.stat()
    assert len(nouveau) == avant.st_size, "mise en scène : la taille doit être gardée"
    chemin.write_bytes(nouveau)
    os.utime(chemin, ns=(avant.st_atime_ns, avant.st_mtime_ns))


# --------------------------------------------------------------------------
# D1 · octets relus, octets notés
# --------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["resume", "rescore"])
def test_d1__un_blob_du_cache_altere_est_refuse_a_la_relecture(
    tmp_path: Path, mode: str
) -> None:
    """D1 (``b1_cache_blob``) : « tout artefact relu d'un cache passe par
    ``read_verified`` (re-haché à chaque lecture) ; un écart est refusé
    (``CinocError``) ». La sortie de ``p1`` sur ``d1`` (``abcdefghiX``, CER 0,1) est
    remplacée **dans le cache** par la vérité terrain (``abcdefghij``), même taille,
    même date. Aujourd'hui ``resume`` comme ``rescore`` relisent le blob sans le
    vérifier : le CER devient 0 et l'``ObservationId`` ne bouge pas."""
    campagne = monter_campagne(tmp_path / "c")
    blob = _octets_du_cache(campagne.cache, SORTIES_1["d1"].encode())
    _alterer_en_place(blob, b"abcdefghij")
    with pytest.raises(CinocError):
        lancer(campagne.spec, _briques(), cache=campagne.cache, mode=mode)


def _identifier(
    tmp_path: Path, *, declare_sortie: str | None, declare_verite: str | None
) -> object:
    """``ObservationId`` du seul score ``cer`` de ``d1`` : sortie ``abcdefghiX``,
    vérité ``abcdefghij`` (octets sur disque), empreintes **déclarées** au choix."""
    identifieur = exiger(
        "ObservationIdentifier", "evaluation", "§ 2.3 d : ObservationId"
    )
    from cinoc.evaluation.registry import MetricRegistry, register_default_metrics
    from cinoc.evaluation.result import MetricScore

    sortie = tmp_path / "sortie.txt"
    sortie.write_bytes(b"abcdefghiX")
    verite = tmp_path / "verite.txt"
    verite.write_bytes(b"abcdefghij")
    registre = MetricRegistry()
    register_default_metrics(registre)
    vue = EvaluationView(
        name="texte",
        candidate_types=frozenset({ArtifactType.RAW_TEXT}),
        metric_names=("cer",),
    )
    document = DocumentRef(
        id="d1",
        image_uri=str(tmp_path / "d1.png"),
        ground_truths=(
            GroundTruthRef(
                type=ArtifactType.RAW_TEXT,
                uri=str(verite),
                content_sha256=declare_verite,
            ),
        ),
    )
    candidat = Artifact(
        id="d1:ce",
        document_id="d1",
        type=ArtifactType.RAW_TEXT,
        uri=str(sortie),
        content_hash=declare_sortie,
    )
    (score,) = identifieur("p" * 64, registre).identify(
        (MetricScore(metric="cer", value=0.1),), vue, document, candidat
    )
    return score.observation_id


def _sha(octets: bytes) -> str:
    return hashlib.sha256(octets).hexdigest()


@pytest.mark.parametrize("quoi", ["sortie", "verite"])
def test_d1__observation_id_calcule_sur_les_octets_notes_pas_sur_la_declaration(
    tmp_path: Path, quoi: str
) -> None:
    """D1 : « ``ObservationId`` et ``CorpusIdentity`` sont calculés sur les octets
    **notés**, jamais sur une empreinte déclarée ; l'empreinte déclarée ne sert qu'à
    retrouver un record ». Le fichier de la sortie porte ``abcdefghiX`` et celui de la
    vérité ``abcdefghij`` ; l'artefact (ou la vérité) **déclare** l'empreinte d'autres
    octets. Soit l'écart est refusé (``CinocError``), soit l'identité est celle des
    octets : celle d'un document dont rien n'est déclaré. Aujourd'hui l'identité suit
    la déclaration (``candidate.content_hash or sha(fichier)``)."""
    vraie = {"sortie": _sha(b"abcdefghiX"), "verite": _sha(b"abcdefghij")}
    reference = _identifier(tmp_path, declare_sortie=None, declare_verite=None)
    assert reference is not None, "mise en scène : l'identité de référence est vide"
    juste = {
        "declare_sortie": vraie["sortie"] if quoi == "sortie" else None,
        "declare_verite": vraie["verite"] if quoi == "verite" else None,
    }
    assert _identifier(tmp_path, **juste) == reference, (
        "mise en scène : une empreinte déclarée juste change l'identité"
    )
    mensonge = {**juste, f"declare_{quoi}": _sha(b"d'autres octets")}
    try:
        obtenue = _identifier(tmp_path, **mensonge)
    except CinocError:
        return  # l'écart est refusé : la décision du contrat
    assert obtenue == reference, (
        f"l'ObservationId suit l'empreinte déclarée de la {quoi}, pas les octets "
        "que le run a lus et notés"
    )


def test_d1b__une_verite_terrain_modifiee_relue_en_rescore_est_refusee(
    tmp_path: Path,
) -> None:
    """D1b (``b2_gt_rescore``) : « une VT relue en ``rescore`` est hachée depuis ses
    octets ; un écart est refusé ». La spec déclare l'empreinte de chaque vérité
    (``content_sha256``, copiée du manifeste du run) ; la vérité de ``d1`` est ensuite
    remplacée par la sortie de ``p1`` (``abcdefghiX``). ``resume`` et ``fresh``
    refusent déjà (``CorpusHashError``) ; ``rescore`` re-note contre les nouveaux
    octets sous l'empreinte déclarée : CER 0,1 → 0 avec le même ``ObservationId``."""
    campagne = monter_campagne(tmp_path / "c")
    publie_corpus = campagne.resultat.manifest.corpus
    assert publie_corpus is not None, "RunManifest.corpus absent (§ 2.3 e)"
    documents = []
    for document in campagne.spec.corpus.documents:
        publie_ = next(d for d in publie_corpus.documents if d.id == document.id)
        verites = {t.type: t for t in publie_.ground_truths}
        documents.append(
            document.model_copy(
                update={
                    "image_sha256": publie_.image_sha256,
                    "ground_truths": tuple(
                        t.model_copy(
                            update={"content_sha256": verites[t.type].content_sha256}
                        )
                        for t in document.ground_truths
                    ),
                }
            )
        )
    declaree = campagne.spec.model_copy(
        update={
            "corpus": campagne.spec.corpus.model_copy(
                update={"documents": tuple(documents)}
            )
        }
    )
    verite = Path(declaree.corpus.documents[0].ground_truths[0].uri)
    verite.write_text("abcdefghiX", encoding="utf-8")
    with pytest.raises(CinocError):
        lancer(declaree, _briques(), cache=campagne.cache, mode="rescore")


# --------------------------------------------------------------------------
# D2 · scellement cohérent
# --------------------------------------------------------------------------


def test_d2__sceller_un_resultat_dont_le_cache_a_ete_reecrit_est_refuse(
    tmp_path: Path,
) -> None:
    """D2 (``a5_seal_cache_reecrit``) : « ``seal`` recalcule l'``ObservationId`` de
    chaque score depuis l'artefact du record qu'il archive et refuse tout écart : une
    archive contient ce qui a été noté ». R1 note ``p1``/``d1`` = ``abcdefghiX`` ;
    un second run ``fresh`` (moteur qui change d'avis) réécrit le cache sous les mêmes
    clés avec ``zzzzzzzzzz``. Sceller R1 depuis ce cache associerait au CER 0,1 une
    sortie qu'il n'a pas notée ; aujourd'hui l'archive est acceptée et valide."""
    campagne = monter_campagne(tmp_path / "c")
    autre = {"d1": "zzzzzzzzzz", "d2": "klmnopqrst"}
    lancer(
        campagne.spec,
        [
            Brique("ce_moteur_1", par_document(autre)),
            Brique("ce_moteur_2", par_document(SORTIES_2)),
        ],
        cache=campagne.cache,
        mode="fresh",
    )
    with pytest.raises(CinocError):
        sceller(
            cache=campagne.cache,
            spec=campagne.spec,
            resultat=campagne.resultat,
            destination=tmp_path / "archive",
        )


# --------------------------------------------------------------------------
# D3 · résolution conclusive (espaces de noms imbriqués)
# --------------------------------------------------------------------------


def _paquet_d_espace_de_noms(racine: Path) -> Path:
    """``ce_ns_a/sub/m.py`` : deux niveaux d'espace de noms (sans ``__init__``)."""
    module = racine / "ce_ns_a" / "sub" / "m.py"
    module.parent.mkdir(parents=True)
    module.write_text("X = 1\n", encoding="utf-8")
    return module


def test_d3__resoudre_par_nom_un_module_d_espace_de_noms_imbrique_non_importe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D3 : « la résolution par nom conclut toujours, espaces de noms imbriqués compris
    (parent non importé) ; un échec de résolution est un verdict typé (« non
    résolu »), jamais une exception non typée ». ``ce_ns_a.sub.m`` est sur
    ``sys.path`` et **rien** n'est importé : on attend sa spec (le fichier que
    l'interpréteur importerait), et ``None`` pour un nom absent. Aujourd'hui le
    chercheur lève un ``KeyError`` (``sys.modules['ce_ns_a']``) en lisant le
    ``__path__`` d'un espace de noms dont le parent n'est pas chargé."""
    resolveur = exiger("NameResolver", "pipeline", "§ 2.3 c : résolution par nom")
    module = _paquet_d_espace_de_noms(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    for nom in ("ce_ns_a", "ce_ns_a.sub", "ce_ns_a.sub.m"):
        assert nom not in sys.modules, "mise en scène : le nom est déjà importé"
    trouve = resolveur().find("ce_ns_a.sub.m")
    assert trouve is not None and trouve.origin == str(module), (
        f"le module d'espace de noms imbriqué n'est pas résolu : {trouve!r}"
    )
    assert resolveur().find("ce_ns_a.sub.absent") is None, (
        "un nom introuvable doit être un verdict « non résolu » (None)"
    )
    assert "ce_ns_a" not in sys.modules, "la résolution a importé le parent"


def test_d3__la_reprise_d_un_cache_ecrit_par_un_processus_qui_avait_importe_le_paquet(
    tmp_path: Path,
) -> None:
    """D3 (``c4_namespace_crash``) : le cache est écrit par un processus qui avait
    importé ``ce_ns_a.sub.m`` (c'est ce que fait ``cinoc serve`` avec ``fastapi`` et
    ``opentelemetry``) ; une **reprise** dans un processus qui ne l'a pas importé
    valide l'environnement enregistré **par nom**. Elle ne plante pas ; le module n'a
    pas changé, le record est valide et les deux unités sont relues."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    racine_ns = tmp_path / "ns"
    module = _paquet_d_espace_de_noms(racine_ns)
    chemins = [scenario.paquets, racine_ns]
    ecrit = scenario.lancer(chemins=chemins, precharge=["ce_ns_a.sub.m"])
    assert contient_empreinte(ecrit.environnement("a"), sha_fichier(module)), (
        "mise en scène : l'environnement enregistré ne contient pas le module "
        "d'espace de noms (le test ne prouverait rien)"
    )
    reprise = scenario.lancer(chemins=chemins, mode="resume")
    assert "plantage" not in reprise.brut, (
        "la reprise plante sur un module d'espace de noms que le processus n'a pas "
        f"importé :\n{reprise.brut.get('plantage', '')[-600:]}"
    )
    assert reprise.erreur is None, f"la reprise échoue : {reprise.erreur}"
    assert reprise.relues() == {("d1", "a"), ("d2", "a")}, (
        "le module d'espace de noms n'a pas changé : la reprise doit relire "
        f"les deux unités, elle en relit {sorted(reprise.relues())}"
    )
    assert reprise.appels() == 0


# --------------------------------------------------------------------------
# D4 · bibliothèque standard par emplacement
# --------------------------------------------------------------------------

_HOMONYME = """\
HOMONYME = True


def rgb_to_hsv(r, g, b):
    return ("HOMONYME", 0, 0)


def hsv_to_rgb(h, s, v):
    return ("HOMONYME", 0, 0)


def rgb_to_hls(r, g, b):
    return ("HOMONYME", 0, 0)


def hls_to_rgb(h, l, s):
    return ("HOMONYME", 0, 0)


def rgb_to_yiq(r, g, b):
    return ("HOMONYME", 0, 0)


def yiq_to_rgb(y, i, q):
    return ("HOMONYME", 0, 0)
"""


def test_d4__un_homonyme_de_la_stdlib_place_plus_tot_interdit_la_reutilisation(
    tmp_path: Path,
) -> None:
    """D4 (``c2_homonyme_fresh``) : « un module est « stdlib » si son fichier résolu est
    sous les répertoires de la bibliothèque standard de l'interpréteur (``sysconfig``
    ``stdlib``/``platstdlib``) ; un homonyme placé ailleurs n'en est pas un et
    interdit la réutilisation ». La brique importe ``colorsys`` ; le cache est écrit
    avec le vrai ; une reprise où un ``colorsys.py`` voisin passe **avant** la stdlib
    dans ``sys.path`` doit réexécuter (aujourd'hui elle relit : l'identité est lue sur
    le **nom**). Un témoin : sans homonyme, la même reprise relit."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    aide = scenario.paquets / "ce_pkg" / "aide.py"
    aide.write_text(
        aide.read_text(encoding="utf-8") + "import colorsys  # noqa: F401\n",
        encoding="utf-8",
    )
    homonyme = tmp_path / "homonyme"
    homonyme.mkdir()
    (homonyme / "colorsys.py").write_text(_HOMONYME, encoding="utf-8")
    stdlib = {
        Path(sysconfig.get_path("stdlib")),
        Path(sysconfig.get_path("platstdlib")),
    }
    assert homonyme not in stdlib

    ecrit = scenario.lancer()
    assert ecrit.appels() == 2, "mise en scène : le premier run exécute les deux unités"
    temoin = scenario.lancer(mode="resume")
    assert temoin.appels() == 0 and len(temoin.relues()) == 2, (
        "témoin : sans homonyme la reprise relit (sinon le test ne distingue rien)"
    )
    avec = scenario.lancer(mode="resume", chemins=[homonyme, scenario.paquets])
    assert avec.erreur is None and "plantage" not in avec.brut, avec.brut.get(
        "plantage"
    )
    assert avec.appels() == 2 and not avec.relues(), (
        "un `colorsys.py` hors de la bibliothèque standard, placé avant elle dans "
        "sys.path, est traité comme la stdlib : la reprise relit des sorties qu'une "
        f"autre version du module aurait produites ({len(avec.relues())} relue(s))"
    )


# --------------------------------------------------------------------------
# D5 · erreurs typées à la lecture d'une archive
# --------------------------------------------------------------------------

FICHIERS_DE_TAGS = [
    "bagit.txt",
    "bag-info.txt",
    "manifest-sha256.txt",
    "tagmanifest-sha256.txt",
]


@pytest.fixture(scope="module")
def archive_scellee(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    """Une archive intacte (sac BagIt) et son empreinte racine : le modèle que
    chaque test copie avant de l'altérer."""
    base = tmp_path_factory.mktemp("d5")
    campagne = monter_campagne(base / "c")
    destination = base / "archive"
    archive = sceller(
        cache=campagne.cache,
        spec=campagne.spec,
        resultat=campagne.resultat,
        destination=destination,
    )
    return destination, str(archive.root_fingerprint)


def test_d5__un_octet_altere_d_un_fichier_de_tags_est_toujours_une_cinocerror(
    tmp_path: Path, archive_scellee: tuple[Path, str]
) -> None:
    """D5 (``a3_tag_fuzz``) : « toute erreur de lecture d'une archive est une
    ``CinocError``, fichiers de tags compris ». Chaque octet de chacun des quatre
    fichiers de tags est changé à son tour (un bit, puis le bit 0x20) ; l'archive est
    ouverte avec l'**empreinte racine d'origine** comme ancre : tout écart d'un seul
    octet est un refus **typé**. Aucun ``ValueError`` (``Payload-Oxum`` illisible, octet
    nul) ne remonte, aucune ouverture n'aboutit."""
    modele, empreinte = archive_scellee
    copie = tmp_path / "archive"
    shutil.copytree(modele, copie)
    mal_traites: dict[str, dict[str, list[tuple[int, int]]]] = {}
    for fichier in FICHIERS_DE_TAGS:
        cible = copie / fichier
        original = cible.read_bytes()
        for position in range(len(original)):
            for masque in (0x01, 0x20):
                octets = bytearray(original)
                octets[position] ^= masque
                cible.write_bytes(bytes(octets))
                try:
                    ouvrir(copie, anchor=empreinte)
                except CinocError:
                    continue
                except Exception as exc:  # noqa: BLE001 - c'est ce que le test mesure
                    resume = f"{type(exc).__name__}: {str(exc)[:50]}"
                else:
                    resume = "ouverture acceptée"
                mal_traites.setdefault(fichier, {}).setdefault(resume, []).append(
                    (position, masque)
                )
        cible.write_bytes(original)
    assert not mal_traites, (
        "des octets de tags altérés ne produisent pas une CinocError : "
        + "; ".join(
            f"{fichier} : {k} (×{len(v)}, ex. {v[0]})"
            for fichier, par_cause in mal_traites.items()
            for k, v in par_cause.items()
        )
    )


def test_d5__la_cli_verify_sort_sans_traceback_sur_un_payload_oxum_illisible(
    tmp_path: Path, archive_scellee: tuple[Path, str]
) -> None:
    """D5 (``a4_cli_valueerror``) : ``Payload-Oxum: 526071/11`` (au lieu de
    ``526071.11``) dans ``bag-info.txt`` : ``cinoc archive verify`` refuse, avec un
    message, un code de sortie non nul et **sans traceback** (aujourd'hui un
    ``ValueError`` de ``bagit`` sort tel quel)."""
    modele, _ = archive_scellee
    copie = tmp_path / "archive"
    shutil.copytree(modele, copie)
    infos = copie / "bag-info.txt"
    texte = infos.read_text(encoding="utf-8")
    alteree = re.sub(r"Payload-Oxum: (\d+)\.(\d+)", r"Payload-Oxum: \1/\2", texte)
    assert alteree != texte, "mise en scène : bag-info.txt sans Payload-Oxum"
    infos.write_text(alteree, encoding="utf-8")
    fait = subprocess.run(
        [
            sys.executable,
            "-P",
            "-c",
            "import sys; from cinoc.interfaces.cli import main; sys.exit(main())",
            "archive",
            "verify",
            str(copie),
        ],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert fait.returncode != 0, "une archive altérée est acceptée par `verify`"
    assert "Traceback" not in fait.stderr, (
        "la CLI laisse échapper une exception non typée :\n" + fait.stderr[-500:]
    )
    assert fait.stderr.strip(), "le refus ne dit rien sur stderr"


# --------------------------------------------------------------------------
# D6 · relecture à l'octet
# --------------------------------------------------------------------------


def test_d6__run_result_json_est_archive_tel_que_le_run_l_a_ecrit(
    tmp_path: Path,
) -> None:
    """D6 (``e2_relecture_diff``) : « ``data/run_result.json`` est archivé tel que le
    run l'a écrit, sans re-sérialisation ». Le run écrit son résultat par
    ``model_dump_json()`` (compact) ou ``dump_run_result`` (``indent=2``) : le contrat
    ne choisit pas, le fichier du sac est **l'un des deux**, octet pour octet. Le sac
    actuel re-sérialise avec ``sort_keys`` : l'ordre des clés (``dependencies_lock``)
    change, et le résultat relu ne se re-sérialise plus comme l'original."""
    campagne = monter_campagne(tmp_path / "c")
    destination = tmp_path / "archive"
    archive = sceller(
        cache=campagne.cache,
        spec=campagne.spec,
        resultat=campagne.resultat,
        destination=destination,
    )
    ecrit = (destination / "data" / "run_result.json").read_bytes()
    attendus = {
        campagne.resultat.model_dump_json().encode("utf-8"),
        campagne.resultat.model_dump_json(indent=2).encode("utf-8"),
    }
    assert ecrit in attendus, (
        "le fichier archivé n'est pas les octets que le run écrit : "
        f"{len(ecrit)} octets, l'ordre des clés ou la mise en forme diffèrent"
    )
    assert (
        archive.run_result.model_dump_json() == campagne.resultat.model_dump_json()
    ), "le résultat relu ne se re-sérialise pas comme celui du run"


# --------------------------------------------------------------------------
# D7 · jamais exécuter ce qu'on identifie
# --------------------------------------------------------------------------

_INSTALLE_PARESSEUX = """\
import importlib.util
import sys

_spec = importlib.util.find_spec("ce_lazy_effet")
_spec.loader = importlib.util.LazyLoader(_spec.loader)
_module = importlib.util.module_from_spec(_spec)
sys.modules["ce_lazy_effet"] = _module
_spec.loader.exec_module(_module)  # paresseux : rien ne s'exécute encore
"""

_EFFET = """\
import os

with open(os.environ["CE_MARQUEUR"], "a", encoding="utf-8") as fichier:
    fichier.write("EXECUTE\\n")
"""


def test_d7__l_instantane_d_environnement_n_execute_pas_un_module_paresseux(
    tmp_path: Path,
) -> None:
    """D7 : « l'instantané d'environnement ne déclenche aucun chargement paresseux ».
    La brique installe ``ce_lazy_effet`` dans ``sys.modules`` par un
    ``importlib.util.LazyLoader`` (rien ne s'exécute) ; son corps écrit un marqueur.
    Lire ``__file__`` d'un tel module l'exécute : l'instantané qui énumère
    ``sys.modules`` déclenche l'effet de bord. Le témoin prouve que le montage est bien
    paresseux ; le run ne doit ensuite laisser **aucun** marqueur (le journal de
    l'oracle, qui énumère lui aussi ``sys.modules``, est coupé)."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    (scenario.paquets / "ce_lazy_effet.py").write_text(_EFFET, encoding="utf-8")
    (scenario.paquets / "ce_lazy_setup.py").write_text(
        _INSTALLE_PARESSEUX, encoding="utf-8"
    )
    temoin = tmp_path / "temoin.txt"
    fait = subprocess.run(
        [
            sys.executable,
            "-P",
            "-c",
            "import sys, pathlib; sys.path.insert(0, sys.argv[1]); "
            "import ce_lazy_setup; m = pathlib.Path(sys.argv[2]); "
            "avant = m.exists(); import ce_lazy_effet; ce_lazy_effet.__file__; "
            "print(avant, m.exists())",
            str(scenario.paquets),
            str(temoin),
        ],
        capture_output=True,
        text=True,
        env={**os.environ, "CE_MARQUEUR": str(temoin)},
        check=False,
    )
    assert fait.stdout.split() == ["False", "True"], (
        f"témoin : module non paresseux ({fait.stdout!r} {fait.stderr[-300:]!r})"
    )
    execution = scenario.lancer(
        comportement={"ce_tierce": {"importer": ["ce_lazy_setup"]}},
        env={"CE_JOURNAL": ""},
    )
    assert execution.erreur is None, execution.erreur
    assert execution.marqueur == [], (
        "l'identité du run a exécuté un module paresseux "
        f"({len(execution.marqueur)} exécution(s) de son corps)"
    )


# --------------------------------------------------------------------------
# D8 · un module local entre dans la définition par ses sources
# --------------------------------------------------------------------------

_LOCAL = {
    "ce_local.py": ("import ce_local  # noqa: F401\n", None),
    "ce_autre/z.py": ("import ce_autre.z  # noqa: F401\n", None),
    "ce_commun.py": ("", "ce_commun"),
}


@pytest.mark.parametrize(
    "fichier",
    [
        pytest.param("ce_local.py", id="import-statique-module-local"),
        pytest.param("ce_autre/z.py", id="import-statique-paquet-local"),
        pytest.param("ce_commun.py", id="dynamic_modules"),
    ],
)
def test_d8__un_module_local_hors_du_paquet_de_la_brique_entre_dans_la_definition(
    tmp_path: Path, fichier: str
) -> None:
    """D8 : « un module atteint qui n'appartient à aucune distribution installée
    (module local, hors du paquet de la brique) entre dans la définition par ses
    sources ; seuls les modules d'une distribution tierce sont résumés par
    ``{distribution : version}`` ». La brique atteint ``ce_local`` ou ``ce_autre.z``
    par un import statique, ``ce_commun`` par ``dynamic_modules`` : modifier un octet
    du fichier (un commentaire) change la définition de l'étape. Aujourd'hui seuls les
    ``.py`` du paquet de la brique sont hachés, le module local est ignoré."""
    ajout, dynamique = _LOCAL[fichier]
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    ecrire_module_partage(scenario.paquets)
    (scenario.paquets / "ce_local.py").write_text('VALEUR = "v1"\n', encoding="utf-8")
    aide = scenario.paquets / "ce_pkg" / "aide.py"
    aide.write_text(aide.read_text(encoding="utf-8") + ajout, encoding="utf-8")
    options: dict[str, Any] = {}
    if dynamique is not None:
        brique = scenario.paquets / "ce_pkg" / "brique.py"
        source = brique.read_text(encoding="utf-8")
        assert '    version = "1.0"\n' in source, "la brique d'essai a changé de forme"
        brique.write_text(
            source.replace(
                '    version = "1.0"\n',
                f'    version = "1.0"\n    dynamic_modules = ("{dynamique}",)\n',
                1,
            ),
            encoding="utf-8",
        )
        options["comportement"] = {"ce_tierce": {"importer": [dynamique]}}
    avant = canon(scenario.lancer(cache=tmp_path / "c1", **options).definition("a"))
    modifier(scenario.paquets / fichier)
    apres = canon(scenario.lancer(cache=tmp_path / "c2", **options).definition("a"))
    assert apres != avant, (
        f"modifier {fichier}, module local atteint par la brique, ne change pas sa "
        "définition : ses sources n'y sont pas"
    )


# --------------------------------------------------------------------------
# D9 · l'environnement du run : un blob, son empreinte au manifeste
# --------------------------------------------------------------------------


def _contenu_de_l_environnement(cache: Path, empreinte: str) -> Any:
    trouves = [
        p for p in cache.rglob("*") if p.is_file() and p.name.startswith(empreinte)
    ]
    assert len(trouves) == 1, (
        f"le blob d'environnement {empreinte[:12]}… n'est pas dans le cache "
        f"({len(trouves)} fichier(s))"
    )
    octets = trouves[0].read_bytes()
    assert _sha(octets) == empreinte, (
        "le blob d'environnement n'est pas adressé par le SHA-256 de ses octets"
    )
    return json.loads(octets)


def _hex64(valeur: object) -> set[str]:
    return {x for x in feuilles(valeur) if HEX64.match(x)}


def test_d9__le_manifeste_publie_l_empreinte_du_blob_d_environnement_du_run(
    tmp_path: Path,
) -> None:
    """D9 : « l'union est un blob du cache et de l'archive ; le manifeste en publie
    l'empreinte (``environment_sha256``), pas le contenu ». Le champ existe ; il est le
    SHA-256 des octets d'un blob du cache ; ce blob contient chaque empreinte de chaque
    environnement enregistré par une étape (l'union, calculée ici par ``json``) ; et
    aucune de ces empreintes de fichiers n'est dans le ``RunResult`` lui-même."""
    campagne = monter_campagne(tmp_path / "c")
    manifeste = campagne.donnees["manifest"]
    if "environment_sha256" not in manifeste:
        raise ContratNonImplemente(
            "RunManifest.environment_sha256 absent (CONTRATS.md § 2.3, D9) ; "
            f"champs : {sorted(manifeste)}"
        )
    empreinte = manifeste["environment_sha256"]
    assert isinstance(empreinte, str) and HEX64.match(empreinte), empreinte
    union = _contenu_de_l_environnement(campagne.cache, empreinte)
    contenu_du_run = _hex64(union)
    attendues: set[str] = set()
    for record in (campagne.cache / "records").glob("*.json"):
        reference = json.loads(record.read_bytes()).get("environment")
        if isinstance(reference, dict) and set(reference) == {"sha256"}:
            attendues |= _hex64(
                _contenu_de_l_environnement(campagne.cache, reference["sha256"])
            )
    assert attendues, "mise en scène : aucun environnement d'étape lu dans le cache"
    assert attendues <= contenu_du_run, (
        f"le blob du run omet {len(attendues - contenu_du_run)} empreinte(s) des "
        "environnements d'étape : ce n'est pas leur union"
    )
    dans_le_resultat = _hex64(campagne.donnees) - {empreinte}
    assert not (contenu_du_run & dans_le_resultat), (
        f"{len(contenu_du_run & dans_le_resultat)} empreinte(s) du contenu de "
        "l'environnement sont dans le RunResult : le manifeste en publie l'empreinte, "
        "pas le contenu"
    )


def test_d9__l_archive_scelle_le_blob_d_environnement_du_run(tmp_path: Path) -> None:
    """D9 : le blob d'environnement du run est aussi **dans l'archive** : son
    SHA-256 figure parmi les sommes que le manifeste BagIt scelle."""
    campagne = monter_campagne(tmp_path / "c")
    empreinte = campagne.donnees["manifest"].get("environment_sha256")
    if empreinte is None:
        raise ContratNonImplemente("RunManifest.environment_sha256 absent (D9)")
    destination = tmp_path / "archive"
    sceller(
        cache=campagne.cache,
        spec=campagne.spec,
        resultat=campagne.resultat,
        destination=destination,
    )
    scelles = (destination / "manifest-sha256.txt").read_text(encoding="utf-8")
    assert empreinte in scelles, (
        "le blob d'environnement du run n'est pas dans le manifeste de l'archive"
    )


# --------------------------------------------------------------------------
# Q4 · ProtocolEnvironment déterministe
# --------------------------------------------------------------------------


def test_q4__le_protocol_environment_ne_depend_pas_de_ce_que_le_processus_a_charge(
    tmp_path: Path,
) -> None:
    """Q4 (``g1_determinisme``) : « il liste les extensions compilées de la fermeture du
    protocole, résolues par nom, avec leurs versions et la plateforme ; il ne dépend
    pas de ce que le processus a chargé, et deux runs de la même spec publient le même
    JSON hors horodatages ». Deux processus, même spec, même corpus : le second a
    d'abord importé ``PIL.Image``, ``yaml``, ``fastapi``, ``lxml.etree`` et
    ``scipy.stats``. Aujourd'hui l'environnement publié liste les extensions
    **chargées**, donc diffère."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    nu = scenario.lancer(cache=tmp_path / "c1")
    charge = scenario.lancer(
        cache=tmp_path / "c2",
        precharge=["PIL.Image", "yaml", "fastapi", "lxml.etree", "scipy.stats"],
    )
    a = publie(nu.resultat, "protocol_environment", "§ 2.3 d : ProtocolEnvironment")
    b = publie(charge.resultat, "protocol_environment", "§ 2.3 d")
    assert canon(a) == canon(b), (
        "deux runs de la même spec publient un protocol_environment différent "
        "selon ce que le processus avait importé : "
        + ", ".join(sorted(k for k in {*a, *b} if canon(a.get(k)) != canon(b.get(k))))
    )


# --------------------------------------------------------------------------
# Q2 · mêmes sources = mêmes octets
# --------------------------------------------------------------------------


def _git(dossier: Path, *arguments: str, entree: str | None = None) -> str:
    fait = subprocess.run(
        ["git", "-C", str(dossier), *arguments],
        capture_output=True,
        text=True,
        input=entree,
        timeout=120,
        check=False,
    )
    assert fait.returncode == 0, f"git {' '.join(arguments)} : {fait.stderr[-300:]}"
    return fait.stdout


def test_q2__gitattributes_impose_eol_lf_aux_sources_python_et_aux_profils() -> None:
    """Q2 : « ``.gitattributes`` impose ``eol=lf`` aux sources Python et aux profils :
    un checkout Windows donne les mêmes octets, donc la même ``ProtocolDefinition`` ».
    Oracle : ``git check-attr`` lui-même, sur **chaque** ``.py`` suivi (les profils de
    normalisation sont ``cinoc/formats/text/normalization.py``) et sur tout autre
    fichier suivi de ``cinoc/formats``."""
    assert (RACINE_DEPOT / ".git").exists(), "pas un dépôt git : rien à interroger"
    suivis = _git(RACINE_DEPOT, "ls-files", "-z").split("\0")
    cibles = sorted(
        f
        for f in suivis
        if f.endswith(".py")
        or (f.startswith("cinoc/formats/") and not f.endswith(".md"))
    )
    assert "cinoc/formats/text/normalization.py" in cibles
    sortie = _git(
        RACINE_DEPOT,
        "check-attr",
        "-z",
        "--stdin",
        "eol",
        entree="\0".join(cibles) + "\0",
    ).split("\0")
    attributs = dict(zip(sortie[0::3], sortie[2::3], strict=False))
    sans_lf = sorted(f for f in cibles if attributs.get(f) != "lf")
    assert not sans_lf, (
        f"{len(sans_lf)} fichier(s) sans `eol=lf` (dont {sans_lf[:5]}) : un checkout "
        "Windows réécrirait leurs fins de ligne et changerait leurs octets"
    )


def test_q2__un_checkout_avec_conversion_de_fins_de_ligne_rend_les_memes_octets(
    tmp_path: Path,
) -> None:
    """Q2, bout en bout : un dépôt neuf reçoit le ``.gitattributes`` du dépôt et deux
    fichiers dont les octets sont ceux du dépôt (un ``.py`` et le fichier des profils) ;
    le checkout se fait comme sous Windows (``core.autocrlf=true``) : les octets du
    répertoire de travail sont ceux d'origine (LF), pas du CRLF."""
    neuf = tmp_path / "neuf"
    neuf.mkdir()
    _git(neuf, "init", "-q")
    for cle, valeur in (
        ("core.autocrlf", "true"),
        ("core.safecrlf", "false"),
        ("user.name", "ce"),
        ("user.email", "ce@example.org"),
    ):
        _git(neuf, "config", cle, valeur)
    shutil.copy(RACINE_DEPOT / ".gitattributes", neuf / ".gitattributes")
    fichiers = ["cinoc/domain/corpus.py", "cinoc/formats/text/normalization.py"]
    originaux: dict[str, bytes] = {}
    for relatif in fichiers:
        source = (RACINE_DEPOT / relatif).read_bytes()
        assert b"\r\n" not in source, f"mise en scène : {relatif} contient déjà du CRLF"
        originaux[relatif] = source
        (neuf / relatif).parent.mkdir(parents=True, exist_ok=True)
        (neuf / relatif).write_bytes(source)
    _git(neuf, "add", "-A")
    _git(neuf, "commit", "-q", "-m", "ce")
    for relatif in fichiers:
        (neuf / relatif).unlink()
    _git(neuf, "checkout", "--", *fichiers)
    for relatif in fichiers:
        obtenu = (neuf / relatif).read_bytes()
        crlf = obtenu.count(b"\r\n")
        assert obtenu == originaux[relatif], (
            f"{relatif} : le checkout sous core.autocrlf=true change les octets "
            f"({crlf} CRLF) : `eol=lf` n'est pas imposé"
        )


# --------------------------------------------------------------------------
# Q1 · le rapport le dit
# --------------------------------------------------------------------------


def _hex_affiches(texte: str) -> set[str]:
    return set(re.findall(r"[0-9a-f]{8,64}", texte))


def _affiche_abregee(texte: str, empreinte: str, minimum: int = 8) -> bool:
    """Un préfixe d'au moins ``minimum`` caractères de ``empreinte`` figure dans le
    texte (le contrat ne fixe pas l'abréviation : ce plancher est le choix du test)."""
    return any(
        len(jeton) >= minimum and empreinte.startswith(jeton)
        for jeton in _hex_affiches(texte)
    )


def _resultat_relu(tmp_path: Path) -> Any:
    from cinoc.evaluation.result import RunResult

    campagne = monter_campagne(tmp_path / "c")
    donnees = json.loads(campagne.resultat.model_dump_json())
    manifeste = donnees["manifest"]
    manifeste["derived_from"] = _sha(b"racine de l'archive source")
    manifeste["modified_during_run"] = [
        {
            "kind": "module",
            "name": "ce_pkg.profond",
            "sha256_before": _sha(b"avant"),
            "sha256_after": _sha(b"apres"),
        }
    ]
    return RunResult.model_validate(donnees), donnees


def _methodologie(resultat: Any, lang: str) -> str:
    from cinoc.reports.section import SectionContext
    from cinoc.reports.sections.methodology import MethodologySection
    from tests.adversarial.applicabilite_echecs._kit_revue import texte_visible

    rendu = MethodologySection().render(resultat, SectionContext(title="ce", lang=lang))
    assert rendu is not None
    return texte_visible(str(rendu))


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_q1__la_methodologie_affiche_les_empreintes_abregees_du_protocole_et_du_corpus(
    tmp_path: Path, lang: str
) -> None:
    """Q1 : « la méthodologie du rapport HTML (FR/EN) affiche l'identité du protocole
    et du corpus (empreintes abrégées) ». ``RunManifest.protocol['digest']`` et
    ``corpus_identity`` : un préfixe d'au moins 8 caractères de chacun est lisible dans
    le texte visible, en français comme en anglais (le plancher de 8 est le seul choix
    de ce test : le contrat n'impose pas la longueur)."""
    resultat, donnees = _resultat_relu(tmp_path)
    protocole = donnees["manifest"]["protocol"]["digest"]
    corpus = donnees["manifest"]["corpus_identity"]
    texte = _methodologie(resultat, lang)
    assert _affiche_abregee(texte, protocole), (
        f"[{lang}] aucune empreinte abrégée du protocole ({protocole[:12]}…) dans la "
        "méthodologie"
    )
    assert _affiche_abregee(texte, corpus), (
        f"[{lang}] aucune empreinte abrégée du corpus ({corpus[:12]}…) dans la "
        "méthodologie"
    )


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_q1__la_methodologie_affiche_derived_from_et_modified_during_run(
    tmp_path: Path, lang: str
) -> None:
    """Q1 : la méthodologie affiche ``derived_from`` (empreinte racine de l'archive
    source, abrégée) et ``modified_during_run`` (le **nom** de chaque fichier modifié
    et ses deux empreintes abrégées), en FR et en EN. Une limite que le manifeste
    publie mais que le rapport tait n'est pas publiée."""
    resultat, donnees = _resultat_relu(tmp_path)
    manifeste = donnees["manifest"]
    texte = _methodologie(resultat, lang)
    assert _affiche_abregee(texte, manifeste["derived_from"]), (
        f"[{lang}] derived_from n'est pas dans la méthodologie"
    )
    (modifie,) = manifeste["modified_during_run"]
    assert modifie["name"] in texte, (
        f"[{lang}] le fichier modifié ({modifie['name']}) n'est pas nommé"
    )
    for cle in ("sha256_before", "sha256_after"):
        assert _affiche_abregee(texte, modifie[cle]), (
            f"[{lang}] l'empreinte `{cle}` du fichier modifié n'est pas affichée"
        )
