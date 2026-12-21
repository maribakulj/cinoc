"""Garde-fou : **le web ne fait aucune capacité que la CLI ne sache faire**.

La règle, et la distinction qui la rend applicable :

* une **capacité** — importer un corpus, savoir quels moteurs sont disponibles,
  exporter un ALTO — doit exister des **deux** côtés, et le contrôle va **dans
  les deux sens** : :data:`PARITE` (chaque route web a son pendant CLI) et
  :data:`PARITE_CLI` (chaque commande a son pendant web) ;
* un **transport** — SSE, CSRF, une page HTML, servir un fichier déjà produit —
  n'a pas à être dupliqué. L'équivalent CLI de « suivre la progression en SSE »
  est stdout, pas une seconde implémentation ;
* et, **troisième sens** (D-257), une route doit être **atteignable depuis la
  page**, ou dire pourquoi elle ne l'est pas : :data:`FRONT`. Les deux premiers
  sens regardent route ⇄ CLI. Aucun ne regardait route ⇄ navigateur, et une
  capacité entière — les **recettes** — est passée par ce trou : livrée en
  ``app``, au routeur, en CLI, testée, documentée, et jamais appelée par le
  front. Elle portait pourtant un statut de parité parfaitement valide.

**Pourquoi un test et pas une intention.** L'app web a grandi pendant que la CLI
suivait de loin, et personne ne l'a vu : au moment d'écrire ce garde-fou, huit
capacités d'acquisition de corpus et quatre d'introspection n'existaient qu'en
web. C'est la même dérive que le statut périmé de ``CLAUDE.md`` §0, et elle se
soigne pareil — par un contrôle mécanique, pas par de la vigilance.

**Comment il mord.** Chaque route de l'app doit avoir une entrée dans
:data:`PARITE`. Ajouter une route sans statuer sur son pendant CLI rend la CI
rouge. Une dette doit en plus être **déclarée** dans :data:`DETTES` avec ce qui
la ferme : on peut donc en porter, jamais en accumuler par inadvertance.

Le modèle est celui de ``test_file_budgets`` : la valeur porte le fait
vérifiable, le commentaire au-dessus porte le *pourquoi*.
"""

from __future__ import annotations

import tempfile
from functools import lru_cache
from pathlib import Path

from cinoc.interfaces._cli_parser import SUBCOMMANDS

#: Dettes connues : identifiant → ce qui la ferme. Une entrée ici est un
#: engagement, pas une excuse ; la liste ne doit que rétrécir.
#:
#: Dettes connues : identifiant → ce qui la ferme.
#:
#: **Vide.** Les cinq dettes ouvertes par D-224 (sens web → CLI) sont fermées par
#: D-225→D-227, et `correction-web` (sens CLI → web) par D-229. Le dictionnaire
#: reste : c'est lui qui rend une nouvelle dette *déclarable*, donc visible et
#: datée, plutôt que tolérée en silence — comme l'a été pendant des mois
#: l'absence de surface web de la post-correction.
DETTES: dict[str, str] = {
    # `revue-station` (D-405) est fermée par les pages Erreurs (D-408) et
    # Document (D-409) : une personne lit l'index sur des pages, et les routes
    # JSON sont déclarées pour ce qu'elles sont, des surfaces d'agents.
    # Fermées par D-299 (S27) : `spec-web` (la porte « spec complète » reçoit
    # une zone de dépôt sur la page d'une instance privée, et se ferme en mode
    # public) et `annulation-web` (le bouton « Arrêter » du suivi de run) sont
    # fermées. Le dictionnaire était vide de D-299 à D-405.
}

