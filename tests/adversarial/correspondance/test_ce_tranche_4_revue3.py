"""Tranche 4 · troisième contre-expertise (à ``2fdc568``), § 2.4 d de ``4142029``.

Le niveau texte déclaré devient un fait à **trois valeurs**,
``layout_text_level ∈ {absent, present, inherited}`` (il **remplace**
``segmentation_only``, sans alias) :

- ``absent`` : un segmenteur — ``precomputed_layout`` (régions seules) compris ;
- ``present`` (défaut) : ce qui produit ou lit du texte ;
- ``inherited`` : une transformation de mise en page qui n'ajoute ni ne retire de
  texte (``reading_order``) : le niveau de sa sortie est celui de son entrée,
  remonté le long des ``StepRecord`` ;
- ``cli_layout`` et ``ocrd`` (segmentent ou reconnaissent selon la configuration)
  **exigent** le réglage ``layout_text_level`` dans la spec : refus avant exécution
  sinon. Le fait est dans la définition calculée (le changer interdit la reprise).

L'étiquette affichée d'une catégorie NER se calcule sur **toute la VT du corpus** de
la vue, quel que soit ce qu'un pipeline a noté.

Scripts : ``precomputed_seg.py``, ``seg_puis_ordre.py``, ``ner_etiquette_support.py``.
"""

from __future__ import annotations

import json
import sys
import textwrap
from pathlib import Path

import pytest

from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.errors import AdapterStepError, CinocError
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.layout import CanonicalLayout, LayoutPage
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance import _correspondance as C
from tests.adversarial.correspondance.test_ce_tranche_4_suppressions import _noms
from tests.adversarial.etape._etape import Brique, etape, lancer, pipeline

pytestmark = pytest.mark.tranche("4")

VT = C.alto([("r1", (0, 0, 100, 40), "un deux"), ("r2", (0, 50, 100, 90), "trois")])
SEGMENTATION = CanonicalLayout(
    pages=(
        LayoutPage(
            width=100,
            height=100,
            regions=(
                C.region("a", (0, 0, 100, 40)),
                C.region("b", (0, 50, 100, 90)),
            ),
            reading_order=("a", "b"),
        ),
    )
)
RECONNU = CanonicalLayout(
    pages=(
        LayoutPage(
            width=100,
            height=100,
            regions=(
                C.region("a", (0, 0, 100, 40), "un deux"),
                C.region("b", (0, 50, 100, 90), "trois"),
            ),
            reading_order=("a", "b"),
        ),
    )
)
METRIQUES = ("region_cer", "region_detection", "reading_order_tau")


def _lancer(
    dossier: Path,
    etapes: tuple[PipelineStep, ...],
    briques: list[Brique],
    *,
    adapter_kwargs: dict | None = None,  # type: ignore[type-arg]
    cache: Path | None = None,
    mode: str | None = None,
    metriques: tuple[str, ...] = METRIQUES,
    fichiers: dict[str, bytes] | None = None,
):  # type: ignore[no-untyped-def]
    """Un document ``d1`` (VT ALTO ``d1.gt.xml``) et un pipeline ``p`` ; ``fichiers`` :
    d'autres fichiers à côté de l'image."""
    dossier.mkdir(parents=True, exist_ok=True)
    image = dossier / "d1.png"
    image.write_bytes(b"\x89PNG stub")
    gt = dossier / "d1.gt.xml"
    gt.write_bytes(VT)
    for nom, octets in (fichiers or {}).items():
        (dossier / nom).write_bytes(octets)
    document = DocumentRef(
        id="d1",
        image_uri=str(image),
        ground_truths=(GroundTruthRef(type=T.LAYOUT, uri=str(gt)),),
    )
    spec = RunSpec(
        run_id="ce-revue3",
        corpus=CorpusSpec(name="ce", documents=(document,)),
        pipelines=(PipelineSpec(name="p", initial_inputs=(T.IMAGE,), steps=etapes),),
        adapter_kwargs=adapter_kwargs or {},
        evaluation=EvaluationSpec(
            views=(
                EvaluationView(
                    name="structure",
                    candidate_types=frozenset({T.LAYOUT}),
                    metric_names=metriques,
                ),
            )
        ),
    )
    return lancer(spec, briques, cache=cache, mode=mode)


