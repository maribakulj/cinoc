# PLAN_QC_SEGMENTATION — contrôle qualité de la segmentation Gallica

> Plan exécuté par une boucle autonome, phase par phase (§ 6). L'**état** de chaque
> phase est tenu au § 7, dans le même commit que la phase. Décision fondatrice :
> D-316 (`MIGRATION_PLAN.md`).

## 0. La question et la campagne visée

**Question.** Pour un type de document Gallica (principalement des **monographies**),
peut-on réocriser en **gardant la segmentation de l'ALTO Gallica** (blocs et lignes),
ou faut-il **resegmenter** ? Réponse à grain fin — ligne, bloc, page — puis agrégée
par strate, avec le coût en CER de chaque type d'erreur de segmentation.

**Campagne visée** (après ce plan, hors de lui) : **des milliers de pages**. Le
corpus est constitué **hors de Cinoc** : un script du mainteneur télécharge chaque
page de l'API Gallica (image + ALTO Gallica) et la confie à un producteur de vérité
terrain (VT) — aujourd'hui BBVLM : lignes par un segmenteur (kraken / eynollah),
texte par un VLM, lignes douteuses écartées. Une fois le corpus **terminé**, on lance
l'analyse avec Cinoc.

**Ce plan** n'implémente que **Cinoc** : lire un corpus terminé, mesurer, attribuer,
trier, à l'échelle, de façon déterministe et reprenable. **Aucun lien avec BBVLM ni
avec le script** : Cinoc lit des formats standard (images, ALTO) et, en option, un
fichier générique de zones exclues que n'importe quel producteur de VT peut écrire.

## 1. Contraintes de méthode (non négociables)

1. **Pas de circularité.** Une VT dont les lignes viennent de l'ALTO Gallica ne peut
   pas juger l'ALTO Gallica (constaté sur ArGiMi : 94–100 % des lignes NewsEye et
   `bnf.zip` *sont* les lignes Gallica, `analyse-ocr/rapports/08`). Cinoc **mesure**
   la ressemblance VT ↔ Gallica et **signale** toute page suspecte de filiation.
2. **Le segmenteur de la VT n'est pas un arbitre neutre.** Les lignes BBVLM viennent
   de kraken ou eynollah : une chaîne candidate qui resegmente avec **le même**
   segmenteur est avantagée par construction. Cinoc lit le segmenteur que la VT
   déclare dans son ALTO (`Description/OCRProcessing`, standard) et **avertit** (`--check`, rapport) quand une chaîne candidate l'utilise.
3. **Le critère principal est le texte.** La géométrie d'une ligne dépend de
   conventions (boîte ALTO serrée ou large, polygone kraken) ; le CER, non. Les
   métriques géométriques de lignes sont des **diagnostics** ; la décision « garder
   ou resegmenter » se fonde sur le **coût en CER** à reconnaisseur constant.
4. **VT partielle = zones exclues, pas erreurs.** Une ligne écartée par le producteur
   de VT, une zone non transcrite, ne comptent ni comme ligne manquée ni comme ligne
   en trop. Deux protections cumulées (Q3) : la mesure est **toujours** restreinte aux
   blocs de la VT ; un fichier **facultatif** de zones exclues, s'il existe, retire en
   plus ces zones des deux côtés.
5. **Unité statistique déclarée.** Grappe = le document (ark) ; les pages d'une même
   monographie ne sont pas indépendantes (D-315). Strates déclarées par le corpus.
6. **Repères vérifiés.** ALTO Gallica, VT et image peuvent avoir des résolutions et
   unités différentes (pixel, mm10, inch1200) ; une page aux repères incohérents est
   **exclue avec motif**, jamais mesurée de travers.
7. **Discipline Cinoc** (`CLAUDE.md` § 5) : couches, budgets de fichier, zéro shim,
   pas de feature sans consommateur, tests d'architecture, `make check-fast` vert.

## 2. Les chaînes comparées

À reconnaisseur **R** constant (même moteur, même modèle, mêmes réglages) :