#: Route → statut. Trois formes, et trois seulement :
#: ``"transport"`` · ``"cli:<sous-commande>"`` · ``"dette:<identifiant>"``.
PARITE: dict[str, str] = {
    # --- Pages HTML et sondes : du transport, par nature. ---------------------
    "GET /": "transport",
    "GET /benchmark": "transport",
    "GET /health": "transport",
    # --- Pages qui portent une capacité, pas seulement un rendu. -------------
    # `/library` expose le catalogue HTR-United et la découverte des datasets
    # curés : de la **découverte de corpus**, pas de la mise en page.
    "GET /library": "cli:corpus",
    "GET /engines": "cli:list",
    "GET /history": "cli:history",
    # Deux runs servis côte à côte : `cinoc compare`, par la même fonction
    # (`reports.compare.compare_runs`).
    "GET /compare": "cli:compare",
    # Les pages d'un run et leur taux : les observations que trie
    # `cinoc query --order` ; leurs avis, `cinoc notes list`.
    "GET /reports/{name}/pages": "cli:query",
    # La synthèse d'un run : les agrégats publiés, choisis pour la première
    # lecture ; `cinoc query` les rend tous, `cinoc report` le rapport entier.
    "GET /reports/{name}/summary": "cli:query",
    # --- Acquisition de corpus. ----------------------------------------------
    # `cinoc corpus import <source>` appelle **les mêmes** builders que ces
    # routes ; seule la destination change (dossier + `corpus.yaml` au lieu d'un
    # store serveur indexé par id).
    "POST /api/corpus": "cli:corpus",
    "POST /api/corpus/import/iiif": "cli:corpus",
    "POST /api/corpus/import/escriptorium": "cli:corpus",
    "POST /api/corpus/import/gallica": "cli:corpus",
    "POST /api/corpus/import/huggingface": "cli:corpus",
    "POST /api/corpus/import/curated": "cli:corpus",
    # Supprimer : le corpus d'une CLI **est** un dossier, et l'effacer relève du
    # système de fichiers. Fournir un `cinoc corpus rm` doublerait `rm -rf` sans
    # rien garantir de plus. Le web, lui, a besoin de la route parce que son
    # store est un registre serveur que l'utilisateur ne peut pas atteindre.
    "DELETE /api/corpus/{corpus_id}": "transport",
    # --- Introspection. ------------------------------------------------------
    # Mêmes sondes de la couche `app` : le web les rend en HTML, `cinoc list`
    # en texte. L'aperçu de normalisation est `cinoc list profiles --preview`,
    # sans persistance des deux côtés.
    "GET /api/models/{model_provider}": "cli:list",
    "POST /api/normalization/preview": "cli:list",
    # --- Lancement et suivi d'un run. ----------------------------------------
    # Une file de recettes, de la page comme de `cinoc run CORPUS --recipe NOM`
    # (`--brick`, `--set`, `--with`) : la même fonction, `plan_recipe_run` — le
    # seul constructeur de pipeline depuis D-298. `cinoc run` accepte en plus
    # un `RunSpec` complet ; le web, par la porte « spec complète » ci-dessous.
    "POST /api/runs": "cli:run",
    # Valider avant de lancer : `cinoc run --check` relit la spec, affiche
    # le plan et n'exécute rien — une spec de benchmark engage des appels
    # facturés.
    "POST /api/runs/config": "cli:run",
    "POST /api/runs/plan": "cli:run",
    # Le catalogue de recettes (`cinoc list recipes`), et la porte « spec
    # complète » qui donne au web le graphe entier, que la CLI avait déjà par
    # son YAML — sur une instance privée : fermée en mode public (D-299), où
    # seule une file bornée s'exécute. La correction d'un ALTO n'a plus de
    # route à part : c'est la recette `alto_corrige`, lancée par
    # `POST /api/runs` (D-298).
    "GET /api/recipes": "cli:list",
    # K3b (D-450) : la déclaration `transcription:` du corpus et un profil défini par
    # une vue (`custom_profile`) sont des champs de la spec : la porte « spec
    # complète » et `cinoc run SPEC.yaml` les lisent, les contrôlent (`--check`) et
    # les avertissent par les mêmes fonctions d'`app`. Le formulaire web de
    # recettes ne construit que des vues à profil intégré : il ne les offre pas, et
    # le dit ici plutôt que de les omettre en silence. L'aperçu de normalisation
    # (`cinoc list profiles --preview`) accepte la clé `conventions`.
    # D-452 : les `probes:` d'un document du corpus (sondes de fidélité) suivent la
    # même règle : champ de la spec, contrôlé par `--check`, absent du formulaire.
    # K4 (D-451) : l'échelle de taux (`ladder:` d'une vue, ou celle des conventions
    # que la VT déclare) est de même un champ de la spec ; `plan_run` et le run la
    # développent en vues, pour les deux transports. Le formulaire de recettes n'en
    # offre pas.
    # K4b, K5b (D-454) : `evaluation.risk_profile` (chaîne de référence, seuil de
    # troncature) et l'analyse `error_shares` qu'il exige suivent la même règle :
    # champs de la spec, contrôlés par `--check`, que la CLI nomme aussi par
    # `--analyses error_shares` ; le formulaire de recettes ne les offre pas.
    "POST /api/runs/spec": "cli:run",
    # L'état d'un job, son annulation et son flux d'événements n'existent que
    # parce que le web exécute **en arrière-plan**. En CLI le run est au premier
    # plan : la progression va sur stdout, l'annulation est Ctrl-C (coopérative,
    # même mécanisme `RunControl` en dessous).
    "GET /api/runs/{job_id}": "transport",
    "POST /api/runs/{job_id}/cancel": "transport",
    "GET /api/runs/{job_id}/events": "transport",
    # --- Segmentation. -------------------------------------------------------
    # `cinoc hybrid --segment-only` écrit un LAYOUT par page, relisible par
    # `precomputed_layout`. L'« aperçu » web est le rendu de ce même LAYOUT :
    # côté CLI le fichier **est** l'aperçu, on l'ouvre avec ses outils.
    "POST /api/segmentation/run": "cli:hybrid",
    "GET /api/segmentation/preview": "cli:hybrid",
    # Sert une image du store serveur : transport pur (en CLI, le fichier est
    # déjà sur le disque de l'utilisateur).
    "GET /api/segmentation/{seg_id}/image": "transport",
    # --- Rapports. -----------------------------------------------------------
    # Servir un rapport déjà produit est du transport ; le **produire** est
    # `cinoc run`, et le bundle dossier est `--report-dir`.
    "GET /reports/{name}": "transport",
    "GET /reports/{name}/bundle.zip": "cli:run",
    # Saveur **servie** : la page ne porte que des URL, ces routes produisent
    # les vignettes à la demande. Du transport — l'équivalent en ligne de
    # commande n'est pas une commande de plus mais l'autre saveur,
    # `cinoc run --report-dir`, qui écrit les mêmes dérivés sur disque.
    "GET /reports/{name}/image/{document_id}": "transport",
    "GET /reports/{name}/facsimile/{document_id}": "transport",
    "GET /reports/{name}/alto.zip": "cli:run",
    # Interroger un run servi (D-405) : `cinoc query` appelle la même fonction,
    # `cinoc.app.run_query.answer`, sur un fichier.
    "GET /api/reports/{name}/query": "cli:query",
    # L'index des erreurs d'un run servi (D-406) : `cinoc errors search`. Le
    # construire reste en CLI (`cinoc errors build`), qui a la spec et le cache.
    "GET /api/reports/{name}/errors": "cli:errors",
    # Une note de personne au carnet (D-410) : `cinoc notes add`.
    "POST /api/reports/{name}/notes": "cli:notes",
    # La page Erreurs (D-408) lit le même index, par la même fonction.
    "GET /reports/{name}/errors": "cli:errors",
    # Trier, recalculer, juger (D-443) : la même sélection en entier (`cinoc errors
    # search --csv`), les taux par type (`rates`), un avis sur plusieurs (`judge`).
    "GET /reports/{name}/errors.csv": "cli:errors",
    "GET /reports/{name}/error-rates": "cli:errors",
    "GET /api/reports/{name}/error-rates": "cli:errors",
    "POST /api/reports/{name}/judgements": "cli:errors",
    # Un document sous une vue (D-409) : `cinoc errors search --document`.
    "GET /reports/{name}/document/{document_id}": "cli:errors",
    # L'image d'une ligne découpée dans la page, comme le fac-similé.
    "GET /reports/{name}/line/{document_id}": "transport",
    # La page à calques (D-429) : les zones de l'index dessinées sur la page, comme
    # l'outil MCP `page_image` avec `layers` ; un dérivé d'image, du transport.
    "GET /reports/{name}/layers/{document_id}": "transport",
    # Juger des découpages (D-422) : l'inspection que `cinoc inspect --json` a
    # enregistrée, servie ; un avis, la capacité de `cinoc notes add`.
    "GET /inspections/{name}": "cli:inspect",
    "GET /inspections/{name}/image/{document_id}": "transport",
    "POST /api/inspections/{name}/notes": "cli:notes",
}


