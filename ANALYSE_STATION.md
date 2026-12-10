# ANALYSE_STATION.md — Ce qui manque à Cinoc pour devenir une station de travail sur l'OCR

> **Statut : analyse, décembre 2026**, sur `main` (`6c3a487`). Elle mesure l'écart
> entre le Cinoc d'aujourd'hui et une **station de travail** que l'on pilote soi-même
> ou par un agent (serveur MCP). Le plan qui en découle est
> [`PLAN_STATION.md`](PLAN_STATION.md). Les verdicts sont **PROVISOIRES — à confirmer
> au build** (`CLAUDE.md` § 9) : le contact du code corrige souvent l'analyse.
>
> Les numéros de ligne datent de `6c3a487`. Les vues de mise en page dessinées et
> les fusions admissibles sont sur une branche en attente de fusion (PR #214) ;
> l'analyse les compte comme acquises quand elle le dit.

---

## 0. La cible, en une page

Une **station** est le lieu où l'on travaille l'OCR d'un corpus patrimonial, en
boucle :

```
lancer ou essayer → voir les erreurs → les classer et les trier → comprendre leur cause
     ↑                                                                    ↓
comparer à un témoin ← essayer une autre technique ← décider quoi corriger ou changer
```

Ce qu'une personne (ou un agent, par le même chemin) doit pouvoir faire :

| # | Geste | Exemple |
|---|---|---|
| V1 | **Lancer** un banc, ou **essayer** un moteur sur une image, sans écrire de spec | « passe ces 3 pages dans Docling et Tesseract, montre-moi le résultat » |
| V2 | **Parcourir** pages, zones, lignes et erreurs, **trier et filtrer** sur n'importe quel champ | « les pages où Docling perd plus de 20 % des mots, triées par titre de presse » |
| V3 | **Voir** une erreur **à sa place sur l'image**, avec ses voisines, moteur par moteur | la ligne 34 de la colonne 3, découpée, GT et trois moteurs dessous |
| V4 | Aller d'une **typologie** à **toutes ses occurrences** | « ſ lu f » → 412 occurrences → vignettes de lignes → page |
| V5 | Classer les erreurs **fines et tordues du patrimoine** | abréviation développée à tort, ligature ct, u/v, trait d'union de fin de ligne perdu, réclame lue dans le texte, colonne traversée |
| V6 | **Trier** : marquer, commenter, écarter, signaler une VT fausse, garder des listes | « VT suspecte », « tolérable », « à corriger dans la segmentation » |
| V7 | **Comparer** deux runs, deux techniques, deux moteurs, **sur les mêmes erreurs** | « ce qu'a corrigé le prétraitement, ce qu'il a cassé » |
| V8 | **Étendre** : brancher un moteur, une règle de typologie, une vue, sans forker | une règle « ꝓ → pro » écrite en YAML ; un segmenteur maison en paquet pip |
| V9 | **Piloter par agent** : tout ce qui précède par MCP, avec la provenance de chaque chiffre, sans que l'agent juge à la place du banc | « trouve où Docling perd du texte, montre-moi 10 exemples » |

Les outils de curation de jeux d'images (FiftyOne de Voxel51, avec son serveur MCP
et ses opérateurs) font V2, V4, V6, V8 et V9 **pour la vision par ordinateur
générique**. Aucun ne sait ce qu'est un ALTO, une ligne de base, un ordre de lecture,
une abréviation ou un profil de normalisation. C'est la place de Cinoc.

---

## 1. Ce qui existe et sur quoi la station se construit

Cinoc a déjà ce qui manque le plus souvent à un outil d'exploration : **une mesure qui
dit vrai**. La station ne la refait pas, elle l'expose.

