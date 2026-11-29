"""Tranche 2 · la contre-expertise (29/11) : records par pipeline, SIGINT,
correcteur déclaré, modèle servi d'une étape en échec, ``produced_in`` affiché,
fichiers de contrôle du cache, ``DocumentUsage.steps`` obligatoire.

Spécification : ``CONTRATS.md``, bloc « Après la contre-expertise de la tranche 2
(29/11) » (§ 2.2) et ses précisions antérieures. Contre-exemples de la revue :
``c3_partage``/``c3b_partage_parallele`` (B3), ``c5_sigint`` (D6), ``c6_base``
(D4), ``c7_servi_echec`` (D8), ``c2_concurrence`` (D7), ``c5_annulation``
(``produced_in`` affiché), D9 (temporaires) et D10 (``DocumentUsage.steps``).

Chaque test affirme l'attendu du contrat sur un cas minimal ; l'oracle est
indépendant du produit : empreintes ``hashlib`` des fichiers du disque, texte
visible du rapport, horodatages d'un journal écrit par les briques elles-mêmes.
"""

from __future__ import annotations

import builtins
import io
import itertools
import json
import os
import re
import signal
import subprocess
import sys
import textwrap
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from cinoc.app import run
from cinoc.app.resume import ResumeStore
from cinoc.domain.errors import CinocError
from cinoc.domain.layout import CanonicalLayout, LayoutPage, Line, Region
from cinoc.domain.pipeline import PipelineStep
from cinoc.domain.usage import ResourceUsage
from cinoc.evaluation.analysis import CorrectionPayload
from cinoc.evaluation.result import DocumentUsage, RunResult
from cinoc.reports import default_report_renderer
from tests.adversarial.applicabilite_echecs._kit import (
    corpus,
    per_document,
    spec,
    text_view,
)
from tests.adversarial.applicabilite_echecs._kit_revue import texte_visible
from tests.adversarial.etape._etape import (
    Brique,
    T,
    avec_kwargs,
    avec_run_id,
    echoue,
    empreintes,
    enregistrements,
    etape,
    fichiers,
    lancer,
    pipeline,
    registre,
    sha,
    texte,
)

pytestmark = pytest.mark.tranche("2")

RACINE = Path(__file__).resolve().parents[3]


def _corpus(tmp_path: Path, references: dict[str, str]) -> Any:
    dossier = tmp_path / "corpus"
    dossier.mkdir(exist_ok=True)
    return corpus(dossier, references)


def _rescore(run_spec: Any, briques: list[Brique], cache: Path) -> RunResult:
    """Relit l'archive sans rien exécuter : ``briques`` sont des pièges (elles
    échouent si on les exécute). Un record absent est dit comme tel."""
    try:
        return lancer(run_spec, briques, cache=cache, mode="rescore")
    except CinocError as erreur:
        pytest.fail(
            f"rescore de l'archive : {type(erreur).__name__}({erreur}) — "
            "l'archive ne contient pas ce que chaque pipeline a noté (B3)"
        )


def _pieges(*vraies: Brique) -> list[Brique]:
    """Des briques de mêmes noms, versions et types, qui échouent si on les exécute."""
    return [
        Brique(
            b.name,
            lambda _appel: 1 / 0,
            in_type=b.in_type,
            out_type=b.out_type,
            version=b.version,
        )
        for b in vraies
    ]


# --------------------------------------------------------------------------
# B3 · un record par pipeline ; les blobs, eux, restent mutualisés
# --------------------------------------------------------------------------


def _vlm_non_deterministe() -> Brique:
    """Un moteur dont chaque appel rend un texte différent (le 1er « le chat »)."""
    compteur = itertools.count()
    return Brique("ce_vlm", lambda _a: ["le chat", "le chien"][next(compteur) % 2])


def test_b3_cle__le_nom_du_pipeline_entre_dans_la_cle(tmp_path: Path) -> None:
    """B3 (« ``lookup_key`` inclut le **nom du pipeline** ») : deux pipelines de
    même étape, même document, mêmes entrées ont deux records aux clés
    différentes ; et la même étape lancée seule sous deux noms de pipeline donne
    deux clés différentes (le nom est bien l'élément qui change la clé)."""
    vlm = Brique("ce_vlm", texte("le chat"))
    c = _corpus(tmp_path, {"d1": "le chat"})
    cache = tmp_path / "cache"
    deux = spec(
        c,
        [pipeline("P1", etape("lire", vlm)), pipeline("P2", etape("lire", vlm))],
        [text_view("v")],
    )
    lancer(deux, [vlm], cache=cache)
    cles = sorted(e.cle for e in enregistrements(cache))
    assert len(cles) == 2 and cles[0] != cles[1], (
        f"{len(cles)} record(s) pour deux pipelines de même étape, clés {cles} : "
        "les deux pipelines se partagent un record (B3 : le nom du pipeline "
        "doit entrer dans la clé)"
    )
    seules: dict[str, str] = {}
    for nom in ("P1", "P2"):
        dossier_cache = tmp_path / f"cache_{nom}"
        lancer(
            spec(c, [pipeline(nom, etape("lire", vlm))], [text_view("v")]),
            [vlm],
            cache=dossier_cache,
        )
        (enr,) = enregistrements(dossier_cache)
        seules[nom] = enr.cle
    assert seules["P1"] != seules["P2"], (
        "la même étape sous deux noms de pipeline a la même lookup_key "
        f"({seules['P1'][:12]}…) : le nom du pipeline n'entre pas dans la clé"
    )