@lru_cache(maxsize=1)
def _web_routes() -> frozenset[str]:
    """Les routes réellement servies, lues dans le schéma OpenAPI de l'app.

    Lues de l'app **construite**, pas d'une expression régulière sur la source :
    une route montée par un routeur, une redirection ou un `include_router`
    échapperait à un grep, et c'est précisément la route oubliée qu'on cherche.
    """
    from cinoc.interfaces.web.app import create_app

    base = Path(tempfile.mkdtemp(prefix="cinoc-parite-"))
    app = create_app(
        reports_dir=base / "reports",
        uploads_dir=base / "uploads",
        data_dir=base / "data",
    )
    chemins = app.openapi()["paths"]
    return frozenset(
        f"{methode.upper()} {chemin}"
        for chemin, methodes in chemins.items()
        for methode in methodes
    )


def test_every_route_has_a_declared_counterpart() -> None:
    """Aucune route hors table, aucune entrée orpheline."""
    routes, declarees = _web_routes(), frozenset(PARITE)
    non_declarees = sorted(routes - declarees)
    fantomes = sorted(declarees - routes)
    assert not non_declarees, (
        f"routes web sans statut de parité : {non_declarees}. Déclare pour "
        "chacune si la CLI la couvre (`cli:<commande>`), si c'est du transport "
        "(`transport`), ou si c'est une dette (`dette:<id>`, à inscrire aussi "
        "dans DETTES)."
    )
    assert not fantomes, (
        f"entrées de parité sans route correspondante : {fantomes}. La route "
        "a été renommée ou retirée — mets la table à jour."
    )


