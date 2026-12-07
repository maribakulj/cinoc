# PLAN_ATELIER.md — Cinoc Atelier : travailler l'OCR et créer des modèles, avec un agent

> **Statut : proposition.** Rien n'est décidé. L'axe s'ouvre (entrée `D-…` au
> `MIGRATION_PLAN.md`, une ligne au § 0 de `CLAUDE.md`, comme l'axe « contrôle
> qualité de la segmentation ») quand les arbitrages du § 9 nécessaires à A1 sont
> rendus. Ce plan ne recopie pas l'état de la route vers la 1.0
> (`PLAN_FIN_MIGRATION.md`) : il s'y raccroche (arbitrage B1).

---

## 0. L'idée

Aujourd'hui, Cinoc est un **banc** : un corpus, des pipelines, un rapport. On s'en
sert une fois la question posée.

L'**atelier** en fait le lieu où l'on travaille l'OCR d'un bout à l'autre, en
boucle :

```
mesurer → comprendre où ça échoue → choisir les pages à corriger → corriger la VT
   ↑                                                                    ↓
adopter ou rejeter ← comparer au témoin ← entraîner ou affiner un modèle ← figer un jeu
```

Une personne mène cette boucle au terminal ou dans l'app web ; un **agent** (tout
client MCP : un assistant de code, une app de bureau) la mène par le même chemin.
L'agent cherche, lance, montre et propose. **Cinoc reste le seul juge** : chaque
chiffre vient de lui, chaque action est tracée, la vérité terrain et les jeux de
test ne bougent pas sans une personne.

Ce que l'atelier **n'est pas** :

- un agent embarqué : Cinoc n'appelle aucun LLM pour se piloter ; l'agent est
  dehors et passe par les mêmes capacités que la CLI ;
- un éditeur d'annotation complet : il corrige du **texte** ; la géométrie se
  corrige dans un outil fait pour (eScriptorium), avec un aller-retour ;
- un service hébergé : il tourne chez l'utilisateur ; le calcul lourd part sur une
  machine distante qu'il déclare ;
- un générateur de prose : rapports, cartes de jeu et cartes de modèle restent des
  fonctions des données (invariant « anti-hallucination », `CLAUDE.md` § 12).

**Ce que ce plan change à `CLAUDE.md`** — à décider avant A1, rien n'est modifié
d'office :

| § de `CLAUDE.md` | Aujourd'hui | Ce que l'atelier demande | Arbitrage |
|---|---|---|---|
| § 1 Ce qu'est Cinoc | un banc d'essai déterministe | un banc, **et** la boucle de travail qui l'entoure (données, entraînement, décision) ; le banc reste le juge | B1 |
| § 8.4 Capacités et transports | une capacité = une fonction `app`, **deux** transports minces (CLI, web) | **trois** transports (CLI, web, MCP), et un statut « humain seulement » pour ce que l'agent ne doit pas faire | B9 |
| § 12 Déterminisme | même spec + même corpus + même code → mêmes artefacts | inchangé pour l'évaluation ; un entraînement est **traçable et rejouable**, pas identique au bit près ; un modèle entre au banc par son empreinte | B2 |
| § 3 Point d'extension unique | les briques de pipeline seulement | **inchangé** : les entraîneurs restent internes | B3 |

---

## 1. Six parcours — ils définissent la V1

| # | Parcours | Ce que fait l'utilisateur (ou l'agent) | Ce que Cinoc garantit |
|---|---|---|---|
| P1 | **Diagnostiquer** un pipeline sur un corpus | lance un banc, cherche les pages et les zones qui coûtent, les regarde, compare deux runs | chaque chiffre a sa provenance (run, vue, métrique, intervalle) ; une page se voit en image |
| P2 | **Contrôler une production** à l'échelle (des milliers de pages Gallica) | trie les pages à resegmenter, inspecte un échantillon, exporte la liste | le tri est celui de l'axe QC (`PLAN_QC_SEGMENTATION.md`), jamais une seconde définition |
| P3 | **Constituer un jeu d'entraînement** | importe, pré-annote, choisit les pages à relire, relit, découpe, fige | aucune fuite entre entraînement et test ; chaque ligne a sa provenance ; le jeu est versionné et scellé |
| P4 | **Entraîner ou affiner** un modèle | déclare un entraînement, l'envoie sur une machine, le suit | le manifeste d'entraînement permet de le rejouer ; le coût est annoncé avant |
| P5 | **Décider** | compare le candidat à son témoin sur le jeu de test figé, l'adopte ou non | inférence confirmatoire seulement pour une famille déclarée avant ; contamination détectée ; carte de modèle sans prose |
| P6 | **Travailler avec un agent** | mène P1 à P5 par MCP, avec des procédures écrites | l'agent ne peut ni modifier la VT, ni toucher un jeu de test figé, ni dépasser un budget |