def test_b3_fresh__chaque_pipeline_retrouve_ce_qu_il_a_note(tmp_path: Path) -> None:
    """B3 (``c3_partage`` a, mode des jobs web) : un moteur non déterministe
    partagé par deux pipelines, run ``fresh`` — l'archive garde ce que chacun a
    noté, et ``rescore`` redonne **exactement** les valeurs du run."""
    vlm = _vlm_non_deterministe()
    c = _corpus(tmp_path, {"d1": "le chat"})
    run_spec = spec(
        c,
        [pipeline("A", etape("lire", vlm)), pipeline("B", etape("lire", vlm))],
        [text_view("v")],
    )
    cache = tmp_path / "cache"
    r1 = lancer(run_spec, [vlm], cache=cache, mode="fresh")
    notes = {p: per_document(r1, p, "d1", view="v").value for p in "AB"}
    assert notes["A"] != notes["B"], f"précondition : deux lectures distinctes {notes}"
    # Oracle indépendant : les deux textes lus sont des fichiers de l'archive.
    presents = empreintes(cache)
    for lu in ("le chat", "le chien"):
        assert sha(lu.encode()) in presents, (
            f"le texte {lu!r} lu par un pipeline n'est dans aucun fichier de "
            "l'archive : le second pipeline a écrasé le record du premier"
        )
    r2 = _rescore(run_spec, _pieges(vlm), cache)
    relus = {p: per_document(r2, p, "d1", view="v").value for p in "AB"}
    assert relus == notes, (
        f"rescore ≠ run : noté {notes}, relu {relus} (écart muet : un pipeline "
        "est noté sur la lecture de l'autre)"
    )


def test_b3_resume__aval_different__l_archive_d_un_run_complet_se_relit(
    tmp_path: Path,
) -> None:
    """B3 (``c3_partage`` a') : deux pipelines qui partagent l'étape ``lire`` puis
    divergent (correcteurs différents) — l'archive d'un run ``fresh`` complet se
    relit en ``rescore`` sans qu'un record manque."""
    vlm = _vlm_non_deterministe()
    maj = Brique(
        "ce_maj",
        lambda a: a.entree(T.RAW_TEXT).decode().upper(),
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
    )
    envers = Brique(
        "ce_envers",
        lambda a: a.entree(T.RAW_TEXT).decode()[::-1],
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
    )
    run_spec = spec(
        _corpus(tmp_path, {"d1": "le chat"}),
        [
            pipeline("A", etape("lire", vlm), etape("corr", maj)),
            pipeline("B", etape("lire", vlm), etape("corr", envers)),
        ],
        [text_view("v", candidates=(T.CORRECTED_TEXT,))],
    )
    cache = tmp_path / "cache"
    r1 = lancer(run_spec, [vlm, maj, envers], cache=cache, mode="fresh")
    r2 = _rescore(run_spec, _pieges(vlm, maj, envers), cache)
    for p in "AB":
        assert (
            per_document(r2, p, "d1", view="v").value
            == per_document(r1, p, "d1", view="v").value
        ), f"pipeline {p} : rescore ≠ run"


def test_b3_resume_2_workers__l_archive_contient_ce_que_chaque_pipeline_a_note(
    tmp_path: Path,
) -> None:
    """B3 (``c3b_partage_parallele``) : ``resume`` à cache vide, deux workers, les
    deux pipelines dans l'étape partagée **en même temps** — chacun écrit son
    record ; ``rescore`` redonne les valeurs du run pour les deux."""
    compteur = itertools.count()
    barriere = threading.Barrier(2, timeout=10)

    def lire(_appel: Any) -> str:
        i = next(compteur)
        try:
            barriere.wait()  # les deux pipelines sont dans l'étape ensemble
        except threading.BrokenBarrierError:
            pass
        return ["le chat", "le chien"][i % 2]

    vlm = Brique("ce_vlm", lire)
    run_spec = spec(
        _corpus(tmp_path, {"d1": "le chat"}),
        [pipeline("A", etape("lire", vlm)), pipeline("B", etape("lire", vlm))],
        [text_view("v")],
    )
    cache = tmp_path / "cache"
    r1 = run(
        run_spec,
        registry=registre(vlm),
        code_version="ce",
        resume_store=ResumeStore(cache),
        mode="resume",
        max_workers=2,
    )
    notes = {p: per_document(r1, p, "d1", view="v").value for p in "AB"}
    assert notes["A"] != notes["B"], f"précondition : deux lectures distinctes {notes}"
    assert len(enregistrements(cache)) == 2, (
        f"{len(enregistrements(cache))} record(s) pour deux pipelines qui ont "
        "chacun exécuté l'étape : le dernier écrivain a écrasé l'autre"
    )
    r2 = _rescore(run_spec, _pieges(vlm), cache)
    relus = {p: per_document(r2, p, "d1", view="v").value for p in "AB"}
    assert relus == notes, f"rescore ≠ run : noté {notes}, relu {relus}"


def test_b3_blobs__un_meme_contenu_n_a_qu_un_blob(tmp_path: Path) -> None:
    """B3 / § 2.3 b (« les blobs restent mutualisés par contenu ; les records,
    jamais ») : deux pipelines qui écrivent le même texte ont **deux** records et
    **un seul** fichier de ce contenu dans l'archive."""
    vlm = Brique("ce_vlm", texte("le chat"))
    run_spec = spec(
        _corpus(tmp_path, {"d1": "le chat"}),
        [pipeline("A", etape("lire", vlm)), pipeline("B", etape("lire", vlm))],
        [text_view("v")],
    )
    cache = tmp_path / "cache"
    lancer(run_spec, [vlm], cache=cache)
    assert len(enregistrements(cache)) == 2, (
        f"{len(enregistrements(cache))} record(s) pour deux pipelines : un "
        "record par pipeline attendu"
    )
    copies = empreintes(cache).get(sha(b"le chat"), [])
    assert len(copies) == 1, (
        f"{len(copies)} fichier(s) de contenu identique « le chat » dans "
        f"l'archive ({[str(c.relative_to(cache)) for c in copies]}) : un seul "
        "blob par contenu"
    )


