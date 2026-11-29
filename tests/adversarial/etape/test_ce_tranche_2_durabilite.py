"""Tranche 2 · durabilité de la persistance par étape (F5, P14) et annulation.

``CONTRATS.md`` § 2.2 : « à la fin de chaque étape, dans cet ordre : ``fsync``
des blobs ; record écrit dans un fichier temporaire puis ``fsync`` ;
``os.replace`` ; ``fsync`` du répertoire. À l'annulation, la file est arrêtée » ;
§ 3, F5 : « panne simulée après chaque appel de la séquence ``fsync``/``replace``
(système de fichiers factice, panne externe) ; jamais de record pointant un blob
absent ou partiel » ; § 5, critère de fin : « une panne simulée ne perd aucune
étape payée » ; § 1.3 : « SIGINT : file non arrêtée, unités payées sans être
archivées ».

Le système de fichiers factice est ``Disque`` : il enveloppe ``os.fsync`` et
``os.replace`` (les deux appels que nomme le contrat), journalise ce qui se passe
**sous le dossier du cache**, peut couper le processus (``Panne``, une
``BaseException``) **après** le n-ième appel, et simule alors la perte
**pessimiste** de ce qui n'a pas été rendu durable : tout fichier dont l'inode
n'a pas été ``fsync``é disparaît, et tout fichier posé par ``os.replace`` dans
un répertoire jamais ``fsync``é depuis disparaît aussi (le renommage est perdu).
Le contrôle est ensuite indépendant de Cinoc : l'empreinte ``hashlib`` de chaque
artefact référencé par un record doit se retrouver sur un fichier du cache.
"""

from __future__ import annotations

import builtins
import os
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from cinoc.domain.errors import RunCancelledError
from cinoc.domain.usage import ResourceUsage
from cinoc.pipeline.run_control import RunControl
from tests.adversarial._contrat import axes
from tests.adversarial.applicabilite_echecs._kit import (
    corpus,
    per_document,
    spec,
    text_view,
)
from tests.adversarial.etape._etape import (
    Appel,
    Brique,
    ContratNonImplemente,
    T,
    blobs_manquants,
    empreintes,
    enregistrements,
    etape,
    fichiers,
    lancer,
    pipeline,
)

pytestmark = pytest.mark.tranche("2")

GT = "abcdefghijklmnopqrst"
APPELS_DE_DURABILITE = ("fsync", "fsync_rep", "replace")
#: Limite écrite (CONTRATS.md, « Après la CI de la tranche 2 ») : sous Windows,
#: un répertoire ne se synchronise pas (``os.open`` d'un dossier est refusé) et
#: NTFS journalise lui-même les renommages ; le disque factice modélise donc un
#: ``os.replace`` durable sans ``fsync`` de dossier, et ne l'exige pas.
FSYNC_REPERTOIRE = sys.platform != "win32"
SEQUENCE_P14 = {"fsync", "replace"} | ({"fsync_rep"} if FSYNC_REPERTOIRE else set())


class Panne(BaseException):
    """Le processus s'arrête ici : jamais attrapée par un ``except Exception``."""


def _chemin_de(fd: int) -> Path | None:
    try:
        return Path(os.readlink(f"/proc/self/fd/{fd}")).resolve()
    except OSError:
        pass
    try:  # macOS
        import fcntl

        brut = fcntl.fcntl(fd, fcntl.F_GETPATH, b"\0" * 1024)
        return Path(os.fsdecode(brut.split(b"\0", 1)[0])).resolve()
    except (ImportError, OSError, AttributeError):
        return None