**Critère de sortie de chaque parcours** : il tourne sur le **paquet installé**, de
bout en bout, et un test le couvre (`tests/installed/`), comme les trois parcours de
la 1.0.

---

## 2. Ce qui existe déjà

L'atelier s'appuie sur des capacités livrées ; il n'en recrée aucune.

| Brique existante | Sert à | Parcours |
|---|---|---|
| `cinoc run` (spec, recettes, `--resume-dir`, `--offline`), `JobRunner` (runs du web en tâche de fond, annulation) | lancer et renoter un banc | P1, P2, P5 |
| `RunResult`, vues, statistiques suffisantes, inférence confirmatoire par famille déclarée (`tests/adversarial/CONTRATS.md`) | mesurer et décider | P1, P5 |
| `cinoc compare`, `cinoc history` | comparer deux runs, suivre un pipeline | P1, P5 |
| `cinoc corpus import` (IIIF, Gallica, eScriptorium, HuggingFace, ZIP), `standardize` | importer des pages et leur VT | P3 |
| `app/filiation.py`, axe QC (couverture de la VT, filiation, attribution, tri) | détecter une VT qui descend d'une sortie ; trier des milliers de pages | P2, P3, P5 |
| `adapters/quality` (`dalembert` : estimation de qualité ; `text_confidences`), section « entre moteurs », vote ROVER | choisir quoi relire | P3 |
| `cinoc archive seal/verify/rescore/reproduce` (BagIt) | sceller un jeu, rejouer une mesure | P3, P5 |
| Briques `kraken`, `tesseract`, `doclayout_yolo`, `pp_doclayout`, `ollama`, `cli_layout`… | faire tourner un modèle produit par l'atelier | P5 |
| Vues de mise en page (`layout_views`, D-335), dessin des erreurs | voir une page | P1, P2 |
| Garde-fou de parité web ⇄ CLI ⇄ page (`tests/guardrails/test_web_cli_parity.py`) | garder une capacité = une fonction `app` | P6 |

---

## 3. Principes — les garde-fous de l'atelier (non négociables)

| # | Principe | Comment il mord |
|---|---|---|
| G1 | **Les chiffres viennent de Cinoc.** Un outil renvoie toujours la provenance de ce qu'il dit (run, vue, métrique, n, intervalle). | Aucun outil ne renvoie un nombre sans provenance ; les procédures interdisent de citer un nombre qu'aucun outil n'a renvoyé. |
| G2 | **Toute action est tracée.** Chaque appel qui change un état (run, import, jeu, entraînement, modèle) écrit une ligne au journal de l'atelier : qui (personne, agent, client), quoi, paramètres, résultat, empreinte. | Le journal est en ajout seul ; une action sans ligne est un défaut (test). |
| G3 | **La VT ne change pas en silence.** Un agent **propose** une correction (un correctif) ; une personne l'applique. Toute version de la VT a une empreinte et une provenance par ligne. | La capacité « appliquer » n'existe pas côté MCP (déclarée « humain seulement » au garde-fou de parité). |
| G4 | **Un jeu de test figé ne bouge plus.** On n'entraîne jamais sur lui, ni sur ce qui lui est lié (même document, même numéro, même image). | Le constructeur de jeux refuse le recouvrement ; le banc marque « contaminée » toute évaluation d'un modèle dont la lignée touche le test (axe de non-mesure). |
| G5 | **Le coût est annoncé avant.** Appel facturé, heure de GPU, quota gratuit : estimation d'abord, puis confirmation au-delà du budget déclaré dans l'atelier. | Le principe de `cinoc run` (« estimation montrée avant tout appel facturé ») étendu à l'entraînement ; un dépassement est refusé, pas averti. |
| G6 | **On regarde les images.** Un diagnostic se conclut après avoir vu des pages, pas sur un agrégat. | L'outil `page_view` rend une page en image ; les procédures exigent d'inspecter les pires pages avant toute conclusion. |
| G7 | **Une variable à la fois, contre un témoin.** Un entraînement candidat se compare à son témoin, sur le même jeu de test, avec la même mesure. | La carte d'expérience nomme la variable et le témoin ; sans elle, la décision est « exploratoire ». |
| G8 | **Une capacité = une fonction `app`, trois transports minces** : CLI, web, MCP. Un outil MCP est une capacité, jamais une lentille d'analyse (`CLAUDE.md` § 8.4). | Le garde-fou de parité gagne une troisième table (MCP), dans les deux sens. |
| G9 | **Une évaluation reste déterministe ; un entraînement est traçable et rejouable**, pas identique au bit près (GPU). Un modèle entre au banc par son empreinte. | Amendement de l'invariant de déterminisme (`CLAUDE.md` § 12), arbitrage B2. |

