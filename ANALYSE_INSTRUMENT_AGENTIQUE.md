# ANALYSE_INSTRUMENT_AGENTIQUE.md — Cinoc comme instrument de visualisation et de recherche agentique (OCR, segmentation, structure logique, OLR)

> **Statut : analyse, 2026-12-14**, sur `main` (`06797d3`). Elle juge Cinoc pour un usage
> précis : **un instrument que l'on regarde et qu'un agent pilote par MCP** pour
> étudier l'OCR/HTR, la segmentation, la structure logique et l'OLR, **à côté** d'outils
> de suivi d'expériences comme MLflow. Elle prolonge
> [`ANALYSE_STATION.md`](ANALYSE_STATION.md) (écart de départ) et
> [`PLAN_STATION.md`](PLAN_STATION.md) (ce qui a été livré depuis), qu'elle ne recopie
> pas. Les verdicts et recommandations sont **PROVISOIRES — à confirmer au build**
> (`CLAUDE.md` § 9). Aucune ligne de code n'est proposée ici sans consommateur nommé.

---

## 0. Verdict en une page

**Cinoc est pertinent, et sur un point il est rare : la mesure.** Il est le *juge*
dont une boucle agentique a besoin : des chiffres déterministes, reconstruits depuis
des statistiques suffisantes, chacun avec sa provenance (run, vue, métrique, effectifs),
des absences qui ne se lisent jamais comme des zéros, un index des erreurs qui doit
retomber **exactement** sur les comptes publiés (G2), des archives BagIt rejouables sans
réseau, et un agent qui ne peut ni trancher la vérité terrain ni dépasser un budget.
Aucun outil généraliste (MLflow, W&B, FiftyOne) ne sait ce qu'est un ALTO, une ligne de
base, une fusion de colonnes admissible, un profil de normalisation ou un ſ lu f.

**Mais l'instrument est inégal selon l'objet étudié :**

| Objet | Mesure | Visualisation | Pilotage MCP | Verdict |
|---|---|---|---|---|
| Texte (OCR/HTR, OCR→LLM, VLM) | ✓ riche | ✓ rapport + web | ✓ index d'erreurs, images de ligne | **prêt** |
| Segmentation physique (zones, lignes) | ✓ riche | ✓ vues dessinées (rapport, plafonnées) | ◐ par métriques de page seulement | **à compléter côté agent** |
| OLR (typologie des zones) | ✓ vocabulaire commun, accord de types | ◐ tableau + calque « types » | ✗ | **à exposer** |
| Ordre de lecture | ✓ Kendall, couverture, lignes déplacées | ◐ calque « ordre » | ✗ hors agrégats | **à exposer** |
| Structure logique (articles, hiérarchie) | ✗ lue et dessinée, **non mesurée** | ◐ listes emboîtées | ✗ | **manque de fond** |
| Recherche multi-runs (balayages, lignée) | ◐ historique SQLite | ✗ | ◐ `compare` de deux runs | **la place de MLflow** |

**En une phrase :** Cinoc est déjà un bon instrument agentique *pour le texte* ; pour la
segmentation et l'OLR, la mesure existe mais l'agent ne la voit pas ; pour la structure
logique, c'est la mesure elle-même qui manque ; et pour la recherche à l'échelle de
dizaines de runs, il faut un compagnon de suivi d'expériences — rôle que MLflow tient
bien, **à condition de ne lui confier que le rangement, jamais le jugement**.

---

## 1. Ce qu'est Cinoc aujourd'hui (faits mesurés sur l'arbre)

