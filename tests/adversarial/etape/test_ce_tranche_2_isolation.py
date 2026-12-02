"""Tranche 2 · isolation physique et critère de fin (F1, A11).

``CONTRATS.md`` § 2.2 : ``RunContext.workspace_uri = <ws>/<pipeline>/<step_id>/``
(isolation physique) ; § 3, F1 : « isolation physique + empreinte vérifiée » ;
§ 5, critère de fin de la tranche 2 : « socle ``tesseract → deskew → tesseract``
: chaque vue garde sa lecture » (A11).

Origine : les tests ``a5_*`` de la contre-expertise (deux étapes du même
adaptateur ; chaque vue notée sur sa sortie ; empreinte archivée ; relecture
hors ligne ; socle tesseract avant/après redressement), réécrits contre le
contrat ; les ``a7_*`` (archive, tranche 3) ne sont pas portés. Le socle est
joué par un OCR factice **déterministe de même forme** que ``tesseract:fra`` (même
nom pour les deux lectures, donc même nom de fichier de sortie) : la lecture
dépend des octets de l'image reçue. Le test sur le binaire réel est marqué
``live``.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from cinoc.adapters.extension import AdapterStepError
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.result import RunResult
from tests.adversarial.applicabilite_echecs._kit import (
    corpus,
    levenshtein,
    per_document,
    spec,
    text_view,
)
from tests.adversarial.etape._etape import (
    Appel,
    Brique,
    T,
    blobs_manquants,
    empreintes,
    enregistrements,
    etape,
    lancer,
    pipeline,
    sha,
)

pytestmark = pytest.mark.tranche("2")

GT = "le petit journal"
LECTURE_INCLINEE = "le pctit jaurnal"
LECTURE_REDRESSEE = GT
#: Deux textes que le CER distingue (0 et 1) : l'un est la vérité terrain, l'autre
#: n'a pas une lettre en commun avec elle.
TEXTE_A = GT
TEXTE_B = "z" * len(GT)


def _un_document(tmp_path: Path, octets_image: bytes = b"\x89PNG stub") -> CorpusSpec:
    dossier = tmp_path / "corpus"
    dossier.mkdir(exist_ok=True)
    corpus_spec = corpus(dossier, {"d1": GT})
    Path(str(corpus_spec.documents[0].image_uri)).write_bytes(octets_image)
    return corpus_spec


# --------------------------------------------------------------------------
# F1 · un dossier de travail par pipeline et par étape
# --------------------------------------------------------------------------


def test_f1_workspace__un_dossier_par_pipeline_et_par_etape(tmp_path: Path) -> None:
    """§ 2.2 : ``workspace_uri = <ws>/<pipeline>/<step_id>/`` — dernier
    composant = identifiant de l'étape, un dossier par pipeline sous une racine
    commune ; deux étapes du même adaptateur, ou deux pipelines qui partagent un
    adaptateur, ne reçoivent jamais le même dossier."""
    brique = Brique("ce_x", lambda appel: str(appel.params["etape"]))

    def unite(nom: str, *ids: str) -> PipelineSpec:
        return pipeline(
            nom,
            *(
                etape(
                    i, brique, params={"etape": i}, inputs_from={T.IMAGE: "__initial__"}
                )
                for i in ids
            ),
        )

    run_spec = spec(
        _un_document(tmp_path),
        [unite("p", "s1", "s2"), unite("q", "t1")],
        [],
    )
    lancer(run_spec, [brique])
    dossiers = {
        (a.pipeline, str(a.params["etape"])): Path(str(a.workspace_uri))
        for a in brique.appels
    }
    assert set(dossiers) == {("p", "s1"), ("p", "s2"), ("q", "t1")}
    for (_, etape_id), dossier in dossiers.items():
        assert dossier.name == etape_id, (
            f"workspace {dossier} : le dernier composant doit être l'étape {etape_id!r}"
        )
    for (pipeline_nom, _), dossier in dossiers.items():
        assert dossier.parent.name == pipeline_nom, (
            f"workspace {dossier} : l'avant-dernier composant doit être le nom du "
            f"pipeline {pipeline_nom!r} (et non son indice)"
        )
    assert len(set(dossiers.values())) == 3
    assert dossiers[("p", "s1")].parent == dossiers[("p", "s2")].parent
    assert dossiers[("p", "s1")].parent != dossiers[("q", "t1")].parent
    assert len({d.parent.parent for d in dossiers.values()}) == 1


@pytest.mark.valide
def test_f1_meme_adaptateur_deux_etapes__le_fichier_de_chaque_etape_est_conserve(
    tmp_path: Path,
) -> None:
    """F1 (port de ``a5_meme_adaptateur_deux_etapes__fichier_de_chaque_etape_
    conserve``) : trois étapes du **même** adaptateur écrivent trois textes ;
    aucune n'écrit dans le fichier d'une autre — avant chaque appel, tout
    fichier déjà écrit pour le document a encore l'empreinte de son écriture."""
    anomalies: list[str] = []

    def verifie(_appel: Appel) -> None:
        for document, chemin, empreinte in brique.ecrits:
            if Path(chemin).is_file() and sha(Path(chemin).read_bytes()) != empreinte:
                anomalies.append(f"{document}:{chemin}")

    brique = Brique("ce_stamp", lambda appel: str(appel.params["texte"]), avant=verifie)
    initial = {T.IMAGE: "__initial__"}
    run_spec = spec(
        _un_document(tmp_path),
        [
            pipeline(
                "p",
                *(
                    etape(i, brique, params={"texte": t}, inputs_from=initial)
                    for i, t in (("a", "AAAA"), ("b", "BBBB"), ("c", "CCCC"))
                ),
            )
        ],
        [],
    )
    lancer(run_spec, [brique])
    chemins = [chemin for _, chemin, _ in brique.ecrits]
    assert len(set(chemins)) == 3, (
        f"trois étapes, {len(set(chemins))} fichier(s) : {chemins}"
    )
    assert not anomalies, (
        f"fichiers écrasés en place par une étape suivante : {anomalies}"
    )