def test_b3_brique__un_module_qui_lit_pipeline_name_produit_sa_propre_sortie(
    tmp_path: Path,
) -> None:
    """B3 (« une brique reçoit ``RunContext.pipeline_name``, c'est une entrée de
    l'étape ») : une brique dont la sortie dépend du nom du pipeline produit pour
    P2 « lu par P2 », jamais la sortie de P1 relue du cache — au premier run, et
    à la relecture ``resume`` (qui ne ré-exécute rien)."""
    nommeur = Brique("ce_nom", lambda a: f"lu par {a.pipeline}")
    run_spec = spec(
        _corpus(tmp_path, {"d1": "lu par P2"}),
        [
            pipeline("P1", etape("lire", nommeur)),
            pipeline("P2", etape("lire", nommeur)),
        ],
        [text_view("v")],
    )
    cache = tmp_path / "cache"
    for passage in ("premier run", "relecture"):
        resultat = lancer(run_spec, [nommeur], cache=cache, mode="resume")
        # CER de P1 : « lu par P1 » contre « lu par P2 » = 1 substitution sur 9.
        assert per_document(resultat, "P2", "d1", view="v").value == 0.0, (
            f"{passage} : P2 n'est pas noté sur « lu par P2 » (CER "
            f"{per_document(resultat, 'P2', 'd1', view='v').value})"
        )
        assert per_document(resultat, "P1", "d1", view="v").value == pytest.approx(
            1 / 9
        ), f"{passage} : P1 n'est pas noté sur « lu par P1 »"
        assert sorted(a.pipeline for a in nommeur.appels) == ["P1", "P2"], (
            f"{passage} : la brique a vu les pipelines "
            f"{[a.pipeline for a in nommeur.appels]} (une exécution par pipeline "
            "attendue, puis aucune à la relecture)"
        )
    lus = {
        Path(p).read_bytes()
        for liste in empreintes(cache).values()
        for p in liste
        if p.suffix == ".txt"
    }
    assert lus == {b"lu par P1", b"lu par P2"}, f"blobs texte de l'archive : {lus}"


# --------------------------------------------------------------------------
# D6 · SIGINT : le RunControl est déclenché, aucune étape ne démarre après
# --------------------------------------------------------------------------

#: Enfant du test D6 : ``cinoc run`` (la CLI, donc ce que fait un Ctrl-C réel) sur
#: six documents × trois étapes de 0,5 s, trois workers. Chaque brique journalise
#: ``BEGIN`` (une fois l'étape démarrée : après le sondage d'annulation) et ``END``
#: (la sortie est produite), avec l'heure murale.
_ENFANT_SIGINT = textwrap.dedent(
    """
    import os, sys, time
    from pathlib import Path

    journal, base = Path(sys.argv[1]), Path(sys.argv[2])

    def note(ligne):
        fd = os.open(journal, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        os.write(fd, f"{ligne} {time.time():.4f}\\n".encode())
        os.close(fd)

    from cinoc.app.modules import discovery
    from cinoc.interfaces import cli
    from tests.adversarial.applicabilite_echecs._kit import (
        _EntryPoint, corpus, spec, text_view)
    from tests.adversarial.etape._etape import Brique, T, etape, pipeline

    def brique(nom, entree, sortie):
        def contenu(appel):
            time.sleep(0.5)
            note(f"END {appel.brique} {appel.document_id}")
            return "le chat"
        return Brique(nom, contenu, in_type=entree, out_type=sortie,
            avant=lambda appel: note(f"BEGIN {appel.brique} {appel.document_id}"))

    a = brique("ce_a", T.IMAGE, T.RAW_TEXT)
    b = brique("ce_b", T.RAW_TEXT, T.CORRECTED_TEXT)
    c = brique("ce_c", T.CORRECTED_TEXT, T.CORRECTED_TEXT)
    base.mkdir(parents=True, exist_ok=True)
    run_spec = spec(
        corpus(base, {f"d{i}": "le chat" for i in range(6)}),
        [pipeline("P", etape("a", a), etape("b", b), etape("c", c))],
        [text_view("v", candidates=(T.CORRECTED_TEXT,))],
    )
    config = base / "spec.yaml"
    config.write_text(run_spec.model_dump_json(), encoding="utf-8")
    points = [_EntryPoint(name=x.name, target=(lambda _k, x=x: x)) for x in (a, b, c)]
    reel = discovery.discover_plugins
    cli.discover_plugins = lambda registry, *, enabled: reel(
        registry, enabled=enabled, entry_points_loader=lambda: points)
    note("PRET")
    sys.exit(cli.main(["run", str(config), "-o", str(base / "r.html"),
        "--resume-dir", str(base / "cache"), "--workers", "3"]))
    """
)