| Élément | État |
|---|---|
| Taille | ~77 700 lignes Python en 8 couches (`evaluation` 17 300, `adapters` 16 100, `app` 14 000, `reports` 12 300, `interfaces` 7 900) ; 521 fichiers de test ; garde-fous d'architecture actifs |
| Schéma de sortie | `RunResult` v8 (`evaluation/result.py:44`), unique |
| Moteurs texte | `tesseract` (binaire), `kraken`, `pero`, `calamari`, `mistral_ocr`, `google_vision`, `azure_di`, LLM/VLM `openai`, `anthropic`, `mistral`, `ollama`, `precomputed` |
| Segmenteurs | `pp_doclayout`, `doclayout_yolo`, `tesseract_layout`, `granite_docling` (découpe et lit), `remote_segmenter` (HF), processeur OCR-D (`adapters/layout/ocrd_processor.py`), `alto_source`/`cli_source` (sorties d'autres outils) |
| Autres briques | prétraitement, vote à trois moteurs, post-correction structurée ALTO→ALTO (`saknussemm`), NER spaCy, estimateur de qualité D'AlemBERT |
| Formats | ALTO, PAGE (y compris coordonnées d'avant 2013), DocLang, texte ; fichiers de zones exclues ; tout XML durci |
| Corpus | import IIIF, Gallica, eScriptorium, HTR-United, HuggingFace, ZIP |
| Extension | un seul contrat `Module` (couche 4), entry points `cinoc.modules`, `PARAMS` déclaratifs, `docs/PLUGINS.md` |
| Reproductibilité | identités par sha256, cache de reprise, `--offline`, archives BagIt (`seal`/`verify`/`rescore`/`reproduce`), historique SQLite par série (corpus, profil, politique, qualité, pipeline, vue) |
| Transports | CLI (`cinoc …`), web (`cinoc serve`), MCP (`cinoc mcp`, stdio) — parité verrouillée par `tests/guardrails/test_web_cli_parity.py` |

---

## 2. Pertinence par domaine

Légende : **✓** présent et solide · **◐** partiel · **✗** absent.

### 2.1 Texte : OCR, HTR, OCR→LLM, VLM — ✓ prêt

| Capacité | État | Où |
|---|---|---|
| CER/WER, précision mots, sac de mots, CER diplomatique, `fca`, recherchabilité | ✓ | `evaluation/metrics/text.py`, `bow.py`, `flexible.py` |
| Phénomènes patrimoniaux : abréviations, ligatures, ſ, MUFI, diacritiques, chiffres romains, données structurées (monnaies, nombres), `hcpr`/`air` | ✓ | `markers.py`, `archaic.py`, `roman.py`, `structured_data.py`, `metrics/philology.py` |
| Hallucination (insertions non ancrées, trigrammes sans ancre) — essentiel pour OCR→LLM et VLM | ✓ | `document_hallucination.py`, `unanchored_trigrams` |
| 16 profils de normalisation ; erreurs **tolérées** visibles à part | ✓ | `formats/text/normalization.py`, index `tolerated=True` |
| Occurrences d'erreurs sans plafond, typées (7 règles YAML à exemples), localisées sur la ligne | ✓ | `app/error_index.py`, `app/error_types.yaml` |
| Inférence appariée, intervalles, analyses de rangs, grappes (document/ark) | ✓ dans le `RunResult` | `evaluation/inference*.py`, `rank_*.py` |
| Calibration des confiances (ECE/MCE) | ✓ | `calibration.py` |

**Limite pour un agent :** il lit moyennes et effectifs, pas les intervalles ni les tests
appariés (cf. § 3.2, L4). Un classement qu'il tire de deux moyennes voisines n'est pas un
résultat.

### 2.2 Segmentation physique — ✓ en mesure, ◐ pour l'agent

| Capacité | État | Où |
|---|---|---|
| Appariement de régions exact (un seul optimum), par géométrie | ✓ | `evaluation/matching.py`, `regions.py` |
| Détection de régions, fusions/scissions (admissibles ou non), recouvrement | ✓ | `metrics/layout.py` (`region_detection`, `region_merge_*`, `region_split_*`) |
| Événements de lignes définis **une fois** : manquée, coupée, fusionnée, traversante, parasite, déplacée | ✓ | `evaluation/structure_events.py` (D-414) |
| Coût en CER attribué à chaque région de la VT | ✓ | `region_attribution.py`, `reference_region_cer` |
| VT à régions seules (presse OLR), zones exclues, repères ALTO/PAGE incohérents exclus avec motif | ✓ | QC segmentation Q3, Q13, Q15 |
| Ligne de base | ◐ agrégat seul | `baseline_deviation_rate` |
| Inspection **sans VT** (« les zones tombent-elles sur les blocs ? ») et jugement au carnet | ✓ CLI + web | `app/inspection.py` (D-419, D-422) |
| Campagne « garder la segmentation Gallica ou resegmenter » à l'échelle (milliers de pages, reprise, tri) | ✓ | `PLAN_QC_SEGMENTATION.md` § 7 (Q0–Q18 livrées) |

**Ce que l'agent n'a pas** : aucun outil MCP ne rend les événements de structure, les
statuts de zones ou une image **avec ses zones**. `page_image` renvoie la page nue
(`interfaces/mcp_server.py`, `thumbnail_bytes`) alors que `PLAN_STATION.md` E1 annonçait
« image d'une page avec zones (VT et sortie) ». L'agent voit la segmentation **seulement**
par les métriques par document que `query` sait trier.

### 2.3 OLR (typologie des zones) — ✓ en mesure, ✗ pour l'agent

| Capacité | État | Où |
|---|---|---|
| Types lus, jamais devinés (ALTO `TYPE`/`TAGREFS`, PAGE `@type`, SegmOnto) ramenés à 15 catégories communes | ✓ | `evaluation/region_types.py` (`CATEGORIES`) |
| Régions manquées / non couvertes **par type** (colonne oubliée ≠ réclame écartée) | ✓ | `region_types.py` (Q5c) |
| Accord de types VT ↔ sortie (matrice de confusion des catégories) | ✓ | `TypeAgreement` (`qc_payloads.py`, `layout_views.py`) |
| Calque « types » dans la fiche de page | ◐ | `reports/sections/_layout_view.py` — 60 pages au plus |
| Un pipeline sans type de zone de texte « ne fait pas d'OLR » et le dit | ✓ | `docs/qc-segmentation.md` |
| Exposition MCP | ✗ | — |

### 2.4 Ordre de lecture — ✓ mesuré, ◐ montré, ✗ pour l'agent

Kendall par paires discordantes, normalisé en comptes (`reading_order.py`), couverture,
`line_misorder_rate`, lignes déplacées (`structure_events.py`). Le calque « ordre et
articles » dessine l'ordre. Mais **aucune localisation exploitable par un agent** (quels
blocs, déplacés où) n'est servie hors du rapport.

### 2.5 Structure logique — ✗ le manque de fond

| Capacité | État | Constat |
|---|---|---|
| Lire les groupes d'un PAGE (`OrderedGroup`/`UnorderedGroup` → articles) | ✓ | `layout_views.py` (`OutlineGroup`) |
| Dessiner la « description logique » en listes emboîtées | ◐ | rapport seulement |
| **Mesurer** l'accord d'articles (une zone dans le bon article, articles fusionnés ou coupés) | ✗ | rien ne compte la structure logique : elle est dessinée, jamais notée |
| Hiérarchie de titres, table des matières, liens titre → corps | ✗ | — |
| METS logique (`structMap LOGICAL`) de la presse BnF / Europeana | ✗ | METS n'est lu que comme conteneur (OCR-D, `dataset_standardize.py`) |
| NER et conformité HIPE (structure *sémantique* du texte) | ✓ | `ner.py`, `conformity.py`, `SPEC_HIPE.md` |

Pour un instrument de recherche sur la structure logique, c'est **la** lacune : la
matière (groupes PAGE, appariement des régions) existe, la mesure non. Une mesure
d'accord de partition (paires de zones « même article » : précision/rappel/F1 en comptes,
additifs comme le reste) se poserait sur l'appariement existant sans seconde définition
(cf. R6).

