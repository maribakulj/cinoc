# PLAN_INSTRUMENT_AGENTIQUE.md — l'agent voit, cherche et expérimente sur la mise en page

> **Statut : axe ouvert (D-423), exécuté par une boucle autonome**, phase par phase
> (§ 5). L'**état** de chaque phase est tenu au § 6, dans le même commit que la phase.
> Il découle de [`ANALYSE_INSTRUMENT_AGENTIQUE.md`](ANALYSE_INSTRUMENT_AGENTIQUE.md)
> (recommandations R1 → R9), qu'il ne recopie pas, et prolonge
> [`PLAN_STATION.md`](PLAN_STATION.md), dont les garde-fous G1 → G9 restent la loi.

---

## 0. La cible

Aujourd'hui un agent, par MCP, diagnostique très bien **le texte** d'un run. Il ne
**voit** ni ne **cherche** rien de la **segmentation**, de l'**OLR** ou de l'**ordre de
lecture**, alors que le banc les mesure ; il ne peut **varier** aucune expérience ; la
**structure logique** (articles) est dessinée mais jamais mesurée ; et rien ne range les
runs d'une campagne de recherche dans un outil de suivi d'expériences.

**À la fin du plan**, par MCP seulement, un agent :

1. sait ce qu'il peut essayer (moteurs, recettes, profils) ;
2. lit un résultat **avec son incertitude** et sait si deux runs sont comparables ;
3. cherche les **événements de structure** (zone manquée, fusionnée, coupée, traversée,
   parasite, déplacée ; confusion de type) sans plafond, comptes retombant sur le banc ;
4. **regarde** une page avec les zones de la VT et d'un pipeline dessinées, colorées par
   statut, type ou ordre ;