def _deux_etapes_meme_adaptateur(tmp_path: Path):  # type: ignore[no-untyped-def]
    brique = Brique("ce_stamp", lambda appel: str(appel.params["texte"]))
    initial = {T.IMAGE: "__initial__"}
    run_spec = spec(
        _un_document(tmp_path),
        [
            pipeline(
                "p",
                etape("a", brique, params={"texte": TEXTE_A}, inputs_from=initial),
                etape("b", brique, params={"texte": TEXTE_B}, inputs_from=initial),
            )
        ],
        [text_view("va", target_step="a"), text_view("vb", target_step="b")],
    )
    return run_spec, brique


@pytest.mark.valide
def test_f1_empreinte_enregistree__egale_l_empreinte_du_fichier_archive(
    tmp_path: Path,
) -> None:
    """F1 (port de ``a5_archive__empreinte_de_chaque_fichier_archive_egale_
    hash_enregistre``) : après un run archivé, le SHA-256 (``hashlib``) de chaque
    texte écrit par une étape se retrouve sur un fichier du cache, et chaque
    ``content_hash`` d'un enregistrement désigne un fichier de cette empreinte."""
    run_spec, brique = _deux_etapes_meme_adaptateur(tmp_path)
    cache = tmp_path / "cache"
    lancer(run_spec, [brique], cache=cache)
    presents = empreintes(cache)
    for texte in (TEXTE_A, TEXTE_B):
        assert sha(texte.encode()) in presents, (
            f"le texte {texte!r} écrit par son étape n'est dans aucun fichier du "
            "cache : un fichier écrasé a été archivé sous l'empreinte de l'autre"
        )
    enregistrements(cache)  # sans enregistrement par étape, rien ne s'archive
    assert blobs_manquants(cache) == []


@pytest.mark.valide
def test_f1_meme_adaptateur_deux_etapes__chaque_vue_notee_sur_sa_sortie(
    tmp_path: Path,
) -> None:
    """A11, F1 (port de ``a5_..._chaque_vue_notee_sur_sa_sortie``) : deux étapes
    ``stamp`` (texte = GT, puis seize ``z``) : la vue qui cible la première vaut
    CER 0, l'autre 1 — oracle d'édition écrit à la main."""
    run_spec, brique = _deux_etapes_meme_adaptateur(tmp_path)
    resultat = lancer(run_spec, [brique])
    assert per_document(resultat, "p", "d1", view="vb").value == pytest.approx(
        levenshtein(GT, TEXTE_B) / len(GT)
    )
    assert per_document(resultat, "p", "d1", view="va").value == pytest.approx(
        levenshtein(GT, TEXTE_A) / len(GT)
    )


