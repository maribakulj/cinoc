"""Garde-fou contre la croissance silencieuse des fichiers (`CLAUDE.md` §5).

Tout fichier de ``cinoc/`` qui atteint le seuil doit avoir une entrée
**justifiée** dans :data:`FILE_BUDGETS`. Sinon le test échoue et force un choix
conscient :

1. **Refactor** pour rentrer sous le seuil (extraire un sous-module, élaguer).
2. **Relever le budget délibérément** : ajouter une entrée ici, justifiée dans le
   message de commit. La hausse devient un acte conscient, pas une dérive.

Cinoc démarre avec une table **vide** : aucun fichier ≥ 600 LOC aujourd'hui. La
table se remplira au fil des tranches, chaque entrée portant sa justification.
"""

from __future__ import annotations

from pathlib import Path

import pytest

CINOC = Path(__file__).resolve().parents[2] / "cinoc"

#: Seuil de surveillance. Sous ce seuil, la couverture suffit ; au-dessus, une
#: entrée justifiée est obligatoire. (Détendu de 400 → 600 : changement de règle.)
THRESHOLD = 600

#: Chemin relatif (depuis ``cinoc/``) → budget en lignes. Vide au démarrage.
FILE_BUDGETS: dict[str, int] = {
    # Hub des payloads ``analyses`` : une **union discriminée** unique (un
    # membre par famille de métriques) + ses sous-modèles. La cohésion du
    # contrat prime sur l'éclatement (CLAUDE.md §5.2) — on ne fragmente pas
    # ``AnalysisPayload``. Le fichier grandit **par construction** d'un membre
    # par famille (axe 2). Budget re-basé aux payloads **par document**
    # (``document_lines`` + ``document_taxonomy``, vue document recentrée :
    # 1102 LOC) + ~15 %.
    # Rév. n° 7 / tranche 1b : statut ``exploratory`` de l'inférence, chemin
    # d'alignement et concordance des confusions / taxonomie / diff (1295 LOC ;
    # les deux payloads de supports vivent à part, ``evaluation/comparison.py``).
    # Revue de 1a + 1b : chemin d'alignement de ``word_errors``, ``textual_
    # fidelity`` et ``correction`` (D8), classes déclarées du bilan des décisions
    # (D6) — moins le booléen de Nemenyi (D11) : 1316 LOC.
    # Tranche 3 : le coût de production des étapes relues, par run d'origine
    # (``HistoricalEconomics``, ``PipelineEconomics.historical``) : 1378 LOC.
    # K4b (D-454) : ``ErrorSharesPayload`` et ses trois sous-modèles (1433 LOC).
    "evaluation/analysis.py": 1480,
    # Économie d'un run : coût d'un préfixe de vue, engagé et historique par run
    # d'origine (tranche 3), Pareto et coût marginal non calculés sur un run qui
    # relit : un seul calcul de coût, 612 LOC.
    "evaluation/economics.py": 650,
    # Orchestrateur de run (couche 6) : la boucle de reprise, d'exécution
    # parallèle et d'assemblage déterministe forme un seul flux. Tranche 1b :
    # refus des vérités terrain absentes avant le premier appel, issues de
    # lignes et états d'étape portés par l'unité (605 LOC). Tranche 2 : un
    # ledger par unité, les records d'étape et leur relecture par mode (643 LOC).
    # K4b (D-454) : le collecteur des parts d'erreurs, trois lignes (701 LOC).
    "app/orchestrator.py": 710,
    # Archive BagIt (couche 6) : sceller, relire, reproduire, réévaluer et rejouer
    # un run forment un seul contrat, dont chaque verbe relit ce que le scellement
    # a écrit. Station E0 (D-404) : l'archive se ferme sur ses entrées — image
    # distante prise au cache, zones exclues scellées avec leur VT, secrets
    # déclarés lus au manifeste (590 → 646 LOC).
    "app/archive.py": 740,
    # Chaînes FR/EN de la coquille web : un dictionnaire de données, pas du
    # code. Une table par langue, tenue en un fichier pour que leur parité se
    # lise et se teste (``test_i18n_strict``). Station E3 (D-408) : la page
    # Erreurs (566 → 648 LOC) ; la page Document, D-409, et le carnet, D-410
    # (710 LOC) ; la page à calques, D-429 (735 LOC) ; les pages Runs et
    # Comparaison, D-439 (783 LOC) ; les pages d'un run et leur relecture, D-440
    # (822 LOC) ; Nouveau run, D-442 : la question posée, les chaînes d'un contrôle
    # de segmentation et ce qui sera lancé (924 → 1 017 LOC).
    "interfaces/web/i18n.py": 1100,
    # Notation par document (couche 3) : la référence d'un document, lue une fois,
    # les trois axes de chaque observation, les étiquettes des projections
    # (``order_by_id``) et la filiation d'une mise en page y forment un seul flux
    # (tranche 4 : 585 → 627 LOC). Éclater ``ReferenceProbe`` ou la lecture de l'état
    # d'exécution par étape séparerait ce qui se lit ensemble. QC segmentation
    # (D-322) : la référence porte ses zones exclues, retirées des deux côtés, et le
    # motif ``gt_refused`` (650 → 670 LOC) ; leur lecture et leur application vivent
    # à part (``evaluation/exclusions.py``), ne restent ici que les trois appels.
    # Sondes de fidélité (D-452) : ``ReferenceProbe.probes`` et les deux contextes
    # qui les portent (690 → 710 LOC).
    "evaluation/scoring.py": 710,
    # Exécuteur déclaratif (couche 4) : le record d'une étape, sa relecture, ses
    # échecs et ce que le record garde (``reads``, tranche 4 : 599 → 616 LOC) sont
    # un seul parcours ; le fan-out et la fermeture des sources vivent déjà à part.
    "pipeline/executor.py": 650,
    # Helpers SVG **serveur** déterministes (un par type de graphe : dispersion,
    # Venn, barres, calibration, heatmap, radar, bulles, box plot, camembert,
    # haltère, colonnes groupées, bump). Cohésion d'un même contrat de rendu
    # (coords ``num`` octet-stables, accents passés par l'appelant) > éclatement ;
    # grandit d'un graphe à la fois (axe 2). Budget re-basé au courant (703 LOC)
    # + ~15 %.
    "reports/svg.py": 810,
    # Le parseur de la CLI : une déclaration d'option par réglage exposé, toutes
    # les commandes dans un seul ``build_parser`` (une seule source de l'aide,
    # comparée au web par ``test_web_cli_parity``). Atteint 600 lignes avec
    # ``--qc-unit`` (D-335) ; grandit d'une option à la fois. 600 + ~15 %.
    "interfaces/_cli_parser.py": 690,
    # L'aiguillage de la CLI : un appel par sous-commande, la logique de chacune
    # vit déjà dans son module ``_*_command``. Atteint 601 lignes avec ``inspect``
    # (D-419) ; grandit de trois lignes par commande. 601 + ~15 %.
    "interfaces/cli.py": 690,
}