### Ce que l'agent peut et ne peut pas faire

| L'agent peut | L'agent ne peut pas |
|---|---|
| lire l'état, les résultats, les pages, les cartes de jeu et de modèle | appliquer un correctif à la VT |
| lancer un banc, importer un corpus (dans le budget) | dégeler ou modifier un jeu de test figé |
| construire et découper un jeu **non figé** | relever un budget, ajouter une machine de calcul |
| proposer une sélection de pages à relire, proposer des correctifs | publier un jeu ou un modèle (HuggingFace…) |
| lancer un entraînement, le suivre, l'annuler (dans le budget) | promouvoir un modèle comme défaut d'une recette |
| ouvrir et clore une carte d'expérience | écrire dans un rapport, une carte de jeu ou de modèle |

---

## 4. Architecture

### 4.1 L'atelier est un dossier

```
mon-atelier/
  atelier.yaml          # déclaration : corpus, budgets, machines de calcul, unité d'indépendance
  journal.jsonl         # chaque action (G2), en ajout seul
  corpus/               # corpus importés (corpus.yaml, comme aujourd'hui)
  runs/                 # RunResult, caches --resume-dir, archives scellées
  verites/              # versions de la VT et correctifs proposés (G3)
  jeux/<nom>/<version>/ # jeux figés : manifeste, découpage, empreintes, carte
  modeles/<nom>/<version>/ # poids (ou référence), manifeste d'entraînement, carte
  experiences/          # cartes d'expérience et décisions
```

Le dossier de données du web (`app/data_dir`) devient un atelier par défaut
(arbitrage B8) : un seul endroit où vivent corpus, runs et historique.

### 4.2 Placement dans les huit couches

| Couche | Ce que l'atelier y ajoute (créé quand son premier consommateur existe) |
|---|---|
| 1 `domain` | types déclaratifs : `TrainingSpec` (comme `RunSpec`), `DatasetRef` et `ModelRef` (identité par empreinte), provenance d'une ligne de VT |
| 2 `formats` | écritures vers les formats d'entraînement : lignes (image + `.gt.txt`), PAGE/ALTO pour kraken, étiquettes YOLO, Parquet HF |
| 3 `evaluation` | axe de non-mesure « contaminée » ; statistiques de jeu (composition, parts machine/humain) ; critères de sélection calculables (désaccord entre moteurs) |
| 4 `pipeline` | exécution d'un entraînement : `Deadline`, `RunControl`, points de reprise ; registre d'étapes |
| 5 `adapters` | entraîneurs de référence ; machines de calcul (locale, ssh, Kaggle, Colab) ; empreinte perceptuelle des images (fuites) |
| 6 `app` | toutes les capacités : atelier, requêtes, jeux, sélection, correctifs, entraînement, registre, expériences, journal |
| 7 `reports` | carte de jeu, rapport d'entraînement (courbes lues dans les journaux), carte de modèle, comparaison candidat/témoin |
| 8 `interfaces` | sous-commandes CLI, pages web, **serveur MCP** (`cinoc mcp`) |