def _scores(resultat) -> dict:  # type: ignore[no-untyped-def,type-arg]
    (entree,) = [e for e in resultat.documents if e.view == "structure"]
    return {s.metric: s for s in entree.scores}


def _segmentation(adapter: str, kind: str = "segmentation") -> PipelineStep:
    return PipelineStep(
        id="seg",
        kind=kind,
        adapter_name=adapter,
        input_types=(T.IMAGE,),
        output_types=(T.LAYOUT,),
    )


def _ordre() -> PipelineStep:
    return PipelineStep(
        id="ordre",
        kind="reading_order",
        adapter_name="reading_order:ordre",
        input_types=(T.LAYOUT,),
        output_types=(T.LAYOUT,),
        inputs_from={T.LAYOUT: "seg"},
    )


ORDRE = {"reading_order:ordre": {"label": "ordre", "strategy": "topdown"}}


def _brique(nom: str, layout: CanonicalLayout, niveau: str | None) -> Brique:
    return C.brique_layout(
        nom,
        lambda _a: C.mise_en_page_json(layout),
        entree=T.IMAGE,
        layout_text_level=niveau,
    )


# --------------------------------------------------------------------------
# precomputed_layout : régions seules, niveau texte absent
# --------------------------------------------------------------------------


def test_niveau_texte__precomputed_layout_note_seul_region_cer_non_applicable(
    tmp_path: Path,
) -> None:
    """``precomputed_seg.py`` : ``precomputed_layout`` « rejoue une mise en page
    pré-calculée (régions seules) » : il déclare ``layout_text_level = "absent"``,
    comme ``pp_doclayout``, ``doclayout_yolo`` et le segmenteur distant. Noté seul,
    ``region_cer`` n'est **pas applicable** (aujourd'hui 1,0 : toute la VT « perdue »
    par un module qui n'a jamais lu de texte) ; ``region_detection`` est notée."""
    resultat = _lancer(
        tmp_path,
        (_segmentation("precomputed_layout"),),
        [],
        fichiers={"d1.layout.json": C.mise_en_page_json(SEGMENTATION)},
    )
    scores = _scores(resultat)
    cer = scores["region_cer"]
    assert cer.stat is None and cer.value is None, cer.model_dump_json()
    assert scores["region_detection"].stat is not None


# --------------------------------------------------------------------------
# reading_order hérite le niveau texte de son entrée
# --------------------------------------------------------------------------


def test_niveau_texte__un_segmenteur_puis_reading_order_reste_sans_texte(
    tmp_path: Path,
) -> None:
    """``seg_puis_ordre.py`` : « segmenteur déclaré → ``reading_order`` » (le rôle du
    composeur) noté à l'étape d'ordre. ``reading_order`` déclare
    ``layout_text_level = "inherited"`` : le niveau de sa sortie est celui de son
    entrée, ici ``absent`` — ``region_cer`` n'est pas applicable (aujourd'hui
    applicable : toute la VT perdue, alors que la sortie est la même mise en page
    sans texte)."""
    segmenteur = _brique("ce_segmenteur", SEGMENTATION, "absent")
    resultat = _lancer(
        tmp_path,
        (_segmentation("ce_segmenteur"), _ordre()),
        [segmenteur],
        adapter_kwargs=ORDRE,
    )
    cer = _scores(resultat)["region_cer"]
    assert cer.stat is None and cer.value is None, cer.model_dump_json()


def test_niveau_texte__un_segmenteur_declare_seul_n_a_pas_de_niveau_texte(
    tmp_path: Path,
) -> None:
    """Le même segmenteur (``layout_text_level = "absent"``) noté seul : pas de niveau
    texte, ``region_cer`` non applicable (rouge tant que la déclaration est lue sous
    son ancien nom)."""
    segmenteur = _brique("ce_segmenteur", SEGMENTATION, "absent")
    resultat = _lancer(tmp_path, (_segmentation("ce_segmenteur"),), [segmenteur])
    assert _scores(resultat)["region_cer"].stat is None