def test_statuses_are_well_formed() -> None:
    mauvais = {
        route: statut
        for route, statut in PARITE.items()
        if statut != "transport"
        and not statut.startswith(("cli:", "dette:"))
    }
    assert not mauvais, (
        f"statuts hors grammaire : {mauvais}. Trois formes seulement — "
        "'transport', 'cli:<sous-commande>', 'dette:<identifiant>'."
    )


def test_declared_cli_counterparts_exist() -> None:
    """Un pendant CLI qui n'existe pas est pire qu'une dette : il la cache."""
    inconnues = sorted(
        {
            statut.removeprefix("cli:")
            for statut in PARITE.values()
            if statut.startswith("cli:")
        }
        - set(SUBCOMMANDS)
    )
    assert not inconnues, (
        f"sous-commandes citées mais inexistantes : {inconnues}. "
        f"Surface réelle : {sorted(SUBCOMMANDS)}."
    )


#: Sous-commande CLI → statut, dans l'autre sens. Trois formes :
#: ``"web:<route>"`` · ``"cli-only: <raison>"`` · ``"dette:<identifiant>"``.
#:
#: **Pourquoi la table symétrique.** La première version de ce garde-fou ne
#: regardait que web → CLI, parce que c'est le manque qu'on venait de constater.
#: Un contrôle unidirectionnel laisse l'autre sens dériver exactement pareil — et
#: c'était déjà le cas : `cinoc correct` existait depuis des mois sans surface
#: web, sous la forme d'un « arbitrage à rendre » que rien ne rappelait.
PARITE_CLI: dict[str, str] = {
    # Le run de démonstration est ce que lance `POST /api/runs` sans concurrent.
    "demo": "web:POST /api/runs",
    # `run --offline` (D-279) — re-noter une archive sans aucun appel — est une
    # **capacité CLI seule, assumée** : une archive est un dossier sur le disque
    # de qui re-note (P5h : un tiers télécharge la campagne publiée), avec la
    # spec qui l'a produite. Le web garde l'archive de chacun de ses runs
    # (`JobRunner`, `<data_dir>/archives/<job>`), mais n'en reçoit pas et n'en
    # sert pas : la re-noter se fait sur le serveur, par la CLI. Une option, pas
    # une sous-commande — d'où ce commentaire plutôt qu'une ligne de la table.
    "run": "web:POST /api/runs",
    # `hybrid` et `correct` sont deux recettes (`segmentation_puis_lecture`,
    # `alto_corrige`) lancées par la même fonction que la file de la page.
    "hybrid": "web:POST /api/runs",
    # `corpus standardize` (D-299) est le seul verbe sans pendant web, et c'est
    # assumé : il **produit** un dataset curé sur le disque du curateur, que
    # `scripts/publish_dataset.py` pousse sur HuggingFace (jeton d'écriture,
    # hors du produit) et que `/library` découvre ensuite. Sur le serveur, il
    # écrirait un dossier que personne ne pourrait publier. Le verbe
    # n'appelle aucune route ; la sous-commande garde le statut de ses imports.
    # `corpus qc` (D-318) est dans le même cas : il **lit en place** un corpus de
    # contrôle de segmentation de milliers de pages, rangé sur le disque de qui
    # l'analyse, et écrit son YAML à côté ; le téléverser sur le serveur pour le
    # relire n'aurait pas de sens. Le `--check` et le run, eux, ont leur route.
    "corpus": "web:POST /api/corpus",
    "list": "web:GET /engines",
    "history": "web:GET /history",
    # Le rapport autonome embarque son propre comparateur (client-side, sans
    # réseau) : la « route » du web est celle qui sert ce rapport.
    "compare": "web:GET /reports/{name}",
    # `serve` **est** le web : lui chercher un pendant web n'aurait pas de sens.
    "serve": "cli-only: c'est la commande qui démarre l'app web.",
    # `archive` (K4, tranche 3) : sceller, vérifier, réévaluer, reproduire une
    # archive BagIt. Une archive est un **objet de fichiers** — un dossier qu'on
    # publie, qu'on télécharge, dont on compare l'empreinte racine —, pas une
    # page : le web ne la sert pas et n'en reçoit pas. Une seule capacité
    # (`cinoc.app.archive.Archive`), appelée par les quatre verbes.
    "archive": "cli-only: une archive est un dossier BagIt publié et vérifié "
    "par son empreinte racine, jamais une page ni une route.",
    # `inspect` (D-419) lit **en place** des dossiers d'images et de découpages que
    # l'utilisateur a sur son disque, et écrit un HTML autonome : aucune route.
    "inspect": "web:GET /inspections/{name}",
    "correct": "web:POST /api/runs",
    "query": "web:GET /api/reports/{name}/query",
    "errors": "web:GET /api/reports/{name}/errors",
    "notes": "web:POST /api/reports/{name}/notes",
    # `mcp` **est** le transport MCP, comme `serve` est le web : il démarre le
    # serveur ; ses outils ont chacun leur ligne dans la table `MCP`.
    "mcp": "cli-only: c'est la commande qui démarre le serveur MCP.",
    # `export` (I10, D-433) copie un run vers un suivi d'expériences que la
    # personne héberge (MLflow) : une écriture vers un service tiers, avec ses
    # accès, lancée de sa machine — pas une page ni une route de l'app.
    "export": "cli-only: une copie vers un suivi d'expériences tiers, lancée "
    "avec ses accès, jamais une page ni une route.",
}