### 2.6 Visualisation — ◐ un très bon rapport, un explorateur naissant

| Surface | Ce qu'elle fait bien | Ses plafonds |
|---|---|---|
| Rapport autonome HTML (FR/EN) | chiffres auditables, galerie, fiche par page, diff pleine page, vues de mise en page à calques (erreurs / types / ordre-articles), tests statistiques | 60 pages dessinées, 1 000 zones par calque, zoom moyen sans zoom profond (D-094), un fichier qui grossit avec le corpus (≈36 Mo pour 48 pages) |
| `cinoc serve` | rapport servi avec ses images, bibliothèque, composeur de runs, suivi SSE, jugement des inspections, carnet | pas de grille triable sur toute mesure, pas de bandes de lignes multi-moteurs, pas de « patchs » d'occurrences, pas de vue partagée pilotée par l'agent |
| MCP | images JPEG de page et de ligne pour l'agent | page sans calques |

### 2.7 Pilotage agentique (MCP) — ◐ solide en lecture, étroit en action

Détaillé au § 3.

---

## 3. Le serveur MCP, tel qu'il est

### 3.1 Surface

| Outil | Rôle | Pendant (parité) |
|---|---|---|
| `runs_list`, `run_overview`, `query`, `document_detail` | runs, agrégats + effectifs, observations triées/filtrées, tout sur un document | `cinoc query`, `GET /` |
| `page_image`, `line_image` | JPEG de la page (1 100 px), de la ligne d'une occurrence | routes fac-similé / ligne |
| `compare` | deltas B − A par (pipeline, vue, métrique) | `cinoc compare` |
| `errors_search`, `errors_group` | occurrences d'éditions, groupées par confusion / type / document / pipeline, part non classée | `cinoc errors` |
| `notes_list`, `note_add` | carnet : constats d'agent **avec preuves**, statuts limités | `cinoc notes` |
| *si `--specs-dir`* `run_plan`, `run_launch`, `run_status`, `run_cancel`, `run_rescore` | lancer une spec **déposée par une personne**, sous budget d'appels facturés | `cinoc run`, `/api/runs` |
| invite `diagnostiquer` | procédure : agrégats → pires pages → **regarder l'image** → erreurs → constats prouvés | — |