| Chaîne | Blocs | Lignes | Ce qu'elle mesure |
|---|---|---|---|
| **G0** | Gallica | Gallica | Texte Gallica actuel (état de l'existant, sans R) |
| **GG** | Gallica | Gallica, **figées** | Réocriser **sans** resegmenter |
| **GN** | Gallica | resegmentées par R dans chaque bloc | Garder les blocs, refaire les lignes |
| **NN** | segmenteur S | resegmentées | Tout resegmenter |
| **VV** | VT | VT, figées | Plafond : segmentation idéale, même R |

**Coût de la segmentation Gallica** pour une région : `CER(GG) − CER(VV)` ; gain de
la resegmentation : `CER(GG) − CER(NN)`. Les deux, avec intervalles par grappe.

## 3. Phases

Chaque phase = **une branche `claude/qcseg-<n>-<nom>`, une PR**, tests et docs dans
le même commit, entrée `D-3xx` au journal, état au § 7. Ordre = dépendances.

### Q0 — Plan et décision fondatrice *(cette PR)*
Ce fichier ; D-316 ; aucun code.

### Q1 — Repères de page (couche 3, `formats`)
- Calcul et contrôle du repère commun image / ALTO source / VT : dimensions de page,
  unité (pixel, mm10, inch1200 → pixel via la résolution déclarée), rapport
  d'aspect ; tolérance déclarée.
- Page aux repères incohérents → **signalée** (qualificatif `frame_mismatch`, expliqué
  dans le rapport), valeur inchangée : le repère commun par axe est un contrat (M8).
  L'**exclusion** se fait au contrôle du corpus (Q2), avant toute mesure.
- Tests : unités, rapports non entiers (IIIF réduit), dimensions absentes, aspect
  divergent, ALTO sans `Page@WIDTH`.

### Q2 — Lecture d'un corpus QC terminé (couches 5–8) — *livrée, D-318*
- **Rangement** (`docs/qc-segmentation.md`) : conventions existantes — `<nom>.png`,
  ALTO source `<nom>.xml` (lu par `alto_source`), VT `<nom>.gt.xml` (`truths_beside`) —
  et un CSV facultatif (`document`, `ark` → grappe, autres colonnes → métadonnées,
  `stratum` = strate). Formats standard seulement.
- **`cinoc corpus qc DOSSIER`** (`app/qc_corpus.py`) : lecture en place, YAML du corpus
  retenu + `<nom>.controle.json`. **Exclusion avec motif** (`no_source`,
  `no_ground_truth`, `unreadable`, `no_frame`, `frame_mismatch` entre image, source
  et VT) ; **filiation suspecte** signalée (≥ 70 % de lignes VT identiques à la
  source, IoU ≥ 0,9) — avancée de Q3 ici, où elle sert avant toute mesure.
- Verbe sans pendant web, assumé comme `standardize` (parité, D-318).
- Défaut corrigé en route : `dump_corpus_spec` perdait la grappe.
- Reporté en Q11 (son consommateur) : l'importeur Gallica qui garderait l'ALTO brut.

### Q3 — Couverture de la VT (couches 1, 3)
> **Q3a livrée (D-320)** : restriction aux blocs, pour les **lignes** (§ 8.5) ; les
> lignes mises à part se lisent dans `line_outside_reference_rate`. **Q3b livrée
> (D-322)** : `<nom>.exclusions.json` (`docs/qc-segmentation.md` § 3), déclaré par
> `GroundTruthRef.exclusions`, appliqué des deux côtés aux vues de mise en page ;
> `refused` → `gt_refused`. Le segmenteur déclaré de la VT part avec Q7, son
> consommateur. Les zones ne s'appliquent pas à un texte (G0) : à reprendre en Q8.
- **Toujours** : les métriques de lignes et de structure ne jugent que l'intérieur des
  blocs de la VT (une ligne Gallica hors de tout bloc VT n'est ni juste ni fausse ;
  elle est comptée à part, `outside_reference`).
- **Facultatif** : fichier générique de zones exclues par page (format Cinoc, JSON :
  polygones ou boîtes, motif libre, repère de la VT). S'il existe, ce qui tombe dans
  une zone est retiré **des deux côtés** ; page entièrement exclue → non-mesure
  `gt_refused`. Absent → aucune hypothèse, seule la restriction aux blocs s'applique.
- **Segmenteur déclaré** de la VT lu dans son ALTO (`OCRProcessing`), conservé pour Q7.
- (L'indice de filiation VT ↔ source est livré en Q2, au contrôle du corpus.)
- Tests : identité ⇒ zéro erreur ; ligne écartée sans fichier ⇒ comptée selon la
  restriction aux blocs ; avec fichier ⇒ ni manquée ni en trop ; page refusée ;
  fichier de zones invalide refusé.

### Q4 — Appariement de lignes (couche 3) — *livrée, D-319*
> Livrée avec le cœur de Q5, son seul consommateur. Le critère est un prédicat
> d'admissibilité passé au moteur unique (l'IoU reste son défaut) ; la variante IoU
> pour les lignes n'a pas de consommateur, elle n'est pas offerte. Le masque de
> couverture (Q3) s'appliquera à l'entrée de `match_lines`.
- `evaluation/line_matching.py`, sur le moteur d'appariement existant (`matching.py`,
  plusieurs-à-plusieurs par composantes, déterministe).