#: Outil MCP → la commande ou la route qui porte **la même** capacité (D-405).
#: Une forme : ``"cli:<sous-commande>"`` ou ``"web:<route>"``. Un agent n'a pas
#: de capacité à lui : un outil sans pendant serait une lecture que ni une
#: personne au terminal ni la page ne pourraient refaire.
MCP: dict[str, str] = {
    # La liste des rapports : celle de la page d'accueil.
    "runs_list": "web:GET /",
    "run_overview": "cli:query",
    "query": "cli:query",
    "document_detail": "cli:query",
    # La page d'un document : le fac-similé que sert le rapport.
    "page_image": "web:GET /reports/{name}/facsimile/{document_id}",
    "line_image": "web:GET /reports/{name}/line/{document_id}",
    # Le carnet (D-410) : `cinoc notes` écrit une note de personne, l'outil un
    # constat d'agent — mêmes règles, en `app/notebook`.
    "notes_list": "cli:notes",
    "note_add": "cli:notes",
    "compare": "cli:compare",
    # L'inférence publiée (I2, D-425) : `cinoc query --inference`.
    "inference": "cli:query",
    # Le catalogue (I1, D-424) : ce que `cinoc list` imprime, en JSON.
    "engines_list": "cli:list",
    "recipes_list": "cli:list",
    "profiles_list": "cli:list",
    "profile_preview": "cli:list",
    "errors_search": "cli:errors",
    "errors_group": "cli:errors",
    "errors_rates": "cli:errors",
    "structure_search": "cli:errors",
    "structure_group": "cli:errors",
    # Les inspections (I7, D-430) : la page servie d'une inspection — ses
    # pages, ses découpages dessinés, sans statut.
    "inspections_list": "web:GET /inspections/{name}",
    "inspection_image": "web:GET /inspections/{name}",
    # Les actions (D-412), ouvertes par `cinoc mcp --specs-dir` : le même cas
    # d'usage que `cinoc run` (`--check`, `--offline`) et que le suivi web.
    "run_plan": "cli:run",
    "run_launch": "cli:run",
    "run_rescore": "cli:run",
    "run_status": "web:GET /api/runs/{job_id}",
    "run_cancel": "web:POST /api/runs/{job_id}/cancel",
}