### 3.2 Ce qui le rend digne de confiance

- **Aucune logique dans le transport** : chaque outil appelle une fonction `app` déjà
  appelée par la CLI ou le web (`CLAUDE.md` § 8.4, D-343, D-405).
- **Provenance** de chaque nombre (G1) ; une valeur absente porte son motif.
- **Pas de SQL fourni par l'agent** : filtres typés, requêtes paramétrées
  (`adapters/storage/error_index_store.py`).
- **L'agent propose, la personne tranche** : `AgentStatus` exclut « confirmé » et « VT
  fausse » (G7).
- **Budget refusé, pas averti** (G8), nul par défaut, non relevable par l'agent ; journal
  de toutes les actions (G6) ; aucun outil d'action en mode public.

### 3.3 Limites constatées pour l'usage visé

| # | Limite | Effet sur la recherche agentique | Preuve |
|---|---|---|---|
| L1 | `page_image` sans calques | l'agent ne peut pas *voir* une erreur de segmentation, seulement la page | `mcp_server.py`, `thumbnail_bytes` |
| L2 | Rien sur la mise en page : ni statuts de zones, ni événements de structure, ni types, ni ordre, ni inspections | segmentation/OLR/ordre invisibles autrement qu'en agrégats par page | `READ_TOOLS` |
| L3 | L'index n'a que les éditions du CER ; les événements de structure n'y sont pas | « toutes les colonnes traversées par ce moteur » est impossible | `structure_events` n'a que deux consommateurs, tous deux en `evaluation/` |
| L4 | Ni intervalle ni test apparié par MCP | l'agent classe sur des moyennes (limite déjà notée, `PLAN_STATION.md` § 6) | `run_query.AggregateRow` |
| L5 | Pas de catalogue (moteurs, recettes, profils, prompts) par MCP | l'agent ne sait pas ce qu'il pourrait essayer | `cinoc list` sans pendant MCP |
| L6 | L'agent ne lance que des specs écrites par une personne, sans variante | pas de balayage de paramètres (seuil de segmenteur, `psm`, modèle kraken) : la question de recherche doit être entièrement pré-écrite | `_mcp_actions.py` |
| L7 | Un run lancé par l'agent n'est pas indexé | les outils `errors_*` sont muets sur ses propres expériences | `PLAN_STATION.md` § 6 |
| L8 | Chaque appel relit et valide le `RunResult` entier | ≈15 Mo pour 48 pages ; à des milliers de pages, chaque question coûte un chargement complet | `load()` dans `build_server`, aucun cache |
| L9 | `runs_list` = fichiers d'un dossier ; pas de lignée, d'étiquettes, de recherche par paramètre | au-delà de quelques runs, l'agent se perd | `available_reports` |
| L10 | stdio, un poste, pas d'authentification ; G7/G8 ne tiennent que pour un agent **sans** shell | correct pour un poste de chercheur, pas pour un service partagé | `PLAN_STATION.md` § 6 |

---

## 4. La boucle de recherche agentique, étape par étape