- **Critère robuste aux conventions** : recouvrement vertical rapporté à la plus petite
  hauteur (bande de texte, ligne de base si présente) **et** recouvrement horizontal ;
  seuils déclarés, l'IoU de boîtes reste disponible comme variante.
- Appariement **dans** la page, avec masque de couverture (Q3) et repère commun (Q1).
- Tests : boîte ALTO large vs polygone kraken serré (même ligne ⇒ appariées) ;
  lignes voisines non confondues ; coupure 1→2 et fusion 2→1 ; lignes inclinées ;
  déterminisme (permutation des entrées ⇒ même résultat).

### Q5 — Métriques de segmentation par ligne (couche 3)
> **Livrées (D-319)**, dans la vue `structure` : `line_detection` (le nom ci-dessous
> `line_detection_f1` suit la convention de `region_detection`), `line_split_rate`,
> `line_merge_rate`, `line_missed_char_rate`, `line_spurious_rate`,
> `line_cross_region_rate` ; avec Q3a, `line_outside_reference_rate` (la restriction
> aux blocs de la VT s'applique à toutes). **Q5b livrée (D-325)** :
> `baseline_deviation_rate` et `line_misorder_rate` (statistiques suffisantes à la
> place de l'écart médian et du tau, qui n'en sont pas). **Q5c livrée (D-326)** :
> l'analyse `region_types`, régions de la VT manquées **par type** (vocabulaire
> commun SegmOnto / PAGE, « non typée » comprise), demandée par le mainteneur le
> 2026-12-05 — sans paire, non couvertes, et leurs caractères. La ventilation des
> métriques de lignes par région de la VT est laissée au rapport (Q9), qui lit
> les mêmes appariements.
Toutes en statistiques suffisantes (K1), niveau absent ⇒ `level_absent`, par page,
région VT et document, profil de métriques `segmentation`.

| Métrique | Définition |
|---|---|
| `line_detection_f1` | F1 des lignes appariées (critère Q4) |
| `line_split_rate` | lignes VT appariées à ≥ 2 lignes hypothèse |
| `line_merge_rate` | lignes hypothèse appariées à ≥ 2 lignes VT |
| `line_missed_char_rate` | caractères VT portés par des lignes sans correspondant |
| `line_spurious_rate` | lignes hypothèse sans correspondant, hors zones exclues |
| `line_cross_region_rate` | lignes hypothèse chevauchant ≥ 2 régions VT (colonnes fusionnées) |
| `baseline_deviation` | écart médian des lignes de base, normalisé par la hauteur de ligne |
| `line_order_tau` | ordre des lignes dans chaque région (tau de Kendall) |

- Tests **à réponse connue** : identité ⇒ 0 ; perturbations synthétiques (supprimer,
  couper, fusionner, décaler, permuter k lignes) ⇒ la métrique compte exactement k.

### Q6 — Reconnaissance « lignes figées » (couches 4–5) — *cœur livré, D-321*
> Livré : `fanout_unit: line` (étape `fanout`), regreffe exacte, ligne perdue
> déclarée, découpe par le `cropper` existant ; Tesseract lit une ligne avec `psm: 7`.
> Reportés jusqu'à ce que Q7 (la recette) en ait l'usage : marge réglable, masque
> hors polygone, capacité « ligne » déclarée par l'adaptateur, traitement par lots,
> kraken / Calamari / PERO en mode ligne.
- Fan-out **par ligne** : découpe de chaque ligne d'un `LAYOUT` (boîte ou polygone,
  marge réglable, masque hors polygone en option), reconnaissance ligne par ligne,
  **regreffe** dans la structure d'origine (identifiants conservés), ordre inchangé.