def test_niveau_texte__une_reconnaissance_puis_reading_order_garde_son_texte(
    tmp_path: Path,
) -> None:
    """``reading_order`` après une **reconnaissance** (niveau ``present``) : le
    niveau de sa sortie est ``present`` : ``region_cer`` est applicable et notée."""
    reconnaisseur = _brique("ce_reconnaisseur", RECONNU, "present")
    resultat = _lancer(
        tmp_path,
        (_segmentation("ce_reconnaisseur", "recognition"), _ordre()),
        [reconnaisseur],
        adapter_kwargs=ORDRE,
    )
    cer = _scores(resultat)["region_cer"]
    assert cer.stat is not None, cer.model_dump_json()
    assert (cer.stat.errors, cer.stat.reference_length) == (0, 12)  # type: ignore[union-attr]


def test_niveau_texte__un_module_non_declare_a_un_niveau_texte_present(
    tmp_path: Path,
) -> None:
    """Un module sans ``layout_text_level`` a le niveau ``present`` (défaut) : une
    sortie sans aucune ligne perd toute la VT et reste **notée**."""
    module = _brique("ce_non_declare", SEGMENTATION, None)
    resultat = _lancer(tmp_path, (_segmentation("ce_non_declare"),), [module])
    cer = _scores(resultat)["region_cer"]
    assert cer.stat is not None, cer.model_dump_json()
    assert (cer.stat.errors, cer.stat.reference_length) == (12, 12)  # type: ignore[union-attr]


# --------------------------------------------------------------------------
# cli_layout et ocrd : le réglage est exigé
# --------------------------------------------------------------------------


def _script_cli(dossier: Path) -> tuple[str, Path]:
    """Un « outil de mise en page » : écrit un PAGE à régions **avec texte** et
    laisse une trace à chaque appel. Rend ``(commande, fichier de traces)``."""
    traces = dossier / "appels.txt"
    xml = (
        '<PcGts xmlns="http://schema.primaresearch.org/PAGE/gts/pagecontent/'
        '2019-07-15"><Page imageFilename="d1.png" imageWidth="100" '
        'imageHeight="100">'
        + "".join(
            f'<TextRegion id="{i}"><Coords points="0,{y} 100,{y} 100,{y + 40} 0,'
            f'{y + 40}"/><TextLine id="{i}l"><Coords points="0,{y} 100,{y} 100,'
            f'{y + 40} 0,{y + 40}"/><TextEquiv><Unicode>{t}</Unicode></TextEquiv>'
            "</TextLine></TextRegion>"
            for i, y, t in (("a", 0, "un deux"), ("b", 50, "trois"))
        )
        + "</Page></PcGts>"
    )
    script = dossier / "outil.py"
    script.write_text(
        textwrap.dedent(
            f"""
            import pathlib, sys
            with open({traces.as_posix()!r}, "a", encoding="utf-8") as f:
                f.write("appel\\n")
            pathlib.Path(sys.argv[2], "page.xml").write_text({xml!r}, encoding="utf-8")
            """
        ),
        encoding="utf-8",
    )
    # `cli_layout` découpe la commande en POSIX sur les trois systèmes et refuse
    # l'antislash : chemins en barres obliques, entre guillemets (Windows).
    python = Path(sys.executable).as_posix()
    return f'"{python}" "{script.as_posix()}" {{image}} {{out}}', traces


def _cli(commande: str, **reglages: str) -> dict:  # type: ignore[type-arg]
    return {"cli_layout:seg": {"label": "seg", "command": commande, **reglages}}


def _appels(traces: Path) -> int:
    return (
        len(traces.read_text(encoding="utf-8").splitlines()) if traces.exists() else 0
    )


def test_cli_layout__sans_le_reglage_refus_avant_toute_execution(
    tmp_path: Path,
) -> None:
    """§ 2.4 d : ``cli_layout`` segmente ou reconnaît selon l'outil branché : il
    **exige** ``layout_text_level`` dans la spec. Sans lui, le run est refusé **avant
    toute exécution** : l'outil n'est pas appelé une fois."""
    commande, traces = _script_cli(tmp_path)
    with pytest.raises(CinocError):
        _lancer(
            tmp_path / "run",
            (_segmentation("cli_layout:seg"),),
            [],
            adapter_kwargs=_cli(commande),
        )
    assert _appels(traces) == 0