Le seul point d'extension public reste la brique de pipeline (`CLAUDE.md` § 3). Un
modèle produit par l'atelier entre au banc **par une brique existante** (kraken lit
un modèle kraken, `doclayout_yolo` des poids YOLO, `ollama` ou une brique VLM un
modèle affiné). Les entraîneurs sont internes en V1 (arbitrage B3).

### 4.3 Trois transports, une capacité

Le garde-fou de parité (`test_web_cli_parity.py`) porte aujourd'hui deux tables
(route ⇄ CLI, route ⇄ page). Il en gagne une troisième : **outil MCP ⇄ capacité
`app`**, avec trois statuts — `cli:<sous-commande>`, `transport`, ou
`humain-seulement: <raison>` pour ce que l'agent ne doit pas faire (G3, G4, G5). Une
capacité sans statut MCP rend la CI rouge, comme une route sans statut CLI.

### 4.4 Le serveur MCP

`cinoc mcp --atelier mon-atelier/` : transport stdio d'abord (extra `[mcp]`, SDK
MCP officiel). Le mode public du Space ne sert jamais d'outil d'action.

**Outils de lecture** (sans effet) :

| Outil | Capacité `app` | Renvoie |
|---|---|---|
| `atelier_status` | état de l'atelier | corpus, runs, jeux, modèles, entraînements en cours, budgets restants |
| `engines_list`, `recipes_list` | existant (`cinoc list`) | ce que l'installation sait faire, et pourquoi pas |
| `runs_list`, `run_summary` | lecture d'un `RunResult` | agrégats par vue, avec n et intervalle (G1) |
| `pages_query` | requête sur un ou plusieurs `RunResult` | pages, zones ou lignes filtrées et triées par métrique, pipeline, type de zone |
| `page_detail` | détail d'une page | métriques, statuts des zones, texte comparé ligne à ligne |
| `page_view` | rendu d'une page | **une image** : zones dessinées (lectures erreurs, types, ordre) ou bande de lignes comparées (G6) |
| `runs_compare` | existant (`cinoc compare`) | deltas, tests appariés quand la famille est déclarée |
| `dataset_card`, `model_card`, `training_status` | lecture des registres | cartes et état, sans prose |
| `journal_read` | journal de l'atelier | les dernières actions |

**Outils d'action** (tracés, dans le budget) : `run_plan` (estimation),
`run_start`, `run_cancel`, `corpus_import`, `dataset_build`, `dataset_split`,
`dataset_freeze`, `review_select` (lot de pages à relire), `truth_propose`
(correctif proposé), `training_plan` (estimation), `training_start`,
`training_cancel`, `model_evaluate`, `experiment_open`, `experiment_close`.

**Humain seulement** (CLI et web, pas MCP) : `truth_apply`, `dataset_unfreeze`,
`budget_set`, `compute_add`, `publish`, `model_promote`.

**Ressources MCP** : rapports HTML, `RunResult`, cartes, images de pages.

**Procédures** : des documents qui disent à l'agent **quand** et **comment** se
servir des outils, avec leurs étapes obligatoires (regarder les pages, ouvrir une
carte d'expérience avant un entraînement, ne citer que des chiffres d'outil) :

1. diagnostiquer un pipeline sur un corpus (P1) ;
2. contrôler la segmentation d'un lot (P2) ;
3. constituer un jeu d'entraînement (P3) ;
4. affiner un modèle et décider (P4, P5).

Elles sont écrites pour tout client MCP ; un paquet pour un assistant de code
particulier n'en est qu'un emballage (arbitrage B10).

### 4.5 Jeux de données

- **Construire** : depuis un ou plusieurs corpus et une version de la VT ; chaque
  ligne garde sa provenance (`humain`, `machine:<moteur>@<version>`, `correctif:<id>`).
  Les étiquettes de machine n'entrent qu'en entraînement, jamais en validation ni
  en test, et la carte du jeu en donne la part.