- Ligne sans géométrie ⇒ perdue **déclarée** (sortie `partial`) ; jamais inventée.
- Reconnaisseurs : capacité « ligne » déclarée par l'adaptateur ; au minimum kraken
  (reconnaissance sur segmentation fournie), Calamari, Tesseract (`--psm 7`) ; PERO si
  son mode ligne est disponible. Traitement par lots pour le débit.
- Tests : regreffe exacte (ids, ordre), ligne sans géométrie, échec d'une ligne,
  déterminisme, adaptateur factice ligne par ligne.

### Q7 — Recette de campagne `qc_segmentation` (couches 5–7)
> Q7a livrée (D-323) : `cinoc run CONFIG --qc-segmentation`, cinq recettes
> `recipes/qc_segmentation/`, brique `truth_layout` (VV), rôle `line_recognizer`,
> forme ligne d'un reconnaisseur de bloc, refus d'un R qui diffère. Q7b livrée
> (D-324) : avertissements de `--check` (segmenteur déclaré, filiation, pages).
- Instancie G0, GG, GN, NN, VV (§ 2) pour un reconnaisseur R et un segmenteur S
  choisis ; vérifie que R est **identique** d'une chaîne à l'autre.
- `--check` : avertit si S est le segmenteur déclaré de la VT (§ 1.2), si la VT est
  suspecte de filiation (§ 1.1), si des pages sont hors repère (Q1).
- Tests : plan de la recette, refus d'un R différent entre chaînes, avertissements.

### Q8 — Attribution et tri (couches 3, 6)
> **Q8a livrée (D-327)** : le coût par région de la VT (`reference_region_cer` — ni
> `cer`, qui pèserait l'ordre entre régions, ni `region_cer`, qui efface une colonne
> fusionnée), la règle déclarée (`--triage-threshold`, `--triage-confidence`, sans
> défaut), les étiquettes par page et la synthèse par strate avec intervalle par
> grappe (analyse `segmentation_triage`). **Q8b livrée (D-328)** : l'analyse
> `region_attribution` (par région de la VT et par pipeline : texte, lignes
> manquées, coupées, fusionnées, traversantes), toujours demandée par la campagne ;
> les tableaux `regions` et `pages` en CSV à côté de `--csv`. Parquet et le grain
> ligne : § 8.7.
- Par **région VT** : erreurs de segmentation Gallica (lignes manquées / coupées /
  fusionnées, blocs fusionnés) × CER de GG, GN, NN, VV ; coût `CER(GG) − CER(VV)`.
- Par **page** : étiquette `garder` / `resegmenter` / `indéterminé` selon une **règle
  déclarée dans la spec** (seuil de coût et niveau de confiance) — aucun seuil
  implicite ; règle et seuil écrits dans le rapport.
- Par **strate** : part des pages de chaque étiquette, coût médian, intervalles par
  grappe (document).
- **Exports** tabulaires à l'échelle : par ligne, par région, par page (CSV et Parquet
  si l'extra est installé), clés stables (`ark`, folio, ids).
- Tests : règle de tri sur cas limites, égalité de seuil, page sans région mesurable,
  agrégation par strate avec grappes.