@pytest.mark.valide
def test_f1_relecture_hors_ligne__chaque_etape_relit_son_propre_fichier(
    tmp_path: Path,
) -> None:
    """F1, F3 (port de ``a5_relecture_offline__chaque_etape_relit_son_propre_
    fichier``) : archive puis ``rescore`` avec des modules qui explosent s'ils
    s'exécutent : chaque vue relit **son** fichier et rien ne s'exécute."""
    run_spec, brique = _deux_etapes_meme_adaptateur(tmp_path)
    cache = tmp_path / "cache"
    premier = lancer(run_spec, [brique], cache=cache)

    def explose(_appel: Appel) -> str | AdapterStepError:
        raise AssertionError("un module a été exécuté pendant un rescore")

    muet = Brique("ce_stamp", explose)
    relu = lancer(run_spec, [muet], cache=cache, mode="rescore")
    for vue in ("va", "vb"):
        assert (
            per_document(relu, "p", "d1", view=vue).value
            == per_document(premier, "p", "d1", view=vue).value
        )
    assert per_document(relu, "p", "d1", view="va").value == pytest.approx(
        levenshtein(GT, TEXTE_A) / len(GT)
    )
    assert muet.appels == []


# --------------------------------------------------------------------------
# Critère de fin : tesseract → deskew → tesseract (A11)
# --------------------------------------------------------------------------


def _socle(tmp_path: Path):  # type: ignore[no-untyped-def]
    """``ce_tess`` (même nom pour les deux lectures, comme ``tesseract:fra``) lit
    la page inclinée, ``ce_deskew`` la redresse, ``ce_tess`` relit : la lecture
    dépend des octets de l'image reçue, jamais du rang de l'appel."""

    def lecture(appel: Appel) -> str:
        return (
            LECTURE_INCLINEE if b"SKEW" in appel.entree(T.IMAGE) else LECTURE_REDRESSEE
        )

    ocr = Brique("ce_tess", lecture)
    redresse = Brique(
        "ce_deskew",
        lambda appel: appel.entree(T.IMAGE).replace(b"SKEW", b"FLAT"),
        out_type=T.IMAGE,
    )
    run_spec = spec(
        _un_document(tmp_path, b"\x89PNG SKEW page"),
        [
            pipeline(
                "ablation_deskew",
                etape("brut", ocr),
                etape("prep", redresse),
                etape("redresse", ocr, inputs_from={T.IMAGE: "prep"}),
            )
        ],
        [
            text_view("v_brut", target_step="brut"),
            text_view("v_redresse", target_step="redresse"),
        ],
    )
    return run_spec, ocr, redresse


def _cer(resultat: RunResult, vue: str) -> float | None:
    return per_document(resultat, "ablation_deskew", "d1", view=vue).value


@pytest.mark.valide
def test_critere_de_fin__socle_tesseract_deskew_tesseract(tmp_path: Path) -> None:
    """§ 5, critère de fin (A11 ; port de ``a5_socle_tesseract_avant_apres_
    redressement``) : sur ``ocr → deskew → ocr`` chaque vue garde sa lecture —
    la page inclinée est lue « le pctit jaurnal » (CER = d/|GT| par l'oracle
    d'édition), la page redressée « le petit journal » (CER 0)."""
    run_spec, ocr, redresse = _socle(tmp_path)
    resultat = lancer(run_spec, [ocr, redresse])
    attendu = levenshtein(GT, LECTURE_INCLINEE) / len(GT)
    assert attendu > 0
    assert _cer(resultat, "v_brut") == pytest.approx(attendu)
    assert _cer(resultat, "v_redresse") == pytest.approx(0.0)


def test_critere_de_fin__la_relecture_du_socle_garde_la_lecture_de_chaque_vue(
    tmp_path: Path,
) -> None:
    """§ 5, critère de fin, F3 : le socle archivé puis relu en ``rescore``, sans
    rien exécuter, redonne à chaque vue sa lecture."""
    run_spec, ocr, redresse = _socle(tmp_path)
    cache = tmp_path / "cache"
    lancer(run_spec, [ocr, redresse], cache=cache)

    def explose(_appel: Appel) -> str | AdapterStepError:
        raise AssertionError("un module a été exécuté pendant un rescore")

    muets = [Brique("ce_tess", explose), Brique("ce_deskew", explose, out_type=T.IMAGE)]
    relu = lancer(run_spec, muets, cache=cache, mode="rescore")
    attendu = levenshtein(GT, LECTURE_INCLINEE) / len(GT)
    assert _cer(relu, "v_brut") == pytest.approx(attendu)
    assert _cer(relu, "v_redresse") == pytest.approx(0.0)


# --------------------------------------------------------------------------
# Le binaire réel (marqueur existant ``live``)
# --------------------------------------------------------------------------