- **Découper** : par **unité d'indépendance** déclarée dans l'atelier — page,
  document, titre et date (presse), fonds. Deux pages d'un même numéro ne se
  répartissent jamais entre entraînement et test.
- **Garde contre les fuites** (G4) : mêmes identifiants (ark, manifeste IIIF),
  même image (empreinte exacte et perceptuelle), filiation de la VT
  (`app/filiation.py`). Le recouvrement est refusé, pas signalé.
- **Figer** : empreinte du jeu, découpage écrit, archive scellée (BagIt) ; un jeu
  figé est un intrant épinglé comme un corpus (`VISION_DATASET_CINOC.md`).
- **Exporter** : vers les formats des entraîneurs (§ 4.2, couche 2) ; publication
  sur HuggingFace par une personne seulement, droits écrits (arbitrage B11).

### 4.6 Sélection et relecture de la VT

- **Sélection** (`review_select`) : un lot de pages ou de lignes choisi par des
  critères **déclarés** — désaccord entre moteurs, estimation de qualité,
  confiance basse, quotas de diversité (titre, décennie, écriture), coût de
  relecture en lignes. Le lot dit pourquoi chaque page y est.
- **Correctifs** : une correction est un correctif (ligne, texte avant, texte
  après, auteur, source). Un agent ou un moteur en propose ; une personne les
  accepte, les modifie ou les rejette, page par page, dans une file de relecture
  (web : image de la ligne et son texte) ou par aller-retour PAGE/ALTO et
  eScriptorium (arbitrage B6). Accepter crée une nouvelle version de la VT.

### 4.7 Entraînement

- **`TrainingSpec`** : entraîneur, modèle de base (empreinte, licence), jeu figé
  (empreinte, découpage), hyperparamètres (`PARAMS`, comme les briques), graine,
  machine de calcul, budget.
- **Entraîneurs de référence** (arbitrage B4) :

  | # | Entraîneur | Produit | Lu au banc par | Calcul |
  |---|---|---|---|---|
  | T1 | reconnaissance par ligne kraken, affinage d'un modèle de base | modèle kraken | brique `kraken` | CPU possible, GPU mieux |
  | T2 | détecteur de zones de la famille YOLO, affinage | poids YOLO | brique `doclayout_yolo` | GPU |
  | T3 | petit VLM (≈ 2-3 milliards de paramètres), affinage LoRA, page ou bloc → texte | adaptateur LoRA | brique VLM (`ollama` ou dédiée) | GPU |
  | T4 *(optionnel)* | Tesseract LSTM, affinage | `.traineddata` | brique `tesseract` | CPU |

  Chacun : versions épinglées dans un extra, essai de fumée en CI sur un jeu
  minuscule (quelques pas, CPU), points de reprise.
- **Machines de calcul** : locale (avec une limite de calculs lourds simultanés),
  ssh (une machine à GPU), Kaggle et Colab (quotas gratuits). Cycle commun :
  estimer, envoyer, suivre, rapatrier, annuler ; secrets jamais dans un manifeste
  ni un rapport (D-262).
- **Manifeste d'entraînement** : tout ce qu'il faut pour rejouer (G9) — code,
  environnement, données, base, graine, hyperparamètres, machine, durée, coût,
  journaux bruts.

### 4.8 Registre de modèles et retour au banc

- Un modèle a une **identité** (empreinte des poids) et une **lignée** (jeu,
  base, entraînement). Une spec le nomme (`modele=atelier:<nom>@<version>`) ; le
  `RunManifest` en porte l'empreinte.
- **Évaluer** (`model_evaluate`) : le candidat et son témoin sur le test figé, même
  vue, même mesure ; inférence confirmatoire si la famille a été déclarée dans la
  carte d'expérience avant l'entraînement, « exploratoire » sinon.
- **Variance d'entraînement** : un gain se juge contre la dispersion entre
  graines ; la carte d'expérience déclare le nombre de graines (arbitrage B12).
- **Carte de modèle** : générée — données (composition, parts machine/humain),
  mesures sur le test figé avec intervalles, statut de contamination, licence de la
  base et des données. Aucune phrase écrite par un LLM.

### 4.9 Expériences