def test_every_mcp_tool_has_a_cli_or_web_counterpart() -> None:
    """Les outils déclarés par le serveur sont ceux de la table, et chaque
    pendant cité existe."""
    from cinoc.interfaces.mcp_server import TOOLS

    assert set(TOOLS) == set(MCP), (
        f"outils MCP sans statut : {sorted(set(TOOLS) - set(MCP))} ; "
        f"entrées sans outil : {sorted(set(MCP) - set(TOOLS))}."
    )
    routes = _web_routes()
    for outil, statut in MCP.items():
        forme, _, cible = statut.partition(":")
        assert forme in ("cli", "web"), f"{outil} : statut hors grammaire {statut!r}"
        existe = cible in SUBCOMMANDS if forme == "cli" else cible in routes
        assert existe, f"{outil} : pendant {statut!r} introuvable."


def test_an_agent_cannot_offer_what_only_a_person_decides() -> None:
    """G7 : les statuts qui tranchent sont « humain seulement ». Le schéma de
    l'outil MCP ``note_add`` ne les offre pas, et ``app`` les refuse à un agent
    (``tests/app/test_notebook.py``). Valider un découpage en fait la base d'une
    VT : « découpage bon » tranche aussi (D-422)."""
    from typing import get_args

    from cinoc.app.notebook import PERSON_ONLY, STATUSES
    from cinoc.interfaces.mcp_server import AgentStatus

    assert PERSON_ONLY == {"confirme", "vt_fausse", "decoupage_bon"}
    assert set(get_args(AgentStatus)) == set(STATUSES) - PERSON_ONLY


def _cli_status_targets() -> set[str]:
    """Routes citées par :data:`PARITE_CLI`, sans le préfixe ``web:``."""
    return {
        statut.removeprefix("web:")
        for statut in PARITE_CLI.values()
        if statut.startswith("web:")
    }


def test_every_cli_command_has_a_declared_counterpart() -> None:
    """Aucune commande hors table, aucune entrée orpheline."""
    commandes, declarees = set(SUBCOMMANDS), set(PARITE_CLI)
    non_declarees = sorted(commandes - declarees)
    fantomes = sorted(declarees - commandes)
    assert not non_declarees, (
        f"commandes sans statut de parité : {non_declarees}. Déclare pour "
        "chacune la route web équivalente (`web:<route>`), pourquoi elle n'a de "
        "sens qu'en CLI (`cli-only: …`), ou la dette (`dette:<id>`)."
    )
    assert not fantomes, (
        f"entrées de parité sans commande correspondante : {fantomes}."
    )


def test_cli_statuses_are_well_formed() -> None:
    mauvais = {
        commande: statut
        for commande, statut in PARITE_CLI.items()
        if not statut.startswith(("web:", "cli-only:", "dette:"))
    }
    assert not mauvais, (
        f"statuts hors grammaire : {mauvais}. Trois formes seulement — "
        "'web:<route>', 'cli-only: <raison>', 'dette:<identifiant>'."
    )


def test_declared_web_counterparts_exist() -> None:
    """Une route citée qui n'existe pas cacherait la dette au lieu de la dire."""
    inconnues = sorted(_cli_status_targets() - _web_routes())
    assert not inconnues, (
        f"routes citées mais inexistantes : {inconnues}. "
        "Elles ont été renommées ou retirées."
    )


def test_a_cli_only_command_says_why() -> None:
    """« CLI seulement » sans raison est une dette déguisée."""
    muettes = sorted(
        commande
        for commande, statut in PARITE_CLI.items()
        if statut.startswith("cli-only:")
        and len(statut.removeprefix("cli-only:").strip()) < 15
    )
    assert not muettes, (
        f"« cli-only » sans justification : {muettes}. Écris pourquoi cette "
        "capacité n'a de sens qu'en ligne de commande."
    )