#: Seuil de surveillance des assets front (JS/CSS) — plus bas que le Python : un
#: rapport/coquille autonome embarque ces fichiers, ils enflent en silence
#: (``test_file_budgets`` ne scannait QUE ``*.py``). Au-dessus, entrée justifiée.
ASSET_THRESHOLD = 500

#: Chemin relatif (depuis ``cinoc/``) → budget en lignes pour les assets front.
#: Budgets re-basés au courant + ~15 %. Cibles de réduction (Phase 3/6) : la
#: coquille tend vers « pas de SPA » — ``shell.css`` à surveiller. ``benchmark.js`` est
#: sorti de la table en S26 (786 → ~400 lignes : l'ancien composeur retiré, D-298).
ASSET_BUDGETS: dict[str, int] = {
    # CSS de la coquille web (design system inline auto-hébergé).
    "interfaces/web/static/css/shell.css": 1477,
    # Script du rapport autonome (enrichissement progressif, CSP-hashé).
    "reports/_assets/report.js": 714,
    # CSS du rapport autonome, sorti de ``reports/html.py`` (D-301 : il en
    # occupait ~580 lignes, l'exemption Python est libérée) ; inliné à la
    # génération. Une ligne par fragment, commentée : 576 lignes + ~15 %.
    "reports/_assets/report.css": 660,
}