| Étape de la boucle | Couverte ? | Par quoi / ce qui manque |
|---|---|---|
| 1. Situer le corpus (strates, grappes, VT partielle, filiation de la VT) | ◐ | `corpus qc`, filiation (`app/filiation.py`) en CLI ; rien par MCP |
| 2. Formuler une hypothèse (« resegmenter aide les monographies du XVIIᵉ à deux colonnes ») | — | rôle de l'agent |
| 3. Choisir l'expérience (recettes, briques, réglages) | ✗ pour l'agent | L5, L6 |
| 4. Estimer le coût, lancer, suivre, annuler | ✓ | `run_plan` → `run_launch` → `run_status` / `run_cancel`, budget |
| 5. Lire le résultat avec son incertitude | ◐ | agrégats + effectifs ✓ ; intervalles et tests appariés ✗ (L4) |
| 6. Localiser les causes : texte | ✓ | `errors_group` → `errors_search` → `line_image` |
| 6. Localiser les causes : segmentation, OLR, ordre, structure | ✗ | L1, L2, L3 ; structure logique non mesurée (§ 2.5) |
| 7. Regarder (G9) | ◐ | page et ligne ✓ ; zones ✗ |
| 8. Consigner un constat prouvé, le faire relire | ✓ | `note_add` + page web ; verdict humain |
| 9. Comparer à un témoin, suivre dans le temps | ◐ | `compare` (deux runs, sans contrôle de comparabilité) ; historique en CLI seulement |
| 10. Publier ce qui a été trouvé, rejouable | ✓ | archives BagIt, empreinte racine, `rescore` hors ligne |

Les étapes **3, 5 et 6-structure** sont celles qui bloquent l'usage visé.

---

## 5. Complémentarité avec MLflow et les autres outils

### 5.1 Le partage des rôles

> **Cinoc juge, les autres rangent, annotent ou tracent.** Une règle suffit : un chiffre
> de qualité ne naît que dans Cinoc ; il peut être *copié* ailleurs avec sa provenance,
> jamais recalculé ni résumé ailleurs.