Une **carte d'expérience** s'ouvre avant un entraînement ou une campagne coûteuse :
hypothèse, **la** variable, le témoin, la mesure de décision, l'effet minimal qui
compterait, la puissance (calculée par les statistiques de Cinoc), le budget. Elle
se clôt sur une décision qui ne cite que des chiffres d'outils. Une expérience sans
carte reste « exploratoire » dans tout ce qui en sort.

---

## 5. Phases

Trois lignes, qui avancent en parallèle une fois A1 posée :

- **ligne Agent** (A2 → A5) — utile tout de suite, sur les bancs existants ;
- **ligne Données** (A6 → A7) ;
- **ligne Modèles** (A8 → A11).

Une phase = une ou plusieurs tranches verticales (`CLAUDE.md` § 4, § 9) ; chacune
sort sur un parcours qui marche sur le paquet installé, et le défaut qu'elle ferme
est d'abord reproduit par un test rouge.

| Phase | But | Livrables | Couches | Critère de sortie | Dépend de | Taille |
|---|---|---|---|---|---|---|
| **A0** | Plan et arbitrages | ce document ; arbitrages B1-B4, B8, B9 rendus | — | entrée `D-…`, ligne au § 0 de `CLAUDE.md` | — | 1 |
| **A1** | L'atelier existe | `atelier.yaml`, journal (G2), `cinoc atelier init/status`, `data_dir` = atelier par défaut | 1, 6, 8 | un atelier se crée, se lit, journalise un `cinoc run` | A0 | 2 |
| **A2** | Interroger et voir | requêtes sur `RunResult` (pages, zones, lignes), détail d'une page, rendu d'une page en image (zones, lignes comparées) ; CLI et web | 3, 6, 7, 8 | les pires pages d'un banc réel se trouvent et se voient sans écrire de script | A1 | 3 |
| **A3** | MCP, lecture | `cinoc mcp` (stdio), outils de lecture, ressources ; parité : troisième table | 8 | un client MCP mène P1 sur le banc de démonstration ; garde-fou de parité vert | A2 | 2 |
| **A4** | MCP, actions sur le banc | `run_plan`, `run_start`, `run_cancel`, `corpus_import` ; budgets (G5) ; refus en mode public | 6, 8 | dépassement de budget refusé (test rouge puis vert) ; action tracée | A3 | 2 |
| **A5** | Procédures 1 et 2 | diagnostic (P1), contrôle de segmentation (P2) ; scénarios de validation rejoués | docs, 8 | un agent suit chaque procédure sur un vrai corpus ; chaque nombre cité a sa provenance | A4 | 2 |
| **A6** | Jeux de données | construire, découper par unité d'indépendance, garde contre les fuites, figer, exporter ; carte de jeu | 1, 2, 3, 5, 6, 7 | un recouvrement entraînement/test est refusé (tests : même document, même image, filiation) | A1 | 4 |
| **A7** | Sélection et relecture | `review_select`, correctifs, file de relecture web, aller-retour PAGE/ALTO (et eScriptorium selon B6), versions de la VT | 1, 3, 6, 7, 8 | un agent propose, une personne applique ; l'agent ne peut pas appliquer (test) | A6 | 4 |
| **A8** | Calcul | machines locale, ssh, Kaggle (Colab selon B5) ; estimer, envoyer, suivre, rapatrier, annuler, reprendre | 4, 5, 6 | un travail factice fait l'aller-retour sur chaque machine déclarée | A1 | 3 |
| **A9** | Entraîneurs | `TrainingSpec`, T1-T3 (T4 selon B4), manifeste, journaux, essais de fumée en CI | 1, 2, 4, 5, 6 | chaque entraîneur affine un modèle minuscule en CI et un vrai modèle sur une machine distante | A6, A8 | 5 |
| **A10** | Registre et retour au banc | identité et lignée, `modele=atelier:…`, `model_evaluate`, axe « contaminée », carte de modèle | 1, 3, 6, 7 | un modèle entraîné sur une page du test est marqué contaminé (test) | A9 | 3 |
| **A11** | Expériences | cartes d'expérience, graines, décision ; procédures 3 et 4 | 3, 6, 7, docs | une décision ne sort « confirmatoire » que déclarée avant | A10, A5 | 2 |
| **A12** | Interface humaine | explorateur de pages (filtres), pages jeu, modèle, entraînement, journal | 7, 8 | parité CLI ⇄ web ⇄ MCP verte sur toutes les capacités | A2…A11 | 3 |
| **A13** | Validation de bout en bout | deux cas réels, menés par un agent avec les procédures | campagnes | voir § 6 | tout | 3 + calcul |
| **A14** | Documentation et release | guide de l'atelier, procédures, testeurs extérieurs, tag | docs | parcours P1-P6 testés sur le paquet installé | A13 | 2 |