5. regarde et consigne des **découpages sans VT** (inspections) ;
6. lance des **variantes** d'une spec, dans les bornes qu'une personne a déclarées ;
7. lit une mesure de la **structure logique** (liens d'articles) ;

et une personne **exporte** une campagne vers **MLflow** sans qu'aucun chiffre n'y perde
ses effectifs, ses absences ou sa série.

**Ce que le plan n'est pas** : un explorateur d'images généraliste, un zoom profond, un
MCP par HTTP, un second juge. Le `RunResult` reste la seule source des chiffres ; une
métrique nouvelle (I9) enrichit le schéma 8 (D-317), sans passer à 9.

---

## 1. Garde-fous ajoutés à G1 → G9

| # | Principe | Comment il mord |
|---|---|---|
| H1 | **Le dessin ne contredit pas le banc.** Un statut de zone dessiné ou indexé vient de la même bijection et des mêmes relations que les métriques (`match_pages`, `page_relations`, `structure_events`). | À la construction de l'index, les comptes de statuts retombent sur les statistiques publiées des métriques de régions et de lignes ; refus sinon (test). |
| H2 | **Une variante est déclarée par une personne.** L'agent ne choisit qu'à l'intérieur d'une liste blanche (réglage, valeurs permises) posée à côté de la spec. | Réglage hors liste ou valeur hors bornes refusé en le nommant (test) ; le budget est inchangé et commun. |
| H3 | **Exporter, c'est copier, jamais résumer.** Une valeur exportée part avec ses effectifs ; une absence part comme motif, jamais comme 0 ; deux séries ne partagent pas une expérience. | Test sur la correspondance pure, sans MLflow installé. |
| H4 | **Aucun calcul dans un transport.** Chaque outil MCP, option CLI ou route web appelle une fonction `app`. | Garde-fou de parité (table `MCP`), `test_interfaces_thin`. |

---

## 2. Phases

| Phase | Ce qu'on obtient | Recommandation | Dépend de |
|---|---|---|---|
| **I0 Plan** | ce plan, D-423, pointeur au `CLAUDE.md` § 0 | — | — |
| **I1 Catalogue** | outils MCP `engines_list`, `recipes_list`, `profiles_list` | R4 | I0 |
| **I2 Incertitude et comparabilité** | inférence appariée et analyses de rangs lisibles (`cinoc query --inference`, outil `inference`) ; contrôle de comparabilité de deux runs partagé par `cinoc compare` et l'outil `compare` | R3 | I0 |
| **I3 Hygiène des runs d'agent** | cache du `RunResult` dans le serveur MCP (par empreinte de fichier) ; index des erreurs construit à la fin d'un run lancé par l'agent ou le web ; `--repeat` et l'index lisent la même répétition | R8 | I0 |
| **I4 Index de structure** | l'index range, sans plafond, les zones (VT et sortie : boîte, type, statut, paire, rang d'ordre, groupe) et les événements de lignes, localisés ; H1 vérifié ; `cinoc errors structure` (recherche, regroupement) | R2 | I3 |
| **I5 Structure par MCP** | outils `structure_search`, `structure_group` ; procédure `diagnostiquer` étendue à la mise en page | R2 | I4 |
| **I6 Page à calques** | une image de page avec les zones de la VT et d'un pipeline, colorées par statut, type ou ordre : outil `page_image(…, layers, reading)`, route web et lien dans la page Document | R1 | I4 |
| **I7 Inspections par MCP** | outils `inspections_list`, `inspection_image` ; constat d'agent au carnet d'une inspection (statuts d'agent seulement) | R7 | I6 |
| **I8 Variantes** | fichier `<spec>.variants.yaml` (liste blanche) ; `run_plan`/`run_launch` acceptent `settings` ; `cinoc run spec.yaml --variant clé=valeur` lit la même liste ; journal des réglages | R5 | I3 |
| **I9 Structure logique mesurée** | métriques de liens d'articles (rappel à dénominateur de référence, précision), sur les régions appariées ; `level_absent` sans groupes ; rapport, glossaire FR/EN, MCP via `query` | R6 | I4 |
| **I10 Export MLflow** | correspondance pure `RunResult` → enregistrements de suivi (H3) ; extra `[mlflow]` ; `cinoc export mlflow` | R9 | I2 |
| **I11 Bout en bout** | scénario MCP complet sur un corpus de fixture à VT de mise en page ; guide, README, CHANGELOG ; critère de fin vérifié | — | tout |

Ordre d'exécution : I0, I1, I2, I3, I4, I5, I6, I7, I8, I9, I10, I11. Une phase indépendante
peut passer devant une phase bloquée (§ 5.5).

---

## 3. Le détail des phases

### I1 — Catalogue

- Outils de lecture : `engines_list` (moteurs, segmenteurs, briques : statut et raison,
  `engine_statuses`, `segmenter_statuses`, statuts des briques), `recipes_list`
  (`recipe_catalog`), `profiles_list` (`normalization_profiles`). Aucun sondage réseau.
- Parité : `cli:list`. Les fonctions sont celles que `cinoc list` appelle déjà ; s'il
  manque une forme sérialisable, elle va en `app` et la CLI l'utilise aussi.

### I2 — Incertitude et comparabilité

- `app.run_query` : une lecture des payloads `paired_inference` et `rank_analyses` d'un
  run, filtrée par vue, métrique, paire ; chaque ligne avec sa provenance (statut
  confirmatoire / exploratoire / non estimable et son motif, famille, n, graine). Aucun
  calcul : on lit ce que le run publie.
- Transports : `cinoc query RUN --inference [--view --metric]`, outil MCP `inference`.
- **Comparabilité** : une fonction `app` qui confronte deux runs (identité du corpus,
  définitions des vues et profils, politique d'échec, version du protocole, version de
  code) et rend des avertissements nommés ; `cinoc compare` l'imprime, l'outil `compare`
  la rend. Les avertissements déjà rendus par `reports/compare.py` passent par elle (pas
  de seconde définition).

### I3 — Hygiène des runs d'agent

- Cache du `RunResult` dans `build_server`, clé (chemin, taille, `mtime_ns`), borné en
  nombre ; un fichier remplacé est relu.
- Fin d'un job (`JobRunner`) : si la spec note une métrique indexable, construire l'index
  depuis l'archive du job (même fonction que `cinoc errors build`) ; un échec
  d'indexation est journalisé et dit par `run_status`, il n'efface pas le run.
- `--repeat` : l'index et le rapport désignent la même répétition (test rouge d'abord,
  `PLAN_STATION.md` § 6).