@pytest.mark.parametrize(
    ("niveau", "applicable"), [("absent", False), ("present", True)]
)
def test_cli_layout__le_reglage_decide_du_niveau_texte(
    tmp_path: Path, niveau: str, applicable: bool
) -> None:
    """Avec ``layout_text_level: absent`` (l'outil est un segmenteur) ``region_cer``
    est non applicable ; avec ``present`` (il reconnaît), applicable : le même outil,
    la même sortie, deux déclarations. Le réglage ne se lit pas dans la réponse."""
    commande, _ = _script_cli(tmp_path)
    resultat = _lancer(
        tmp_path / "run",
        (_segmentation("cli_layout:seg"),),
        [],
        adapter_kwargs=_cli(commande, layout_text_level=niveau),
    )
    cer = _scores(resultat)["region_cer"]
    assert (cer.stat is not None) is applicable, cer.model_dump_json()


def test_cli_layout__changer_le_reglage_interdit_la_reprise(tmp_path: Path) -> None:
    """Le niveau texte est dans la **définition calculée** : un record produit sous
    ``absent`` ne se relit pas sous ``present`` (``resume``) — l'outil est rappelé
    (2 appels, aucun record relu), et le niveau est celui de la nouvelle
    déclaration."""
    commande, traces = _script_cli(tmp_path)
    cache = tmp_path / "cache"
    etapes = (_segmentation("cli_layout:seg"),)
    _lancer(
        tmp_path / "run",
        etapes,
        [],
        adapter_kwargs=_cli(commande, layout_text_level="absent"),
        cache=cache,
        mode="fresh",
    )
    assert _appels(traces) == 1
    resultat = _lancer(
        tmp_path / "run",
        etapes,
        [],
        adapter_kwargs=_cli(commande, layout_text_level="present"),
        cache=cache,
        mode="resume",
    )
    assert _appels(traces) == 2, "le record d'une autre déclaration a été relu"
    assert _scores(resultat)["region_cer"].stat is not None


def _faux_ocrd(dossier: Path) -> tuple[Path, Path]:
    """Un dossier d'exécutables avec un faux ``ocrd-fake`` qui trace ses appels."""
    bin_dir = dossier / "bin"
    bin_dir.mkdir()
    traces = dossier / "ocrd_appels.txt"
    exe = bin_dir / "ocrd-fake"
    exe.write_text(f"#!/bin/sh\necho appel >> {traces}\nexit 1\n", encoding="utf-8")
    exe.chmod(0o755)
    return bin_dir, traces


def test_ocrd__sans_le_reglage_refus_avant_toute_execution(tmp_path: Path) -> None:
    """Même règle pour ``ocrd`` : sans ``layout_text_level`` dans la spec, refus
    avant exécution — le processeur n'est pas lancé."""
    bin_dir, traces = _faux_ocrd(tmp_path)
    with pytest.raises(CinocError):
        _lancer(
            tmp_path / "run",
            (_segmentation("ocrd:seg"),),
            [],
            adapter_kwargs={
                "ocrd:seg": {
                    "label": "seg",
                    "processor": "ocrd-fake",
                    "bin_dir": str(bin_dir),
                }
            },
        )
    assert not traces.exists()


@pytest.mark.parametrize("niveau", ["absent", "present"])
@pytest.mark.parametrize("module", ["cli_layout", "ocrd"])
def test_modules_a_reglage__le_niveau_declare_est_celui_du_reglage(
    module: str, niveau: str
) -> None:
    """Le module construit par le registre porte le niveau texte **du réglage** :
    ``layout_text_level`` vaut ``absent`` ou ``present`` selon la spec, jamais une
    valeur figée dans le code."""
    from cinoc.app.modules.registry import ModuleRegistry, register_default_modules

    registre = ModuleRegistry()
    register_default_modules(registre)
    reglages: dict[str, str] = {"label": "x", "layout_text_level": niveau}
    if module == "cli_layout":
        reglages["command"] = "outil {image} {out}"
    else:
        reglages["processor"] = "ocrd-fake"
    construit = registre.build(f"{module}:x", reglages)
    assert getattr(construit, "layout_text_level", None) == niveau


# --------------------------------------------------------------------------
# segmentation_only n'existe plus
# --------------------------------------------------------------------------