def _tesseract(image: Path) -> str:
    sortie = subprocess.run(
        ["tesseract", str(image), "stdout", "-l", "fra", "--psm", "6"],
        capture_output=True,
        check=True,
        timeout=120,
    )
    return " ".join(sortie.stdout.decode("utf-8").split())


@pytest.mark.valide
def test_critere_de_fin__socle_tesseract_reel(tmp_path: Path) -> None:
    """§ 5, critère de fin, sur le binaire : ``tesseract:fra`` sur une page
    inclinée de 8°, ``preprocess:deskew``, ``tesseract:fra`` sur la page
    redressée. Oracle indépendant : chaque vue vaut le CER de ce que
    ``tesseract`` lit **directement** sur l'image que son étape a reçue (la page
    d'origine, puis l'image redressée relue dans le cache)."""
    from PIL import Image, ImageDraw, ImageFont

    if shutil.which("tesseract") is None:
        # Convention du dépôt pour le binaire (cf. tests/adapters/test_tesseract.py) :
        # absent, le test le dit ; le marqueur ``live`` (réseau) ne convenait pas,
        # le test ne joint aucun réseau. Il tourne là où tesseract est installé.
        pytest.skip("binaire tesseract absent")
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    page = Image.new("L", (1400, 360), 255)
    trait = ImageDraw.Draw(page)
    police = ImageFont.load_default(size=44)
    trait.text((40, 60), "Le Petit Journal, douze mars 1894.", fill=0, font=police)
    trait.text((40, 180), "On annonce de Boulogne-sur-Mer que", fill=0, font=police)
    image = dossier / "folio.png"
    page.rotate(8.0, expand=True, fillcolor=255).save(image)
    verite = "Le Petit Journal, douze mars 1894.\nOn annonce de Boulogne-sur-Mer que"
    (dossier / "folio.gt.txt").write_text(verite, encoding="utf-8")
    corpus_spec = CorpusSpec(
        name="ce",
        documents=(
            DocumentRef(
                id="folio",
                image_uri=str(image),
                ground_truths=(
                    GroundTruthRef(type=T.RAW_TEXT, uri=str(dossier / "folio.gt.txt")),
                ),
            ),
        ),
    )
    ocr = {
        "kind": "ocr",
        "adapter_name": "tesseract:fra",
        "input_types": (T.IMAGE,),
        "output_types": (T.RAW_TEXT,),
    }
    chaine = PipelineSpec(
        name="ablation_deskew",
        initial_inputs=(T.IMAGE,),
        steps=(
            PipelineStep(id="brut", **ocr),  # type: ignore[arg-type]
            PipelineStep(
                id="prep",
                kind="preprocess",
                adapter_name="preprocess:deskew",
                input_types=(T.IMAGE,),
                output_types=(T.IMAGE,),
            ),
            PipelineStep(
                id="redresse",
                inputs_from={T.IMAGE: "prep"},
                **ocr,  # type: ignore[arg-type]
            ),
        ),
    )

    def vue(nom: str, cible: str) -> EvaluationView:
        return text_view(nom, target_step=cible)

    run_spec = RunSpec(
        corpus=corpus_spec,
        pipelines=(chaine,),
        evaluation=EvaluationSpec(
            views=(vue("v_brut", "brut"), vue("v_redresse", "redresse"))
        ),
        adapter_kwargs={
            "tesseract:fra": {"label": "fra", "lang": "fra", "psm": 6},
            "preprocess:deskew": {
                "label": "deskew",
                "operations": "deskew",
                "skew_amplitude_deg": 10.0,
            },
        },
    )
    from tests.adversarial.applicabilite_echecs._kit import registry_with

    cache = tmp_path / "cache"
    resultat = lancer(run_spec, registry_with(), cache=cache)
    verite_plate = " ".join(verite.split())

    def attendu(lecture: str) -> float:
        return levenshtein(verite_plate, lecture) / len(verite_plate)

    def note(vue_nom: str) -> float | None:
        return per_document(resultat, "ablation_deskew", "folio", view=vue_nom).value

    lu_brut = _tesseract(image)
    assert note("v_brut") == pytest.approx(attendu(lu_brut), abs=0.03)
    prep = next(e for e in enregistrements(cache) if e.step_id == "prep")
    redressees = [
        chemin
        for artefact in prep.artefacts
        for chemin in empreintes(cache).get(str(artefact["content_hash"]), [])
    ]
    assert redressees, "l'image redressée n'est pas relisible du cache"
    lu_redresse = _tesseract(redressees[0])
    assert note("v_redresse") == pytest.approx(attendu(lu_redresse), abs=0.03)
    assert lu_brut != lu_redresse, "cas non discriminant : deux lectures égales"
