# PLAN_STATION.md — Cinoc Station : explorer, trier et comprendre les erreurs d'OCR, seul ou avec un agent

> **Statut : proposition.** Rien n'est décidé. Ce plan remplace `PLAN_ATELIER.md`
> (même branche), dont il reprend la partie données et modèles au § 6. Il découle de
> l'analyse [`ANALYSE_STATION.md`](ANALYSE_STATION.md), qu'il ne recopie pas : chaque
> phase renvoie au manque qu'elle ferme. L'axe s'ouvre (entrée `D-…` au
> `MIGRATION_PLAN.md`, une ligne au § 0 de `CLAUDE.md`) quand les arbitrages du § 10
> nécessaires à S1 sont rendus.

---

## 0. L'idée

Cinoc est aujourd'hui un **banc** : un corpus, des pipelines, un rapport figé. La
**station** en fait un lieu de travail : on lance ou on essaie, on voit chaque erreur
à sa place sur l'image, on les classe, on les trie, on compare des techniques, et on
recommence. Une personne la mène dans son navigateur ou au terminal ; un **agent** la
mène par MCP, par les mêmes capacités.

**Idée directrice : le banc juge, la station indexe.** Le `RunResult` et les
archives restent la seule source des chiffres. La station construit à partir d'eux
un **index** interrogeable (pages, zones, lignes, occurrences d'erreurs), qu'on peut
détruire et reconstruire à l'identique, et un **carnet** séparé où vivent les
étiquettes, notes et statuts de tri. Ni l'un ni l'autre ne change un chiffre du banc.
Conséquence : **aucun changement de schéma du `RunResult` n'est nécessaire.**

Ce que la station **n'est pas** :

- un agent embarqué : Cinoc n'appelle aucun LLM pour se piloter ;
- un éditeur d'annotation : la géométrie se corrige dans eScriptorium, avec un
  aller-retour ; le texte de la VT ne change que par une personne ;
- un service hébergé : elle tourne chez l'utilisateur, ou sur une machine qu'il
  déclare ;
- un générateur de prose : tout ce qu'elle affiche est une fonction des données
  (`CLAUDE.md` § 12).

**Ce que ce plan change à `CLAUDE.md`** — à décider avant S1, rien n'est modifié
d'office :

| § | Aujourd'hui | Ce que la station demande | Arbitrage |
|---|---|---|---|
| § 1 | un banc déterministe | un banc **et** la station qui l'explore ; le banc reste le juge | C1 |
| § 3 | un seul point d'extension, les briques | **inchangé pour le code** ; les règles de typologie sont de la **donnée** (comme les profils de normalisation), pas une prise | C6 |
| § 6, D-094 | rapport autonome, JS mince, pas de SPA, zoom moyen sans zoom profond | le rapport autonome **reste** ; la station est une **application servie** : API JSON, modules JS sans étape de construction, zoom profond par tuiles | C2 |
| § 8.4 | une capacité, deux transports (CLI, web) | **trois** transports (CLI, web, MCP) ; un statut « humain seulement » | C7 |
| § 12 | même entrée → même `RunResult` | et **même index** ; le carnet est hors mesure et journalisé | C3 |

---

## 1. Parcours — ils définissent la V1

| # | Parcours | Exemple | Ce que Cinoc garantit |
|---|---|---|---|
| P1 | **Essayer** une brique sur des images | « passe ces 3 pages dans Docling et Tesseract » → résultat dessiné en quelques secondes | même brique, mêmes réglages qu'un run ; l'essai peut devenir un run |
| P2 | **Lancer** un banc ou une technique sur une sélection | « relance avec prétraitement sur les 40 pages filtrées » | estimation et budget avant ; run indexé à l'arrivée |
| P3 | **Explorer** | trier les pages par perte de mots, ouvrir la pire, voir zones, lignes et erreurs sur l'image | chaque chiffre a sa provenance (run, vue, mesure, n) |
| P4 | **Classer** les erreurs | « ſ lu f » → 412 occurrences → vignettes → page ; « colonne traversée » → 9 pages | la somme des occurrences retombe sur les comptes du banc ; ce que la vue tolère est montré à part |
| P5 | **Trier** | marquer « VT suspecte », « tolérable », « à resegmenter » ; garder des listes ; exporter | le tri ne change aucun chiffre ; chaque marque a un auteur |
| P6 | **Comparer** deux moteurs, deux runs, deux techniques | « ce que le prétraitement a corrigé, ce qu'il a cassé », occurrence par occurrence | appariement exact sur les mêmes pages ; inférence confirmatoire seulement pour une famille déclarée |
| P7 | **Étendre** | une règle « ꝓ → pro » en YAML ; un segmenteur maison en paquet | contrat vérifié ; règle testée par ses propres exemples |
| P8 | **Travailler avec un agent** | P1 à P7 par MCP, l'agent montre à la personne ce qu'il a trouvé dans son navigateur | l'agent ne cite que des chiffres d'outils, ne dépasse pas son budget, ne tranche pas à la place d'une personne |

**Critère de sortie d'un parcours** : il tourne sur le **paquet installé**, de bout en
bout, couvert par un test (`tests/installed/`).

---

## 2. Garde-fous (non négociables)

| # | Principe | Comment il mord |
|---|---|---|
| G1 | **Les chiffres viennent du banc.** Tout outil renvoie la provenance de ce qu'il affirme (run, vue, mesure, n, intervalle). | Aucun outil ne renvoie un nombre sans provenance ; les procédures d'agent interdisent de citer un nombre qu'aucun outil n'a renvoyé. |
| G2 | **L'index ne contredit jamais le banc.** Pour chaque (document, pipeline, vue), les occurrences comptées retombent exactement sur les substitutions, suppressions et insertions du `RunResult`. | Test d'invariant sur le corpus de référence, le banc de démonstration et chaque index construit (vérifié à la construction, refus sinon). |
| G3 | **L'index est déterministe.** Même `RunResult` + mêmes artefacts + même code → même index (empreinte identique). | Test : deux constructions, une empreinte. |
| G4 | **Compté et toléré ne se mélangent pas.** Une différence repliée par le profil de la vue est une occurrence **tolérée**, affichée à part, jamais dans un taux. | Le type d'occurrence est un champ obligatoire ; les agrégats filtrent dessus (test). |
| G5 | **Le tri ne change aucun chiffre.** Étiquettes, notes et statuts vivent dans le carnet, hors du `RunResult` et des archives. Écarter une page la **masque** dans l'explorateur ; l'exclure d'une mesure passe par la spec, comme aujourd'hui. | Aucune fonction de mesure ne lit le carnet (garde-fou d'import). |
| G6 | **Toute action est journalisée** : qui (personne, agent, client), quoi, paramètres, résultat. | Journal en ajout seul ; une action sans ligne est un défaut (test). |
| G7 | **La VT ne change pas en silence.** Un agent **propose** (« VT suspecte », correctif) ; une personne confirme. | Les statuts qui tranchent sont « humain seulement » au garde-fou de parité. |
| G8 | **Le coût est annoncé avant.** Estimation, puis confirmation au-delà du budget déclaré. | Dépassement refusé, pas averti (test rouge puis vert). |
| G9 | **On regarde les images.** Un diagnostic se conclut après avoir vu des occurrences en image. | `page_view`, `lines_view`, `errors_patches` rendent des images ; les procédures l'exigent. |
| G10 | **Une capacité = une fonction `app`, trois transports minces** (CLI, web, MCP). Un outil MCP est une capacité, jamais une lentille d'analyse (`CLAUDE.md` § 8.4). | Le garde-fou de parité gagne une table MCP, dans les deux sens. |

---

## 3. Architecture

### 3.1 L'espace de travail est un dossier

```
ma-station/
  station.yaml        # corpus, budgets, machines de calcul, dossiers autorisés, règles de l'utilisateur
  journal.jsonl       # chaque action (G6), en ajout seul
  corpus/             # corpus importés (comme aujourd'hui)
  runs/               # RunResult + cache de reprise ou archive scellée de chaque run
  index.sqlite        # l'index (§ 3.2), reconstructible
  carnet.sqlite       # étiquettes, notes, statuts, vues sauvegardées (§ 3.8)
  regles/             # règles de typologie de l'utilisateur (§ 3.4)
  vignettes/          # tuiles et découpes d'images, cache jetable
```

Le dossier de données du web (`app/data_dir`) devient une station par défaut
(arbitrage C4). Un run de la station garde toujours ses artefacts (cache ou
archive) : sans eux, pas d'occurrences.

### 3.2 L'index

Une base **SQLite** (bibliothèque standard, déjà employée pour l'historique ; FTS5
pour la recherche plein texte), en `adapters/storage`, remplie par une capacité `app`
à partir des `RunResult` et des artefacts. Tables principales :

| Table | Une ligne par | Clé | Champs clés |
|---|---|---|---|
| `pages` | page | empreinte de l'image | corpus, document, strate, métadonnées, dimensions |
| `runs` | run | `run_id` | spec, manifeste, lignée (`derived_from`), date, état |
| `scores` | (run, page, pipeline, vue, mesure) | `ObservationId` | valeur, statistique suffisante, applicabilité |
| `zones` | zone de la VT ou d'une sortie | (page, source, id) | type commun, boîte, polygone, ordre, texte |
| `lignes` | ligne de la VT ou d'une sortie | (page, source, id) | boîte, ligne de base, zone, texte |
| `occurrences` | occurrence d'erreur de texte (§ 3.3) | empreinte (observation, position) | type compté/toléré, opération, attendu, lu, ligne, boîte, classes (§ 3.4), groupe multi-moteurs |
| `evenements` | événement de structure (§ 3.5) | empreinte (observation, objet) | genre, zones concernées, boîtes, admissible ou non |
| `textes` (FTS5) | texte de page, par source | (page, source) | recherche d'un mot dans la VT et toutes les sorties |

**Construire** est incrémental (un run ajouté n'oblige pas à tout refaire) et vérifie
G2 avant d'écrire. **Interroger** passe par un modèle de requête typé (cible, filtres,
tri, groupement, limite, curseur), décrit par un **catalogue de champs**
introspectable : l'agent ne reçoit jamais un accès SQL. Le même modèle sert à
l'explorateur web, à la CLI (`cinoc station query`) et à MCP.

### 3.3 L'occurrence d'erreur

Pour chaque (run, page, pipeline, vue) :

1. **Comptées** : l'alignement canonique de la vue (`evaluation/_alignment.py`, le
   même que le CER) est rejoué sur les textes du cache ; chaque opération devient une
   occurrence (substitution, suppression, insertion, avec le texte attendu et le texte
   lu, et un contexte). Leur somme égale les comptes du `RunResult` (G2).
2. **Tolérées** : le même alignement sur les textes **avant** le profil de la vue ;
   chaque différence que le profil replie devient une occurrence tolérée, avec le
   nom de la règle du profil qui l'a repliée (ſ → s, u → v, apostrophes…).
3. **Localisées** : la projection du texte (`formats/layout_text.py`) apprend à rendre,
   à côté de la chaîne, une **table de positions** (caractère → ligne → zone de la
   VT). Chaque occurrence reçoit sa ligne et sa boîte **sur la VT** ; une insertion
   prend la position de son voisin. Quand la sortie a sa propre géométrie (ALTO,
   PAGE), l'occurrence reçoit aussi sa boîte côté sortie. Les mots de la VT, quand ils
   existent, donnent une boîte de mot ; sinon la ligne, sans boîte inventée.
4. **Regroupées** : les occurrences de plusieurs moteurs sur le même passage de la VT
   forment un **groupe** (« même endroit, moteurs A, B, C »).

Les plafonds du rapport (§ 2.1 de l'analyse) ne s'appliquent pas à l'index ; ils
restent ceux du rapport autonome.

### 3.4 Typologie en couches, règles en données

Une occurrence porte **plusieurs** classes, une par couche, au lieu d'une seule
classe par mot :

| Couche | Question | Classes (exemples) |
|---|---|---|
| L1 Opération | qu'est-ce qui a changé ? | substitution, suppression, insertion ; mot collé, mot coupé |
| L2 Caractère | sur quoi ? | lettre, casse, diacritique, chiffre, ponctuation, apostrophe, trait d'union, espace, symbole, hors Unicode courant (MUFI, zone privée) |
| L3 Phénomène patrimonial | quel phénomène ? | ſ/f/s ; ligatures (æ œ ﬁ ﬂ ﬀ ﬃ ﬄ ﬅ ﬆ, ct) ; abréviations et signes tironiens (ꝑ ꝓ ꝗ ꝯ ⁊ p̃ q̃, tildes et macrons) ; u/v, i/j, y/i ; exposants (1ᵉʳ, aͤ) ; chiffres romains ; dates, foliotation, monnaies ; trait d'union de fin de ligne ; graphie ancienne modernisée ; écritures gothiques (ꝛ, ſ/f, ä/aͤ) ; homoglyphes de scripts différents |
| L4 Cause de structure | d'où vient-elle ? | ligne oubliée, zone oubliée, colonne traversée, ordre de lecture, réclame ou titre courant lu dans le texte, illustration lue comme texte, texte halluciné, troncature de la sortie |
| L5 Statut | qu'en fait-on ? | compté, toléré par la vue ; **VT suspecte** (§ 3.6) |

Les couches L2 à L4 sont des **règles déclarées en YAML**, à la manière des profils de
normalisation : identifiant, libellés FR/EN, couche, motif sur le couple (attendu, lu)
et son contexte, portée (langue, période, type de zone). Chaque règle porte ses
**exemples positifs et négatifs**, rejoués en CI : une règle sans exemple ne se charge
pas. Le paquet livre des jeux de règles (imprimés anciens, presse, manuscrits
médiévaux, gothique) ; l'utilisateur ajoute les siennes dans `regles/` sans écrire de
code. Une occurrence qu'aucune règle ne classe est « autre » ; sa part est affichée
partout, jamais cachée.

Les familles existantes (marqueurs, `hcpr`/`air`, romains, données structurées,
taxonomie) restent les **mesures** ; les règles reprennent leurs définitions (une seule
table de signes pour les deux) et en donnent les **occurrences**.

### 3.5 Événements de structure

À partir de l'appariement de régions et de lignes existant (une seule définition) et
des layouts du cache :

| Événement | Source | Ce que l'index garde |
|---|---|---|
| zone manquée, zone en trop | `matching.py`, `regions.py` | boîtes, type, caractères perdus |
| fusion, scission (admissibles ou non) | `regions.py` (D-337 de la PR #214) | zones des deux côtés, boîtes, admissibilité |
| traversée de colonnes | `region_attribution.py` | zones traversées |
| confusion de type **côté sortie** | nouveau, sur les paires appariées | type VT, type sortie |
| texte lu dans une illustration ou un séparateur | nouveau | zone, texte produit |
| ligne hors bloc, ligne oubliée, ligne de base déviée | `line_matching.py` | boîtes |
| **bloc déplacé** dans l'ordre de lecture | nouveau, complément de la plus longue sous-suite croissante | blocs déplacés, rang attendu et obtenu |
| bloc halluciné | `document_hallucination.py` | position, texte |

Une mesure nouvelle est proposée à part : la **décomposition de l'erreur de page**
en part découpage, part lecture et interaction (dans l'esprit du *Character Error
Vector*, Bourne et al. 2026), pour séparer ce que le CER de page mélange aujourd'hui.

### 3.6 La VT suspecte

Une occurrence est **VT suspecte** quand au moins k moteurs indépendants lisent la même
chose et que la VT dit autre chose (k et la notion d'indépendance déclarés dans
`station.yaml`). La filiation (`app/filiation.py`) marque en plus les pages dont la
VT descend d'une sortie. La station **signale** ; une personne tranche (G7). Les pages
dont la VT est confirmée fausse s'excluent de la mesure par la spec, comme
aujourd'hui.

### 3.7 L'interface de la station

Application servie (`cinoc serve`), pages rendues par le serveur et **API JSON**
paginée ; modules JS sans étape de construction ; une seule bibliothèque vendue,
pour le zoom profond (OpenSeadragon, licence BSD), compatible avec la CSP actuelle
(arbitrage C2). Les images passent par des **tuiles** (IIIF Image API niveau 0 générées
localement, ou le serveur IIIF de la source quand il existe : Gallica, Europeana).

| Page | Ce qu'on y fait |
|---|---|
| **Explorateur** | grille ou liste de pages, zones, lignes ou occurrences ; tri et filtres sur tout champ du catalogue ; histogrammes cliquables qui filtrent ; état dans l'URL ; vues sauvegardées ; sélection multiple |
| **Page** | image en zoom profond ; calques activables : VT, chaque moteur, zones, lignes, mots, occurrences, événements ; lectures « erreurs », « types », « ordre » (PR #214) ; texte comparé VT + N moteurs, synchronisé avec l'image (survoler un mot l'éclaire sur la page) |
| **Lignes** | bande de lignes : la découpe de chaque ligne, la VT et chaque moteur dessous, triables par erreur |
| **Erreurs** | arbre de la typologie (couches L1 à L5) avec n et part par moteur ; un nœud ouvre la **grille de vignettes** de ses occurrences (patchs) ; une vignette ouvre la page à l'endroit ; vues croisées par type de zone, strate, document |
| **Comparer** | deux moteurs ou deux runs sur les mêmes pages : occurrences corrigées, introduites, inchangées ; pages où A bat B de plus de X |
| **Essayer** | déposer des images, choisir des briques et leurs réglages, voir le résultat dessiné ; « en faire un run » |
| **Tri** | listes, statuts, notes, étiquettes ; actions groupées ; export (CSV, liste de pages pour une spec, PAGE avec commentaires pour eScriptorium) |
| **Journal** | les dernières actions, des personnes et des agents |

**Session partagée** : la page ouverte écoute la station (SSE). Un agent peut y
**pousser une vue** (« voici les 40 occurrences ») que la personne voit aussitôt, et la
personne peut envoyer sa sélection à l'agent. Une seule session locale, pas de
multi-utilisateur en V1.

Le **rapport autonome** reste le livrable figé d'un run, inchangé ; la station peut
l'exporter pour une vue (« rapport de ces 200 pages »).

### 3.8 Le carnet (état de l'utilisateur)

`carnet.sqlite`, rattaché aux clés stables de l'index (empreinte de page,
`ObservationId`, empreinte d'occurrence), donc valable d'un index reconstruit à
l'autre :

- **étiquettes** libres et **statuts** de tri (à voir, confirmée, tolérable, VT
  suspecte, VT fausse, à resegmenter, écartée) ;
- **notes** sur une page, une occurrence, un groupe ;
- **listes** nommées et **vues sauvegardées** (une requête + un affichage) ;
- chaque entrée a un auteur (`personne`, `agent:<client>`) et une date ; les statuts
  qui tranchent (« VT fausse », « confirmée ») sont réservés aux personnes (G7).

### 3.9 Lancer et essayer

- **Un seul cas d'usage `run`** en couche `app` : `planifier(spec, options) → Plan`
  (objet : étapes, briques, réglages, contrôles, **estimation**), puis
  `executer(plan) → Issue` (run, rapport, exports, indexation). La CLI, le web et MCP
  l'appellent ; `interfaces/cli.py` n'assemble plus rien (`ANALYSE_STATION.md`
  § 2.5).
- **Estimation et budget** : jetons et euros estimés depuis `pricing.json`, la taille
  du corpus et des essais passés ; budget de la station ; dépassement refusé (G8).
- **Tâches persistantes** : l'état d'une tâche survit au redémarrage (le cache de
  reprise permet déjà de reprendre) ; `start`, `status`, `events` (avec curseur),
  `cancel` en couche `app`.
- **Essayer** : une ou quelques images, une ou plusieurs briques, sans corpus ;
  mêmes briques, mêmes réglages, même cache qu'un run ; le résultat est indexé comme
  un petit run « essai », que l'on peut promouvoir.
- **Run sur une sélection** : une vue sauvegardée devient un sous-corpus déclaré
  (ses pages, leur empreinte) ; le run qui en sort se compare au run d'origine sur
  les mêmes pages.

### 3.10 Le serveur MCP

`cinoc mcp --station ma-station/` : transport stdio d'abord, SDK MCP officiel en extra
`[mcp]` (arbitrage C7). Jamais d'outil d'action en mode public.

**Lecture** (sans effet) :

| Outil | Renvoie |
|---|---|
| `station_status` | corpus, runs, tâches en cours, budget restant, index à jour ou non |
| `catalog` | briques (réglages, besoins, disponibilité et raison), vues, mesures, profils, règles, champs interrogeables |
| `runs_list`, `run_summary` | agrégats par vue avec n et intervalle (G1) ; jamais le `RunResult` entier |
| `query` | pages, zones, lignes, occurrences ou événements filtrés, triés, groupés, paginés |
| `typology` | l'arbre des classes avec n et parts, pour un filtre |
| `page_detail` | mesures, zones, lignes, occurrences d'une page |
| `page_view`, `lines_view`, `errors_patches` | **des images** : page avec calques, bande de lignes, grille de vignettes d'occurrences (G9) |
| `compare` | deux runs ou deux moteurs : deltas, occurrences corrigées et introduites, tests appariés si la famille est déclarée |
| `search_text` | un mot ou un motif dans la VT et les sorties |
| `journal_read` | dernières actions |

**Action** (journalisées, dans le budget) : `run_plan`, `run_start`, `run_status`,
`run_cancel`, `try_images`, `corpus_import`, `index_build`, `tag`, `note`,
`status_propose`, `list_save`, `view_save`, `show` (pousse une vue dans le navigateur
de la personne).

**Humain seulement** (CLI et web) : confirmer « VT fausse » ou « confirmée »,
relever un budget, ajouter une machine de calcul ou un dossier autorisé, installer
ou autoriser un plugin, publier.

**Ressources** : rapports, cartes, images de pages. **Invites (prompts MCP)** : les
procédures (§ 3.12).

**Sécurité** : liste blanche de dossiers (`station.yaml`), `validated_path` sur toute
entrée ; plugins chargés seulement s'ils sont autorisés dans la station ; erreurs
typées (code, message, indice) renvoyées par `app`, pas par un routeur.

### 3.11 Extensibilité

| Quoi | Comment | Change § 3 ? |
|---|---|---|
| Brique (moteur, segmenteur, VLM…) | inchangé, plus : `api_version` vérifiée à la découverte ; déclaration des besoins (extra, binaire, clé, classe de coût) et d'une sonde de disponibilité ; `PARAMS` obligatoire pour un plugin ; **kit de conformité** (`cinoc plugin check`) ; gabarit de paquet dans `examples/` | non |
| Règle de typologie | YAML dans `regles/` (§ 3.4), testée par ses exemples | non : de la donnée |
| Recette | YAML dans `recettes/` de la station (`load_recipes` lit déjà un dossier) | non |
| Profil de normalisation | YAML (déjà possible en aperçu) | non |
| Mesure, vue, section, page de la station | internes ; un **guide « ajouter une mesure »** avec un seul lieu d'enregistrement par registre | non |
| Détecteur d'erreurs en code (quand une règle ne suffit pas) | **option** : second point d'extension `cinoc.detectors`, fonctions pures et déterministes, refusé en mode public | **oui**, arbitrage C6 ; recommandation : attendre qu'un besoin réel le demande |

### 3.12 Procédures pour l'agent

Des documents (servis comme invites MCP) qui disent **quand** et **comment** se servir
des outils, avec leurs étapes obligatoires :

1. **diagnostiquer** un pipeline sur un corpus (regarder les pires pages en image
   avant toute conclusion) ;
2. **classer et trier** les erreurs d'un run (partir de la typologie, ouvrir les
   vignettes, proposer des statuts) ;
3. **auditer la VT** (VT suspecte, filiation, proposer, jamais trancher) ;
4. **contrôler une segmentation** à l'échelle (axe QC, `PLAN_QC_SEGMENTATION.md`) ;
5. **comparer deux techniques** (une variable, un témoin, une famille déclarée avant).

Elles sont écrites pour tout client MCP ; un emballage pour un assistant de code
particulier n'est qu'un emballage (arbitrage C8).

### 3.13 Placement dans les huit couches

| Couche | Ce que la station y ajoute (quand son premier consommateur existe) |
|---|---|
| 1 `domain` | clé de page (empreinte d'image), références de station, d'index et de vue |
| 2 `formats` | table de positions de la projection du texte ; lecture des règles YAML ; export PAGE avec commentaires |
| 3 `evaluation` | occurrences comptées et tolérées, localisation, regroupement multi-moteurs, moteur de règles de typologie, événements de structure, blocs déplacés, décomposition de l'erreur de page, VT suspecte — **fonctions pures** ; aucune ne lit le carnet |
| 4 `pipeline` | rien de neuf (l'essai réutilise l'exécution d'étape) |
| 5 `adapters` | `storage` : index et carnet SQLite ; tuiles et découpes d'images |
| 6 `app` | station, cas d'usage `run` (plan, estimation, budget, exécution), tâches persistantes, construction de l'index, requêtes et catalogue de champs, carnet, essai, run sur une sélection, session partagée, journal |
| 7 `reports` | rendu de page avec calques, bande de lignes, vignettes d'occurrences (SVG et images) ; rapport autonome inchangé |
| 8 `interfaces` | `cinoc station …` (CLI), pages et API de la station (web), `cinoc mcp` |

---

## 4. Phases

Quatre lignes, qui avancent en parallèle une fois S1 et S2 posées : **Fondations**
(S1-S3), **Mesure** (S4-S6, S14), **Interface** (S7-S10), **Agent** (S11-S13). Une
phase = une ou plusieurs tranches verticales (`CLAUDE.md` § 4, § 9), chacune sur un
parcours qui marche sur le paquet installé ; le défaut qu'elle ferme est d'abord
reproduit par un test rouge. « Manque » renvoie à `ANALYSE_STATION.md`.

| Phase | But | Livrables | Manque fermé | Critère de sortie | Dépend de | Sessions |
|---|---|---|---|---|---|---|
| **S0** | Plan et arbitrages | ce plan ; C1-C4, C7 rendus | — | entrée `D-…`, ligne au § 0 de `CLAUDE.md` | — | 1 |
| **S1** | Un seul chemin pour lancer | cas d'usage `run` en `app` (plan objet, exécution) ; estimation et budget ; tâches persistantes ; CLI et web branchés dessus | § 2.5 | `cli.py` n'assemble plus de run ; un dépassement de budget est refusé (test rouge puis vert) | S0 | 3 |
| **S2** | La station et son index | `station.yaml`, journal, `cinoc station init/status/index/query` ; tables `pages`, `runs`, `scores` ; modèle de requête et catalogue de champs ; jointure de runs | § 2.1 | « pages où A bat B de plus de X » sur le banc presse, sans script ; index reconstruit = même empreinte | S0 | 3 |
| **S3** | Du texte à l'image | table de positions de la projection ; tables `zones`, `lignes` ; rendu de page avec calques et découpe de lignes en image (couche 7) ; tuiles | § 2.2 (lien), § 2.4 | la ligne d'un passage du texte s'affiche découpée, à la bonne place, sur 3 corpus (presse, imprimé ancien, manuscrit) | S2 | 2 |
| **S4** | Les occurrences | occurrences comptées et tolérées, localisées, regroupées entre moteurs ; recherche plein texte | § 2.2 | invariant G2 vert sur le corpus de référence et le banc presse ; une différence ſ/s pardonnée par `minimal` apparaît comme tolérée | S3 | 3 |
| **S5** | La typologie | moteur de règles en couches ; jeux de règles (imprimés anciens, presse, médiéval, gothique) ; règles de l'utilisateur ; typologie par document, type de zone, strate ; part « autre » affichée | § 2.2 (classes), § 3 (anomalies 5, 6) | chaque règle passe ses exemples ; sur deux corpus réels, la part « autre » est mesurée et une cible fixée | S4 | 4 |
| **S6** | La structure localisée | événements de structure, confusion de type côté sortie, texte lu dans une illustration, blocs déplacés ; décomposition de l'erreur de page | § 2.3 | sur le banc presse, chaque fusion, scission, zone manquée et bloc déplacé s'ouvre à sa place ; la décomposition sépare découpage et lecture sur un cas construit | S3 (et PR #214) | 3 |
| **S7** | Explorateur et page | API JSON paginée ; pages Explorateur et Page (zoom profond, calques, texte synchronisé) ; histogrammes qui filtrent ; URL | § 2.4 | trier 5 000 pages et ouvrir la pire en moins de 2 s sur un portable | S3 | 4 |
| **S8** | Erreurs et comparaison | pages Erreurs (typologie → vignettes → page) et Lignes ; Comparer (moteurs, runs) | § 2.4, § 2.2 | de « ſ lu f » à la page en 3 gestes ; occurrences corrigées et introduites entre deux runs | S5, S7 | 3 |
| **S9** | Le tri | carnet : étiquettes, statuts, notes, listes, vues sauvegardées ; actions groupées ; exports | § 2.1 (état) | un statut survit à la reconstruction de l'index ; aucune mesure ne lit le carnet (garde-fou) | S7 | 2 |
| **S10** | Essayer et relancer | page Essayer ; run sur une sélection ; « en faire un run » | § 2.5 | une image, Tesseract, résultat dessiné en moins de 10 s en local ; un run sur une vue se compare à son origine | S1, S7 | 2 |
| **S11** | MCP, lecture | `cinoc mcp` (stdio), outils de lecture, images, ressources ; table MCP du garde-fou de parité | § 2.7 | un client MCP mène P3 sur le banc de démonstration ; parité verte | S2, S3 | 2 |
| **S12** | MCP, actions et session partagée | outils d'action, budget, statuts proposés, `show` ; refus en mode public | § 2.7 | l'agent ne peut ni trancher un statut, ni dépasser le budget (tests) ; une vue poussée s'affiche dans le navigateur | S1, S9, S11 | 2 |
| **S13** | Procédures | les cinq procédures ; scénarios de validation rejoués | § 2.7 | un agent suit chaque procédure sur un vrai corpus ; chaque nombre cité a sa provenance | S8, S12 | 2 |
| **S14** | Audit de la VT | VT suspecte, filiation dans la station, file « VT suspecte » | § 2.2 | les pages suspectes du banc presse ressortent ; une personne tranche, l'agent propose | S4, S9 | 2 |
| **S15** | Extension | `api_version`, besoins et sonde, kit de conformité, gabarit ; recettes et règles de la station ; guide « ajouter une mesure » | § 2.6 | un plugin du gabarit passe le kit ; une règle de l'utilisateur apparaît dans la typologie sans code | S5 | 2 |
| **S16** | Échelle | essai à 5 000 pages (index, requêtes, interface, disque) ; budgets de temps | § 2.1, § 2.4 | cibles du § 7 tenues sur un portable de 16 Go | S8 | 2 |
| **S17** | Validation réelle | deux cas menés par un agent avec les procédures (§ 7) | — | voir § 7 | tout | 3 + calcul |
| **S18** | Documentation et version | guide de la station, procédures, configuration d'un client MCP, testeurs extérieurs | — | parcours P1-P8 testés sur le paquet installé | S17 | 2 |

**Jalons** :

- après **S2 + S3 + S11** : le **banc interrogeable** — un agent répond « où ce
  moteur perd-il du texte ? » avec des images, sans interface nouvelle ;
- après **S8** : la **station visuelle** — typologie, vignettes, comparaison ;
- après **S13** : la **station agentique** — un agent et une personne trient ensemble ;
- après **S18** : **Station 1.0**.

Ordre de grandeur : **une cinquantaine de sessions**, plus le calcul de S16 et S17.
Recommandation de départ : S1, S2 et S3 d'abord, puis S11 aussitôt, pour être utile
à un agent avant que l'interface n'existe.

---

## 5. Ce qui ne bouge pas

- Le `RunResult` (schéma 8), les mesures, les vues, les statistiques, l'inférence
  confirmatoire, les archives : la station les lit.
- Le rapport autonome : il reste le livrable d'un run, pour être lu sans serveur.
- Le mode public : aucun outil d'action, aucun plugin, aucune station persistante.
- Le point d'extension unique pour le code (sauf arbitrage C6).

---

## 6. Ensuite : données et modèles (ligne Modèles)

Reprise de `PLAN_ATELIER.md`, après la Station 1.0 (arbitrage C9). Elle s'appuie sur
la station : le tri et l'audit de la VT (S9, S14) deviennent la sélection de pages à
relire.

| Phase | But | Garde-fou principal |
|---|---|---|
| M1 Jeux de données | construire depuis une version de la VT, découper par unité d'indépendance (page, document, titre et date, fonds), figer, exporter (lignes, PAGE/ALTO, YOLO, Parquet) | aucun recouvrement entraînement/test : même document, même image (empreinte exacte et perceptuelle), filiation — **refusé**, pas signalé |
| M2 Relecture | correctifs proposés par un agent ou un moteur, appliqués par une personne ; file de relecture web (texte des lignes), aller-retour eScriptorium (géométrie) ; versions de la VT | l'agent ne peut pas appliquer |
| M3 Calcul | machines locale, ssh (une machine à GPU), Kaggle ; estimer, envoyer, suivre, rapatrier, annuler, reprendre | budget refusé au-delà ; secrets jamais écrits |
| M4 Entraîneurs | `TrainingSpec` ; kraken (reconnaissance par ligne), YOLO (zones), petit VLM en LoRA ; Tesseract en option ; essais de fumée en CI | manifeste qui permet de rejouer ; versions épinglées |
| M5 Registre de modèles | identité par empreinte, lignée, `modele=station:<nom>@<version>`, carte de modèle sans prose ; axe « contaminée » | un modèle entraîné sur une page du test est marqué contaminé (test) |
| M6 Expériences | carte d'expérience : hypothèse, **la** variable, témoin, mesure, effet minimal, puissance, graines, budget ; décision | « confirmatoire » seulement si déclaré avant |

Ordre de grandeur : une vingtaine de sessions, plus le calcul d'entraînement.

---

## 7. Critère « Station 1.0 prête »

- [ ] P1 à P8 tournent sur le paquet installé, chacun couvert par un test de bout en
  bout.
- [ ] **Invariant G2** vert sur le corpus de référence, le banc de démonstration et
  deux corpus réels ; **G3** : deux constructions de l'index, une empreinte.
- [ ] Garde-fous prouvés par des tests rouges devenus verts : l'agent ne peut ni
  trancher un statut réservé, ni dépasser un budget, ni lire hors des dossiers
  autorisés ; aucune mesure ne lit le carnet ; aucun outil d'action en mode public.
- [ ] Parité CLI ⇄ web ⇄ MCP verte, dettes vides.
- [ ] **Échelle**, sur un portable de 16 Go, 5 000 pages et 3 pipelines (cibles
  provisoires, confirmées en S16) : index construit en moins de 30 min depuis les
  artefacts ; requête filtrée et triée en moins de 1 s ; page ouverte avec calques en
  moins de 2 s ; index de moins de 2 Go.
- [ ] **Typologie** : chaque règle livrée passe ses exemples ; la part « autre » est
  mesurée sur deux corpus réels et sous la cible fixée en S5.
- [ ] **Validation réelle (S17)**, deux cas, menés par un agent avec les procédures et
  vérifiés par une personne en images :
  1. **presse** : le banc de segmentation de presse (48 pages, Gallica, Docling,
     Tesseract) étendu à quelques centaines de pages — d'où vient la perte de mots de
     chaque moteur (zones sautées, colonnes, ordre, lecture), avec les vignettes qui
     le montrent ;
  2. **imprimés anciens ou manuscrits** : la typologie patrimoniale d'un moteur sur
     un corpus public à VT, et l'effet d'une technique (prétraitement ou correction)
     occurrence par occurrence, contre un témoin.
- [ ] Le rapport autonome d'un run est produit à l'identique d'avant la station.
- [ ] Documentation : guide de la station, cinq procédures, configuration d'un client
  MCP, guide « ajouter une règle », guide des plugins à jour.

---

## 8. Hors périmètre de la V1 (décidé, pas oublié)

Éditeur de géométrie (aller-retour eScriptorium) · multi-utilisateurs et
hébergement · serveur MCP par HTTP avec outils d'action · agent embarqué ·
recherche par plongements et similarité d'images (pages semblables, doublons) — à
reconsidérer après S16 · second point d'extension en code (C6) tant qu'aucun besoin
réel ne le demande · entraînement (ligne Modèles, § 6) · génération de pages
synthétiques.

---

## 9. Risques et parades

| Risque | Parade |
|---|---|
| **Enflure** (le syndrome Picarones) : la station double la taille de Cinoc | quatre lignes, une phase à la fois, entière et budgétée ; hors périmètre écrit ; budgets de fichiers inchangés ; aucune mesure dupliquée (l'index rejoue les définitions du banc) |
| **Seconde définition** d'une erreur, qui diverge du banc | G2 vérifié à chaque construction ; l'index appelle `_alignment` et `regions`, jamais une copie |
| **Une typologie qui ment** (classes trop larges, « autre » caché) | multi-label par couches ; exemples obligatoires par règle ; part « autre » toujours affichée |
| **Taille** : occurrences par millions à l'échelle de Gallica | SQLite indexé, construction incrémentale, vignettes calculées à la demande et mises en cache ; essai S16 avant de promettre |
| **Interface lourde** à maintenir sans framework | pages rendues serveur, JS par modules, une seule bibliothèque vendue ; `no_dead_ui` étendu aux pages de la station |
| **L'agent conclut trop vite** ou cite des chiffres inventés | G1, G9 ; procédures à étapes obligatoires ; scénarios rejoués (S13) |
| **Coût** | G8 ; budget nul par défaut pour tout ce qui est facturé |
| **Sécurité** : l'agent fait exécuter du code ou lire des fichiers | stdio local ; liste blanche de dossiers ; plugins autorisés par une personne ; mêmes refus que le web |
| **Concurrence avec la route de la 1.0** | arbitrage C1 ; la station démarre sur une branche sans toucher un chiffre affiché |

---

## 10. Arbitrages à rendre (mainteneur) — chacun avant la phase qui en dépend

| # | Question | Recommandation | Avant |
|---|---|---|---|
| C1 | **Calendrier** : la station après le tag `v1.0.0` (une 2.0), ou dans la route de la 1.0 ? | Après : la route de la 1.0 n'accepte rien de neuf ; S1-S3 peuvent commencer sur une branche | S1 |
| C2 | **Interface** : amender D-094 pour une application servie (API JSON, modules JS, zoom profond par tuiles, une bibliothèque vendue) à côté du rapport autonome ? | Oui ; le rapport autonome reste tel quel | S7 |
| C3 | **Déterminisme** : étendre l'invariant à l'index ; carnet hors mesure | Oui (G3, G5) | S2 |
| C4 | **Station et dossier de données du web** : les unifier ? | Oui : `data_dir` devient une station par défaut | S2 |
| C5 | **Stockage** : SQLite (bibliothèque standard, FTS5) ou DuckDB/Parquet (extra) ? | SQLite ; réévaluer après S16 | S2 |
| C6 | **Extension des erreurs** : règles en données seulement, ou second point d'extension en code (`cinoc.detectors`) ? | Données seulement en V1 | S5 |
| C7 | **MCP** : SDK officiel en extra `[mcp]`, stdio, statut « humain seulement » au garde-fou | Oui ; HTTP hors V1 | S11 |
| C8 | **Procédures** : documents génériques servis comme invites MCP, plus un emballage pour un assistant de code ? | Génériques dans `docs/` ; l'emballage suit, sans logique | S13 |
| C9 | **Ligne Modèles** : dans la V1 de la station, ou après ? | Après (§ 6) | S18 |
| C10 | **VT suspecte** : seuil k et définition de l'indépendance des moteurs | k = 2 moteurs de familles différentes par défaut, réglable | S14 |
| C11 | **Nom** : « station » (`cinoc station`, `cinoc mcp`) | Oui | S2 |