def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


@pytest.mark.parametrize(("rel_path", "budget"), sorted(FILE_BUDGETS.items()))
def test_file_size_within_budget(rel_path: str, budget: int) -> None:
    path = CINOC / rel_path
    assert path.exists(), (
        f"Fichier disparu : {rel_path}. Retire l'entrée de FILE_BUDGETS."
    )
    actual = _line_count(path)
    assert actual <= budget, (
        f"\n{rel_path} a {actual} lignes (budget {budget}).\n"
        "Refactor pour rentrer dans le budget, ou relève-le consciemment ici "
        "avec une justification dans le message de commit."
    )


def test_no_orphaned_budget_entries() -> None:
    missing = [p for p in FILE_BUDGETS if not (CINOC / p).exists()]
    assert not missing, f"Entrées orphelines dans FILE_BUDGETS : {missing}."


@pytest.mark.parametrize(("rel_path", "budget"), sorted(ASSET_BUDGETS.items()))
def test_asset_size_within_budget(rel_path: str, budget: int) -> None:
    path = CINOC / rel_path
    assert path.exists(), (
        f"Asset disparu : {rel_path}. Retire l'entrée de ASSET_BUDGETS."
    )
    actual = _line_count(path)
    assert actual <= budget, (
        f"\n{rel_path} a {actual} lignes (budget {budget}).\n"
        "Refactor/élague, ou relève le budget consciemment dans ASSET_BUDGETS."
    )


def test_no_orphaned_asset_budget_entries() -> None:
    missing = [p for p in ASSET_BUDGETS if not (CINOC / p).exists()]
    assert not missing, f"Entrées orphelines dans ASSET_BUDGETS : {missing}."


def test_asset_budget_covers_all_large_assets() -> None:
    """Tout ``*.js``/``*.css`` ≥ ASSET_THRESHOLD doit avoir une entrée justifiée."""
    untracked: list[tuple[str, int]] = []
    for pattern in ("*.js", "*.css"):
        for path in CINOC.rglob(pattern):
            rel = path.relative_to(CINOC).as_posix()
            if rel in ASSET_BUDGETS:
                continue
            count = _line_count(path)
            if count >= ASSET_THRESHOLD:
                untracked.append((rel, count))
    assert not untracked, (
        f"\nAssets ≥ {ASSET_THRESHOLD} lignes non surveillés :\n"
        + "\n".join(f"  {p} ({n} lignes)" for p, n in sorted(untracked))
        + "\n\nAjoute-les à ASSET_BUDGETS (budget = current + ~15 %), ou splitte."
    )


def test_budget_table_covers_all_large_files() -> None:
    """Tout fichier ≥ THRESHOLD lignes doit avoir une entrée justifiée.

    Empêche un fichier nouveau ou subitement gros d'échapper à la surveillance.
    """
    untracked: list[tuple[str, int]] = []
    for path in CINOC.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(CINOC).as_posix()
        if rel in FILE_BUDGETS:
            continue
        count = _line_count(path)
        if count >= THRESHOLD:
            untracked.append((rel, count))
    assert not untracked, (
        f"\nFichiers ≥ {THRESHOLD} lignes non surveillés :\n"
        + "\n".join(f"  {p} ({n} lignes)" for p, n in sorted(untracked))
        + "\n\nAjoute-les à FILE_BUDGETS avec budget = current + ~15 %, "
        "ou splitte-les."
    )