def _lignes(journal: Path) -> list[list[str]]:
    if not journal.exists():
        return []
    return [ligne.split() for ligne in journal.read_text().splitlines() if ligne]


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="banc POSIX : send_signal(SIGINT) vers un sous-processus",
)
def test_d6_sigint__aucune_etape_ne_demarre_apres_le_signal(tmp_path: Path) -> None:
    """D6 (« un Ctrl-C déclenche le ``RunControl`` : aucune unité en vol ne démarre
    d'étape après le signal ; l'étape en cours finit ou est interrompue comme une
    annulation — record ``step_cancelled`` durable ») : un vrai ``SIGINT`` envoyé
    à ``cinoc run`` dès qu'une étape ``b`` a démarré (trois unités en vol, chacune
    avec une étape ``c`` à venir)."""
    script = tmp_path / "enfant.py"
    script.write_text(_ENFANT_SIGINT, encoding="utf-8")
    journal = tmp_path / "journal.txt"
    base = tmp_path / "travail"
    processus = subprocess.Popen(
        [sys.executable, str(script), str(journal), str(base)],
        cwd=RACINE,
        env={**os.environ, "PYTHONPATH": str(RACINE)},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        debut = time.time()
        while time.time() - debut < 90:
            if any(ligne[:2] == ["BEGIN", "ce_b"] for ligne in _lignes(journal)):
                break
            if processus.poll() is not None:
                pytest.fail(
                    "le processus s'est arrêté avant la 2e étape : "
                    f"{processus.communicate()[1][-600:]}"
                )
            time.sleep(0.02)
        else:
            pytest.fail("aucune étape b n'a démarré en 90 s")
        signal_a = time.time()
        processus.send_signal(signal.SIGINT)
        try:
            _, erreur = processus.communicate(timeout=90)
        except subprocess.TimeoutExpired:
            processus.kill()
            pytest.fail("cinoc run ne s'est pas arrêté 90 s après le SIGINT")
    finally:
        if processus.poll() is None:
            processus.kill()
    lignes = _lignes(journal)
    apres = [
        f"{ligne[1]}:{ligne[2]}"
        for ligne in lignes
        if ligne[0] == "BEGIN" and float(ligne[-1]) > signal_a + 0.1
    ]
    assert not apres, (
        f"des étapes ont démarré après le SIGINT : {apres} — le signal ne "
        "déclenche pas le RunControl (la file n'est pas arrêtée, les unités en "
        f"vol continuent leurs étapes aval). Fin de stderr : {erreur[-200:]!r}"
    )
    # Ce qui a démarré est durable : sorties produites -> record ok ; sinon
    # record failed/step_cancelled. Rien n'a une autre issue.
    records = enregistrements(base / "cache", exiger=False)
    produits = sum(1 for ligne in lignes if ligne[0] == "END")
    ok = sum(1 for r in records if r.issue == "ok")
    assert ok >= produits, (
        f"{produits} étape(s) ont produit leur sortie, {ok} record(s) ok durables : "
        "une étape payée n'est pas archivée"
    )
    autres = [
        (r.step_id, r.issue, r.brut.get("reason"))
        for r in records
        if r.issue != "ok"
        and not (r.issue == "failed" and r.brut.get("reason") == "step_cancelled")
    ]
    assert not autres, f"records d'une autre issue que ok / step_cancelled : {autres}"


# --------------------------------------------------------------------------
# D4 · le bilan de correction : correcteur = déclare CORRECTED_TEXT ou DECISIONS
# --------------------------------------------------------------------------

_MISE_EN_PAGE = CanonicalLayout(
    pages=(
        LayoutPage(
            regions=(Region(id="r1", lines=(Line(id="l1", text="le chat noir"),)),),
            reading_order=("r1",),
        ),
    )
).model_dump_json()

_DECISIONS = json.dumps(
    {
        "document_id": "d1",
        "lines": [
            {
                "document_id": "d1",
                "page_id": "P1",
                "line_id": "l1",
                "status": "corrected",
                "line_class": "corrected",
                "source_text": "le chat noir",
                "final_text": "le chat noir",
                "proposed_text": "le chat noir",
                "reason_code": None,
                "reason_detail": None,
            }
        ],
    }
)


def _run_de_mise_en_page(tmp_path: Path, aval: PipelineStep, briques: list[Brique]):  # type: ignore[no-untyped-def]
    """``segmentation (IMAGE → LAYOUT)`` puis ``aval`` (entrée LAYOUT, sortie texte)."""
    seg = Brique("ce_seg", texte(_MISE_EN_PAGE), out_type=T.LAYOUT)
    run_spec = spec(
        _corpus(tmp_path, {"d1": "le chat noir"}),
        [pipeline("P", etape("seg", seg, kind="segmentation"), aval)],
        [text_view("v", candidates=(T.RAW_TEXT, T.CORRECTED_TEXT))],
        analyses="toutes",
    )
    return lancer(run_spec, [seg, *briques])


def _bilans(resultat: RunResult) -> list[Any]:
    return [
        a.payload for a in resultat.analyses if isinstance(a.payload, CorrectionPayload)
    ]


def test_d4_projection__layout_to_text_ne_recoit_pas_de_bilan_de_correction(
    tmp_path: Path,
) -> None:
    """D4 (« une projection (``LAYOUT → RAW_TEXT``) n'est pas un correcteur ») : la
    vue qui note la projection ``layout_to_text`` n'a pas de bilan de correction
    (aucun correcteur n'a été exécuté)."""
    projection = PipelineStep(
        id="texte",
        kind="projection",
        adapter_name="layout_to_text:proj",
        input_types=(T.LAYOUT,),
        output_types=(T.RAW_TEXT,),
    )
    seg = Brique("ce_seg", texte(_MISE_EN_PAGE), out_type=T.LAYOUT)
    run_spec = avec_kwargs(
        spec(
            _corpus(tmp_path, {"d1": "le chat noir"}),
            [pipeline("P", etape("seg", seg, kind="segmentation"), projection)],
            [text_view("v")],
            analyses="toutes",
        ),
        "layout_to_text:proj",
        label="proj",
    )
    bilans = _bilans(lancer(run_spec, [seg]))
    assert not bilans, (
        f"{len(bilans)} bilan(s) de correction pour une projection LAYOUT → "
        "RAW_TEXT : l'étape n'est pas un correcteur (elle ne déclare ni "
        "CORRECTED_TEXT ni DECISIONS)"
    )


def test_d4_correcteur__une_etape_qui_declare_corrected_text_recoit_un_bilan(
    tmp_path: Path,
) -> None:
    """D4 : même entrée (LAYOUT) et même texte de sortie que la projection, mais
    l'étape **déclare** ``CORRECTED_TEXT`` : elle est un correcteur, la vue qui la
    note reçoit un bilan de correction."""
    correcteur = Brique(
        "ce_lcorr",
        texte("le chat noir"),
        in_type=T.LAYOUT,
        out_type=T.CORRECTED_TEXT,
    )
    resultat = _run_de_mise_en_page(
        tmp_path, etape("corr", correcteur, kind="correction"), [correcteur]
    )
    assert len(_bilans(resultat)) == 1, (
        f"{len(_bilans(resultat))} bilan(s) de correction pour une étape qui "
        "déclare CORRECTED_TEXT (1 attendu)"
    )


def test_d4_correcteur__une_etape_qui_declare_decisions_recoit_un_bilan(
    tmp_path: Path,
) -> None:
    """D4 : l'étape déclare ``DECISIONS`` (et un texte ``RAW_TEXT``) : correcteur,
    donc un bilan."""
    correcteur = Brique(
        "ce_ldec",
        texte("le chat noir"),
        in_type=T.LAYOUT,
        out_type=T.RAW_TEXT,
        extras={T.DECISIONS: lambda _a: _DECISIONS},
    )
    resultat = _run_de_mise_en_page(
        tmp_path, etape("corr", correcteur, kind="correction"), [correcteur]
    )
    assert len(_bilans(resultat)) == 1, (
        f"{len(_bilans(resultat))} bilan(s) de correction pour une étape qui "
        "déclare DECISIONS (1 attendu)"
    )


# --------------------------------------------------------------------------
# D8 · modèle servi d'une étape en échec
# --------------------------------------------------------------------------


def _record_en_echec(tmp_path: Path, brique: Brique) -> tuple[Any, Any]:
    """``(record sur disque, ligne d'étape du RunResult)`` de l'étape ``s``."""
    cache = tmp_path / "cache"
    resultat = lancer(
        spec(
            _corpus(tmp_path, {"d1": "x"}),
            [pipeline("P", etape("s", brique))],
            [text_view("v")],
        ),
        [brique],
        cache=cache,
    )
    (enr,) = enregistrements(cache)
    return enr, resultat.usage[0].steps[0]


def test_d8_etape_distante__facture_puis_echoue__modele_servi_inconnu(
    tmp_path: Path,
) -> None:
    """D8 (« à défaut, ``None`` (« inconnu ») si l'étape a facturé — un appel
    distant a eu lieu ») : une étape qui a fait facturer des jetons puis échoue
    sans dire son modèle est publiée « inconnu » (``None``), pas « moteur local »
    (``()``) — dans le record du disque comme dans la ligne d'étape du résultat."""
    distante = Brique(
        "ce_llm",
        echoue(
            "refus du fournisseur", billed=ResourceUsage(tokens_in=10, tokens_out=3)
        ),
    )
    enr, ligne = _record_en_echec(tmp_path, distante)
    assert enr.issue == "failed" and ligne.outcome == "failed"
    assert ligne.usage.tokens_in == 10, "précondition : la facture est conservée"
    assert enr.brut["served_models"] is None, (
        f"record : served_models = {enr.brut['served_models']!r} pour une étape "
        "distante qui a facturé puis échoué (None = inconnu attendu)"
    )
    assert ligne.served_models is None, (
        f"ligne d'étape : served_models = {ligne.served_models!r} (None attendu)"
    )


def test_d8_etape_locale__echoue_sans_rien_facturer__aucun_modele_servi(
    tmp_path: Path,
) -> None:
    """D8 (« ``()`` sinon ») : une étape locale en échec, qui n'a rien fait
    facturer, a ``served_models == ()`` — aucun modèle n'a été appelé."""
    locale = Brique("ce_loc", echoue("panne locale"))
    enr, ligne = _record_en_echec(tmp_path, locale)
    assert enr.issue == "failed"
    assert enr.brut["served_models"] == [], (
        f"record : served_models = {enr.brut['served_models']!r} (() attendu)"
    )
    assert ligne.served_models == (), (
        f"ligne d'étape : served_models = {ligne.served_models!r} (() attendu)"
    )


# --------------------------------------------------------------------------
# « Publié veut dire affiché » : produced_in d'une étape relue
# --------------------------------------------------------------------------


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_produced_in__le_rapport_dit_run_et_repetition_de_l_etape_relue(
    tmp_path: Path, lang: str
) -> None:
    """« Publié veut dire affiché » (précisions de la tranche 2, contre-expertise) :
    le rapport dit, pour une étape **relue**, le run et la répétition qui l'ont
    produite. Run d'origine ``run-origine-77`` (répétition 7), puis un second run
    ``run-relecture-88`` (même répétition 7, mode ``resume``) qui relit tout : le
    texte visible du rapport du second nomme le run d'origine, et la répétition 7
    figure à côté (les libellés ne sont pas fixés par le contrat)."""
    vlm = Brique("ce_vlm", texte("le chat"))
    run_spec = spec(
        _corpus(tmp_path, {"d1": "le chat"}),
        [pipeline("P", etape("lire", vlm))],
        [text_view("v")],
    )
    cache = tmp_path / "cache"
    lancer(
        avec_run_id(run_spec, "run-origine-77"),
        [vlm],
        cache=cache,
        mode="fresh",
        repetition_id=7,
    )
    relu = lancer(
        avec_run_id(run_spec, "run-relecture-88"),
        [vlm],
        cache=cache,
        mode="resume",
        repetition_id=7,
    )
    (ligne,) = relu.usage[0].steps
    assert ligne.reread and tuple(ligne.produced_in) == ("run-origine-77", 7), (
        f"précondition : l'étape est relue de ('run-origine-77', 7), pas "
        f"({ligne.reread}, {ligne.produced_in})"
    )
    visible = texte_visible(default_report_renderer().render(relu, lang=lang))
    place = visible.find("run-origine-77")
    assert place >= 0, (
        "le rapport ne nomme pas le run qui a produit l'étape relue "
        "(« run-origine-77 » absent du texte visible) : produced_in est publié, "
        "pas affiché"
    )
    voisinage = visible[max(0, place - 80) : place + 100]
    assert re.search(r"(?<![\w.,-])7(?![\w.,-])", voisinage), (
        "le rapport nomme le run d'origine mais pas sa répétition (7) à côté : "
        f"« {voisinage} »"
    )


# --------------------------------------------------------------------------
# D7 · cache.json, seul témoin du format, écrit selon P14
# --------------------------------------------------------------------------


def _contenu(base: Path) -> dict[str, bytes]:
    return {
        str(f.relative_to(base)): f.read_bytes() for f in base.rglob("*") if f.is_file()
    }


@pytest.mark.parametrize(
    "fichier", ["binaries.json", "unite/index.json", "autre.txt"], ids=str
)
def test_d7_temoin__un_dossier_non_vide_sans_cache_json_est_refuse_sans_ecriture(
    tmp_path: Path, fichier: str
) -> None:
    """D7 et arbitrage du mainteneur (option 3, 29/11) : ``cache.json`` est le
    seul témoin du format, et un cache antérieur est **refusé**. Un dossier non
    vide sans ``cache.json`` (cache de format 3, archive historique, dossier
    étranger) est donc refusé par une erreur typée — qui ne prétend pas en
    reconnaître le format — et **rien** n'y est écrit : ouvrir une archive
    historique ne doit ni la modifier ni la relancer en silence.
    (Correction de l'architecte, 29/11 : la version précédente exigeait de
    l'ouvrir comme un cache neuf, ce qui contredisait l'option 3.)"""
    base = tmp_path / "cache"
    (base / fichier).parent.mkdir(parents=True, exist_ok=True)
    (base / fichier).write_text("{}", encoding="utf-8")
    avant = _contenu(base)
    with pytest.raises(CinocError) as refus:
        ResumeStore(base)
    message = str(refus.value)
    assert "cache.json" in message, f"le refus nomme le marqueur absent : {message}"
    assert "format 3" not in message, (
        f"un autre fichier que cache.json a servi à reconnaître un format : {message}"
    )
    assert _contenu(base) == avant, "le dossier refusé a été modifié"


def test_d7_temoin__un_dossier_vide_ou_seul_un_marqueur_en_cours_s_ouvre(
    tmp_path: Path,
) -> None:
    """D7 : un dossier vide s'ouvre et reçoit son marqueur ; un dossier qui ne
    contient que le temporaire d'un marqueur en cours d'écriture par un autre
    processus vivant (ce que voit le second de deux ouvertures concurrentes)
    s'ouvre aussi, sans retirer ce temporaire."""
    vide = tmp_path / "vide"
    vide.mkdir()
    ResumeStore(vide)
    marqueur = json.loads((vide / "cache.json").read_bytes())
    assert isinstance(marqueur.get("format"), int), f"marqueur posé : {marqueur}"

    en_cours = tmp_path / "en_cours"
    en_cours.mkdir()
    import socket

    vivant = (
        en_cours
        / f".cache.json.{socket.gethostname()}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    )
    vivant.write_bytes(b"{")
    ResumeStore(en_cours)
    assert vivant.exists(), "le temporaire d'un écrivain vivant a été retiré"


class _Espion:
    """Journal des écritures qui touchent ``cache.json`` et des ``fsync``."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.evenements: list[tuple[str, str]] = []

    def installer(self, monkeypatch: pytest.MonkeyPatch) -> None:
        reel_open, reel_io_open = builtins.open, io.open
        reel_os_open, reel_replace, reel_fsync = os.open, os.replace, os.fsync

        def vise(chemin: Any) -> bool:
            try:
                return Path(os.fspath(chemin)).name == "cache.json"
            except TypeError:
                return False

        def ouvrir(reel: Any) -> Any:
            def espion(fichier: Any, mode: str = "r", *a: Any, **k: Any) -> Any:
                if vise(fichier) and any(c in str(mode) for c in "wax+"):
                    self.evenements.append(("ecrit-directement", "cache.json"))
                return reel(fichier, mode, *a, **k)

            return espion

        def os_open(chemin: Any, flags: int, *a: Any, **k: Any) -> Any:
            if vise(chemin) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
                self.evenements.append(("ecrit-directement", "cache.json"))
            return reel_os_open(chemin, flags, *a, **k)

        def remplacer(src: Any, dst: Any, *a: Any, **k: Any) -> Any:
            if vise(dst):
                self.evenements.append(("replace", "cache.json"))
            return reel_replace(src, dst, *a, **k)

        def synchroniser(fd: int) -> Any:
            self.evenements.append(("fsync", ""))
            return reel_fsync(fd)

        monkeypatch.setattr(builtins, "open", ouvrir(reel_open))
        monkeypatch.setattr(io, "open", ouvrir(reel_io_open))
        monkeypatch.setattr(os, "open", os_open)
        monkeypatch.setattr(os, "replace", remplacer)
        monkeypatch.setattr(os, "fsync", synchroniser)


def test_d7_marqueur__cache_json_est_ecrit_selon_p14(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D7 / P14 (« ``cache.json`` est écrit selon P14 ») : le marqueur n'est jamais
    écrit sous son nom final (un lecteur concurrent le verrait partiel) ; il est
    écrit dans un fichier temporaire, ``fsync``, ``os.replace``, puis le dossier
    est ``fsync``é (sauf où l'OS ne le permet pas : Windows)."""
    base = tmp_path / "cache"
    espion = _Espion(base)
    espion.installer(monkeypatch)
    ResumeStore(base)
    monkeypatch.undo()
    evenements = espion.evenements
    assert ("ecrit-directement", "cache.json") not in evenements, (
        "cache.json est ouvert en écriture sous son nom final : un second "
        "processus peut le lire vide ou partiel (P14 : fichier temporaire, "
        "fsync, os.replace)"
    )
    assert ("replace", "cache.json") in evenements, (
        "cache.json n'est pas posé par os.replace d'un fichier temporaire"
    )
    avant = evenements[: evenements.index(("replace", "cache.json"))]
    assert ("fsync", "") in avant, "aucun fsync du fichier temporaire avant os.replace"
    if os.name != "nt":
        apres = evenements[evenements.index(("replace", "cache.json")) + 1 :]
        assert ("fsync", "") in apres, "le dossier n'est pas fsyncé après os.replace"
    assert json.loads((base / "cache.json").read_bytes())["format"] is not None


#: Enfant du test D7 : ouvre, à des instants alignés sur l'horloge murale, des
#: caches neufs (un par tour) — ce que font deux ``cinoc run --resume-dir`` lancés
#: ensemble — et rend les refus de format. (Il y écrivait aussi ``binaries.json``
#: par ``record_binaries`` ; tranche 3 : plus de fichier de binaires, le cache
#: n'est pas une archive.)
_ENFANT_CONCURRENCE = textwrap.dedent(
    """
    import json, os, sys, time
    from pathlib import Path
    from cinoc.app.resume import ResumeStore
    from cinoc.domain.errors import CinocError

    racine, nombre, tours = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
    prets = racine / "prets"
    prets.mkdir(exist_ok=True)
    (prets / str(os.getpid())).write_text("")
    while len(list(prets.iterdir())) < nombre:  # tous ont fini leurs imports
        time.sleep(0.01)
    depart = max(p.stat().st_mtime for p in prets.iterdir()) + 0.3
    refus = []
    for tour in range(tours):
        while time.time() < depart + tour * 0.03:
            pass
        try:
            ResumeStore(racine / f"cache{tour}")
        except CinocError as erreur:
            refus.append(f"{type(erreur).__name__}: {str(erreur)[-120:]}")
    print(json.dumps(refus))
    """
)


def test_d7_concurrence__des_ouvertures_simultanees_d_un_cache_neuf_ne_se_refusent_pas(
    tmp_path: Path,
) -> None:
    """D7 (``c2_concurrence``) : six processus ouvrent les mêmes caches neufs au
    même instant, cinquante fois — aucun ne reçoit de refus de format."""
    script = tmp_path / "enfant.py"
    script.write_text(_ENFANT_CONCURRENCE, encoding="utf-8")
    processus_nb, tours = 6, 50
    enfants = [
        subprocess.Popen(
            [sys.executable, str(script), str(tmp_path), str(processus_nb), str(tours)],
            cwd=RACINE,
            env={**os.environ, "PYTHONPATH": str(RACINE)},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(processus_nb)
    ]
    refus: list[str] = []
    for enfant in enfants:
        sortie, erreur = enfant.communicate(timeout=120)
        assert enfant.returncode == 0, f"enfant en erreur : {erreur[-400:]}"
        refus.extend(json.loads(sortie))
    assert not refus, (
        f"{len(refus)} refus sur {processus_nb * tours} ouvertures concurrentes "
        f"d'un cache neuf, p. ex. {refus[0]!r}"
    )


# --------------------------------------------------------------------------
# D9 · les temporaires d'une écriture interrompue sont retirés à l'ouverture
# --------------------------------------------------------------------------

#: Enfant du test D9 : deux documents en séquence ; au ``n``-ième ``os.replace`` dont
#: la destination est sous ``<dossier>`` (``blobs`` ou ``records``), le processus se
#: tue (SIGKILL) — après avoir noté le fichier temporaire que ce renommage allait
#: poser : l'écriture interrompue, telle qu'une panne la laisse.
_ENFANT_INTERROMPU = textwrap.dedent(
    """
    import os, sys
    from pathlib import Path

    racine, dossier, rang = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
    cache = racine / "cache"
    vus = [0]
    reel = os.replace

    def remplacer(src, dst, *a, **k):
        if Path(dst).parent.name == dossier:
            vus[0] += 1
            if vus[0] == rang:
                (racine / "temporaire.txt").write_text(str(src), encoding="utf-8")
                # Arrêt brutal portable (SIGKILL n'existe pas sous Windows) :
                # ni finally, ni atexit, comme une coupure de courant.
                os._exit(137)
        return reel(src, dst, *a, **k)

    os.replace = remplacer
    from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view
    from tests.adversarial.etape._etape import (
        Brique, etape, lancer, par_document, pipeline)

    vlm = Brique("ce_vlm", par_document({"d1": "premier texte", "d2": "second texte"}))
    (racine / "corpus").mkdir()
    run_spec = spec(
        corpus(racine / "corpus", {"d1": "premier texte", "d2": "second texte"}),
        [pipeline("P", etape("lire", vlm))],
        [text_view("v")],
    )
    lancer(run_spec, [vlm], cache=cache)
    """
)


@pytest.mark.parametrize("dossier", ["blobs", "records"])
def test_d9_temporaires__une_ecriture_interrompue_est_nettoyee_a_l_ouverture(
    tmp_path: Path, dossier: str
) -> None:
    """D9 (« les fichiers temporaires d'une écriture interrompue sont retirés à
    l'ouverture du cache (jamais référencés) ») : un run tué pendant l'écriture,
    du second document, d'un blob ou d'un record laisse un fichier temporaire ; à
    l'ouverture suivante du cache il a disparu, et le record valide du premier
    document est intact (mêmes octets, toujours relu)."""
    script = tmp_path / "enfant.py"
    script.write_text(_ENFANT_INTERROMPU, encoding="utf-8")
    racine = tmp_path / "travail"
    racine.mkdir()
    fini = subprocess.run(
        [sys.executable, str(script), str(racine), dossier, "2"],
        cwd=RACINE,
        env={**os.environ, "PYTHONPATH": str(RACINE)},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    note = racine / "temporaire.txt"
    assert note.exists(), (
        f"l'enfant n'a pas été interrompu pendant l'écriture d'un second fichier "
        f"de {dossier}/ (code {fini.returncode}) : {fini.stderr[-400:]}"
    )
    temporaire = Path(note.read_text(encoding="utf-8"))
    cache = racine / "cache"
    assert temporaire.is_file(), f"précondition : {temporaire} laissé par la panne"
    avant = {p: p.read_bytes() for p in fichiers(cache) if p != temporaire}
    valides = [e for e in enregistrements(cache) if e.documents == {"d1"}]
    assert len(valides) == 1, "précondition : le record valide de d1 est sur disque"
    if sys.platform == "win32":
        # Réponses du 29/11 : là où la vivacité d'un pid ne se vérifie pas
        # (Windows), un temporaire n'est jugé mort qu'au-delà de 24 heures. On le
        # vieillit donc ; le cas « jeune et gardé » est couvert par d7_concurrence.
        vieux = time.time() - 25 * 3600
        os.utime(temporaire, (vieux, vieux))
    store = ResumeStore(cache)
    assert not temporaire.exists(), (
        f"{temporaire.relative_to(cache)} (écriture interrompue) est toujours là "
        "après l'ouverture du cache"
    )
    for chemin, octets in avant.items():
        assert chemin.is_file() and chemin.read_bytes() == octets, (
            f"{chemin.relative_to(cache)} a été retiré ou modifié à l'ouverture "
            "du cache (un record valide n'est jamais retiré)"
        )
    assert store.lookup(valides[0].cle) is not None, "le record valide ne se relit plus"


def test_d9_temporaires__rien_a_retirer__le_cache_est_inchange(tmp_path: Path) -> None:
    """D9 (« un record valide n'est jamais retiré ») : l'ouverture d'un cache
    complet et sain, sans temporaire, ne retire ni ne modifie aucun fichier."""
    vlm = Brique("ce_vlm", texte("le chat"))
    cache = tmp_path / "cache"
    lancer(
        spec(
            _corpus(tmp_path, {"d1": "le chat", "d2": "le chat"}),
            [pipeline("P", etape("lire", vlm))],
            [text_view("v")],
        ),
        [vlm],
        cache=cache,
    )
    avant = {p: sha(p.read_bytes()) for p in fichiers(cache)}
    assert any(e.documents for e in enregistrements(cache))
    ResumeStore(cache)
    apres = {p: sha(p.read_bytes()) for p in fichiers(cache)}
    assert apres == avant, (
        f"fichiers retirés ou modifiés à l'ouverture : "
        f"{sorted(str(p.relative_to(cache)) for p in set(avant) ^ set(apres))}"
    )


# --------------------------------------------------------------------------
# D10 · DocumentUsage.steps est obligatoire
# --------------------------------------------------------------------------


def test_d10_steps__une_ligne_d_unite_sans_steps_est_refusee() -> None:
    """D10 (« ``DocumentUsage.steps`` obligatoire, sans branche de repli « ligne
    sans étapes » ») : construire une ligne d'exécution sans ``steps`` est refusé
    (champ obligatoire)."""
    champ = DocumentUsage.model_fields["steps"]
    assert champ.is_required(), (
        f"DocumentUsage.steps a une valeur par défaut ({champ.default!r}) : une "
        "ligne sans étapes est acceptée"
    )
    with pytest.raises(ValidationError) as refus:
        DocumentUsage(document_id="d1", pipeline="P", usage=ResourceUsage())
    assert "steps" in str(refus.value)


def test_d10_steps__un_resultat_archive_dont_une_ligne_n_a_pas_de_steps_est_refuse(
    tmp_path: Path,
) -> None:
    """D10 : un ``RunResult`` relu d'un JSON dont une ligne d'exécution a perdu
    ``steps`` est refusé, non lu comme « unité dont l'exécution n'a pas détaillé
    ses étapes »."""
    vlm = Brique("ce_vlm", texte("le chat"))
    resultat = lancer(
        spec(
            _corpus(tmp_path, {"d1": "le chat"}),
            [pipeline("P", etape("lire", vlm))],
            [text_view("v")],
        ),
        [vlm],
    )
    donnees = json.loads(resultat.model_dump_json())
    assert donnees["usage"][0]["steps"], "précondition : la ligne porte ses étapes"
    del donnees["usage"][0]["steps"]
    try:
        RunResult.model_validate(donnees)
    except ValidationError:
        return
    pytest.fail(
        "un RunResult dont une ligne d'exécution n'a pas de `steps` est accepté "
        "(branche de repli « ligne sans étapes »)"
    )