| Acquis | Où | Ce qu'il apporte à la station |
|---|---|---|
| Identité par contenu : sha256 des images, des VT, des sorties d'étape ; `CorpusIdentity`, `ObservationId` | `domain/identity.py`, `pipeline/fingerprint.py` | des clés stables pour indexer et joindre |
| Statistiques suffisantes additives (comptes entiers, jamais tronqués) | `evaluation/statistics.py`, `MetricScore.stat` | un invariant de contrôle : la somme des instances doit retomber sur les comptes |
| Sorties complètes rechargeables sans relancer les moteurs : cache de reprise (`records/`, `blobs/`), archives BagIt, `--offline`, `Archive.rescore` | `app/resume.py`, `app/archive.py` | la matière première de l'index (textes, layouts, géométrie) |
| Un seul alignement canonique (CER, diff) | `evaluation/_alignment.py` | une seule définition de « où est l'erreur » |
| Un seul appariement de régions, exact, entier | `evaluation/matching.py`, `regions.py` | les événements de segmentation, sans seconde définition |
| Relations de structure : fusions, scissions (admissibles ou non, PR #214), traversées, zones oubliées, lignes hors blocs, ordre de lecture | `regions.py`, `region_attribution.py`, `line_matching.py`, `reading_order.py` | une typologie de structure déjà définie, à localiser |
| Familles patrimoniales : marqueurs (abréviations, ligatures, ſ, tildes nasaux), `hcpr`/`air`, chiffres romains, données structurées, MUFI, NER, conformité HIPE, fidélité textuelle | `evaluation/markers.py`, `archaic.py`, `roman.py`, `structured_data.py`, `metrics/philology.py`, `textual_fidelity.py` | les définitions des phénomènes à transformer en instances |
| 16 profils de normalisation (données) | `formats/text/normalization.py` | la notion d'erreur **tolérée** par une vue |
| Une trentaine de briques intégrées (OCR, VLM, segmenteurs, assembleurs, correction, vote) ; contrat `Module` unique ; découverte par entry points `cinoc.modules` ; `PARAMS` déclaratifs ; guide `docs/PLUGINS.md` testé | `app/modules/`, `adapters/extension.py` | V8 pour les moteurs, déjà fait |
| Runs du web en tâche de fond : `JobRunner`, progression par SSE, annulation coopérative | `app/jobs.py`, `interfaces/web/routers/runs.py` | V1 côté web |
| Parité web ⇄ CLI ⇄ page verrouillée par un garde-fou | `tests/guardrails/test_web_cli_parity.py` | le modèle pour un troisième transport (MCP) |
| Mode public fermé par défaut, chemins confinés, secrets jamais écrits | `app/security.py`, `interfaces/web/security/` | la base de la sécurité d'un serveur MCP |
| Rapport autonome : galerie, fiche par page, diff pleine page, vues de mise en page dessinées (PR #214) | `reports/` | le livrable figé, qui reste |

---

## 2. Les manques, domaine par domaine

Légende : **✗** absent · **◐** partiel · **✓** présent.

### 2.1 Données : il n'y a pas d'échantillons interrogeables

| Besoin | État | Constat |
|---|---|---|
| Une base d'échantillons (page, zone, ligne, mot, erreur) que l'on filtre et trie | ✗ | Tout est un `RunResult` JSON monolithique par run, validé en entier en mémoire. 14,9 Mo pour 48 pages et 4 pipelines (banc presse) ; `document_texts` seul pèse environ 100 Ko par page, soit environ 100 Mo pour 1 000 pages. Aucune base, aucun index, aucune pagination. La seule base est SQLite, pour l'historique des **agrégats** (`adapters/storage/history_store.py`). |
| Registre des runs d'un espace de travail | ✗ | Le web liste les `*.json` d'un dossier. Pas de lignée hors `derived_from`, pas de recherche. |
| Identité d'une page indépendante du corpus | ◐ | `DocumentRef.id` est local au corpus ; `image_sha256` existe mais ne sert pas de clé de jointure. |
| Joindre deux runs page à page ; « pages où A bat B de plus de X » | ✗ | `cinoc compare` compare des agrégats et des tests appariés dans un run ; aucune jointure par page n'est offerte. |
| Index « page → artefacts » (textes, layouts) | ✗ | Le cache est adressé par `lookup_key` (définition d'étape + entrées), pas par (page, pipeline). |
| Plafonds pensés pour un rapport, pas pour une base | ◐ | Codés en dur, sans réglage : 10 confusions, **5 pires lignes au total**, 5 documents (`diagnostics.py:41-43`), 50 mots (`word_errors.py:39`), 400 lignes par page (`document_lines.py:20`), 40 000 caractères par texte (`analysis.py:377`), 6 pages et 400 boîtes d'overlay (`overlays.py:44-45`), 60 fac-similés (`report_images.py:42`). |
| État de l'utilisateur : étiquettes, notes, statut de tri, vues sauvegardées | ✗ | Rien de mutable hors runs, corpus et historique. |

### 2.2 Erreurs : des comptes, pas des occurrences

| Besoin | État | Constat |
|---|---|---|
| **L'occurrence d'erreur** comme objet : type (S/D/I), texte attendu et lu, document, ligne, position, zone, moteur, vue | ✗ | L'alignement est calculé puis jeté. Les analyses gardent des comptes et des échantillons plafonnés sans position. `word_errors.py:72-75` reçoit `document_id` et l'ignore. |
| Relier une erreur de texte à sa **place sur l'image** | ✗ | `layout_text` (`formats/layout_text.py:166`) renvoie une chaîne, sans table « caractère → ligne → boîte ». `WorstLine` porte un numéro de ligne, pas de boîte. |
| Typologie au niveau du caractère | ✗ | La taxonomie est au mot, 8 classes, une seule par mot (`taxonomy.py:46-55`) ; les confusions ne comptent que les substitutions. |
| Classes manquantes | ✗ | ponctuation, chiffres, apostrophes, trait d'union de fin de ligne, espaces (mots collés ou coupés), u/v et i/j, abréviation développée ou perdue, exposants, erreurs multiples dans un mot, confusions de script (homoglyphes). La classe « other » est un fourre-tout non borné. |
| Erreurs **tolérées** par la vue | ✗ | Le profil s'applique avant tout calcul ; une classe que le profil a repliée (ſ, ligatures, u/v, apostrophes) ne peut plus apparaître. On ne voit ni ce qui est compté ni ce qui a été pardonné. |
| Phénomènes patrimoniaux comme **occurrences** | ◐ | Ils sont mesurés en taux de préservation (marqueurs, `hcpr`/`air`, romains, données structurées) ; les « pertes » sont 12 chaînes sans lieu. |
| Typologie par document, par type de zone, par strate | ✗ | Taxonomie et confusions sont agrégées par pipeline seulement. On ne peut pas dire « dans les notes de bas de page, ce sont les chiffres qui tombent ». |
| Même erreur, plusieurs moteurs | ✗ | Pas d'alignement des occurrences entre moteurs sur un même passage de la VT. |
| VT suspecte (tous les moteurs d'accord contre la VT) | ◐ | La filiation (`app/filiation.py`) détecte une VT qui descend d'une sortie ; rien ne signale un passage précis où la VT est probablement fausse. |
| Erreur de lecture de page dominée par l'ordre | ◐ | Le CER de page mêle lecture et ordre des blocs (banc presse : CER 0,41 pour des mots justes à 0,82). Le profil par défaut donne une seule ligne de chaque côté, et `fca` y vaut alors 1 − CER (`metrics/flexible.py`, D-288). Il manque une décomposition « lecture / découpage / interaction ». |
| Écritures gothiques (Fraktur) | ✗ | Aucune table propre : ſ/f, ꝛ, aͤ/oͤ/uͤ ne sont gérés que dans le profil `hipe`. |

### 2.3 Structure : des relations définies, rarement localisées

| Besoin | État | Constat |
|---|---|---|
| Événements de segmentation localisés (zone manquée, en trop, fusion, scission, traversée de colonnes) avec leur géométrie | ◐ | Les relations existent et sont exactes ; `region_attribution` donne une ligne par zone de la VT, **sans boîte**. Les vues dessinées (PR #214) les montrent, mais sur au plus 60 pages et dans le rapport seulement. |
| Confusion de type côté sortie (titre lu comme texte, illustration lue comme texte) | ✗ | Seul le type déclaré par la VT est compté. |
| Ordre de lecture : quels blocs sont déplacés, et où | ✗ | Seulement des agrégats (`reading_order_tau`, `line_misorder_rate`). |
| Colonnes, tableaux, légendes, réclames, titres courants : analyse propre | ◐ | Comptes par type de zone, pas de mesure du texte par type. |
| Lignes de base, hauteur de ligne | ◐ | `baseline_deviation_rate` existe, sans occurrence localisée. |

### 2.4 Visualisation : un rapport, pas un explorateur

| Besoin | État | Constat |
|---|---|---|
| Grille de pages triable et filtrable sur toute mesure, avec l'état dans l'URL | ◐ | Galerie paginée (60), filtres par strate et par anomalie (P90). Pas de tri par mesure, pas de recherche, pas de requête composée. |
| Calques sur l'image : VT, moteurs, zones, lignes, mots, erreurs | ◐ | Vues de mise en page dessinées (PR #214) : zones, deux vues à la fois, trois lectures. Pas de lignes ni de mots, pas d'erreurs de texte sur l'image. |
| Zoom profond sur une page de journal | ✗ | Fac-similé de 1 100 px, zoom « medium » par choix (D-094). Une colonne de presse n'est pas lisible. |
| Bande de lignes : vignette de la ligne, VT et N moteurs dessous | ✗ | Aucune découpe de ligne. |
| « Patchs » d'erreurs : une grille de vignettes d'occurrences d'un même type | ✗ | Pas d'occurrences, donc pas de patchs. |
| De la typologie aux occurrences, puis à la page | ✗ | Toutes les sections de typologie sont des agrégats sans lien. |
| GT et plusieurs moteurs côte à côte sur la même page | ◐ | Un moteur à la fois dans la fiche (onglets). |
| Run contre run sur une même page | ✗ | `compare.js` ne compare que le CER par (pipeline, vue). |
| Graphiques reliés aux filtres (cliquer une barre → filtrer) | ✗ | SVG statiques. |
| Passage à l'échelle de l'interface | ◐ | Une fiche `<template>` par document, une seule vivante : bon. Mais un seul fichier qui grossit avec le corpus (36 Mo pour 48 pages), sans chargement paresseux possible en `file://`. |

### 2.5 Essayer et lancer

| Besoin | État | Constat |
|---|---|---|
| **Essai immédiat** : une image téléversée + une brique → résultat dessiné | ✗ | Seul `POST /api/segmentation/run` s'en approche, sur un corpus existant et pour la segmentation seulement. Pour une transcription, il faut un corpus et un run. |
| Lancer une technique **sur une sélection** (une vue filtrée) | ✗ | Un run porte sur un corpus entier. |
| Un cas d'usage `exécuter un run` unique en couche `app` | ✗ | La CLI assemble vérification, découverte, exécution, rapport et exports dans `interfaces/cli.py:271-395` ; le web a son propre chemin (`JobRunner`). Contraire à `CLAUDE.md` § 8.4 pour un troisième transport. |
| Un plan de run renvoyé comme **objet** | ✗ | `run --check` imprime (`_print_plan`). |
| **Estimation du coût avant** un appel facturé, budget | ✗ | Le coût n'est connu qu'après (`economics.py`). Aucun plafond. Un agent pourrait lancer des appels payants sans limite. |
| Tâches persistantes, consultables après redémarrage | ✗ | `JobStore` en mémoire ; perdu au redémarrage. La CLI n'a ni tâche de fond ni statut. |

### 2.6 Extensibilité

| Besoin | État | Constat |
|---|---|---|
| Brancher un moteur | ✓ | Contrat `Module`, entry points, `PARAMS`, guide testé, paquet d'exemple installé en test. |
| Version du contrat, vérifiée à la découverte | ✗ | `version` est une chaîne libre ; pas d'`api_version`. |
| Déclarer ses besoins (extra, binaire, clé) et sa disponibilité | ✗ | Les briques intégrées ont des sondes écrites à la main (`engines.py`) ; une brique tierce a un statut générique. |
| Kit de conformité (`cinoc plugin check`) et gabarit de paquet | ✗ | Le paquet d'exemple vit dans `tests/fixtures/`. |
| Ajouter une **règle de typologie** sans code | ✗ | Les classes sont codées dans `taxonomy.py`. Les profils de normalisation montrent pourtant la voie : de la **donnée**, pas une prise. |
| Ajouter une métrique, une vue, une section | ◐ | Possible en interne, à plusieurs endroits ; impossible pour un tiers, **par choix** (`CLAUDE.md` § 3). |
| Recettes de l'utilisateur | ◐ | `load_recipes(directory)` lit un dossier ; la CLI ne l'expose pas. |

### 2.7 Agent

| Besoin | État | Constat |
|---|---|---|
| Serveur MCP | ✗ | Aucun code ni document. |
| Fonctions `app` appelables par un outil | ◐ | Beaucoup existent et sont propres (`engine_statuses`, `recipe_catalog`, `plan_recipe_run`, `orchestrator.run`, `load_run_result`, `plan_evaluation`) ; d'autres impriment (`_list_command`, `_corpus_command`, `_archive_command`). |
| Résumé compact d'un run, requêtes ciblées | ✗ | Un agent devrait lire un JSON de 15 Mo ou le HTML. |
| Montrer une image à l'agent | ✗ | Aucun rendu de page ou de ligne en image hors du rapport. |
| Erreurs typées pour l'agent (code, message, indice) | ◐ | `CinocError` en couche `app`, traduites en codes HTTP dans le routeur seulement. |
| Garde-fous : budget, liste blanche de dossiers, confiance dans les plugins, actions réservées aux personnes | ◐ | Le mode public refuse tout ce qui est risqué ; en local, la CLI fait confiance aux chemins et charge les plugins installés. |
| Agent et personne qui regardent **la même chose** | ✗ | Aucune session partagée : l'agent ne peut pas dire à l'interface « montre ces 40 erreurs ». |

---

## 3. Anomalies relevées en passant

À corriger quelle que soit la suite ; chacune mérite une ligne au `MIGRATION_PLAN.md`
quand elle est traitée.

1. `DocumentTextsCollector` : sa docstring parle des « pires » documents ; il les garde
   **tous**, chacun jusqu'à 40 000 caractères (`document_texts.py`, `analysis.py:377`).
   C'est l'essentiel du poids d'un `RunResult`.
2. `diagnostics.py:42` : les « 5 pires lignes » sont 5 au total pour tout le run, pas 5
   par pipeline ; un pipeline très mauvais peut toutes les prendre.
3. La fiche d'une page lisait la première vue déclarée (corrigé dans la PR #214) ; la
   même hypothèse « la première vue est la vue texte » peut se trouver ailleurs
   (`gallery.py:99-100`).
4. Numérotation des décisions : la PR #214 et `main` ont utilisé D-335 à D-337 pour
   des décisions différentes ; à renuméroter à la fusion.
5. `taxonomy.py:58-61` : la table des ligatures n'a ni ﬃ, ﬄ, ﬅ, ﬆ ni la ligature ct.
6. La classe `visual` replie `u→n` et `0→o` des deux côtés : une confusion réelle
   « u lu n » et un mot juste « nu » lu « un » tombent dans la même classe.

---

## 4. Les dix manques qui comptent le plus

Dans l'ordre où ils bloquent :

1. **Pas d'occurrence d'erreur.** Sans elle, ni tri, ni patchs, ni passage de la
   typologie à l'image (V3, V4, V6).
2. **Pas de lien texte → image.** La projection du texte ne garde pas la position de
   chaque caractère dans la page (V3).
3. **Pas de base interrogeable** d'échantillons, de runs et d'état de l'utilisateur
   (V2, V6, V7, V9).
4. **Une typologie trop grossière pour le patrimoine**, et aveugle à ce que le profil
   a pardonné (V5).
5. **Des événements de structure non localisés** (ordre de lecture, confusion de type
   côté sortie, colonnes) (V3, V5).
6. **Pas d'explorateur** : grille triable, calques, zoom profond, bandes de lignes,
   patchs, comparaison sur la même page (V2, V3, V7).
7. **Pas d'essai immédiat**, ni de run sur une sélection (V1).
8. **Pas de cas d'usage « run » unique, ni d'estimation ni de budget** : préalable à
   tout agent (V1, V9).
9. **Pas de serveur MCP**, ni de résumé compact, ni de rendu d'image pour l'agent, ni
   de session partagée (V9).
10. **Extension des règles et des vues** : rien pour ajouter une classe d'erreur ou un
    phénomène patrimonial sans toucher au code (V8).

Rien de tout cela n'oblige à toucher au `RunResult` ni aux mesures : la station
**indexe** ce que le banc a produit, elle ne le remplace pas. C'est l'idée directrice
du plan.

---

## 5. Travaux voisins

| Outil | Ce qu'il fait | Ce que la station fait autrement |
|---|---|---|
| FiftyOne (Voxel51) | base d'échantillons, application de navigation (grille, filtres, patchs, panneau d'évaluation), plugins (opérateurs et panneaux), serveur MCP (plus de 80 opérateurs). L'OCR n'y existe qu'en greffon communautaire (`text_evaluation_metrics` : CER, WER, ANLS par échantillon) | typologie d'erreurs de texte et de structure propre au patrimoine ; ALTO/PAGE ; profils de normalisation ; fusions admissibles ; ordre de lecture ; statistiques confirmatoires ; déterminisme |
| dinglehopper (OCR-D) | CER et WER d'une page ALTO, PAGE ou texte ; rapport HTML de différences | même usage, mais à l'échelle d'un corpus, typé, trié, relié à l'image |
| Outil d'évaluation de mise en page PRImA | erreurs de segmentation pondérées par scénario | la station en garde les relations, sans les poids (D-337, PR #214) |
| eScriptorium (kraken), Transkribus | annotation, entraînement, transcription | la station mesure et trie ; la correction de géométrie reste dans ces outils |
| Character Error Vector (Bourne et al., 2026, arXiv:2604.06160) | mesure en sac de caractères qui décompose l'erreur d'une page en part **découpage**, part **lecture** et interaction | précisément ce qui manque au CER de page (§ 2.2) ; candidat à une métrique interne |