@dataclass
class Disque:
    """Système de fichiers factice sous ``racine`` (voir le docstring du module)."""

    racine: Path
    apres: int | None = None
    journal: list[tuple[Any, ...]] = field(default_factory=list)
    synchronises: set[int] = field(default_factory=set)
    sales: dict[Path, set[Path]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.racine = self.racine.resolve()

    def compter(self) -> int:
        return sum(1 for e in self.journal if e[0] in APPELS_DE_DURABILITE)

    def _journaliser(self, *evenement: Any) -> None:
        self.journal.append(evenement)
        if self.apres is not None and self.compter() >= self.apres:
            raise Panne(f"coupure après l'appel n° {self.apres} : {evenement[:2]}")

    def dessous(self, chemin: Path) -> bool:
        return chemin == self.racine or self.racine in chemin.parents

    def installer(self, monkeypatch: pytest.MonkeyPatch) -> None:
        reel_fsync, reel_replace = os.fsync, os.replace
        reel_open = builtins.open
        # Sous Windows, un descripteur ne dit pas son chemin (ni /proc ni
        # F_GETPATH) : le disque factice retient le chemin de chaque fichier
        # ouvert par ``open`` (correction du 29/11 ; sans cela aucun ``fsync`` de
        # fichier n'était journalisé sous Windows, quel que soit le produit).
        ouverts: dict[int, Path] = {}

        def ouvrir(fichier: Any, *args: Any, **kwargs: Any) -> Any:
            poignee = reel_open(fichier, *args, **kwargs)
            if isinstance(fichier, (str, os.PathLike)):
                try:
                    ouverts[poignee.fileno()] = Path(os.fspath(fichier)).resolve()
                except (OSError, ValueError, AttributeError):
                    pass
            return poignee

        def fsync(fd: int) -> None:
            reel_fsync(fd)
            chemin = _chemin_de(fd) or ouverts.get(fd)
            if chemin is None or not self.dessous(chemin):
                return
            info = os.fstat(fd)
            if stat.S_ISDIR(info.st_mode):
                self.sales.pop(chemin, None)
                self._journaliser("fsync_rep", chemin, info.st_ino)
            else:
                self.synchronises.add(info.st_ino)
                self._journaliser("fsync", chemin, info.st_ino)

        def replace(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:
            source = Path(os.path.realpath(src))
            reel_replace(src, dst, *args, **kwargs)
            cible = Path(os.path.realpath(dst))
            if not self.dessous(cible):
                return
            if FSYNC_REPERTOIRE:
                self.sales.setdefault(cible.parent, set()).add(cible)
            self._journaliser("replace", source, cible, os.stat(cible).st_ino)

        monkeypatch.setattr(os, "fsync", fsync)
        monkeypatch.setattr(os, "replace", replace)
        monkeypatch.setattr(builtins, "open", ouvrir)

    def perdre_le_non_durable(self) -> None:
        """La perte de courant : ce qui n'a pas été rendu durable disparaît."""
        for chemin in fichiers(self.racine):
            if chemin.stat().st_ino not in self.synchronises:
                chemin.unlink()
        for fichiers_poses in self.sales.values():
            for chemin in fichiers_poses:
                chemin.unlink(missing_ok=True)


def _deux_etapes(tmp_path: Path, disque: Disque, documents: tuple[str, ...]):  # type: ignore[no-untyped-def]
    """``ce_a`` (IMAGE → RAW) puis ``ce_b`` (RAW → CORRECTED) sur ``documents`` ;
    chaque exécution est journalisée à son rang parmi les appels de durabilité."""

    def note(appel: Appel) -> None:
        disque.journal.append(("exec", appel.brique, appel.document_id))

    a = Brique("ce_a", lambda ap: f"A-{ap.document_id}", avant=note)
    b = Brique(
        "ce_b",
        lambda ap: GT,
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
        avant=note,
    )
    dossier = tmp_path / "corpus"
    dossier.mkdir(exist_ok=True)
    run_spec = spec(
        corpus(dossier, {d: GT for d in documents}),
        [pipeline("p", etape("a", a), etape("b", b))],
        [text_view("v", candidates=(T.CORRECTED_TEXT,), target_step="b")],
    )
    return run_spec, a, b


# --------------------------------------------------------------------------
# F5 · l'ordre de la séquence, étape par étape
# --------------------------------------------------------------------------


def test_f5_sequence__blobs_puis_record_temporaire_puis_replace_puis_repertoire(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P14 (§ 2.2) : à la fin de **chaque** étape, ``fsync`` des blobs → record
    temporaire écrit puis ``fsync`` → ``os.replace`` → ``fsync`` du répertoire ;
    et l'étape suivante ne démarre qu'après (« une panne ne perd aucune étape
    payée »). Lu sur le journal des appels, avec les inodes comme témoins."""
    cache = tmp_path / "cache"
    cache.mkdir()
    disque = Disque(cache)
    disque.installer(monkeypatch)
    run_spec, a, b = _deux_etapes(tmp_path, disque, ("d1",))
    lancer(run_spec, [a, b], cache=cache)
    journal = disque.journal
    genres = {e[0] for e in journal}
    assert SEQUENCE_P14 <= genres, (
        f"appels observés sous le cache : {sorted(genres)} ; la séquence de "
        "durabilité fsync (blobs, record), os.replace, fsync (répertoire) "
        "n'est pas appliquée (CONTRATS.md § 2.2, P14)"
    )
    brique_de = {"a": "ce_a", "b": "ce_b"}
    records = enregistrements(cache)
    assert sorted(e.step_id for e in records) == ["a", "b"]
    assert len({e.fichier for e in records}) == 2, "un fichier par record attendu"
    presents = empreintes(cache)
    for enr in records:
        cible = enr.fichier.resolve()
        pose = [i for i, e in enumerate(journal) if e[0] == "replace" and e[2] == cible]
        assert pose, f"le record de {enr.step_id!r} n'est pas posé par os.replace"
        i_replace = pose[-1]
        temporaire = journal[i_replace][1]
        i_temp = [
            i for i, e in enumerate(journal) if e[0] == "fsync" and e[1] == temporaire
        ]
        assert i_temp and i_temp[0] < i_replace, (
            f"{enr.step_id!r} : le fichier temporaire du record n'est pas fsyncé "
            "avant os.replace"
        )
        for artefact in enr.artefacts:
            for blob in presents[str(artefact["content_hash"])]:
                inode = blob.stat().st_ino
                i_blob = [
                    i
                    for i, e in enumerate(journal)
                    if e[0] == "fsync" and e[2] == inode
                ]
                assert i_blob and i_blob[0] < i_temp[0], (
                    f"{enr.step_id!r} : le blob {blob.name} n'est pas fsyncé "
                    "avant le record"
                )
        i_rep = [
            i
            for i, e in enumerate(journal)
            if e[0] == "fsync_rep" and e[1] == cible.parent and i > i_replace
        ]
        assert i_rep or not FSYNC_REPERTOIRE, (
            f"{enr.step_id!r} : le répertoire n'est pas fsyncé après replace"
        )
        suivante = {"a": "ce_b"}.get(enr.step_id)
        if suivante is not None:
            demarrage = [
                i for i, e in enumerate(journal) if e[:2] == ("exec", suivante)
            ]
            durable = i_rep[0] if i_rep else i_replace  # Windows : replace durable
            assert demarrage and demarrage[0] > durable, (
                f"l'étape {suivante!r} démarre avant que le record de "
                f"{brique_de[enr.step_id]!r} soit durable"
            )


# --------------------------------------------------------------------------
# F5 · une coupure après chaque appel de la séquence
# --------------------------------------------------------------------------


def test_f5_panne__apres_chaque_appel_aucun_record_ne_pointe_un_blob_perdu(
    tmp_path: Path,
) -> None:
    """F5, critère de fin (§ 2.2, § 5) : on coupe le processus **après chacun** des
    ``n`` appels de la séquence, puis on perd tout ce qui n'était pas durable.
    Dans chaque état, (1) aucun record ne pointe un blob absent ou partiel (le
    SHA-256 de chaque artefact référencé se retrouve sur un fichier du cache) ;
    (2) la reprise aboutit au même score que le run sans panne ; (3) une étape
    dont le record a survécu n'est pas réexécutée."""
    documents = ("d1", "d2")
    cache = tmp_path / "ref" / "cache"
    cache.mkdir(parents=True)
    reference = Disque(cache)
    run_spec, a, b = _deux_etapes(tmp_path / "ref", reference, documents)
    with pytest.MonkeyPatch.context() as patch:
        reference.installer(patch)
        attendu = lancer(run_spec, [a, b], cache=cache)
    n = reference.compter()
    assert {e[0] for e in reference.journal} >= SEQUENCE_P14, (
        f"appels observés sous le cache : {sorted({e[0] for e in reference.journal})}"
        " : la séquence P14 manque"
    )
    score = per_document(attendu, "p", "d1", view="v").value
    problemes: list[str] = []
    for coupure in range(1, n + 1):
        racine = tmp_path / f"panne-{coupure}"
        dossier_cache = racine / "cache"
        dossier_cache.mkdir(parents=True)
        disque = Disque(dossier_cache, apres=coupure)
        run_spec, a, b = _deux_etapes(racine, disque, documents)
        with pytest.MonkeyPatch.context() as patch:
            disque.installer(patch)
            with pytest.raises(Panne):
                lancer(run_spec, [a, b], cache=dossier_cache)
        disque.perdre_le_non_durable()
        perdus = blobs_manquants(dossier_cache)
        if perdus:
            problemes.append(f"coupure {coupure}/{n} : record vers blob perdu {perdus}")
            continue
        # Un record « a survécu » s'il est au bout d'un os.replace : un fichier
        # temporaire durable mais jamais renommé n'est pas un record.
        poses = {e[2] for e in disque.journal if e[0] == "replace"}
        survivants = {
            (doc, e.step_id)
            for e in enregistrements(dossier_cache, exiger=False)
            if e.issue in ("ok", "truncated") and e.fichier.resolve() in poses
            for doc in e.documents
        }
        sans_panne = Disque(dossier_cache)
        run_spec, a2, b2 = _deux_etapes(racine, sans_panne, documents)
        reprise = lancer(run_spec, [a2, b2], cache=dossier_cache, mode="resume")
        if per_document(reprise, "p", "d1", view="v").value != score:
            problemes.append(f"coupure {coupure}/{n} : la reprise change le score")
        for (doc, etape_id), brique in (
            *(((d, "a"), a2) for d in documents),
            *(((d, "b"), b2) for d in documents),
        ):
            if (doc, etape_id) in survivants and doc in brique.documents:
                problemes.append(
                    f"coupure {coupure}/{n} : ({doc}, {etape_id}) durable puis "
                    "réexécutée"
                )
    assert not problemes, "\n".join(problemes)


# --------------------------------------------------------------------------
# F5 · annulation : la file est arrêtée, l'amont payé est conservé
# --------------------------------------------------------------------------


FACTURE_ANNULEE = ResourceUsage(tokens_in=42)


def _annule_apres_facture(appel: Appel) -> None:
    """Annule le run au milieu de ``b`` sur ``d1``, après qu'elle a fait
    facturer 42 jetons (la facture voyage sur l'exception : ``billed``)."""
    if appel.document_id == "d1":
        appel.control.trigger_cancel()
        erreur = RunCancelledError("annulé en cours d'étape")
        erreur.billed = FACTURE_ANNULEE  # type: ignore[attr-defined]
        raise erreur


def _briques_annulables() -> tuple[Brique, Brique]:
    a = Brique("ce_a", lambda ap: f"A-{ap.document_id}")
    b = Brique(
        "ce_b",
        lambda ap: GT,
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
        avant=_annule_apres_facture,
    )
    return a, b


def test_f5_annulation__la_file_est_arretee_et_l_etape_interrompue_est_durable(
    tmp_path: Path,
) -> None:
    """F5, F2, § 1.3 (précisions de la tranche 2) : ``b`` est interrompue sur
    ``d1`` après avoir fait facturer 42 jetons. (1) La file est arrêtée : ni
    ``d2`` ni ``d3`` ne démarrent, et elles n'ont aucun record ; (2) ``a`` de
    ``d1`` est enregistrée ; (3) ``b`` laisse un record ``failed`` de motif
    ``step_cancelled`` qui garde la facture ; (4) tout cela **survit à la perte
    du non-durable** ; (5) la reprise ne réexécute pas ``a``."""
    a, b = _briques_annulables()
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {d: GT for d in ("d1", "d2", "d3")}),
        [pipeline("p", etape("a", a), etape("b", b))],
        [],
    )
    cache = tmp_path / "cache"
    cache.mkdir()
    disque = Disque(cache)
    with pytest.MonkeyPatch.context() as patch:
        disque.installer(patch)
        with pytest.raises(RunCancelledError):
            lancer(run_spec, [a, b], cache=cache, control=RunControl())
    assert a.documents == ["d1"] and b.documents == ["d1"], (
        f"la file n'est pas arrêtée : a={a.documents}, b={b.documents}"
    )
    disque.perdre_le_non_durable()
    try:
        records = enregistrements(cache)
    except ContratNonImplemente as erreur:
        raise AssertionError(
            "ni `a` (exécutée et payée) ni `b` (interrompue) ne sont durables : "
            f"{erreur}"
        ) from erreur
    assert sorted((e.step_id, e.issue) for e in records) == [
        ("a", "ok"),
        ("b", "failed"),
    ], "un record par étape de d1, aucun pour d2 et d3"
    interrompue = next(e for e in records if e.step_id == "b")
    assert interrompue.brut["reason"] == "step_cancelled"
    assert interrompue.brut["usage"]["tokens_in"] == 42
    assert blobs_manquants(cache) == []
    a2, b2 = _briques_annulables()
    b2.avant = None
    lancer(run_spec, [a2, b2], cache=cache, mode="resume")
    assert a2.documents.count("d1") == 0, "l'amont payé de d1 est repayé à la reprise"
    assert b2.documents.count("d1") == 1, "le record failed de b doit être retenté"
    assert sorted(a2.documents) == ["d2", "d3"]


def test_f5_annulation__l_etape_interrompue_et_son_aval_se_relisent(
    tmp_path: Path,
) -> None:
    """§ 2.1 b, précisions : sur l'archive d'un run annulé, ``rescore`` dit
    ``step_cancelled`` pour la vue qui cible l'étape interrompue (``b``),
    ``step_not_reached`` pour celle de l'étape en aval (``c``), et note l'amont
    (``a``) sur sa sortie."""
    a, b = _briques_annulables()
    c = Brique(
        "ce_c", lambda ap: GT, in_type=T.CORRECTED_TEXT, out_type=T.CORRECTED_TEXT
    )
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    run_spec = spec(
        corpus(dossier, {"d1": GT}),
        [pipeline("p", etape("a", a), etape("b", b), etape("c", c))],
        [
            text_view("va", candidates=(T.RAW_TEXT,), target_step="a"),
            text_view("vb", candidates=(T.CORRECTED_TEXT,), target_step="b"),
            text_view("vc", candidates=(T.CORRECTED_TEXT,), target_step="c"),
        ],
    )
    cache = tmp_path / "cache"
    with pytest.raises(RunCancelledError):
        lancer(run_spec, [a, b, c], cache=cache, control=RunControl())
    muets = [Brique(n, lambda _ap: GT) for n in ("ce_a", "ce_b", "ce_c")]
    relu = lancer(run_spec, muets, cache=cache, mode="rescore")
    disponibilites = {
        vue: axes(per_document(relu, "p", "d1", view=vue))[1]
        for vue in ("va", "vb", "vc")
    }
    assert disponibilites == {
        "va": "available",
        "vb": "step_cancelled",
        "vc": "step_not_reached",
    }
    assert [len(m.appels) for m in muets] == [0, 0, 0]