#: Route → **où la page l'atteint**. Quatre formes, et quatre seulement :
#: ``"vue"`` · ``"page:<fichier>"`` · ``"front-absent: <raison>"`` ·
#: ``"dette:<identifiant>"``.
#:
#: **Pourquoi une déclaration et non une détection.** La première rédaction de
#: cette clause devait *lire* le front et prouver l'appel toute seule. Trois
#: règles ont été écrites et mesurées sur les trente-deux routes ; les trois ont
#: échoué, chacune à sa manière. Chercher le chemin littéral rate les URL
#: concaténées (``"/api/corpus/import/" + source``) et celles que le serveur
#: fabrique en f-string (``f"/reports/{quoted}/bundle.zip"``). Élargir au
#: préfixe rend « atteinte » toute route dont un ancêtre l'est. Exiger chaque
#: segment littéral bute sur des mots trop communs — ``corpus``, ``runs``,
#: ``image`` — présents partout. Une quatrième règle aurait sans doute trouvé
#: une quatrième façon de mentir.
#:
#: La forme fiable est celle des deux clauses qui fonctionnent déjà : une
#: **table**. Son pouvoir n'est pas de deviner, c'est d'**exiger une décision au
#: moment où la route est ajoutée** — exactement ce qui manquait. Nommer le
#: fichier plutôt que dire « oui » garde la déclaration vérifiable à la main et
#: utile à la lecture : elle dit *où aller voir*.
FRONT: dict[str, str] = {
    # --- La route **est** la surface : on y arrive par navigation ou par URL.
    "GET /": "vue",
    "GET /benchmark": "vue",
    "GET /library": "vue",
    "GET /history": "vue",
    "GET /compare": "vue",
    "GET /reports/{name}/pages": "vue",
    "GET /reports/{name}/summary": "vue",
    "GET /engines": "vue",
    "GET /reports/{name}": "vue",
    # --- Sonde de déploiement. -----------------------------------------------
    "GET /health": (
        "front-absent: sonde de santé consommée par l'orchestrateur de "
        "déploiement ; lui donner une surface de page n'aurait pas de sens."
    ),
    # --- Appelées par le JavaScript servi au navigateur. ---------------------
    # `corpus.js` concatène la source : `"/api/corpus/import/" + source`, les
    # sources venant des `data-import-source` de `library.html`.
    "POST /api/corpus": "page:static/js/corpus.js",
    "POST /api/reports/{name}/notes": "page:static/js/notebook.js",
    "POST /api/corpus/import/iiif": "page:static/js/corpus.js",
    "POST /api/corpus/import/escriptorium": "page:static/js/corpus.js",
    "POST /api/corpus/import/gallica": "page:static/js/corpus.js",
    "POST /api/corpus/import/huggingface": "page:static/js/corpus.js",
    "POST /api/corpus/import/curated": "page:static/js/corpus.js",
    "DELETE /api/corpus/{corpus_id}": "page:static/js/corpus.js",
    "GET /api/models/{model_provider}": "page:static/js/recipe_steps.js",
    "POST /api/normalization/preview": "page:static/js/benchmark.js",
    "POST /api/runs": "page:static/js/benchmark.js",
    "POST /api/runs/config": "page:static/js/benchmark.js",
    # Le catalogue de recettes : `recipes.js` le lit et pose l'entrée choisie
    # dans la file ; `benchmark.js` lance la file par `POST /api/runs`.
    "GET /api/recipes": "page:static/js/recipes.js",
    # « Ce qui sera lancé », recalculé à chaque changement de la demande.
    "POST /api/runs/plan": "page:static/js/benchmark.js",
    "GET /api/runs/{job_id}": "page:static/js/recipes.js",
    "GET /api/runs/{job_id}/events": "page:static/js/run_follow.js",
    # L'aperçu des régions lit les champs de l'étape de segmentation, que
    # `recipes.js` rend : il vit avec eux (D-299).
    "GET /api/segmentation/preview": "page:static/js/recipes.js",
    "POST /api/segmentation/run": "page:static/js/recipes.js",
    # « Arrêter » sur le suivi de run (annulation coopérative, `RunControl`),
    # et la zone de dépôt d'une spec complète — instance privée seulement :
    # la route est fermée en mode public, la page n'y montre pas la zone.
    "POST /api/runs/{job_id}/cancel": "page:static/js/run_follow.js",
    "POST /api/runs/spec": "page:static/js/benchmark.js",
    # --- URL fabriquées côté serveur, dans le HTML qu'on envoie. -------------
    # Ce sont des appels du front tout autant que les précédents : seul change
    # qui écrit l'URL. `segmentation.py` pose `image_href` dans son fragment,
    # `reports.py` les `src` des vignettes et fac-similés, `home.py` les liens
    # de téléchargement de la page historique.
    "GET /api/segmentation/{seg_id}/image": "page:routers/segmentation.py",
    "GET /reports/{name}/image/{document_id}": "page:routers/reports.py",
    "GET /reports/{name}/facsimile/{document_id}": "page:routers/reports.py",
    "GET /reports/{name}/line/{document_id}": "page:routers/_errors_page.py",
    "GET /reports/{name}/layers/{document_id}": "page:routers/_document_page.py",
    "GET /reports/{name}/document/{document_id}": "vue",
    "GET /inspections/{name}": "vue",
    "GET /inspections/{name}/image/{document_id}": "page:routers/inspections.py",
    "POST /api/inspections/{name}/notes": "page:static/js/notebook.js",
    "GET /reports/{name}/alto.zip": "page:routers/home.py",
    "GET /reports/{name}/bundle.zip": "page:routers/home.py",
    # --- Dettes datées. ------------------------------------------------------
    "GET /api/reports/{name}/query": "front-absent: interroger un run est une "
    "surface d'agents et de scripts (MCP, cinoc query) ; une personne lit les "
    "mêmes observations dans le rapport servi et sur la page Document",
    "GET /api/reports/{name}/errors": "front-absent: la page Erreurs "
    "(GET /reports/{name}/errors) lit la même fonction côté serveur, sans "
    "script ; la route JSON sert les agents et les scripts",
    "GET /reports/{name}/errors": "vue",
    "GET /reports/{name}/error-rates": "vue",
    "GET /reports/{name}/errors.csv": "page:routers/_errors_page.py",
    "POST /api/reports/{name}/judgements": "page:static/js/judgements.js",
    "GET /api/reports/{name}/error-rates": "front-absent: la page des taux "
    "(GET /reports/{name}/error-rates) lit la même fonction côté serveur ; la "
    "route JSON sert les agents et les scripts",
}