**Jalons** : après A5, Cinoc est un **banc pilotable par un agent** (utile sans
aucun entraînement) ; après A7, un **atelier de données** ; après A11, un **atelier
de modèles**.

Ordre de grandeur : une quarantaine de sessions, plus le calcul de A9 et A13 sur
des quotas de GPU gratuits ou une machine déclarée.

---

## 6. Critère « Atelier 1.0 prêt »

- [ ] P1 à P6 tournent sur le paquet installé, chacun couvert par un test de bout
  en bout (modèles et jeux minuscules en CI).
- [ ] Garde-fous prouvés par des tests rouges devenus verts : l'agent ne peut ni
  appliquer un correctif, ni dégeler un test, ni dépasser un budget ; une fuite
  entraînement/test est refusée ; une évaluation contaminée est marquée.
- [ ] Parité CLI ⇄ web ⇄ MCP verte, dettes vides.
- [ ] Déterminisme : une évaluation rejouée donne le même `RunResult` ; un
  entraînement rejoué depuis son manifeste donne un modèle dont la mesure tombe dans
  la dispersion entre graines déclarée.
- [ ] **Validation réelle (A13)**, deux cas :
  1. **reconnaissance** : un lecteur affiné dans l'atelier, sur un jeu de VT
     publique d'imprimés ou de presse, comparé à son modèle de base et à un OCR de
     production sur un test figé découpé par document, avec une famille déclarée
     avant l'entraînement. Le résultat est publié tel qu'il sort, gain ou non ;
  2. **contrôle** : un lot de pages Gallica trié par un agent suivant la procédure
     de contrôle de segmentation, échantillon inspecté en images.
- [ ] Documentation : guide de l'atelier, quatre procédures, configuration d'un
  client MCP.

---

## 7. Hors périmètre de la V1 (décidé, pas oublié)