| Outil | Ce qu'il fait mieux que Cinoc | Ce qu'il ne sait pas faire | Frontière recommandée |
|---|---|---|---|
| **MLflow** (tracking, registry, UI, serveur MCP orienté traces dans les versions récentes) | ranger des centaines de runs, params/métriques/artefacts, recherche et filtres, graphiques multi-runs, registre de modèles (un kraken affiné, un YOLO réentraîné), traces d'appels LLM | effectifs, absences motivées, séries non comparables, statistiques suffisantes, ALTO, images annotées | **export à sens unique** Cinoc → MLflow (§ 5.2) ; MLflow ne renvoie rien dans Cinoc |
| **Weights & Biases** | idem MLflow, tableaux riches, balayages | idem | même frontière que MLflow ; n'en choisir qu'un |
| **DVC / git-annex** | versionner corpus et VT volumineux | — | en amont : le corpus versionné, Cinoc hache ce qu'il lit (identité par contenu) |
| **FiftyOne** (curation d'images, MCP, opérateurs) | explorer des milliers d'images, filtres visuels, patchs, embeddings | ALTO, ordre de lecture, profils, VT textuelle patrimoniale | possible **visionneuse** des zones (export des détections) ; ne pas y déporter la mesure |
| **eScriptorium, Label Studio, Transkribus** | corriger la VT, annoter des zones | mesurer, comparer des pipelines | aller : import (déjà pour eScriptorium) ; retour : les notes « VT suspecte » du carnet comme liste de travail d'annotation |
| **OCR-D** | chaînes de processeurs normalisées, workspaces METS | banc statistique comparatif | déjà branché : un processeur OCR-D est une brique (`ocrd_processor.py`) |
| **dinglehopper, ocrevalUAtion, PRImA** | références historiques de mesure | intégration agentique, inférence | **oracles** de test (déjà pour dinglehopper, venv d'oracles) |
| **Langfuse / Phoenix / MLflow Tracing** | traces fines des appels LLM (prompts, jetons, latences) | qualité du texte produit | complémentaire des `StepRecord` : Cinoc garde ce qui a été noté, le traceur ce qui a été dit au modèle |
| **DuckDB / notebooks** | analyses ad hoc | — | lire les CSV (`--csv`, exports QC par région et par page) et l'index SQLite en lecture |

### 5.2 Brancher MLflow sans trahir Cinoc

**Deux voies, par ordre de coût :**

1. **Composition côté agent, zéro code** : l'agent a deux serveurs MCP (Cinoc et MLflow).
   *Risque* : l'agent recopie des chiffres d'un serveur à l'autre — exactement ce que G1 et
   l'invariant anti-hallucination interdisent. **À éviter pour les métriques**, acceptable
   pour des notes et des liens.
2. **Un export déterministe** (recommandé quand une campagne de balayage en a besoin) :
   une capacité `app` (`export_to_tracking(run_result, archive)` ou équivalent), un extra
   `[mlflow]`, transports CLI (`cinoc archive export-mlflow` ou une option de `run`) **et**
   MCP (parité). Ce n'est **pas** un point d'extension : un exporteur first-party, comme
   `csv_export`.

**Correspondance proposée** (provisoire) :

| `RunResult` / archive | MLflow | Pourquoi ainsi |
|---|---|---|
| clé de série de l'historique : corpus, profil, politique d'échec, qualité principale, vue | **tags** + nom d'expérience par (corpus, profil, politique) | deux séries ne doivent jamais se croiser sur un graphique (D-288, D-313) ; MLflow ne le sait pas, la structure d'expérience l'impose |
| pipeline | un run MLflow **enfant** par pipeline, sous un run parent par run Cinoc | une comparaison de pipelines devient une comparaison de runs MLflow |
| spec (hash des paramètres), `code_version`, identité du corpus, empreinte racine de l'archive | params | traçabilité, et le chemin de retour vers le juge |
| agrégat principal **et** `support`, `expected`, bornes d'intervalle | métriques sœurs (`cer`, `cer.support`, `cer.expected`, `cer.ci_low`, `cer.ci_high`) | une valeur sans effectifs ni intervalle est un chiffre orphelin |
| valeur absente | **aucune** métrique + tag `cer.absent=<motif>` | MLflow lit un trou comme rien et un 0 comme 0 : ne jamais écrire 0 |
| rapport HTML, `run_result.json`, index d'erreurs | artefacts | l'humain clique de MLflow vers la preuve |
| test apparié A vs B | artefact JSON + tag de verdict | pas une métrique scalaire : une différence n'est pas une performance |

Ce qu'on gagne : la vue « des cinquante runs du balayage de seuils de DocLayout-YOLO,
lequel améliore `region_detection` sans dégrader `reference_region_cer` », le registre des
modèles affinés reliés aux runs qui les ont jugés, et l'UI de comparaison multi-runs que
Cinoc n'a pas et n'a pas vocation à refaire.

---

## 6. Recommandations, par ordre de levier

Chacune suit la règle maison : une capacité en couche `app`, deux ou trois transports
minces, garde-fou de parité, un consommateur réel avant d'écrire, un test rouge d'abord.

| # | Recommandation | Débloque | Matière déjà là | Taille |
|---|---|---|---|---|
| R1 | **Page avec calques** pour l'agent : `page_image(…, layers=["truth", "<pipeline>"], reading="errors\|types\|order")`, raster des mêmes zones et statuts que le rapport | L1 ; G9 pour la segmentation | `layout_views` (statuts, catégories, ordre), `layout_svg`, Pillow | M |
| R2 | **Index de structure** : ajouter à l'index des erreurs les événements de `structure_events` et les statuts de zones, **localisés** (boîte), sans plafond, contrôlés comme G2 (les comptes retombent sur les métriques de lignes et de régions) ; outils `structure_search`/`structure_group` | L2, L3 ; « toutes les colonnes traversées » | `structure_events.py`, `region_attribution.py`, `error_index_store` | L |
| R3 | **Incertitude par MCP** : intervalles et tests appariés dans `run_overview` / `compare`, et contrôle de comparabilité de deux runs (corpus, vues, protocole) | L4, étape 5 | `inference_payloads.py`, avertissements de `cinoc compare` | S |
| R4 | **Catalogue par MCP** : moteurs disponibles et pourquoi, recettes, profils | L5 | `cinoc list` (parité directe) | S |
| R5 | **Specs à variantes déclarées** : la personne écrit la spec **et** les paramètres que l'agent peut faire varier (liste blanche, bornes) ; `run_plan`/`run_launch` acceptent ces surcharges seulement | L6, étape 3 — sans céder G7/G8 | `--set` des recettes, `PARAMS` déclaratifs | M |
| R6 | **Mesure de la structure logique** : accord d'articles en comptes de paires (précision, rappel, F1 additifs), puis hiérarchie de titres ; lecture du METS logique quand un corpus réel l'exige | § 2.5 | appariement de régions, `OutlineGroup` | L |
| R7 | **Inspections par MCP** (segmentation sans VT : regarder, consigner) | exploration OLR de fonds sans VT | `app/inspection.py`, carnet | S |
| R8 | **Indexer à la fin** d'un run lancé par l'agent ; **cache** du `RunResult` par empreinte dans le serveur MCP | L7, L8 | `run_case`, `error_index` | S |
| R9 | **Export MLflow** (§ 5.2), extra `[mlflow]`, quand une campagne de balayage le demande | L9, étape 9 | `history.py` (aplatissement par série), `csv_export` | M |
| R10 | MCP par HTTP + authentification | L10 | — | **à ne pas faire** sans usage partagé réel (`PLAN_STATION.md` § 5) |

**Ordre conseillé** : R3 + R4 + R8 (petits, immédiatement utiles) → R1 (l'agent *voit* la
segmentation) → R2 (l'agent *cherche* dans la segmentation) → R5 (l'agent *expérimente*)
→ R6 (la structure logique devient mesurable) → R9 quand le nombre de runs l'exige.

**Critère de réussite proposé** (dans l'esprit de `PLAN_STATION.md` § 7) : par MCP
seulement, un agent explique sur le banc de presse (48 pages, trois segmenteurs) **où et
pourquoi** chaque segmenteur perd du texte — colonnes traversées, réclames lues comme
texte, articles coupés —, chaque constat prouvé par une image à calques et un compte qui
retombe sur le `RunResult` ; une personne les relit et les juge dans `cinoc serve`.

---

## 7. Risques et points de vigilance

| Risque | Pourquoi il compte ici | Parade |
|---|---|---|
| **Dérive de surface** | « instrument de recherche » invite à tout ajouter (grille, zoom profond, huit pages d'UI) — ce que `CLAUDE.md` § 2 et § 5.3 interdisent et ce que `PLAN_STATION.md` § 5 a écarté | une recommandation = un consommateur nommé ; R10 et le zoom profond restent hors périmètre |
| **Moteurs non déterministes** (VLM, LLM) | l'agent lance beaucoup ; `--repeat` publie la dernière répétition et l'index relit la première (`PLAN_STATION.md` § 6) | régler ce défaut avant d'ouvrir R5 |
| **Chiffres recopiés par l'agent** | un nombre retapé dans MLflow, un rapport ou un carnet échappe à G1 | export déterministe (R9), constats qui citent des preuves, pas des valeurs |
| **Circularité de la VT** | une VT segmentée par le même outil qu'un candidat l'avantage ; une VT tirée de l'ALTO Gallica juge Gallica contre lui-même | déjà détecté et averti (QC § 1) ; à exposer à l'agent (étape 1) |
| **Coût** | balayages × moteurs facturés | budget d'appels nul par défaut ; R5 ne doit jamais permettre de relever le budget |
| **Agent avec shell** | G7/G8 ne tiennent que pour un agent limité au MCP | le dire dans la consigne de déploiement ; isoler l'agent (conteneur sans shell) quand l'enjeu le demande |
| **Échelle** | `RunResult` monolithique ; rapport de 36 Mo pour 48 pages | R8 (cache) ; l'index SQLite comme surface de requête, le rapport comme livrable |

---

## 8. Conclusion

Pour **le texte**, Cinoc est dès aujourd'hui un instrument de recherche agentique sérieux :
un agent peut diagnostiquer un run, descendre jusqu'à l'occurrence, regarder la ligne,
consigner un constat prouvé, et une personne le juge — sans qu'aucun chiffre ne sorte
d'ailleurs que du banc. Pour **la segmentation et l'OLR**, la mesure est l'une des plus
complètes du domaine (appariement exact, événements définis une fois, typologie lue et non
devinée, zones exclues, coût en CER par zone), mais l'agent n'y a pas accès : quatre
petits à moyens chantiers (R1, R2, R4, R7) suffisent à l'ouvrir. Pour **la structure
logique**, il faut d'abord une mesure (R6). Pour **la recherche à l'échelle de nombreux
runs**, MLflow est un bon compagnon — rangement, lignée, registre, graphiques multi-runs —
à condition d'être alimenté par un export déterministe qui garde effectifs, absences et
séries, et de ne jamais devenir un second juge.