### I4 — Index de structure

- À la construction de l'index, pour chaque vue qui note la mise en page : les zones de la
  VT et de chaque sortie (boîte en pixels de la page, catégorie commune, statut de
  `layout_views._statuses`, paire, rang dans l'ordre de lecture, groupe logique) et les
  événements de `structure_events` (indices de lignes et leurs boîtes). Toutes les pages,
  sans plafond — les plafonds du rapport restent les siens.
- **H1** : les paires comptées retombent sur la statistique publiée de
  `region_detection` ; les événements de lignes sur celles des métriques de lignes
  publiées. Sinon l'index est refusé, comme pour le texte (G2).
- Schéma de l'index relevé ; empreinte (G3) étendue aux nouvelles tables.
- `cinoc errors structure search|group RUN` (filtres : vue, pipeline, document, statut,
  événement, catégorie VT / sortie).

### I5 — Structure par MCP

- `structure_search`, `structure_group` (par statut, événement, catégorie, confusion de
  types VT → sortie, document, pipeline), paginés, avec provenance.
- `diagnostiquer` : une étape « mise en page » (groupes d'événements, pages les plus
  touchées, regarder la page à calques) — l'image avant toute conclusion (G9).

### I6 — Page à calques

- `adapters.images` : dessiner des boîtes (contour, remplissage léger, couleur par classe)
  sur la vignette d'une page — Pillow, extra `[images]`, dégradé dit sans lui.
- `app` : `layered_page(result_path, document, layers, reading)` lit les zones dans
  l'index de structure, choisit la légende, rend les octets JPEG et la légende.
- Transports : outil `page_image(run, document, layers=None, reading="status")` (sans
  `layers` : la page nue, comportement actuel) ; route
  `GET /reports/{name}/layers/{document_id}` appelée par la page Document.

### I7 — Inspections par MCP

- `inspections_list`, `inspection_image(name, document, layers)` (mêmes dessins, sans
  statut : rien n'est apparié) ; `note_add` accepte une inspection, statuts d'agent
  seulement (« découpage bon » reste aux personnes, D-422).
- Parité : routes `GET /inspections/{name}` et son image.

### I8 — Variantes

- Fichier `<spec>.variants.yaml` posé par la personne : pour chaque réglage permis,
  `pipeline.étape.réglage` et ses valeurs (liste) ou bornes (nombre). Lu en `app`
  (`apply_variant(spec, variants, settings) → RunSpec`), validé contre `PARAMS`.
- `run_plan(spec, settings)`, `run_launch(spec, settings)` ; le nom du run porte un
  condensé des réglages ; le journal les écrit.
- CLI : `cinoc run spec.yaml --variant clé=valeur` (même fonction, même fichier).

### I9 — Structure logique mesurée

**Bloquée (D-432) : sans consommateur réel.** Aucun segmenteur du socle, aucune lecture
ALTO et aucun corpus du dépôt ne produit de groupes d'articles dans l'ordre de lecture ;
la métrique ne mesurerait que des sorties PAGE précalculées contre une VT PAGE groupée,
qu'aucun corpus identifié ne fournit. Question au mainteneur : § 7, 2.

Définition **contre-expertisée** (agent `scientific-reviewer`, D-432), prête à coder dès
qu'un corpus la demande. Elle corrige la première :

- **Articles**, par page : si la suite racine est un unique groupe non ordonné (PAGE
  `UnorderedGroup` racine), ses membres ; sinon, les éléments de la suite racine. Un
  `OrderGroup` est un article qui porte toutes ses unités, à toute profondeur (un
  article à colonnes reste un article) ; un identifiant nommé hors groupe — un
  `ComposedBlock` compris, contenant physique et non article — donne un singleton par
  unité. Niveau article de la VT : au moins un article est un groupe ; **sinon `None`**
  (`level_absent`) pour les deux métriques.
- **Univers** : les unités de la VT appariées **et** nommées par l'ordre de la VT (une
  région non nommée n'est rangée par la VT dans aucun article, comme pour Kendall).
  Côté sortie, une unité non nommée est un singleton.
- **Liens** : paires non ordonnées de l'univers ; tp = même article dans la VT et
  partenaires dans le même article de sortie ; fn, fp de même. Pas de lien entre pages.
- **`article_links`** = `MatchCounts(tp, fp, fn)` (F1, précision, rappel comme
  `region_detection`) ; **`article_exact_regions`** = `Proportion` — unités de la VT
  nommées par l'ordre dont l'ensemble des voisins d'article dans l'univers est le même
  dans la sortie, sur toutes les unités nommées : le compagnon par région qui corrige
  le poids quadratique des paires (un gros article gardé ne masque pas dix petits
  éclatés) et tient lieu de couverture (une région non appariée y est un échec).
- **Une sortie sans groupe n'est pas un niveau absent** : ses régions sont des singletons,
  elle rend `MatchCounts(0, 0, fn)`. Lire l'absence dans le contenu, page par page,
  noterait un OLR sur les seules pages qu'il groupe (biais de sélection) ; si les zéros
  des segmenteurs gênent, ce sera un **fait déclaré** de l'étape, à son consommateur.
- Catégorie exploratoire, unité région ; rapport (vue structure), glossaire FR/EN,
  lisible par `query`. Cas adversariaux à écrire d'abord : racine non ordonnée, sortie
  plate, tout fusionné, VT sans groupe, région non nommée, un gros article et dix petits,
  article à colonnes, `ComposedBlock` racine, additivité entre pages.

### I10 — Export MLflow

- `app` : `tracking_runs(result) → tuple[TrackingRun, ...]`, pure, sans MLflow : un run
  parent par run Cinoc, un enfant par pipeline ; expérience nommée par la série
  (corpus, profil, politique, qualité) ; params (spec, code, corpus, empreinte racine de
  l'archive si fournie) ; métriques sœurs `support`, `expected`, et bornes d'intervalle
  quand le run les publie ; absences en tags ; inférence appariée en artefact JSON.
- `adapters/storage` : un éditeur MLflow (extra `[mlflow]`), importé à l'appel.
- CLI : `cinoc export mlflow RUN.json [--tracking-uri] [--report r.html]`. Pas d'outil
  MCP (un agent n'en a pas l'usage avant qu'un cas le demande).

### I11 — Bout en bout

- Un test qui joue, par une vraie session client MCP en mémoire, sur un corpus de fixture
  à VT ALTO/PAGE avec groupes : `engines_list` → `run_overview` → `inference` →
  `structure_group` → `page_image` à calques → `note_add` ; puis l'export MLflow de la
  correspondance (sans MLflow).
- `docs/guide.md` (section agent), `README.md` (commandes), `CHANGELOG.md`, état § 6.

---

## 4. Critère de fin

- [ ] Chaque phase I1 → I11 livrée, `make check-fast` complet vert à chacune. *Toutes
  sauf I9, qui attend un corpus (§ 7, 2) ; vert à chacune des autres.*
- [x] H1 vérifié sur le corpus de référence et sur la fixture de mise en page (D-427,
  D-434 : `test_mcp_end_to_end`).
- [x] Parité CLI ⇄ web ⇄ MCP verte ; aucun outil MCP sans pendant.
- [x] Un agent ne peut ni sortir d'une liste de variantes, ni relever un budget, ni poser
  un statut réservé, ni agir en mode public (tests).
- [x] Le rapport autonome d'un run existant est inchangé, hormis la ligne de structure
  logique (I9) quand la VT a des groupes. *Vérifié en D-434 : le rapport de démo d'avant
  le plan et d'après ne diffère que par sa provenance.*

---

## 5. Règles de la boucle autonome

1. Lire § 6, prendre la **première phase non livrée** dont les dépendances sont livrées ;
   une phase par itération (une longue peut s'étaler, état « en cours » au § 6).
2. Branche **`claude/brave-allen-d5ub7b`** (celle de la session) ; jamais de push
   ailleurs ; pas de PR sans demande. Tests rouges d'abord quand c'est possible ; code ;
   docs ; **`make check-fast` complet** vert avant chaque push.
3. Chaque phase : une décision `D-4xx` au journal de `MIGRATION_PLAN.md`, une entrée au
   `CHANGELOG.md` (`[Non publié]`), le § 6 à jour, **dans le même commit** que le code.
4. Discipline `CLAUDE.md` : couches, budgets de fichier, zéro shim, pas de surface sans
   consommateur (le consommateur de chaque phase est nommé au § 2), parité des transports.
5. **Bloqué** (décision du mainteneur, ressource absente) ⇒ écrire la question au § 7,
   passer à la phase indépendante suivante ; tout bloqué ⇒ arrêter la boucle et le dire.
6. Jamais : contourner un refus de permission, appeler un moteur facturé, sonder le
   réseau public hors test marqué, publier un secret, affaiblir un test pour le passer.
7. **Mémoire = fichiers** : l'état tient dans ce plan, le journal `D-4xx` et l'historique
   git ; une session fraîche reprend en lisant `CLAUDE.md` puis ce plan.
8. Fin : toutes les phases livrées et § 4 vérifié ⇒ arrêter la boucle et rendre compte.

---

## 6. État

| Phase | État | Décision | Commit |
|---|---|---|---|
| I0 Plan | livrée | D-423 | — |
| I1 Catalogue | livrée | D-424 | — |
| I2 Incertitude et comparabilité | livrée | D-425 | — |
| I3 Hygiène des runs d'agent | livrée | D-426 | — |
| I4 Index de structure | livrée | D-427 | — |
| I5 Structure par MCP | livrée | D-428 | — |
| I6 Page à calques | livrée | D-429 | — |
| I7 Inspections par MCP | livrée | D-430 | — |
| I8 Variantes | livrée | D-431 | — |
| I9 Structure logique mesurée | bloquée | D-432 | § 7, 2 |
| I10 Export MLflow | livrée | D-433 | — |
| I11 Bout en bout | livrée | D-434 | — |

## 7. Questions ouvertes au mainteneur

Valeurs par défaut appliquées tant qu'il n'a pas tranché :

1. **Nom et place de l'export** : `cinoc export mlflow` (nouvelle commande) plutôt qu'une
   option de `cinoc history` ou de `cinoc archive`. *Défaut : nouvelle commande `export`,
   qui pourra accueillir un autre outil de suivi si un usage le demande.*
2. **I9 — un corpus pour la structure logique** (D-432). La métrique est définie et
   contre-expertisée (§ I9), mais rien ne la consomme : il faut un corpus réel dont la VT
   PAGE groupe ses régions en articles dans l'ordre de lecture, et au moins une sortie à
   groupes à comparer. Les VT de presse portent souvent l'article ailleurs (`structMap`
   METS logique pour l'ALTO, attribut `custom` de Transkribus) : lire ces encodages
   serait un autre chantier. *Défaut : I9 attend ; la boucle passe à I10 puis à I11,
   qui vérifie le critère de fin hors I9.*