Entraînement de grands modèles depuis zéro · éditeur de géométrie (zones, lignes,
lignes de base) : aller-retour avec eScriptorium · service hébergé multi-utilisateurs ·
agent embarqué dans Cinoc · recherche d'hyperparamètres automatique au-delà d'une
grille déclarée dans la carte · génération de pages synthétiques (un corpus
synthétique s'importe comme un autre) · affinage de modèles de post-correction ·
serveur MCP par HTTP avec outils d'action · explorateur par plongements et
similarité · entraîneurs fournis par des tiers (B3).

---

## 8. Risques et parades

| Risque | Parade |
|---|---|
| **Enflure de surface** (le syndrome Picarones) : l'atelier double la taille de Cinoc | trois lignes, une phase à la fois, chaque phase entière et budgetée ; hors périmètre écrit (§ 7) ; budgets de fichiers inchangés |
| **L'agent conclut trop vite** ou cite des chiffres inventés | G1, G6, G7 ; procédures avec étapes obligatoires ; scénarios de validation rejoués (A5) |
| **Fuite entre entraînement et test** | G4 appliqué par le constructeur de jeux et par le banc, jamais par la bonne volonté de l'agent |
| **Coût** (API, GPU) | G5 ; estimation avant ; budget refusé au-delà ; quotas gratuits par défaut |
| **Fragilité du calcul distant** (quotas, déconnexions) | points de reprise, reprise automatique, rapatriement idempotent |
| **Entretien des entraîneurs** (API de kraken, YOLO, transformers qui bougent) | versions épinglées par extra, essais de fumée en CI, trois entraîneurs seulement |
| **Sécurité** : l'agent fait exécuter des commandes | mêmes refus que le web (`cli_layout` refusé en public) ; stdio local seulement ; outils d'action absents du mode public |
| **Droits** des données et des modèles de base | licence écrite obligatoire dans chaque carte ; publication humaine seulement (B11) |
| **Schéma** : `RunResult` change encore | un seul passage de schéma, coordonné avec celui de l'axe QC (`PLAN_QC_SEGMENTATION.md` § 8.9) — B13 |

---

## 9. Arbitrages à rendre (mainteneur) — chacun avant la phase qui en dépend

| # | Question | Recommandation | Avant |
|---|---|---|---|
| B1 | **Calendrier** : l'atelier après le tag `v1.0.0` (une 2.0), ou dans la route de la 1.0 ? | Après : la route de la 1.0 n'accepte rien de neuf ; la ligne Agent peut commencer sur une branche dès A0 sans toucher un chiffre affiché | A1 |
| B2 | **Déterminisme** : amender l'invariant — évaluation déterministe, entraînement traçable et rejouable, modèle identifié par son empreinte | Oui (G9) | A9 |
| B3 | **Point d'extension** : entraîneurs internes seulement en V1, ou second point d'extension public ? | Internes ; un modèle tiers entre déjà par une brique | A9 |
| B4 | **Entraîneurs de référence** | T1 kraken, T2 YOLO, T3 petit VLM en LoRA ; T4 Tesseract en option | A9 |
| B5 | **Machines de calcul** : lesquelles, quels budgets par défaut, qui paie | locale + ssh + Kaggle ; Colab en option ; budget par défaut nul pour tout ce qui est facturé | A8 |
| B6 | **Relecture de la VT** : file de relecture web minimale, aller-retour eScriptorium, ou les deux ? | Les deux : la file pour le texte des lignes, eScriptorium pour la géométrie | A7 |
| B7 | **Qui applique un correctif** : une personne toujours, ou application automatique au-delà d'un accord entre moteurs ? | Une personne toujours en V1 (G3) | A7 |
| B8 | **Atelier et dossier de données du web** : les unifier ? | Oui : `data_dir` devient l'atelier par défaut | A1 |
| B9 | **MCP** : SDK officiel en extra `[mcp]`, stdio d'abord | Oui ; HTTP hors V1 | A3 |
| B10 | **Emballage des procédures** : documents génériques, plus un paquet pour un assistant de code ? | Documents génériques dans `docs/` ; l'emballage suit, sans logique propre | A5 |
| B11 | **Publication** de jeux et de modèles sur HuggingFace : droits, noms, licences | Humaine seulement ; licence écrite exigée ; refus si inconnue | A6 |
| B12 | **Graines** : combien pour une décision confirmatoire ? | Au moins trois quand le coût le permet ; sinon décision « exploratoire » | A11 |
| B13 | **Schéma** : nouvelles valeurs (`DatasetRef`, `ModelRef`, axe « contaminée ») | Un seul passage de schéma avec celui de l'axe QC | A6 |

---

## 10. Travaux voisins — où se place l'atelier

| Outil | Ce qu'il fait | Ce que l'atelier fait autrement |
|---|---|---|
| eScriptorium (avec kraken) | annotation, entraînement, transcription, interface web | mesure confirmatoire, garde contre les fuites, pilotage par agent ; l'atelier s'y raccorde pour la géométrie |
| Transkribus | plateforme hébergée d'annotation et d'entraînement | local, ouvert, modèles et mesures traçables |
| OCR-D | chaînes de traitement normalisées, évaluation | l'atelier fait tourner OCR-D comme brique (`ocrd_processor`) et en mesure les sorties |
| HTR-United | catalogue de jeux de VT | source de corpus (`cinoc corpus import`) |
| Outils de curation de jeux d'images avec serveur MCP (FiftyOne de Voxel51, par exemple) | navigation, filtrage, évaluation générique, pilotage par agent | mesures propres au texte et à la mise en page patrimoniale (ALTO/PAGE, fusions admissibles, ordre de lecture, normalisations), statistiques confirmatoires, déterminisme |

La place de l'atelier : **la rigueur de mesure de Cinoc, mise au service d'une
boucle de travail complète**, et ouverte aux agents sans leur confier le jugement.