#: Racine du front, pour vérifier qu'un fichier déclaré existe.
_WEB = Path(__file__).resolve().parents[2] / "cinoc" / "interfaces" / "web"


def test_every_route_declares_how_the_page_reaches_it() -> None:
    """Aucune route hors table, aucune entrée orpheline."""
    routes, declarees = _web_routes(), frozenset(FRONT)
    non_declarees = sorted(routes - declarees)
    fantomes = sorted(declarees - routes)
    assert not non_declarees, (
        f"routes sans statut de joignabilité : {non_declarees}. Déclare pour "
        "chacune si elle est une page ('vue'), quel fichier du front l'appelle "
        "('page:<fichier>'), pourquoi la page ne l'appelle pas "
        "('front-absent: <raison>'), ou la dette ('dette:<id>')."
    )
    assert not fantomes, (
        f"entrées de joignabilité sans route correspondante : {fantomes}. "
        "La route a été renommée ou retirée — mets la table à jour."
    )


def test_front_statuses_are_well_formed() -> None:
    mauvais = {
        route: statut
        for route, statut in FRONT.items()
        if statut != "vue"
        and not statut.startswith(("page:", "front-absent:", "dette:"))
    }
    assert not mauvais, (
        f"statuts hors grammaire : {mauvais}. Quatre formes seulement — "
        "'vue', 'page:<fichier>', 'front-absent: <raison>', 'dette:<id>'."
    )


def test_declared_front_files_exist() -> None:
    """Un fichier cité qui n'existe pas cacherait l'absence au lieu de la dire."""
    manquants = sorted(
        {
            statut.removeprefix("page:")
            for statut in FRONT.values()
            if statut.startswith("page:")
        }
        - {
            chemin.relative_to(_WEB).as_posix()
            for chemin in _WEB.rglob("*")
            if chemin.is_file()
        }
    )
    assert not manquants, (
        f"fichiers de front cités mais inexistants : {manquants}. "
        "Ils ont été renommés ou retirés."
    )


def test_a_front_absent_route_says_why() -> None:
    """« Pas dans la page » sans raison est une dette déguisée."""
    muettes = sorted(
        route
        for route, statut in FRONT.items()
        if statut.startswith("front-absent:")
        and len(statut.removeprefix("front-absent:").strip()) < 15
    )
    assert not muettes, (
        f"« front-absent » sans justification : {muettes}. Écris pourquoi "
        "aucune page n'appelle cette route."
    )


def test_debts_are_declared_and_none_is_stale() -> None:
    """Chaque dette porte son identifiant **et** ce qui la ferme, dans les deux
    sens : pas de dette non déclarée, pas de dette déclarée puis oubliée."""
    citees = {
        statut.removeprefix("dette:")
        for statut in (*PARITE.values(), *PARITE_CLI.values(), *FRONT.values())
        if statut.startswith("dette:")
    }
    non_declarees = sorted(citees - set(DETTES))
    obsoletes = sorted(set(DETTES) - citees)
    assert not non_declarees, (
        f"dettes citées mais non déclarées : {non_declarees}. Ajoute-les à "
        "DETTES avec la tranche qui les ferme — une dette sans échéance est un "
        "abandon qui n'ose pas dire son nom."
    )
    assert not obsoletes, (
        f"dettes déclarées que plus aucune route ne porte : {obsoletes}. "
        "Elles sont fermées : retire-les de DETTES."
    )
