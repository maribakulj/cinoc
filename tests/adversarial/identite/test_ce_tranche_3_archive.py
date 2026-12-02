"""Tranche 3 · l'archive : un sac BagIt, intègre, jamais écrit (§ 2.3 a, e).

Invariants : I4, I6, F6, F7.

``CONTRATS.md`` § 2.3 e : ``Archive`` = sac BagIt dont **tout** le contenu est sous
``data/`` (``objects/<sha>``, ``ground_truth/<sha>``, ``spec.json``,
``run_result.json``, observations) ; la lecture = ``bagit.Bag.validate()`` + refus de
tout fichier hors des manifestes et des fichiers de tags standard + refus des liens
(symboliques, ou ``st_nlink > 1`` hors option) + refus de ``fetch.txt`` + empreinte
racine comparée à l'ancre. § 2.3 a : BagIt vérifie l'intégrité, ni l'immuabilité ni
l'authenticité ; Cinoc n'écrit **jamais** dans une archive scellée et la vérifie à
**chaque** lecture. Révision n° 7 : une archive relue est validée **sémantiquement**.

**Oracle.** ``bagit`` pour dire ce qui est un sac valide, ``hashlib`` pour les
empreintes, ``os.stat`` pour les liens. Les altérations sont de deux sortes : celles
que ``bagit`` voit (un octet changé sous ``data/``) et celles qu'il **ne voit pas**
(``k4_bagit_fichiers_hors_manifeste`` : un fichier ajouté à la racine, un sac
re-scellé par l'attaquant) — ce sont les secondes qui font la valeur du contrat.

Les verbes (``sceller``, ``ouvrir``) sont la **forme attendue** de ``_identite`` :
le contrat nomme ``Archive``, pas ses méthodes. Toute lecture refusée lève une
``CinocError`` (erreur typée, § 7 de ``CLAUDE.md``).

Origine : ``k4_bagit_fichiers_hors_manifeste.py`` (porté et réécrit : le script ne
rejouait que ``bagit``), ``a7_*`` de la contre-expertise (octet changé, index
altéré, lien symbolique, chemins) ; le reste est nouveau.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from cinoc.domain.errors import CinocError
from tests.adversarial.identite._identite import (
    Campagne,
    bagit_oracle,
    empreinte_racine,
    exiger,
    fichiers_du_sac,
    monter_campagne,
    octets_de,
    ouvrir,
    resceller_comme_un_attaquant,
    sceller,
)

pytestmark = pytest.mark.tranche("3")

PAS_POSIX = pytest.mark.skipif(os.name != "posix", reason="liens symboliques")

NOMS_APP = [
    pytest.param("Archive", id="Archive"),
    pytest.param("BlobStore", id="BlobStore"),
    pytest.param("Cache", id="Cache"),
    pytest.param("read_verified", id="read_verified"),
]


@pytest.mark.parametrize("nom", NOMS_APP)
def test_noms__le_type_d_archive_existe_en_couche_app(nom: str) -> None:
    """§ 2.3 e, tableau « Couche » : « ``BlobStore`` et archive en ``app`` (6), avec
    ``bagit`` » ; ``Cache`` = ``BlobStore`` + index mutable ; ``read_verified``."""
    exiger(nom, "app", "§ 2.3 e")


def _sceller(tmp_path: Path, **options: Any) -> tuple[Campagne, Path, Any]:
    campagne = monter_campagne(tmp_path / "campagne")
    destination = tmp_path / "archive"
    archive = sceller(
        cache=campagne.cache,
        spec=campagne.spec,
        resultat=campagne.resultat,
        destination=destination,
        **options,
    )
    return campagne, destination, archive


def _flip(chemin: Path) -> None:
    octets = chemin.read_bytes()
    chemin.write_bytes(octets[:-1] + bytes([octets[-1] ^ 1]))


def _un_blob(archive: Path) -> Path:
    return sorted((archive / "data" / "objects").iterdir())[0]


# --------------------------------------------------------------------------
# La disposition
# --------------------------------------------------------------------------


def test_archive__sac_bagit_dont_tout_le_contenu_est_sous_data(tmp_path: Path) -> None:
    """§ 2.3 e : ``bagit`` valide le sac (``validate(fast=False)``, oracle) ; hors
    ``data/``, il n'y a **que** les fichiers de tags standard (``bagit.txt``,
    ``bag-info.txt``, manifestes, ``tagmanifest``) — ni ``spec.json`` ni
    ``run_result.json`` à la racine, qu'aucun manifeste ne lirait
    (``k4_bagit_fichiers_hors_manifeste``). ``data/`` porte la spec, le résultat, les
    observations, et chaque objet sous le ``sha256`` de ses octets."""
    campagne, archive, _ = _sceller(tmp_path)
    bagit = bagit_oracle()
    bagit.Bag(str(archive)).validate(fast=False)
    racine = {p.name for p in archive.iterdir()}
    standard = {"bagit.txt", "bag-info.txt", "data"}
    hors_norme = {
        n
        for n in racine - standard
        if not (n.startswith(("manifest-", "tagmanifest-")) and n.endswith(".txt"))
    }
    assert not hors_norme, (
        "fichiers hors de data/ qui ne sont pas des tags standard : "
        f"{sorted(hors_norme)}"
    )
    data = archive / "data"
    assert (data / "spec.json").is_file() and (data / "run_result.json").is_file()
    assert any("observation" in p.name for p in data.rglob("*")), (
        "aucun fichier d'observations sous data/ (§ 2.3 e : « observations »)"
    )
    for dossier in ("objects", "ground_truth"):
        blobs = [p for p in (data / dossier).iterdir() if p.is_file()]
        assert blobs, f"data/{dossier}/ est vide"
        for blob in blobs:
            assert (
                blob.name.split(".")[0] == hashlib.sha256(blob.read_bytes()).hexdigest()
            ), f"data/{dossier}/{blob.name} n'est pas nommé par le sha256 de ses octets"
    noms = {p.name.split(".")[0] for p in (data / "objects").iterdir()}
    sorties = {
        hashlib.sha256(texte.encode()).hexdigest()
        for texte in ("abcdefghiX", "abcdefghij", "klmnopqrst", "klmnopqrsX")
    }
    images = {
        hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((campagne.dossier / "corpus").glob("*.png"))
    }
    assert sorties <= noms and images <= noms, (
        "objects/ ne contient pas toutes les sorties des moteurs et les images "
        "du corpus"
    )
    verites = {p.name.split(".")[0] for p in (data / "ground_truth").iterdir()}
    assert {
        hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((campagne.dossier / "corpus").glob("*.gt.txt"))
    } <= verites


def test_archive__aucun_chemin_absolu_de_la_machine_d_origine(tmp_path: Path) -> None:
    """``a7_archive__aucun_chemin_absolu_de_la_machine_d_origine`` : aucun fichier du
    sac ne contient un chemin absolu de la machine qui l'a produit — une archive se
    télécharge et se relit ailleurs."""
    _, archive, _ = _sceller(tmp_path)
    origine = str(tmp_path).encode()
    fuites = [
        str(p.relative_to(archive))
        for p in fichiers_du_sac(archive)
        if origine in p.read_bytes()
    ]
    assert not fuites, f"chemins absolus d'origine dans : {fuites}"


# --------------------------------------------------------------------------
# I6 · ce que la lecture refuse
# --------------------------------------------------------------------------


def _fetch(archive: Path) -> None:
    (archive / "fetch.txt").write_text(
        "https://exemple.invalid/objet - data/objects/distant\n", encoding="utf-8"
    )
    resceller_comme_un_attaquant(archive)


def _sous_dossier_racine(archive: Path) -> None:
    (archive / "overrides").mkdir()
    (archive / "overrides" / "spec.json").write_text('{"metric": "wer"}')


def _manifeste_vers_l_exterieur(archive: Path) -> None:
    """Un manifeste qui nomme un fichier **hors du sac** (``../dehors``), puis le
    ``tagmanifest`` recalculé à la main : un sac cohérent pour ses propres manifestes,
    dont ``bagit`` refuse le chemin (« unsafe »)."""
    dehors = archive.parent / "dehors"
    dehors.write_bytes(b"hors du sac")
    manifeste = archive / "manifest-sha256.txt"
    empreinte = hashlib.sha256(dehors.read_bytes()).hexdigest()
    manifeste.write_text(
        manifeste.read_text(encoding="utf-8") + f"{empreinte}  data/../../dehors\n",
        encoding="utf-8",
    )
    tags = archive / "tagmanifest-sha256.txt"
    lignes = []
    for ligne in tags.read_text(encoding="utf-8").splitlines():
        _, nom = ligne.split(maxsplit=1)
        if nom == manifeste.name:
            ligne = f"{hashlib.sha256(manifeste.read_bytes()).hexdigest()}  {nom}"
        lignes.append(ligne)
    tags.write_text("\n".join(lignes) + "\n", encoding="utf-8")


ALTERATIONS: list[Any] = [
    pytest.param(
        lambda a: _flip(a / "data" / "run_result.json"), id="octet-du-resultat"
    ),
    pytest.param(lambda a: _flip(a / "data" / "spec.json"), id="octet-de-la-spec"),
    pytest.param(lambda a: _flip(_un_blob(a)), id="octet-d-un-blob"),
    pytest.param(lambda a: _flip(a / "bag-info.txt"), id="tag-liste-altere"),
    pytest.param(
        lambda a: (a / "data" / "intrus.txt").write_text("x"),
        id="fichier-ajoute-sous-data",
    ),
    pytest.param(
        lambda a: (a / "observations.json").write_text('[{"cer": 0.0}]'),
        id="fichier-ajoute-a-la-racine",
    ),
    pytest.param(_sous_dossier_racine, id="sous-dossier-ajoute-a-la-racine"),
    pytest.param(_fetch, id="fetch.txt"),
    pytest.param(_manifeste_vers_l_exterieur, id="manifeste-vers-l-exterieur"),
]


@pytest.mark.parametrize("alterer", ALTERATIONS)
def test_archive__lecture_refuse_ce_qui_n_est_pas_le_sac_scelle(
    tmp_path: Path, alterer: Callable[[Path], None]
) -> None:
    """I6, § 2.3 e : un octet changé (résultat, spec, blob, fichier de tag), un
    fichier ajouté sous ``data/`` **ou à la racine** (que ``bagit.validate()`` ne voit
    pas : ``k4_bagit_fichiers_hors_manifeste``), un sous-dossier ajouté à la racine, un
    ``fetch.txt`` (même dans un sac re-scellé et valide pour ``bagit``) : la lecture
    refuse avec une erreur typée, avant toute note."""
    _, archive, _ = _sceller(tmp_path)
    ouvrir(archive)  # témoin : le sac intact se lit
    alterer(archive)
    with pytest.raises(CinocError):
        ouvrir(archive)


@PAS_POSIX
def test_archive__lien_symbolique_refuse_meme_avec_l_option(tmp_path: Path) -> None:
    """I6, ``a7_lien_symbolique_hors_archive__refuse`` : un blob remplacé par un lien
    symbolique vers un fichier **hors de l'archive** aux mêmes octets est refusé, option
    ou non — seul le lien **dur** en a une. (Un ``bagit`` récent refuse déjà un chemin
    de manifeste qui sort du sac ; la lecture de Cinoc ne s'en remet pas à lui.)"""
    _, archive, _ = _sceller(tmp_path)
    blob = _un_blob(archive)
    dehors = tmp_path / "ailleurs"
    dehors.write_bytes(blob.read_bytes())
    blob.unlink()
    os.symlink(dehors, blob)
    with pytest.raises(CinocError):
        ouvrir(archive)
    with pytest.raises(CinocError):
        ouvrir(archive, allow_links=True)


def test_archive__lien_dur_refuse_sauf_option(tmp_path: Path) -> None:
    """I6, § 2.3 b : un blob dont ``st_nlink > 1`` est invisible à un test de lien
    symbolique (``lstat`` ne le voit pas comme lien) mais refusé « comme un lien »
    **hors option** — et accepté quand l'option est donnée."""
    _, archive, _ = _sceller(tmp_path)
    blob = _un_blob(archive)
    os.link(blob, tmp_path / "second-nom")
    assert os.lstat(blob).st_nlink == 2
    bagit_oracle().Bag(str(archive)).validate(fast=False)
    with pytest.raises(CinocError):
        ouvrir(archive)
    ouvrir(archive, allow_links=True)


# --------------------------------------------------------------------------
# I6, A (O9) · l'empreinte racine et l'ancre
# --------------------------------------------------------------------------


def test_archive__empreinte_racine_ancre_et_attaque_par_re_scellement(
    tmp_path: Path,
) -> None:
    """§ 2.3 a, e, I6, O9 : l'empreinte racine est le ``sha256`` du ``tagmanifest``
    (``hashlib``), **publiée hors de l'archive** (elle n'est dans aucun de ses fichiers
    : un fichier du sac ne peut pas citer l'empreinte du fichier qui le liste) et
    comparée quand elle est fournie. Un attaquant qui modifie le sac **et** régénère
    les manifestes (``bagit.Bag.save``) obtient un sac valide pour ``bagit`` : seule
    l'ancre le refuse. Une ancre fausse est refusée, la bonne acceptée."""
    _, chemin, archive = _sceller(tmp_path)
    ancre = empreinte_racine(chemin)
    assert getattr(archive, "root_fingerprint", None) == ancre, (
        "l'empreinte racine rendue au scellement n'est pas le sha256 du tagmanifest"
    )
    assert all(ancre.encode() not in p.read_bytes() for p in fichiers_du_sac(chemin)), (
        "l'empreinte racine figure dans l'archive : elle n'est pas publiée hors d'elle"
    )
    ouvrir(chemin, anchor=ancre)
    with pytest.raises(CinocError):
        ouvrir(chemin, anchor="0" * 64)
    resultat = json.loads((chemin / "data" / "run_result.json").read_text("utf-8"))
    resultat["manifest"]["metadata"]["intrus"] = "x"
    (chemin / "data" / "run_result.json").write_text(
        json.dumps(resultat), encoding="utf-8"
    )
    nouvelle = resceller_comme_un_attaquant(chemin)
    bagit_oracle().Bag(str(chemin)).validate(
        fast=False
    )  # valide pour tout lecteur BagIt
    assert nouvelle != ancre
    with pytest.raises(CinocError):
        ouvrir(chemin, anchor=ancre)


def _altere(resultat: dict[str, Any], quoi: str) -> None:
    if quoi == "scalaire":
        score = next(
            s
            for d in resultat["documents"]
            for s in d["scores"]
            if s.get("stat") is not None
        )
        score["value"] = 0.123456
    else:
        agregat = next(
            a for p in resultat["pipelines"] for a in p["conditional_aggregate"]
        )
        agregat["value"] = 0.654321


@pytest.mark.parametrize("quoi", ["scalaire", "agregat"])
def test_archive__validation_semantique_scalaires_et_agregats(
    tmp_path: Path, quoi: str
) -> None:
    """Révision n° 7, § 2.3 e : « chaque scalaire doit égaler la finalisation de sa
    statistique, et chaque agrégat la combinaison des observations conservées. Sinon
    l'archive est refusée. » Un sac altéré **puis re-scellé** (donc valide pour BagIt
    et cohérent pour ses manifestes) dont un scalaire, ou un agrégat, ne vaut plus ce
    que ses statistiques disent est refusé — sans ancre."""
    _, archive, _ = _sceller(tmp_path)
    chemin = archive / "data" / "run_result.json"
    resultat = json.loads(chemin.read_text("utf-8"))
    _altere(resultat, quoi)
    chemin.write_text(json.dumps(resultat), encoding="utf-8")
    resceller_comme_un_attaquant(archive)
    bagit_oracle().Bag(str(archive)).validate(fast=False)
    with pytest.raises(CinocError):
        ouvrir(archive)


# --------------------------------------------------------------------------
# F7 · jamais écrite, re-hachée à chaque lecture, 0444 n'est pas une protection
# --------------------------------------------------------------------------


def _instantane(archive: Path) -> dict[str, Any]:
    """Octets, dates de modification et liste des entrées d'un dossier."""
    return {
        "octets": octets_de(archive),
        "dates": {
            str(p.relative_to(archive)): p.lstat().st_mtime_ns
            for p in sorted(archive.rglob("*"))
        },
    }


def test_archive__jamais_ecrite_par_une_lecture_ni_une_reprise(tmp_path: Path) -> None:
    """F7, § 2.3 a : « Cinoc n'écrit jamais dans une archive scellée ». Ouvrir, relire,
    et tenter une **reprise normale** en la désignant comme dossier de cache
    (``a7_archive_publiee__une_reprise_normale_ne_la_modifie_pas``) ne changent ni un
    octet, ni une date, ni la liste des entrées du sac."""
    from tests.adversarial.identite._identite import lancer

    campagne, archive, _ = _sceller(tmp_path)
    avant = _instantane(archive)
    ouvrir(archive)
    ouvrir(archive, anchor=empreinte_racine(archive))
    try:
        lancer(campagne.spec, campagne.briques, cache=archive, mode="resume")
    except CinocError:
        pass  # refuser d'écrire est une réponse admise ; écrire ne l'est pas
    assert _instantane(archive) == avant, (
        "une lecture ou une reprise a écrit dans le sac scellé"
    )


def test_archive__re_hachee_a_chaque_lecture_meme_si_la_date_n_a_pas_bouge(
    tmp_path: Path,
) -> None:
    """F7, § 2.3 b (« Tous : re-hachage à chaque lecture ») : une première lecture
    réussit ; un blob est ensuite altéré **sans changer sa taille ni sa date de
    modification** (``os.utime``) — ce que tromperait une mémoïsation par ``stat`` —
    la lecture suivante, dans le **même processus**, le refuse."""
    _, archive, _ = _sceller(tmp_path)
    ouvrir(archive)
    blob = _un_blob(archive)
    avant = blob.stat()
    _flip(blob)
    os.utime(blob, ns=(avant.st_atime_ns, avant.st_mtime_ns))
    assert (
        blob.stat().st_size == avant.st_size
        and blob.stat().st_mtime_ns == avant.st_mtime_ns
    )
    with pytest.raises(CinocError):
        ouvrir(archive)


def test_archive__le_mode_0444_n_est_pas_une_protection(tmp_path: Path) -> None:
    """F7, § 2.3 b : « le mode 0444 n'arrête pas root » — et ne rend pas un fichier
    intègre. Un blob remis en lecture seule **après** altération (ou resté 0444 pendant
    qu'un propriétaire le réécrit) n'est pas compté comme sain : la lecture le re-hache
    et le refuse."""
    _, archive, _ = _sceller(tmp_path)
    blob = _un_blob(archive)
    os.chmod(blob, 0o644)
    _flip(blob)
    os.chmod(blob, 0o444)
    with pytest.raises(CinocError):
        ouvrir(archive)


def test_archive__read_verified_re_hache_a_chaque_appel(tmp_path: Path) -> None:
    """§ 2.3 e : ``read_verified(artifact)`` rend les octets d'un artefact **après**
    avoir vérifié leur empreinte déclarée, à chaque appel : intact, il rend ses
    octets ; altéré entre deux appels (même taille, même date), il lève une erreur
    typée au lieu de rendre des octets que personne n'a vérifiés."""
    from cinoc.domain.artifacts import Artifact, ArtifactType

    read_verified = exiger("read_verified", "app", "§ 2.3 e")
    fichier = tmp_path / "blob.txt"
    fichier.write_bytes(b"abcdefghij")
    artefact = Artifact(
        id="d1:a:raw_text",
        document_id="d1",
        type=ArtifactType.RAW_TEXT,
        uri=str(fichier),
        content_hash=hashlib.sha256(b"abcdefghij").hexdigest(),
    )
    assert read_verified(artefact) == b"abcdefghij"
    avant = fichier.stat()
    _flip(fichier)
    os.utime(fichier, ns=(avant.st_atime_ns, avant.st_mtime_ns))
    with pytest.raises(CinocError):
        read_verified(artefact)