def test_supprime__segmentation_only_n_existe_plus_nulle_part() -> None:
    """§ 2.4 d : ``layout_text_level`` **remplace** ``segmentation_only``, sans
    alias : plus aucun nom, argument, attribut ou chaîne ``"segmentation_only"`` dans
    ``cinoc`` (un alias garderait deux contrats pour un même fait)."""
    import ast

    from tests.adversarial.correspondance.test_ce_tranche_4_suppressions import RACINE

    restes = {
        f"{ou}:{ligne}" for nom, ou, ligne in _noms() if nom == "segmentation_only"
    }
    for chemin in sorted(RACINE.rglob("*.py")):
        for noeud in ast.walk(ast.parse(chemin.read_text("utf-8"))):
            if isinstance(noeud, ast.Constant) and noeud.value == "segmentation_only":
                restes.add(f"{chemin.relative_to(RACINE.parent)}:{noeud.lineno}")
    assert not restes, f"`segmentation_only` survit : {sorted(restes)}"


# --------------------------------------------------------------------------
# NER : l'étiquette affichée se calcule sur toute la VT du corpus
# --------------------------------------------------------------------------


def _entites(texte: str, spans: list[tuple[str, int, int]]) -> bytes:
    return json.dumps(
        {
            "text": texte,
            "entities": [
                {"label": label, "start": debut, "end": fin}
                for label, debut, fin in spans
            ],
        }
    ).encode()


def test_ner__l_etiquette_affichee_ne_depend_pas_de_ce_qu_un_pipeline_a_note(
    tmp_path: Path,
) -> None:
    """``ner_etiquette_support.py`` : la VT a une catégorie écrite « PER » dans d1 (1
    fois) et « Per » dans d2 (2 fois) : l'étiquette affichée est la graphie la plus
    fréquente **de toute la VT du corpus** — « Per » — pour **tous** les pipelines.
    Le pipeline B échoue sur d2 : il ne note que d1, et affichait « PER » (les graphies
    étaient accumulées par pipeline, sur les seuls documents notés)."""
    donnees = {
        "d1": ("Paris", [("PER", 0, 5)]),
        "d2": ("Hugo Victor", [("Per", 0, 4), ("Per", 5, 11)]),
    }
    documents = []
    for ident, (texte, spans) in donnees.items():
        image = tmp_path / f"{ident}.png"
        image.write_bytes(b"\x89PNG stub")
        gt = tmp_path / f"{ident}.gt.json"
        gt.write_bytes(_entites(texte, spans))
        documents.append(
            DocumentRef(
                id=ident,
                image_uri=str(image),
                ground_truths=(GroundTruthRef(type=T.ENTITIES, uri=str(gt)),),
            )
        )

    def rendu(appel) -> bytes:  # type: ignore[no-untyped-def]
        texte, spans = donnees[appel.document_id]
        return _entites(texte, spans)

    def rendu_ou_echec(appel):  # type: ignore[no-untyped-def]
        if appel.document_id == "d2":
            return AdapterStepError("503")
        return rendu(appel)

    complet = Brique(
        name="ce_ner_a", contenu=rendu, in_type=T.IMAGE, out_type=T.ENTITIES
    )
    partiel = Brique(
        name="ce_ner_b", contenu=rendu_ou_echec, in_type=T.IMAGE, out_type=T.ENTITIES
    )
    spec = RunSpec(
        run_id="ce-ner",
        corpus=CorpusSpec(name="ce", documents=tuple(documents)),
        pipelines=(
            pipeline("A", etape("ocr", complet)),
            pipeline("B", etape("ocr", partiel)),
        ),
        evaluation=EvaluationSpec(
            analyses=("ner",),
            views=(
                EvaluationView(
                    name="ner",
                    candidate_types=frozenset({T.ENTITIES}),
                    metric_names=("ner_f1",),
                ),
            ),
        ),
    )
    resultat = lancer(spec, [complet, partiel])
    etiquettes = {}
    for analyse in resultat.analyses:
        for ligne in getattr(analyse.payload, "pipelines", ()):
            if hasattr(ligne, "per_category"):
                etiquettes[ligne.pipeline] = [c.label for c in ligne.per_category]
    assert set(etiquettes) == {"A", "B"}, etiquettes
    assert etiquettes["A"] == etiquettes["B"] == ["Per"], etiquettes