### Q9 — Rapport (couche 7)
> **Q9a livrée (D-329)** : la section « Segmentation » — règle, strates, histogramme
> des coûts, pages les plus coûteuses, erreurs par chaîne, coût de chaque type
> d'erreur, régions manquées par type. **Q9b livrée (D-330)** : la superposition
> VT / Gallica / S des six pages les plus coûteuses — leurs lignes relues après le
> tri, plafonnées à 400 par calque, un chemin SVG par calque, sous 200 ko au pire.
- Section « Segmentation » : synthèse par strate, distributions de coût, matrice des
  types d'erreur, pages les plus coûteuses avec **superposition** VT / Gallica / S
  (SVG, nombre de pages plafonné, budget d'octets), règle de tri affichée.
- Bilingue FR/EN, chiffres auditables (aucune prose générée).
- Tests : rendu avec/sans lignes, plafond respecté, budget d'octets.

### Q10 — Passage à l'échelle (toutes couches)
> **Q10a livrée (D-331)** : évaluation et rapport mesurés à 1 000 et 5 000 pages
> synthétiques (linéaires) ; exports embarqués du rapport sous budget d'octets
> (50 → 5,6 Mo à 1 000 pages) ; `tests/scale/` verrouille les tailles (toujours) et
> le temps et la mémoire (`CINOC_SCALE_PAGES=5000`, hors CI). **Q10b livrée
> (D-332)** : une page décodée une fois pour toutes ses lignes (40 découpes : 3,1 →
> 0,44 s), au plus huit pages gardées ; `corpus qc` et `--check` mesurés (0,004 s par
> page) et verrouillés hors CI. Reprise et `--workers` : ceux de `cinoc run`, rejoués
> sur la campagne au dry-run de Q12.
- Corpus synthétique de **5 000 pages** (générateur de test, marqueur `slow`) :
  temps et mémoire bornés (cibles à mesurer en début de phase puis verrouillées par
  test), reprise après interruption (`--resume-dir`), `--workers`, rapport dans son
  budget, `--check` rapide.
- Mise en cache des découpes de lignes ; pas de chargement de toutes les images en
  mémoire ; résultats écrits au fil de l'eau.

### Q11 — Validation sur ArGiMi (hors CI, `campaigns/qc-segmentation-argimi/`)
- Lots du rapport 08 : imprimés anciens (Gallicorpora, OCR17+ : lignes indépendantes)
  pour valider Q4–Q5 face à kraken ; presse BnF (blocs) et NewsEye (lignes Gallica)
  pour valider Q6–Q8 ; la filiation (Q2) doit **signaler** NewsEye et `bnf.zip`.
- Moteurs CPU sur la VM (kraken, Tesseract). GPU Coder seulement avec l'accord du
  mainteneur.
- Livrable : un court rapport de validation (ce qui marche, limites).
> **Livrée sans moteur (D-333)** : `campaigns/qc-segmentation-argimi/README.md`.
> Lots A et B, filiation signalée (31/31, 38/38), G0 contre la VT ; quatre défauts
> corrigés (filiation en colonnes, moteur absent, marges ALTO, fac-similés). Les
> chaînes à moteur et le tri attendent Tesseract (§ 8.8) ; le lot C, l'ALTO Gallica.

### Q12 — Documentation et maturité
- Passage unique de `RunResult` à **v9** (§ 8.4) et renotation hors ligne des
  campagnes de référence archivées.
- `docs/qc-segmentation.md` : guide de campagne de bout en bout (rangement du corpus
  → `--check` → run → rapport → exports), format du fichier de zones exclues ; `CHANGELOG` ;
  statut dans `CLAUDE.md` § 0 (délégué au roll-up) ; journal `D-3xx`.
- Dry-run complet sur un mini-corpus QC fabriqué à la main (fixtures).
- Ce dry-run rejoue aussi l'interruption et la reprise (`--resume-dir`) et
  `--workers` sur la campagne (critère § 4.1 ; Q10b, D-332).
> **Livrée sauf v9 (D-334)** : guide complet (§ 6 échelle, § 7 limites), CHANGELOG,
> essai à blanc `tests/app/test_qc_dry_run.py` (interruption et reprise,
> `--workers 2`). Le passage à v9 attend les archives de référence (§ 8.9).

### Q13 — VT à régions seules (couches 3, 6, 8)
> **Livrée (D-335).** Demandée par le mainteneur le 2026-12-10 : la presse OLR de la
> BnF (vérité terrain PAGE, texte porté par la région, sans ligne) doit se mesurer
> par Cinoc, et le texte d'un VLM lu bloc par bloc (Granite Docling) y être jugé.
- **Texte localisé par sa région** (`line_matching`) : une ligne sans géométrie dans
  une région localisée se range par la boîte de sa région — côté VT
  (`ref_region_texts`, une région dont aucune ligne n'est localisée), côté sortie
  (`hyp_texts`, tout le texte dans l'ordre de la page). `reference_region_cer` et
  `region_attribution` les lisent ; les métriques de lignes, non (rien à apparier).
- **Unité de la campagne** déclarée (`--qc-unit line|region`) : au grain du bloc, G0,
  GN, NN et **VB** (`qc_vb`, blocs de la VT relus par R), tri CER(GN) − CER(VB) ;
  `--check` signale une VT sans ligne localisée au grain ligne.
- Tests à réponse connue : VT à régions seules contre elle-même et contre des lignes
  localisées, lecteur de bloc sans géométrie de ligne, bloc sur deux régions,
  régions non localisées ; plan, tri et refus de l'unité.

### Q14 — Brique Granite Docling (couches 2, 5, 6)
> **Livrée (D-336).** Le reconnaisseur R et le segmenteur S de la campagne presse
> du mainteneur (2026-12-10) : Granite Docling V2, servi par vLLM sur un GPU.
- `formats/doclang.py` : DocLang → `CanonicalLayout`, lecteur tolérant (sortie
  tronquée, balises non fermées), éléments typés et localisés (grille de 512),
  lignes sans géométrie (D-335 les range).
- `adapters/layout/granite_docling.py` : `IMAGE → LAYOUT` par un serveur compatible
  OpenAI (`endpoint` requis), rôles `segmenter` et `region_recognizer` ; refusée en
  mode public. Les planificateurs exigent l'`endpoint` de **toute** brique qui le
  déclare requis (et non plus du seul `remote_segmenter`).
- Tests : lecteur DocLang, requête de la fiche du modèle contre un faux serveur
  local, pannes en erreurs d'étape.
- Fan-out (D-337) : une région que sa source déclare sans texte (catégorie
  `illustration` ou `separator`) n'est plus lue. L'essai sur deux pages l'a
  montré : GN relisait une `Illustration` Gallica de 6 000 caractères, le texte
  qu'elle recouvre comptait double.
- Métrique `reference_group_cer` (D-338) : le même essai donnait encore 78 % à GN
  pour un texte de la bonne longueur. Un bloc Gallica couvre plusieurs paragraphes
  de la VT ; sans lignes localisées, son texte rejoignait une seule région. Les
  régions qu'un même texte recouvre forment un groupe ; le tri au grain du bloc le
  lit.

### Q15 — Coordonnées des PAGE d'avant 2013 (couche 2)
> **Livrée (D-339).** Trouvée par la campagne presse du mainteneur : 19 vérités
> terrain sur 61 sont en PAGE 2010.
- `formats/pagexml/parser` : `Coords` et `Baseline` se lisent de l'attribut
  `points` ou des enfants `<Point x= y=>`. Un point malformé fait ignorer tout le
  polygone, avec un avertissement.

### Q16 — Réponse coupée du segmenteur Granite (couche 5)
> **Livrée (D-340).** Trouvée par la campagne presse du mainteneur : les pages
> denses s'arrêtaient à 8 192 jetons.
- `granite_docling` lit `finish_reason` : `length` → `StepOutput.truncation`, la
  mise en page gardée. Le guide donne `seg.max_tokens` pour la presse.

### Q17 — Blocs délimités sans transcription (couche 3)
> **Livrée (D-341).** Trouvée par la même campagne : 67 tableaux délimités, non
> transcrits, sur cinq pages.
- Ce que la sortie lit dans un tel bloc se compte à part, comme hors des blocs (Q3).

### Q18 — Page lue par bandes (couche 5)
> **Livrée (D-342).** Granite seul perd sur les pages denses, qu'il reçoit réduites.
- `granite_docling` : `band_pixels` coupe la page en bandes, `_bands.stitch` les recoud.

## 4. Critère « prêt pour la campagne »

Toutes les phases livrées et :
1. un corpus QC de 5 000 pages synthétiques passe `--check`, le run et le
   rapport dans les cibles de Q10, et reprend après interruption ;
2. les tests à réponse connue de Q4–Q5 et Q8 sont verts ;
3. la validation ArGiMi (Q11) est écrite, avec ses limites ;
4. le guide Q12 permet de lancer la campagne sans lire le code.

## 5. Hors périmètre

Tout lien avec BBVLM ou avec le script de constitution du corpus ; ingestion
incrémentale (le corpus est lu une fois terminé) ; lancer la campagne réelle ; tri **sans** VT de corpus entiers
(indicateurs sans référence, second étage) ; accès Kubernetes ; nouveaux moteurs
au-delà de ceux nommés en Q6.

## 6. Règles de la boucle autonome

1. Lire § 7, prendre la **première phase non livrée** dont les dépendances sont
   livrées ; une seule phase par itération (une phase longue peut s'étaler sur
   plusieurs itérations sur sa branche).
2. Depuis `main` à jour : branche `claude/qcseg-<n>-<nom>` ; tests rouges d'abord
   quand c'est possible ; code ; docs ; `make check-fast` **complet** vert.
3. Pousser, ouvrir la PR, attendre la CI ; **verte ⇒ fusion** (merge commit), puis
   `main` à jour ; rouge ⇒ corriger. Jamais de push sur `main`.
4. Mettre à jour § 7 (état, PR, commit) dans la PR de la phase.
5. **Bloqué** (décision du mainteneur, accès, ressource GPU) ⇒ écrire la question au
   § 8, passer à la phase indépendante suivante ; tout bloqué ⇒ arrêter la boucle et
   le dire.
6. Jamais : contourner un refus de permission, sonder le réseau, utiliser un GPU sans
   accord, toucher BBVLM ou y créer un lien, publier un secret.
7. **Mémoire = fichiers** (`CLAUDE.md` § 9) : l'état de la boucle tient dans ce
   plan (§ 7), les branches et le journal `D-3xx`, jamais dans la conversation ; une
   session fraîche doit pouvoir reprendre en lisant `CLAUDE.md` puis ce plan.
8. Fin : toutes les phases livrées et § 4 vérifié ⇒ arrêter la boucle et rendre compte.

## 7. État

| Phase | État | PR | Commit |
|---|---|---|---|
| Q0 Plan | livrée | #194 | — |
| Q1 Repères | livrée | #195 | — |
| Q2 Lecture du corpus | livrée | #196 | — |
| Q3 Couverture VT | livrée (Q3a, Q3b) | #198, #200 | — |
| Q4 Appariement de lignes | livrée | #197 | — |
| Q5 Métriques de lignes | livrée (Q5a avec Q4, Q5b, Q5c) | #197, #198, #203, #204 | — |
| Q6 Lignes figées | livrée (cœur) | #199 | — |
| Q7 Recette | livrée (Q7a, Q7b) | #201, #202 | — |
| Q8 Attribution et tri | livrée (Q8a, Q8b) | #205, #206 | — |
| Q9 Rapport | livrée (Q9a, Q9b) | #207, #208 | — |
| Q10 Échelle | livrée (Q10a, Q10b) | #209, #210 | — |
| Q11 Validation ArGiMi | livrée sans moteur (D-333) ; partie à moteur : § 8.8 | #211 | — |
| Q12 Documentation | livrée sauf v9 (D-334) ; v9 : § 8.9 | #212 | — |
| Q13 VT à régions seules | livrée (D-335) | #215 | — |
| Q14 Brique Granite Docling | livrée (D-336 → D-338) | #216 | — |
| Q15 Coordonnées PAGE d'avant 2013 | livrée (D-339) | #220 | — |
| Q16 Réponse coupée de Granite | livrée (D-340) | #221 | — |
| Q17 Blocs délimités sans transcription | livrée (D-341) | #222 | — |
| Q18 Page lue par bandes | livrée (D-342) | — | — |

Dépendances : Q1 → Q3, Q4 ; Q2 → Q3, Q7 ; Q3 + Q4 → Q5 ; Q6 → Q7 ; Q5 + Q7 → Q8 ;
Q8 → Q9 ; Q2…Q9 → Q10 ; Q5…Q8 → Q11 ; tout → Q12.

## 8. Questions ouvertes au mainteneur

Valeurs par défaut appliquées tant qu'il n'a pas tranché :

1. **Segmenteur de la VT** : le producteur de VT ne doit **jamais** initialiser ses
   lignes depuis l'ALTO Gallica (sinon § 1.1). *Défaut : Cinoc le détecte (Q3) et
   l'avertit ; il ne peut pas l'empêcher (livré en Q2).*
2. **Segmenteur S de la chaîne NN** : différent de celui de la VT. *Défaut : avertir,
   ne pas refuser.*
3. **Règle de tri** (seuil de coût en points de CER, niveau de confiance). *Défaut :
   aucune valeur par défaut, la spec doit la déclarer.*
4. **Version du schéma `RunResult`** : l'axe ajoute des valeurs (qualificatifs, motifs,
   métriques). Passer à v9 oblige à renoter les campagnes de référence archivées en
   v8. *Défaut : un seul passage à v9 pour tout l'axe, en Q12 (renotation hors ligne
   des campagnes de référence comprise) ; d'ici là, `main` écrit des « v8 » enrichis,
   aucune version n'étant publiée entre deux phases (D-317).*
   **Rendue le 2026-12-05 : le mainteneur suit ce défaut.**
5. **Restriction aux blocs de la VT, pour les régions aussi ?** Q3 l'applique aux
   **lignes** (D-320). L'appliquer aux métriques de **régions** changerait le sens du
   faux positif de `region_detection` (une région de la sortie hors des blocs de la
   VT cesserait d'en être un) pour toutes les campagnes, QC ou non. *Défaut : lignes
   seulement ; une VT partielle se traite, pour les régions, par le fichier de zones
   exclues (Q3b), qui s'applique des deux côtés.*
   **Le mainteneur, le 2026-12-05** : les métriques de régions sont parmi les plus
   essentielles du contrôle (une colonne oubliée par un vieux moteur, une publicité
   écartée par un annotateur doivent se voir). Le défaut est maintenu : aucune
   restriction automatique des régions.
6. **Type des régions de la VT** (pour Q5c) : Cinoc ne devine pas un type, il lit
   celui que la VT déclare (ALTO `TYPE`/`TAGREFS`, PAGE `@type`). Le segmenteur du
   script BBVLM du mainteneur en pose-t-il un (kraken avec un modèle SegmOnto,
   eynollah, étiquette du VLM) ? *Défaut : ventiler par le type déclaré, ramené à
   un vocabulaire commun ; une région sans type compte dans « non typée ».*
7. **Exports en Parquet, et par ligne ?** (Q8b) Q8b écrit les tableaux par région et
   par page en CSV, à côté de `--csv`. Parquet demande `pyarrow` (un extra de plus,
   absent du venv et de la CI) ; un tableau **par ligne** demande de garder chaque
   ligne de chaque pipeline dans le `RunResult` (≈ 1 M de lignes pour 5 000 pages ×
   40 lignes × 5 chaînes). *Défaut : CSV seulement, et les erreurs de lignes
   comptées par région ; Parquet et le grain ligne se décident en Q10, sur les
   tailles mesurées.*

8. **Moteurs CPU pour Q11.** Ni Tesseract ni kraken ne sont installés sur la VM, et
   la boucle n'installe rien depuis le réseau. Q11 valide donc tout ce qui se
   passe de moteur (corpus, filiation, chaîne G0, attribution par région, rapport)
   sur les lots A (presse `bnf.zip`, 72 pages) et B (NewsEye, 38 pages), rangés
   sous `Num_Datasets/ArGiMi/benchmarks/qc-segmentation/` ; les chaînes GG, GN, NN,
   VV et le tri y échouent proprement (moteur absent, D-333). Installer Tesseract
   (paquet système) ou kraken (pip), ou lancer sur une machine qui les a ?
   *Défaut : la validation à moteur est faite par le mainteneur, avec la même
   commande (`campaigns/qc-segmentation-argimi/README.md`).* Le lot C (imprimés
   anciens, lignes indépendantes) attend en plus l'ALTO Gallica de ses pages,
   absent du disque (rapport 08, question 2).
9. **Passage de `RunResult` à v9 (Q12, § 8.4).** Le défaut rendu le veut **unique,
   renotation des campagnes de référence comprise**. Les archives scellées de
   `campaigns/2026-11-26-reference/` (S30, v8) ne sont pas sur la VM, et le test
   d'intégration du rapport lit leur `RunResult` v8 commité : passer à v9 sans les
   renoter le casserait. *Défaut : le passage à v9 et la renotation se font
   ensemble, sur la machine qui a les archives (`cinoc archive rescore --anchor`
   sous le code de `main`) ; d'ici là `main` écrit des « v8 » enrichis (D-317),
   comme depuis le début de l'axe.*
