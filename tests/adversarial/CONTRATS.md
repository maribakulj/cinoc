# Synthèse de conception : cinq contrats à remplacer (contre-expertise `04a1c17b`)

Ce document fait suite à `README.md`, `CONVENTIONS.md`, `BIBLIOTHEQUES.md`, `rapports/*.md` et `rapports/REVUE_CONTRATS.md` de ce dossier. Il ne corrige rien et n'écrit aucun code. Il ramène les 90 défauts confirmés (51 `valide`, 39 `discutable`) à cinq contrats fautifs, et donne pour chacun :
- le contrat qui le remplace ;
- les invariants qui jugeront la correction ;
- l'ordre des corrections ;
- la liste fermée de ce qui reste à arbitrer.

**Règles suivies** (consigne du mainteneur) :
- chaque cause remplace un contrat existant, en place ;
- bibliothèque mature d'abord ;
- tests avant correctifs ;
- une tranche est finie quand ses **invariants** sont établis ;
- la cohérence des contrats n'est jamais sacrifiée à une contrainte de taille ou de dépendance.

Les scripts de vérification de l'auteur sont tous dans **un seul dossier**, `tests/adversarial/rapports/revision2_verifications/`. Ceux de la revue sont dans `tests/adversarial/rapports/revue_contre_exemples/`.

## Révision n° 7 (arbitrages du mainteneur du 28/11, après la tranche 1a)

Ce sont des précisions ciblées, pas une révision générale.

| Point | Section | Ce qui change |
|---|---|---|
| Observations partielles et correction structurée | § 2.1 f (nouveau) | Une observation partielle est conservée. On publie une qualité **conditionnelle** (observations complètes, par défaut) et une qualité **opérationnelle** (ce que l'utilisateur reçoit), toujours avec la couverture. Les lignes de saknussemm se répartissent en quatre classes : corrigée (dont `review_required`), abstention volontaire, refus technique, repli. Seul le repli rend l'étape partielle. L'évaluation lit l'état déclaré et ne le reconstruit pas ; la tranche 2 le porte au `StepRecord`. |
| Chemins d'alignement des analyses qualitatives | § 2.1 a, § 6.2 | Les confusions, la taxonomie et le diff surligné gardent **temporairement** le chemin RapidFuzz. La convention est inscrite dans chaque résultat concerné (`alignment_path: "rapidfuzz"`, contre `"canonical"` pour les comptes). Le résultat ne prétend pas décomposer exactement les comptes canoniques quand ils divergent. La fréquence et l'ampleur des divergences seront mesurées avant toute reconstruction canonique (question ouverte, non bloquante). |
| Taille du JSON | § 2.1 a | Le JSON complet est conservé. Sa taille compressée est mesurée et publiée, sans nouveau format. |
| Verdicts de l'ancienne inférence | § 2.1 d | Jusqu'à la livraison de la tranche I, aucun verdict n'est **confirmatoire**. Tout résultat de test produit par l'ancienne inférence est étiqueté **exploratoire** dans le rapport et le `RunResult`, et le mot « significatif » n'est plus employé comme verdict. Le chantier de recherche statistique n'est pas rouvert pour autant.<br>Le périmètre est fixé par l'inventaire du 28/11 :<br>• les tests inter-moteurs (Wilcoxon, Friedman, Holm, Nemenyi) : sections `cross_engine` et `key_measures`, `_inference_text` ;<br>• le scalaire `significance_p` ;<br>• les tendances longitudinales de l'historique web (pente OLS, rupture de Pettitt).<br>Les p brutes et corrigées restent publiées comme nombres. Le payload porte un statut `exploratory` ; aucun libellé « significatif / significant / significative » ne sert de verdict, et aucune paire n'est dite « significative ». Les booléens internes (`significant`) ne sont plus publiés comme verdicts. |
| Validation sémantique de l'archive | § 2.3 e, I (tranche 3) | Une archive relue est validée sémantiquement. Chaque scalaire doit égaler la finalisation de sa statistique, et chaque agrégat doit égaler la combinaison des observations conservées. Sinon l'archive est refusée. |
| Coût de l'alignement canonique | § 2.1 a | Il est mesuré sur des textes longs et fortement dégradés (pages entières bruitées, CER élevé), pas seulement sur les petits exemples. |
| Réévaluations | D-313 | Les réévaluations faites sur `abee7b5` seul (S30) sont distinguées de celles qui demandent les deux correctifs gelés (`aba0fe7`, `50cad9f` : S31, S31L). Les `RunResult` v5 d'origine et leurs réévaluations v6 sont conservés comme artefacts distincts, avec leur provenance. L'écart d'un ULP du CER Dresden E5 est consigné dans D-313. |

## Révision n° 6 (arbitrages du mainteneur)

| Point | Section | Ce qui change |
|---|---|---|
| **Défaut du générateur** de `revision2_verifications/d1_d3_options.py` | § 2.1 d, annexe (D3) | **Partie (1), D3** : FN était fixe alors que TP variait, donc TP + FN ≠ 5. Corrigé avec fn = 5 − tp et une assertion TP + FN = 5 pour chaque document et chaque pipeline. Après rejeu, la conclusion ne change pas :<br>• F1 de B : 0,592 → **0,586** (avec invention : 0,097, inchangé) ;<br>• Kish(den) de B : 39,0 → **39,8** (avec invention : 1,4, inchangé) ;<br>• F1 de A : **0,818** (non affiché avant) ;<br>• Kish(réf) = 40 dans les deux cas ; la p de BA s'écrit maintenant < 2·10⁻⁴ (aucun réplicat de signe contraire sur 4 999), et non « < 10⁻⁴ », qui excédait la résolution.<br>**Partie (2), B9c** : le générateur respectait déjà TP + FN = r (A : (r, 2r, 0) ; B : (r, 0, 0) ou (0, 0, r)). L'assertion est ajoutée ; rejoué, les chiffres sont **identiques**. |
| **Principe métrologique / inférentiel** | en-tête, § 2.1 d, § 3, § 5, § 6.3 | Les garanties M et le cœur de K1 à K5 sont **inconditionnels**. Les invariants d'inférence (A3, A5, A8, A9, A10, A13) sont **conditionnels** à une procédure validée. Hors de ce cadre : « inférence non estimable » ou étiquette **exploratoire**. Les tranches métrologiques passent d'abord ; l'inférence conditionnelle (tranche I) et la recherche (R, sans échéance) sont à part. |
| B1 | § 2.1 a, M2 | Plancher au niveau du corpus, documenté ; les comptes et le taux d'erreur non tronqué sont publiés à côté. |
| B2 | § 2.1 d | Le bootstrap percentile et le bootstrap-t sont deux procédures distinctes. La cohérence de leurs p et IC n'est pas présumée. Toute procédure non validée reste exploratoire. |
| B3 | § 2.1 c | Grappes déclarées par le corpus, avec la **population cible** et la **pondération des grappes** documentées. |
| B4 | § 2.1 d, A9 | Pas de famille exhaustive par défaut (720 tests sur Dresden). La spec déclare **avant l'expérience** des hypothèses principales et secondaires ; Holm s'applique à la famille confirmatoire déclarée. Sans déclaration, aucune inférence confirmatoire n'est publiée. |
| B5 | § 2.1 d, A5 | Méthode de permutation explicite, jamais `auto` ; analyses de rangs distinctes des tests du micro et du macro. |
| B6, B7 | § 2.1 b, c | validés |
| B8 | § 2.3 d | Reproductibilité sous environnement **et** protocole identiques (`ProtocolDefinition` + environnement complet), pas seulement les versions de NumPy et SciPy. |
| B9a | § 2.1 d, § 6.3 | Kish(réf) est utile, mais ne mesure pas directement l'influence d'une observation sur un ratio à dénominateur d'hypothèse : ce n'est pas une garantie. |
| B9b | § 6.3 | La calibration empirique est validée en principe, pas comme preuve générale. Une calibration à α = 0,05 ne démontre rien aux seuils extrêmes qu'exige Holm. |
| B9c | § 2.1 d | Aucune solution validée. Les familles à dénominateur d'hypothèse rendent **« inférence non estimable »** ; les options passent en recherche (§ 6.3). |
| Tranches | § 5 | Ordre : 1a, 1b, 2, 3, 4 (métrologiques), puis I (inférence conditionnelle) ; R (recherche) sans échéance. |
| Tests de 1a et 1b | § 4.1 | Liste exacte : 17 tests valides importés, dont 3 reformulés (rév. 7 : `mx::…deplace_lagregat`) ; 9 discutables reformulés ; tests à écrire, dont les tests de la révision n° 7 (§ 4.1, « 1b · Tests de la révision n° 7 »). |
| Historique | annexe | Les révisions 1 à 5 sont déplacées en annexe, sans modification de leur contenu. |

## Principe : garanties métrologiques et garanties inférentielles

> « Les calculs des métriques, leur agrégation, l'applicabilité et les supports doivent être corrects pour **toutes** les observations. L'inférence statistique, en revanche, est **conditionnée** à un protocole, des hypothèses et des méthodes **effectivement validées**. » (mainteneur)

| Nature | Ce qui est garanti | Où |
|---|---|---|
| **Métrologique** (inconditionnelle) | Vrai pour **toute** observation, sans hypothèse statistique : statistiques suffisantes, combinaison et finalisation, agrégats micro et macro, quatre axes, supports, couverture, échecs, étapes, identité, archive, correspondance. | K1 (§ 2.1 a), K2 (§ 2.1 b, c, e), K3, K4, K5 ; invariants M, A1, A2, A4, A6, A7, A11, A12, I, F ; tranches 1a, 1b, 2, 3, 4 |
| **Inférentielle** (conditionnelle) | Vrai seulement pour une procédure **validée**, sous sa H0 nommée, sur une famille confirmatoire **déclarée** a priori. Sinon : « inférence non estimable », ou étiquette « exploratoire » (jamais « significatif »). | § 2.1 d ; invariants A3, A5, A8, A9, A10 ; tranche I |
| **Recherche** | Procédures candidates non validées, sans échéance de livraison. | § 6.3 ; A13 |

Procédures **validées** en 1.0 :
- **SF**, le changement de signe exact (énumération, ou tirages en nombre suffisant pour le plus petit seuil de Holm) ;
- la **permutation explicite des rangs** ;
- **Holm**, sur la famille déclarée.

Toute autre procédure (bootstrap percentile, bootstrap-t, PS) est **non validée**.

**Les questions ouvertes de B9 ne bloquent pas** les corrections suivantes, toutes métrologiques :
- le F1 ;
- le CER sur les références vides ;
- l'intégrité des artefacts ;
- les échecs partiels ;
- l'archivage ;
- les correspondances documentaires.

---

## 1. Causes communes

### 1.1 Les cinq contrats

| # | Contrat fautif (actuel) | Pourquoi il produit plusieurs symptômes | Arbitrages | Tests V / D |
|---|---|---|---|---|
| **K1** | **L'observation est un ratio et un poids, pas une statistique suffisante.** `Observation(value, weight)` (`evaluation/metric.py:22`). L'agrégat est Σv·w/Σw (`runner.py:307-327` → `inference.py:166`). Les IC sont calculés par pipeline sur les couples (v, w) (`inference.py:182-271`). `_error_rate` vaut 0 ou 1 (`metrics/text.py:114`). | Aucun poids ne reconstruit un F1. Un dénominateur nul perd son numérateur. Un plancher par page n'est pas un plancher du corpus. Le poids du τ n'est pas son dénominateur. Aucun Δ apparié ni aucune grappe n'est possible. **14 métriques sur 29** sont fausses. | **2**, **1** | V 9 · D 10 (C01, C02×3, C03, C04, C05×2, C06 `ic_apparie`, C09) |
| **K2** | **La non-mesure n'a ni axe ni motif ; « attendu » et support dérivent de l'échec d'exécution.** `MetricScore.value=None` (`result.py:31-46`). `missed` n'est compté que sur `failed` (`runner.py:146-160`). Cinq endroits rendent `None` sans motif (`runner.py:519-538`, `:555-575`, `layout.py:92`, `fanout.py:230-235`, `analysis.py:960`). Le support est implicite (`inference.py:116-122`). `max_error` est déduit du signe de la métrique (`runner.py:409`). | `None` code six situations. Une unité réussie mais inexploitable sort des compteurs. Un pipeline non applicable vide les tests des autres. Un échec non aléatoire fait gagner. L'imputation dépend du signe de la métrique. | **3**, **8**, **1** | V 8 · D 6 (C06 `meme_documents`, C07, C08×2, C13×2) |
| **K3** | **L'étape n'est pas l'unité d'enregistrement.** `DocumentExecution` (`pipeline/types.py:73-142`, `:96-99`, `:111-112`) ; orchestrateur `:333-347` ; workspace par pipeline (`orchestrator.py:233-243` → `_workspace.py:23-28`) ; usage et clé de reprise par unité (`result.py:82`, `resume.py:130`) ; pool final (`runner.py:131-138`). | L'échec aval efface l'amont. Deux étapes de même label s'écrasent. Les analyses jugent la dernière étape. Une vue de préfixe est facturée au coût du pipeline entier. | **4**, **8**, **7** | V 13 · D 5 (C12×3, C18×2) |
| **K4** | **L'identité est déclarée et non vérifiée ; le cache tient lieu d'archive.** `content_hash` jamais relu (`resume.py:296-301`, `:316-324`, `representations.py:37`) ; version saisie à la main (`fingerprint.py:72`, `:18`) ; GT sans empreinte (`documents.py:22-32`) ; manifeste réduit à `corpus_name`/`n_documents` (`run.py:90-91`) ; empreinte d'image jetée (`resume.py:150-172`) ; double rôle du `ResumeStore` (`:205-219`) ; `_rebased` (`:187-200`) ; téléchargement hors ligne (`orchestrator.py:246-268`). | Sorties altérées, index modifiés, GT remplacées et briques corrigées passent sans trace ; une reprise réécrit l'archive. | **5**, **7**, **4** | V 9 · D 9 (C14×4, C15×3, C17×2) |
| **K5** | **La correspondance est une égalité de clé, pas un alignement global.** `layout.py:232-265`, `:256`, `:372-392` ; glouton (`:172-195`) ; pages aplaties (`:145`, `:202`, `:49`) ; deux projections (`projectors.py:30-67` contre `to_text.py:31-86`) ; fan-out (`fanout.py:67,101`) ; multi-ensemble (`calibration.py:126`) ; appariement NER glouton par IoU (`ner.py`, `align_entities`, R8). | Ids partagés par hasard, mots répétés et ordre du fichier tiennent lieu de preuve d'homologie. | **6** | V 12 · D 5 (C10×2, C11×2, C16) |
| — | Plan d'expérience | méthode, pas code | — | D 4 (C19) |

Totaux : V **51** ; D **39**.

### 1.2 Recoupements

| Arbitrage | K1 | K2 | K3 | K4 | K5 |
|---|---|---|---|---|---|
| 1 Estimandes, tests appariés, grappes | ● | ◐ | | | |
| 2 Statistiques suffisantes | ● | | | | |
| 3 Non-mesure typée | ○ | ● | ○ | | |
| 4 Par étape, isolation, intégrité | | | ● | ◐ | |
| 5 Archive ≠ cache | | | ○ | ● | |
| 6 Appariement | ○ | | | | ● |
| 7 Empreintes, identité des données, distant | | | ◐ | ● | |
| 8 Conditionnel, couverture, supports, opérationnel | ○ | ● | ◐ | | |

● = cause principale ; ◐ = contribue ; ○ = ingrédient.

Les arbitrages 3 et 8 découlent de K1 et K2 (conçus ensemble, § 2.1). Les arbitrages 4, 5 et 7 se partagent `StepRecord` (K3) et son identité calculée (K4).

Tests à cheval :
- `a5_*` (K3, K4) ;
- C01 (K1, K2) ;
- C12 `la_reprise` (K3, K4) ;
- C18 (K3, K4) ;
- `ner_payload…label_absent` (K2, K1).

### 1.3 Hors des cinq contrats

| Défaut | Rattachement |
|---|---|
| SIGINT : file non arrêtée, unités payées sans être archivées | persistance atomique immédiate + arrêt de la file (tranche 2) |
| saknussemm : délai codé en dur, unité `ok` en repli total | réglage opérationnel déclaré (K4) ; `partial` (K2, K3) |
| `dependencies_lock` = métadonnées d'installation | K4 (instantané du processus) |
| Lignes avec des `\n` (fan-out → saknussemm) | corrigé dans `aba0fe7`, gelé |

---

## 2. Contrats

### 2.1 K1 + K2 : observation, axes, supports, estimandes (conception commune)

#### a. Statistique suffisante par famille (point 1 ; R1, R2, P1, P3)

Chaque métrique déclare sa statistique `S`, sa **combinaison** (addition exacte, donc associative et commutative, avec un élément neutre) et sa **finalisation** `S → float | None`. La valeur d'un document et l'agrégat micro passent par la même finalisation.

Il n'y a pas d'algèbre générique : une petite classe par famille. Deux règles d'exactitude :
- **R1.** Les composantes sont entières quand la grandeur est discrète (comptes, jetons, durées en ns, coûts en micro-unités), et `Fraction` sinon (Σ conf). La conversion en flottant n'a lieu qu'une fois, à la finalisation.
- **P1.** Les comptes d'édition (S, D, I) sont **canoniques** : parmi les alignements de coût minimal, on retient celui qui maximise S. Comme S+D+I = d et I − D = \|h\| − \|r\|, ce choix fixe les trois comptes. Calcul : d = `Levenshtein.distance(r, h)`, W = `Levenshtein.distance(r, h, weights=(K, K, K−1))` avec K = \|r\|+\|h\|+1, puis S = K·d − W. Le procédé vaut aussi pour les mots (listes). Vérifié contre une DP lexicographique (`p1_departage_canonique.py`, 3 000 cas). Il diffère de jiwer et de `rapidfuzz.editops` sur I et D (« ab »/« ba » : (2, 0, 0) contre (0, 1, 1)), jamais sur S+D+I.

| Famille | Métriques | Statistique `S` | Finalisation | Scalaire indéfini quand |
|---|---|---|---|---|
| Taux d'édition | `cer`, `cer_diplo`, `wer`, `ins_rate`, `del_rate` | (S, D, I, n_réf) canoniques | (S+D+I)/n_réf ; I/n_réf ; D/n_réf | n_réf = 0 |
| MER | `mer`, `cmer` | (S+D+I, n_réf + I) | ratio | deux textes vides |
| Exactitudes | `char_accuracy`, `word_accuracy`, `fca` | (erreurs, n_réf) | max(0, 1 − e/n), plancher **au niveau du corpus**, après combinaison (B1, documenté) ; les comptes (e, n) et le taux d'erreur **non tronqué** e/n sont publiés à côté | n = 0 |
| Appariement P/R/F | `ner_f1`, `ner_f1_exact`, `region_detection`, `bow_*` | (tp, fp, fn) | F1 = 2tp/(2tp+fp+fn) ; P ; R | dénominateur nul |
| Proportions | `searchability`, `diacritic_err`, `mufi_err`, `hcpr`, `air`, `numseq_*`, `unanchored_trigrams`, `*_coverage`, préservation | (k, n) | k/n | n = 0 |
| Texte par région (R2) | `region_cer`, `line_identity_cer` | (éditions sur paires bijectives **+ texte de l'hypothèse non apparié + texte de la référence non apparié**, car. réf.) | ratio | car. réf. = 0 |
| Ordre de lecture (R3) | `reading_order_tau` | (discordantes, paires que la référence ordonne) sur les régions appariées | d/(c+d) | aucune paire |
| Calibration (analyse) | ECE, MCE | (n_b, justes_b) entiers, Σ conf_b en `Fraction`, sur 10 classes fixées par le protocole | ECE = (1/N) Σ_b \|justes_b − Σconf_b\| ; MCE = max sur classes non vides | N = 0 |
| Moyennes | estimande macro, durées, coûts | (Σ x exacte, n) | Σx/n | n = 0 |
| Quantiles (P3) | percentiles par ligne | multi-ensemble des valeurs **du document** ; combinaison = concaténation | quantile, méthode déclarée | vide |

La valeur ponctuelle (page, micro, macro) est **exacte**, et c'est une garantie métrologique. Les procédures de tirage de la tranche I (SF en tirages) parcourent les documents dans l'ordre canonique (tri par id) ; leurs sorties sont reproductibles sous environnement et protocole identiques (B8). Les IC de quantiles relèvent de la recherche (A13, § 6.3).

#### b. Quatre axes par observation (point 3 ; R6, P7)

```
Observation[S] (pipeline × document × vue × métrique)
  applicability : "applicable" | "no_ground_truth" | "not_transcribed" (P7, déclaré par l'importeur) | "not_in_view"
  availability  : "available" | "gt_unreadable" | "output_missing" | "output_unreadable"
                  | "step_failed" | "step_cancelled" | "step_not_reached"       # l'exécution (K3) est une cause
  validity      : "valid" | "partial_output" | "truncated_output" (R6) | motif propre à la métrique
  stat          : S | None            # présente ⇔ axes 1 à 3 au vert ; une statistique partielle est gardée à part (stat_partielle) pour la sensibilité
  scalar, scalar_reason               # axe 4 : finalize(S_d) défini ?
```

- Une page à référence vide est applicable, disponible et valide, avec `scalar=None` pour `zero_denominator` : elle contribue au micro.
- Une page `not_transcribed` est hors des attendus.
- Une sortie `partial` (régions en échec) ou `truncated` n'est **pas** notée par défaut (R6).

#### c. Trois supports (point 4 ; R5, P8)

Pour la vue v, la métrique m et la famille F déclarée par la spec :
- **attendus** = {d : applicable} ;
- **D^μ_P** = {d : stat présente} ;
- **D^M** = {d : la **référence** définit le scalaire}, c'est-à-dire n_réf > 0, ou tp + fn > 0 (R5). Ce support est le même pour tous les pipelines.

Le macro n'est **publié que si**, sur D^M, le scalaire est défini pour toute hypothèse : taux d'édition, MER/cMER, exactitudes, rappels, F1 (tp + fn > 0 suffit), proportions à dénominateur de référence. Il n'est pas publié pour les précisions (`bow_precision`, précision NER), `unanchored_trigrams`, `air` et τ. Sur D^M, un pipeline sans statistique (axes 2 ou 3) sort du support macro, avec son motif.

**Ce que le macro ne voit pas (N3).** Un document sans référence est hors de D^M par définition, donc le macro ne voit jamais l'invention sur un tel document. Elle est visible à deux endroits :
- au **micro**, par les insertions et les fp au numérateur ;
- dans l'analyse dédiée **« invention hors référence »** (C5). Elle est calculée sur le **support apparié** de chaque paire (documents sans référence où les deux pipelines ont une statistique), et sur le support global de la famille pour le tableau. Pour chaque pipeline, la couverture des pages sans référence (mesurées / attendues) est publiée à côté. Unité inventée, par famille dont le macro est publié :
  - taux d'édition, MER, cMER, exactitudes : insertions (caractères ou mots), soit \|h\| ;
  - F1 et rappels (NER, régions, `bow`) : fp ;
  - texte par région : texte des régions d'hypothèse non appariées ;
  - proportions à dénominateur de référence (`numseq_*`, `searchability`, `diacritic_err`, `mufi_err`, `hcpr`, préservation, couvertures) : « **non définie** », car la statistique ne compte aucune unité de l'hypothèse. La fiche de ces métriques dit « insensible à l'invention par construction ».

| Support | Définition | Analyses |
|---|---|---|
| Conditionnel, par pipeline | D^μ_P ; D^M_P = D^M ∩ D^μ_P | agrégats micro et macro d'un pipeline ; couverture ventilée par axe et par motif (l'IC marginal n'a pas de procédure validée en 1.0 : § 6.3) |
| Apparié, par paire | D^μ_AB = D^μ_A ∩ D^μ_B ; D^M_AB = D^M ∩ D^μ_A ∩ D^μ_B | Δ micro et Δ macro ponctuels (métrologiques) ; leurs p et IC si une procédure validée s'applique (§ 2.1 d) ; Wilcoxon de la paire |
| Global, sur la famille | D^μ_F, D^M_F (∩ sur F) | Friedman et Nemenyi ; **seul tri** multi-pipelines (P8 : les ordres appariés ne composent pas un classement) |
| Sensibilité `empty_page` | attendus ∩ {VT disponible} | toute part manquante notée vide : unité en échec, région en échec, fin tronquée (R6) |

**Grappes (B3).** Les grappes sont déclarées par le corpus (champ de `DocumentRef`). Le corpus documente aussi :
- la **population cible** : ce que l'échantillon de documents ou de grappes représente ;
- la **pondération des grappes** : le macro est une moyenne par document ou par grappe, déclarée.

Les deux sont publiés avec chaque agrégat. Le micro, ratio de sommes, ne dépend pas de la pondération ; le macro en dépend.

**Ce que publient les supports.** Les supports conditionnel, apparié et global sont **métrologiques**. Ils définissent sur quoi portent un agrégat, une couverture ou un Δ ponctuel, et restent corrects pour toute observation. Les colonnes « IC » et « p » qu'ils servent relèvent du § 2.1 d (inférence conditionnelle).

#### d. Inférence conditionnelle (points 2 et 10 ; B2, B4, B5, B9)

Rien dans cette sous-section n'est une garantie métrologique. Une p ou un IC est publié comme **confirmatoire** seulement si trois conditions sont réunies :
1. la comparaison appartient à la famille confirmatoire **déclarée par la spec avant l'expérience** (B4) ;
2. la procédure est **validée** pour la famille de métriques concernée ;
3. ses conditions d'application sont remplies.

Sinon, le résultat est publié comme :
- « **inférence non estimable** », avec son motif, quand aucune procédure validée n'existe ou que ses conditions ne sont pas remplies ;
- ou « **exploratoire** », quand une procédure validée est appliquée hors de la famille déclarée. Le résultat porte alors une p non corrigée et n'est jamais présenté comme « significatif ».

Le Δ ponctuel, lui, reste toujours publié : il est métrologique.

n est le nombre d'unités de rééchantillonnage : documents, ou grappes si elles sont déclarées.

| Procédure | Statut en 1.0 | H0 nommée | p | IC | Conditions |
|---|---|---|---|---|---|
| **SF** : changement de signe exact sur r_d(δ) = e_d − δ·n_d (Δ micro), ou sur d_d(δ) = r_A,d − r_B,d − δ (Δ macro) | **validée** (exacte, à tout seuil) | A et B échangeables dans chaque unité | p(0) par énumération si 2^n ≤ 2^16 ; sinon (k+1)/(B+1) avec B + 1 ≥ m/α, pour que le plus petit seuil de Holm soit atteignable, et une graine déclarée | inversion du même test, {δ : p(δ) > α}, **sous le modèle déclaré d'effet constant**. Il est d'un seul tenant (monotonie, revue § 7.1) ; couverture mesurée 0,942 sous effets hétérogènes, une mesure et non une preuve | rejet possible dans une famille de taille m ssi max n₀ ≥ 1 + log₂(m/α) ; IC borné ssi l'inversion le borne (voir « IC borné » ci-dessous ; C3, D4) |
| **Permutation des rangs** : Wilcoxon par paire sur D^M_AB ; Friedman et Nemenyi sur D^M_F si k ≥ 3 | **validée** (exacte) | échangeabilité | `zero_method="wilcox"`, `method=PermutationMethod` explicite, jamais `auto` (B5) ; rangs sur `Fraction` | — | publiée comme « analyse de rangs par document », **distincte** des tests du micro et du macro ; variance nulle → « non calculé » |
| **Holm** | **validé** | — | sur la famille confirmatoire déclarée (B4) ; un test non calculable y garde sa place (p = 1) ; aucune fusion de pipelines sur leurs résultats | — | m = taille de la famille **déclarée** |
| **BA percentile**, **bootstrap-t**, **PS** | **non validées** (B2, B9c) | R_A = R_B | — | — | non publiées en 1.0 ; recherche (§ 6.3) |

| Famille de métriques | Dénominateur | Δ micro en 1.0 | Δ macro en 1.0 |
|---|---|---|---|
| Taux d'édition ; proportions à dénominateur de référence ; `bow_recall`, rappel NER ; texte par région | référence | SF | SF |
| Exactitudes ; F1 ; MER, cMER | hypothèse, ou finalisation non linéaire | **« inférence non estimable »** (B9c) ; Δ ponctuel publié | SF (statistique linéaire des différences de scalaires sur D^M_AB, fixé par la référence) |
| Précisions, `unanchored_trigrams`, `air`, τ | hypothèse | « inférence non estimable » ; Δ ponctuel publié | pas de macro |
| ECE, MCE (analyses) | — | aucun test ; IC non estimable | — |

Règles :
- **Familles déclarées (B4).**
  - La spec déclare, avant l'expérience, ses hypothèses **principales** et **secondaires**, chacune sous la forme (vue, métrique, estimande, paire de pipelines). Holm s'applique à chacune des deux familles déclarées (Q1, rendue).
  - Toute autre comparaison est descriptive (Δ ponctuel) ou exploratoire (p non corrigée de SF, étiquetée).
  - Sans déclaration, **aucune inférence confirmatoire** n'est publiée. La famille exhaustive (720 tests sur `dresden.yaml`) n'est jamais un défaut confirmatoire.
  - Chaque famille déclarée est publiée avec son m et le n₀ requis, ⌈1 + log₂(m/α)⌉. **La composition de la famille décide directement de ce qui est publiable** (D4).
- **Peu d'unités (C3).** Avec au plus 5 unités (les 5 grappes BNL), aucun Δ n'est significatif : SF a p ≥ 1/16. Avec 10 pages (Dresden), un rejet n'est possible que si la famille déclarée vérifie m ≤ α·2^(n₀−1), soit m ≤ 25 pour n₀ = 10.
- **Grappes et répétitions (P5, P6).**
  - SF échange A et B au niveau de la grappe déclarée.
  - Les grappes sont triées par leur plus petit id de document.
  - Une répétition n'est jamais une unité d'inférence.
  - Sous grappes, les rangs portent sur les moyennes par grappe, selon la pondération déclarée (B3), ou ne sont pas publiés.
- **Diagnostic de levier (B9a).** n_eff_réf = (Σ r_d)² / Σ r_d², sur une quantité de **référence** commune à la paire. Il n'est **pas** une condition de validité : il ne mesure pas directement l'influence d'une observation sur un ratio à dénominateur d'hypothèse. Il est publié à titre descriptif à côté de chaque Δ des familles concernées, et sert à la recherche (§ 6.3).

**Précisions (tranche I, 30/11, avant l'implémentation).** Réponses aux questions du premier commit rouge (`636a377`) ; Q1 rendue par sa recommandation.
- **Déclaration (B4).** `EvaluationSpec.hypotheses: InferenceFamilies | None`, avec `primary` et `secondary: tuple[Hypothesis, ...]` et `seed: int = 0` ; `Hypothesis(view, metric, estimand: Literal["micro", "macro"], pair: tuple[str, str])`, figé, `extra="forbid"`. Le premier pipeline de la paire est A ; Δ = A − B (micro : Σ(e_A − e_B)/Σn ; macro : moyenne de r_A − r_B).
- **Q1 : deux familles**, principale et secondaire, chacune corrigée par Holm au niveau α ; les secondaires sont publiées comme telles. Pas de procédure hiérarchique.
- **Publication.** Un payload d'analyse `paired_inference`, une ligne par (vue, métrique, estimande, paire) : `delta`, `status` ∈ {`confirmatory`, `exploratory`, `not_estimable`}, `reason` (motif de `not_estimable`), `p` (brute), `p_holm` (seulement `confirmatory`), `ci_low` et `ci_high` (`None` = côté non borné ; seulement si SF s'applique), `unit` ∈ {`document`, `cluster`}, `n_units`, `n_informative`, `n_eff_ref`, `family` ∈ {`primary`, `secondary`, `None`}, `n_draws` et `seed` (`None` en énumération). Le payload porte aussi `families` : par famille, `role`, `m`, `n0_required` = ⌈1 + log₂(m/α)⌉, `members`. Les lignes exploratoires sont celles des comparaisons hors famille que l'utilisateur demande (`analyses`) ; aucune n'est calculée par défaut hors famille. Les analyses de rangs ont leur propre payload, `rank_analyses` (B5), jamais `paired_inference`.
- **IC borné.** L'IC est l'inversion {δ : p(δ) > α} ; il est borné, de chaque côté, si et seulement si l'inversion le borne — il n'y a pas d'autre règle (la condition « m_unités ≥ 6 », même comme condition nécessaire, est fausse dès qu'une unité à n_d = 0 et e_d ≠ 0 entre dans la loi : contre-expertise de `5284a00`, `s7_n0_informatives.py`). Le diagnostic publié est `n_nonzero` = #{unités à r_d(0) ≠ 0} (C3 : la p minimale vaut 2^(1−n_nonzero)) ; « aucun rejet possible » se dit si et seulement si 2^(1−n_nonzero) > α/m pour la ligne. `n_informative` est retiré.
- **Tirages** (2^n > 2^16) : B = max(9 999, ⌈m/α⌉ − 1) ; vecteurs de signes tirés par `numpy.random.Generator(PCG64(seed))` sur les unités **triées par id** (A10) ; p = (k + 1)/(B + 1), k = nombre de tirages avec \|T*\| ≥ \|T\|.
- **Rangs.** Wilcoxon : `zero_method="wilcox"`, énumération si 2^n_nonnulles ≤ 2^16, sinon `PermutationMethod(n_resamples=B, random_state=seed)` ; publiés |D^M_AB| et le nombre de différences non nulles ; `MIN_SUPPORT` est supprimé (le diagnostic n₀ le remplace) ; variance nulle → « non calculé ». Friedman : p par permutation des rangs dans chaque document, énumérée si (k!)^n ≤ 2^16, sinon tirée (même B, même graine) ; jamais l'approximation du χ². Nemenyi : la loi de permutation de max_{a<b} \|R_a − R_b\| sous la même permutation.
- **Grappes.** Pour le macro, l'unité de SF est la grappe, avec d_g = moyenne pondérée (B3) des r_A,d − r_B,d de ses documents dans D^M_AB ; pour le micro, (Σ_g e, Σ_g n).
- **Répétitions.** Une évaluation porte sur un seul `RunResult` ; des répétitions sont des `RunResult` distincts (`run_repeatedly`). Aucune inférence ne les combine en 1.0 : elles ne sont jamais des unités (garde-fou « pas de consommateur » : aucune règle de moyenne n'est livrée). Aucune ligne d'inférence pour ECE et MCE.
- **Complément (après `a6cbfbe`).** Les deux payloads portent leurs lignes sous `rows` (et `paired_inference` ses familles sous `families`). Champs de `rank_analyses` : `test`, `pipelines`, `p`, `reason`, `n_documents`, `n_nonzero`, `n_draws`, `seed`, `pairwise` (`a`, `b`, `p`) pour Nemenyi. Tirage des signes : un seul appel `rng.integers(0, 2, size=(B, n))` sur `Generator(PCG64(seed))`, signe = 1 − 2·bit, pour le micro comme pour le macro ; Wilcoxon tiré : `PermutationMethod(n_resamples=B, rng=Generator(PCG64(seed)))`. `analyses="toutes"` demande les lignes exploratoires hors famille. Une hypothèse déclarée à Δ nul est `confirmatory`, p = 1, `p_holm` = 1. Macro sous grappes : pondération `cluster` → d_g = moyenne des différences de la grappe ; pondération `document` → d_g = leur somme (la statistique de SF reste Σ_g s_g d_g).
- **Après la contre-expertise de `5284a00`.**
  - **Arithmétique exacte pour le macro.** Chaque scalaire entrant dans SF est la finalisation **exacte** (`Fraction`) de sa statistique suffisante ; les d_d sont mis au dénominateur commun et SF travaille en entiers, comme pour le micro. Aucune tolérance flottante, ni pour p ni pour l'IC.
  - **Rangs sous grappes déclarées** : Wilcoxon, Friedman et Nemenyi portent sur les agrégats par grappe (le macro de la grappe selon la pondération déclarée) ; l'effectif publié est le nombre de grappes.
  - **A10 pour les rangs** : les unités sont triées par id avant tout calcul, énuméré ou tiré.
  - **Tirages** : la matrice des signes n'est mise en cache que pour l'énumération (n ≤ 16) ; jamais une matrice tirée.
  - **Corpus BNL** : les 37 pages déclarent leur grappe, la page ALTO source (préfixe `ALTO0000k` du `<fileName>`), pondération `document` (population cible : les pages). Dresden ne déclare pas de grappe (le § 2.1 d le traite par pages).
  - **Antériorité de la déclaration** : la famille des specs de `campaigns/2026-11-26-reference/` est déclarée **après** que les résultats de S30 sur les mêmes corpus ont été vus ; la relance v8 est une reproduction, pas une expérience indépendante. Le README le dit en tête de la section inférence, et ne présente aucune ligne comme une confirmation indépendante. (Numériquement, aucune n'est rejetable : 5 grappes BNL, p ≥ 1/16 ; E5 Dresden sur 3 pages.)
- **Après la seconde passe (`2fdc568`).** Wilcoxon : `zero_method="wilcox"` écarte les différences nulles ; elles sont **retirées avant** l'appel à la permutation, qui énumère donc 2^n_nonnulles vecteurs (ou tire), jamais 2^n ; la p est inchangée, |D^M_AB| et `n_nonzero` restent publiés. Coût borné par le nombre de non-nulles, quel que soit le nombre de zéros. **Limite écrite** : SF macro exact coûte environ 1,3 s par ligne à 500 unités, 6 s à 2 000. Libellés : sous pondération `document`, la valeur par grappe est la **somme** des différences de ses documents (la moyenne par document de l'agrégat) et se nomme ainsi, pas « macro par grappe » ; la population cible des specs BNL se dit « les pages ; unité de rééchantillonnage : la grappe (page ALTO source) ».
- **Prévision BNL.** Lue sur la campagne de référence relancée sous le code final (S30, v8), dont le corpus déclare les 5 grappes et la spec sa famille.

#### e. Échecs

`FailurePolicy = Literal["exclude", "empty_page"]`. `max_error` est retiré. Il n'y a pas d'imputation par défaut, y compris pour `partial` et `truncated` (R6). `UnitOutcome` gagne `partial`. La validation a lieu avant exécution : VT et image lisibles et hachées, pont de projection présent.

| | |
|---|---|
| **Supprime** | `Observation`, `micro_ratio`, `micro_ratio_ci` (aucune procédure d'IC marginal validée : § 6.3), `bootstrap_batch`, `_intervals`, `_aggregate`, `_error_rate`, `missed`/`_expects`, `worst`/`_score_failed`, F1 par document, `support ≥ 1`, la famille de Holm « tests calculés », le jugement par `editops` non canonique |
| **Bibliothèques** | `scipy.stats` (`permutation_test`, `wilcoxon` avec `PermutationMethod`, `friedmanchisquare`) ; `rapidfuzz` (distances simple et pondérée) ; `fractions` (stdlib). Oracles : DP lexicographique (S/D/I), jiwer (S+D+I quand Σ n_réf > 0), énumération exhaustive (NER, régions), scipy |
| **Couche** | `evaluation` (3) ; `partial` en `domain/usage.py` (1) ; `not_transcribed` déclaré par l'importeur (`app`, 6) ; validation préalable en `app` |
| **Ne fait pas** | Pas d'algèbre générique, pas de méthode delta pour l'IC, pas de bornes dans `MetricSpec`, pas d'imputation par défaut |

#### f. Observations partielles et issues de la correction structurée (révision n° 7, tranche 1b)

**Une observation partielle est conservée.** Son axe 3 vaut `partial_output` ou `truncated_output`, et sa statistique est calculée sur ce qui a été produit, puis stockée (`stat_partielle`). Elle n'est jamais jetée, ni imputée en silence.

**Deux qualités publiées, toujours avec leur couverture.**

| Qualité | Population | Rôle |
|---|---|---|
| **Conditionnelle** (défaut) | observations complètes : axes 1 à 3 au vert | qualité de ce que le pipeline sait faire quand il va au bout |
| **Opérationnelle** | toutes les unités attendues : partielles notées telles que produites ; échecs notés comme une sortie vide (politique `empty_page`) | qualité de ce que l'utilisateur reçoit réellement |

La couverture (complètes / partielles / en échec / attendues) est publiée à côté des deux. Les deux qualités sont **métrologiques** : aucune inférence n'en découle sans procédure validée (§ 2.1 d).

**Issues d'une ligne de correction structurée (saknussemm), en quatre classes.** Les trois premières sont des **décisions du correcteur**. L'unité reste complète et sa sortie est notée normalement.
- **Corrigée** (`corrected` avec texte modifié). `review_required` en est une sous-classe : la correction est gardée, et le correcteur déclare ne pas pouvoir l'établir. Elle est comptée à part.
- **Abstention volontaire**. Le producteur propose le texte source inchangé (statut `corrected` avec `final_text == source_text`). C'est aussi le cas d'une règle qui ne s'applique pas. Ce n'est ni un échec ni un repli.
- **Refus technique**. Les garde-fous de la bibliothèque ou une revue refusent la proposition. La source est gardée, avec un code dans l'ensemble fermé `FALLBACK_REASON_CODES`, hors `all_attempts_exhausted` et `chunk_error_absorbed` : étage C (`too_different_from_source`, `closer_to_*`, `absorbs_*`, `unanchored_run`, `rejected`), césure et paires, passes document-wide, revue humaine. C'est une décision valide, pas une panne.

La quatrième est un **incident d'exécution**.
- **Repli**. Aucune proposition exploitable n'a pu être obtenue (`all_attempts_exhausted` : délais, réponses illisibles ; `chunk_error_absorbed`). La source est gardée par nécessité : l'étape est **partielle**. Une unité dont **toutes** les lignes sont en repli est partielle, sans aucune correction, et ne passe **jamais** pour `ok`.

**Comptes publiés par unité et par pipeline** : lignes corrigées, `review_required`, abstentions, refus par code, replis par code. Ces classes sont **disjointes** : `corrected` n'inclut pas `review_required`, et le total des corrections est leur somme.

**Précisions d'implémentation tranchées le 28/11**, après les tests rouges :
- **`failure_policy`.** Elle choisit lequel des deux agrégats est l'agrégat **principal** : `exclude` donne le conditionnel, `empty_page` donne l'opérationnel. Les deux sont **toujours** publiés.
- **Couverture.** Ses catégories sont : complètes, partielles (`partial_output` **et** `truncated_output`, ventilées par motif), en échec, attendues. La couverture publiée à côté de l'opérationnel est la même que celle du conditionnel.
- **Diff surligné.** Son payload de données (`document_texts`, couche 3) porte `alignment_path`, que le rendu affiche.
- **Statut `exploratory`.** Tout payload de l'ancienne inférence le porte, y compris `not_computed`.
- **Historique web.** Une rupture de Pettitt est affichée dès que le test est calculable, avec sa p et l'étiquette exploratoire, quelle que soit la valeur de p. Filtrer sur la significativité serait un verdict implicite. « Calculable » veut dire **au moins 3 runs**, comme pour la pente : à 2 points, le test n'a aucun degré de liberté et sa p est fixée à 1 par construction.
- **A2, propriété des quatre axes.** L'attendu pour `no_gt` ne contraint que l'axe 1 ; une coquille (`applicability` au lieu de `availability`) a été corrigée.
- **Unité à la fois tronquée et partielle.** `partial` l'emporte sur l'axe 3 ; la troncature reste typée dans les issues d'étape (voir ci-dessous, D12).
- **Wording des sections.** Toute phrase qui qualifie un résultat de test de « verdict » est reformulée en « résultat (exploratoire) ».
- Le CER compare le texte produit à la vérité terrain, quelle que soit la classe.
- La classe change seulement l'axe 3 (repli ⇒ `partial_output`) et les comptes publiés.

**Précisions tranchées le 28/11 après la validation finale de 1a + 1b** (revue indépendante, défauts D1 à D15 et questions Q1 à Q9 ; contre-exemples exécutables sur la branche `claude/contre-expertise-04a1c17b`, dossier `tests/adversarial/rapports/revue-1ab/`). Chacune découle d'une règle déjà arbitrée, citée entre parenthèses ; aucune n'ouvre de chantier.
- **`not_in_view` est une propriété du pipeline (D1 ; § 2.1 b).** Il se lit sur les types de sortie **déclarés** par les étapes du pipeline, jamais sur ce qu'une unité a produit ou non. Un pipeline hors vue n'entre ni dans la famille F de cette vue, ni dans ses supports, ni dans son tri ; ses échecs ne changent le support de personne.
- **Sortie illisible (D2, Q1 ; § 2.1 c, ligne « Sensibilité `empty_page` »).** `output_unreadable` est un échec de production : noté comme une sortie vide dans la qualité opérationnelle et sous `empty_page`, exactement comme `step_failed`. Une sortie inexploitable n'est jamais mieux notée qu'une sortie vide honnête. `gt_unreadable` est hors du support de sensibilité (VT indisponible) et, comme une VT absente, refusé **avant tout appel** (F8, D9) : la VT est décodée et hachée à la validation. Un octet non UTF-8 dans une sortie donne `output_unreadable`, jamais une exception qui perd le run.
- **Tout agrégat publié se recalcule depuis le JSON (D3, D4 ; invariant I, validation sémantique de la tranche 3).** L'archive porte, pour chaque unité notée vide, la statistique « sortie vide » qui entre dans l'opérationnel, et, pour chaque document, sa grappe. Le recalcul de chaque agrégat (conditionnel, opérationnel, micro, macro, par grappe) depuis le seul `RunResult` est un test.
- **Le macro est exact (D5 ; § 2.1 a, R1).** Moyenne en `Fraction` des scalaires exacts par document (puis par grappe, selon la pondération déclarée), une seule conversion flottante à la finalisation.
- **Comparaisons sous la politique principale (D10, Q2 ; précision `failure_policy` ci-dessus).** Les supports apparié et global, le tri, les Δ et les tests exploratoires portent sur les observations de l'agrégat **principal** : complètes sous `exclude`, opérationnelles (unités attendues à VT disponible, échecs notés vides, partielles telles que produites) sous `empty_page`. Un test et le Δ qu'il accompagne ont toujours le même support.
- **« Publié » veut dire affiché (D7, Q3 ; `CLAUDE.md` § 5.3).** Un champ de `RunResult` sans lecteur dans le rapport n'est pas publié. Le rapport affiche : les deux qualités avec la couverture, le tri sur le support global (et non sur les supports propres), `comparison`, l'invention hors référence, les comptes de lignes déclarés, la population cible et la pondération des grappes. Ce qui n'a pas de lecteur sort.
- **Une seule représentation de l'agrégat principal (Q9 ; règle 1 de `CLAUDE.md` § 5).** `RunResult` stocke les agrégats conditionnel et opérationnel ; le principal est **dérivé** de `failure_policy` par un accesseur, jamais stocké une seconde fois.
- **Schéma v7 (D13, Q5 ; rupture explicite, arbitrage n° 3 du 28/11).** Le sens d'`aggregate` a changé entre 1a et 1b, et Q9 change la forme : `RunResult` passe en v7, v1 à v6 refusés avec le message de re-notation depuis l'archive. Les fichiers v6 de 1a restent des artefacts historiques distincts, avec leur provenance ; la réévaluation v7 s'y ajoute, sans les écraser.
- **Classes de lignes : déclarées, jamais reconstruites (D6 ; § 2.1 f).** L'adaptateur déclare la classe de **chaque** ligne (identifiant, classe, code) ; l'exécuteur la porte ; l'analyse des décisions et le rapport la lisent. Aucune classe n'est recalculée en couche `evaluation`. Dans l'adaptateur, la seule comparaison de textes permise est l'égalité exacte `final_text == source_text`, qui constate l'abstention et ne devine aucun état (Q6).
- **Chemin d'alignement partout où une analyse nomme des éditions (D8, Q7 ; arbitrage n° 1 du 28/11).** `word_errors`, `textual_fidelity`, les séquences d'éditions de `correction` et le diff portent `alignment_path`, et le rendu l'affiche. Quand `matches_canonical_counts` est faux, aucune phrase du rapport ne présente ces éditions comme la décomposition des comptes canoniques.
- **Unité tronquée et partielle (D12, Q4).** `step_issues` associe à chaque étape l'ensemble trié de ses issues (ensemble fermé) : la troncature reste typée à côté de `partial`, et pas seulement dans `message`. La tranche 2 déplace cet ensemble dans le `StepRecord`, sans changer sa sémantique.
- **Pettitt sur une série sans variation (Q8).** Si max |U_t| = 0, la position de rupture n'est pas définie : rien n'est publié (« non calculé : série sans variation »), pas une « rupture » à p = 1.
- **Restes de verdict (D11).** Tout scalaire issu de l'ancienne inférence, `significance_p` compris, porte le statut exploratoire ; `PairwiseDifference.significant` (un verdict booléen) est retiré ; les textes livrés qui parlent de « verdict », rendus ou non, sont reformulés ou retirés.
- **Classe de calibration exacte (D14 ; M6).** Les bornes de classe sont les binary64 les plus proches de k/10 (`float(k/10)`, soit les littéraux `0.1` … `0.9`), et la comparaison de la confiance à ces bornes est exacte. Une confiance déclarée « 0,3 » (le binaire `0.3`) tombe dans [0,3 ; 0,4[, et `0.8999999999999999` dans [0,8 ; 0,9[. Ni `int(c·10)` en flottant (il arrondit `0.8999999999999999` à la classe supérieure), ni une borne rationnelle exacte 3/10 (elle chasserait le `0.3` déclaré dans la classe inférieure).
- **Noms fixés pour l'implémentation (réponses du 28/11 aux tests rouges).** Dans le JSON : `stat_vide` sur l'observation, pour la statistique « sortie vide » qui entre dans l'opérationnel (à côté de `stat` et `stat_partielle`) ; `cluster` sur le document ; `conditional_aggregate` et `operational_aggregate` stockés ; l'accesseur du principal s'appelle `principal_aggregate` ; le statut exploratoire de `significance_p` est le champ `status`, comme pour les autres payloads ; les comptes de l'analyse des décisions reprennent les noms de `_contrat.COMPTES_*`. Un pipeline hors vue n'a **aucune** entrée d'agrégat dans cette vue (absence stricte). Les phrases qui nient un verdict (« jamais un verdict ») sont reformulées aussi : le mot ne qualifie plus aucun résultat de test.
- **Reportés, avec leur tranche.** Une archive de format de cache 3 ne dit rien des issues partielles : sa relecture et son étiquetage relèvent de la tranche 3 (archive et validation sémantique), et `PROVENANCE.md` le dit. `step_not_reached` vient avec le `StepRecord` (tranche 2).

**Précisions tranchées le 28/11 après la seconde validation** (défauts N1 à N12, questions 1 à 10 ; contre-exemples r01 à r11 sur la branche `claude/contre-expertise-04a1c17b`, `tests/adversarial/rapports/revue-1ab-2/`). Chacune applique une règle déjà posée, citée entre parenthèses.
- **Une étape déclare ses types de sortie (N1 ; F8, « jamais un défaut muet »).** Une `RunSpec` dont une étape a `output_types` vide est refusée au chargement (`--check`, CLI, dépôt web), avec le nom de l'étape. La vérification « produit ⊆ déclaré » à l'exécution vient avec le `StepRecord` (tranche 2).
- **Archives S30 et replis déclarés (N2).** Les sidecars de décision de ces archives déclarent des replis (`all_attempts_exhausted`) : Dresden E3, 129 lignes sur 132 et 10 unités sur 10 ; BNL E3 et E4, 110 lignes sur 218 et 39 unités sur 74. `PROVENANCE.md` le dit avec ces comptes ; la qualité conditionnelle v7 de E3 et E4 y est déclarée **non conforme au § 2.1 f** et ne doit pas être citée. La manière de relire une archive dont le cache ne porte pas l'état de l'étape (re-déclaration par l'adaptateur depuis le rapport archivé de la bibliothèque, étiquette « complétude non enregistrée », ou refus) est un arbitrage de la tranche 3, posé au mainteneur.
- **Classes non déclarées (N3 ; non-mesure typée, K2).** Un sidecar sans `line_class` ne produit aucun compte : la ligne du pipeline porte le statut `not_declared`, sans compte, et le rapport écrit « classes non déclarées par l'archive ». Jamais un zéro.
- **Le texte suit le support (N4, question 5 ; « un test et le Δ qu'il accompagne ont toujours le même support »).** Sous `exclude` : « observations complètes » ; sous `empty_page` : « observations opérationnelles (échecs notés comme une sortie vide) ». Les valeurs affichées à côté d'un test sont calculées sur le support de ce test, avec sa taille ; les valeurs sur le support propre de chaque pipeline restent dans le tableau des moteurs.
- **`stat_partielle` a un seul sens (N5, question 6).** Elle porte ce qui a été produit et lu ; une sortie illisible n'a rien produit de lisible : `stat_partielle` = `None` sous les deux politiques, la statistique vide va dans `stat_vide`.
- **Grappe implicite sans collision (N6 ; B3).** Un document sans grappe déclarée forme sa propre grappe, distincte de toute grappe déclarée de même nom : `cluster` = `None` dans le JSON, et la clé de regroupement distingue « déclarée » de « singleton ».
- **« Ni plus ni moins » seulement pour une liste complète (N7 ; arbitrage n° 1).** Si la liste des confusions est tronquée, le texte dit « les k plus fréquentes sur N », et ne présente pas la liste comme la décomposition des comptes.
- **Flèche de tri (N8).** Elle dépend de `higher_is_better` et suit la légende.
- **Chaque agrégat stocké a un lecteur (N9, question 10 ; « publié veut dire affiché »).** Partout où le rapport affiche l'agrégat principal d'une métrique, l'autre qualité est affichée à côté, avec sa couverture.
- **Comparateur (N10, N11 ; rupture explicite).** `compare.js` et le chargeur refusent un JSON de schéma antérieur à 7, ou sans `schema_version`, avec le message de re-notation. Deux runs sous des politiques différentes sont comparés en le disant (qualité et politique de chaque run).
- **Titres (question 7 ; « jamais présenté comme significatif »).** « Significativité inter-moteurs », « Significativité & recouvrement » et leurs équivalents anglais deviennent « Tests inter-moteurs (exploratoires) », « Tests et recouvrement (exploratoires) », « Inter-engine tests (exploratory) », « Tests and overlap (exploratory) ».
- **Pipeline hors vue dans les tableaux (question 8 ; D1).** Il n'a aucune ligne dans les tableaux d'une vue où il est hors vue ; les faits d'exécution (issues d'unité, coûts) restent dans les sections d'exécution.
- **CSV (question 9).** Il exporte les deux qualités, chacune nommée, et marque laquelle est principale.
- **Réponses du 28/11 aux tests rouges de la seconde revue.** N3 : le statut est le champ `status = "not_declared"` de la ligne du pipeline ; une unité dont **une** ligne au moins n'a pas de `line_class` est entièrement `not_declared` (pas de compte partiel, qui sous-compterait sans le dire) ; libellé anglais « line classes not declared by the archive ». N4, anglais : « complete observations » sous `exclude`, « operational observations (failures scored as empty output) » sous `empty_page`. N7 : une formulation unique, « les k paires les plus fréquentes sur N paires distinctes (S substitutions) », en anglais « the k most frequent of N distinct pairs (S substitutions) ». N10 : `compare.js` n'a pas de banc d'exécution ; le test porte sur son source et sur l'équivalent Python, et un banc `node` n'est pas ajouté dans cette tranche. N1 : les tests qui construisent une étape sans `output_types` passent par `tests/declared_specs.py` ; aucun test ne garde une étape non déclarée.
- **Après l'implémentation N1-N12 (28/11).** (a) Les champs nouveaux d'un payload v7 sont **obligatoires** (`n_pairs`, `n_substitutions` compris) : le schéma v7 n'est pas figé avant la fusion, et un champ optionnel « pour lire un ancien v7 » serait un shim. Les fichiers `v7/` de la campagne de référence sont régénérés par le code final de la tranche, et `PROVENANCE.md` nomme le commit qui les produit. (b) N3 : un pipeline dont une unité au moins est `not_declared` est `not_declared` au niveau du pipeline ; les unités qui déclarent leurs classes gardent leurs comptes par unité. (c) N9 : l'autre qualité n'est écrite que si elle diffère du principal (valeur ou support), et une légende sous chaque tableau concerné dit que son absence signifie l'égalité. (d) Le texte du widget de comparaison (`compare.js`) n'existe qu'en français : dette FR/EN antérieure, hors de cette tranche, notée au CHANGELOG.
- **Après la troisième validation (29/11 ; B1-B3, m1-m5).** (a) **La valeur suit l'estimande du test** : à côté d'un test de rangs (Wilcoxon, Friedman, sur D^M), la valeur écrite est le **macro sur D^M** du test, avec sa taille ; à côté d'un test du Δ micro (sur D^μ), le micro sur ce même support. (b) `line_outcomes` **absent** pour une unité (cache de format 3, ou unité relue sans déclaration) vaut `not_declared` ; un pipeline qui a une telle unité ne publie **aucun** compte de lignes, ni dans `PipelineResult.line_outcomes` ni dans le rapport, et ses unités déclarées gardent leurs comptes par unité. (c) La règle « l'autre qualité à côté du principal » vaut pour **toute** surface qui affiche un principal : section structure et rapport `cinoc compare` compris. (d) `PipelineDecisions.status` est obligatoire, `Literal["declared", "not_declared"]`. Un v7 produit avant la fusion n'est pas un artefact de référence : seuls comptent ceux que produit le code fusionné (les fichiers de la campagne sont régénérés par lui). (e) Le CSV suit la règle des tableaux de vue : aucune ligne de document pour un pipeline hors vue. (f) Hygiène : docstrings « cas complets » corrigées ; le refus N1 lève `RunSpecError` ; un `schema_version` qui n'est pas un entier est refusé avec un message qui le dit ; les booléens `significant` de `TrendResult` et `PettittResult`, sans consommateur et verdicts implicites, sont retirés.
- **Réponses du 29/11 aux tests rouges de la troisième revue.** (a) s'applique aussi au tableau détaillé de `cross_engine` : à côté de la colonne « rangs », le macro sur D^M. Pour (b), quand le `line_outcomes` d'une unité est absent, l'unité est `not_declared` **partout**, analyse `decisions` comprise, même si son sidecar porte des classes : une seule source de la déclaration, celle que porte l'exécuteur. (c) vaut aussi pour le widget de comparaison embarqué ; la légende réutilise `other_quality_legend`. m1 ne porte pas sur les `.md` d'historique. m4 : `load_run_spec` traduit en `RunSpecError` les refus de validation de la spec (étape sans sortie comme cible de vue invalide). m5 : `schema_version` est un entier **strict** (`7.0` et `"7"` refusés).
- **Après l'implémentation B1-B3 (29/11).** (b) ne vise que les unités qui ont **produit** une sortie : une unité en échec n'a rien à déclarer, son échec est publié par son issue, et elle ne rend pas le pipeline `not_declared` (lecture littérale écartée : un correcteur sur 100 pages dont une expire perdrait tous ses comptes). (c) vise les surfaces du rapport (rapport de run, `cinoc compare`, widget) ; l'historique et la variance du web suivent une seule quantité à travers les runs : ils **nomment** la qualité et la politique qu'ils suivent, sans afficher l'autre. Le test N4 de la seconde revue, qui exigeait le micro à côté d'un test de rangs, est inversé par (a) : il exige le macro (modification de l'implémenteur, validée).
- **Après la quatrième validation (29/11).** (1) **Historique et variance.** `HistoryRecord` porte la politique d'échec (`failure_policy`) et le nom de la qualité principale ; la clé de série les inclut : deux politiques ne sont **jamais** dans la même série, et une régression ne se lit qu'à politique égale. La page `/history` et la sortie de variance nomment la qualité et la politique de chaque série (FR/EN). Une base d'historique dont le schéma n'a pas ces colonnes n'est pas relue : erreur typée qui dit de la reconstruire, aucune valeur par défaut. (2) **Valeur à côté d'un test sous grappes (Q1, suite de (a)).** Le test de rangs actuel a pour unité le **document** : la valeur écrite à côté est le macro **par document** sur son support, quel que soit `cluster_weighting`, libellée « moyenne par document (unité du test) » ; le macro publié selon la pondération déclarée reste dans le tableau des moteurs. Les rangs par grappe sont de la tranche I (§ 2.1 d). (3) **Support du test de rangs (Q2).** Le test de rangs porte sur D^M (tableau du § 2.1 d), pour toutes les métriques, MER et cMER compris : les pages hors de D^M (référence vide) en sortent, et la valeur écrite est le macro sur ce même D^M. (4) **Statut de déclaration sur le pipeline (Q3).** `PipelineResult` porte `line_outcomes_status` : `"declared"`, `"not_declared"`, ou `None` pour un pipeline sans étape qui déclare des classes de lignes. Avec les analyses par défaut, le rapport écrit « classes non déclarées par l'archive » pour un pipeline `not_declared`. (5) **`7.0` dans `compare.js` (Q4).** Limite acceptée : `JSON.parse` ne distingue pas `7.0` de `7` ; le chargeur Python, qui fait foi, le refuse. Le source le dit en commentaire.
- **Réponses du 29/11 aux tests rouges de la quatrième revue.** (1) Le champ de qualité de `HistoryRecord` s'appelle `principal_quality`, valeurs `"conditional"` / `"operational"`. La sortie console de variance suit la langue des autres messages CLI (français) ; `/history` est bilingue. (2) Libellé anglais : « per-document mean (test unit) ». La ligne « Support global » de la comparaison appariée publie le macro selon la pondération déclarée, sans test à côté : elle ne change pas. (4) Un correcteur dont toutes les unités échouent est `"declared"` avec des comptes nuls : aucune ligne n'a été produite, aucune n'est non déclarée ; ses échecs sont publiés par leurs issues.
- **Après l'implémentation de la quatrième revue (29/11).** Le statut `line_outcomes_status` se lit sur les signaux que l'exécuteur porte : un pipeline a des classes de lignes à déclarer quand une de ses étapes déclare `DECISIONS` en sortie **ou** qu'une de ses unités a déclaré des `line_outcomes` ; la tranche 2 (« produit ⊆ déclaré ») fera coïncider les deux signaux. Quand un test de rangs n'est pas calculé, le rapport écrit tout de même la moyenne par document à côté de son motif, puisqu'elle suit l'unité du test ; `PipelineResult.line_outcomes_status` et `GlobalSupport.document_macro` sont des champs **obligatoires** du schéma v7 (règle (a) de la troisième revue).
- **Clôture de 1a + 1b (29/11, cinquième passe : « validables »).** Trois mineurs, corrigés avant la tranche 2. (m1) Pour une métrique sans macro (§ 2.1 c : précisions, `unanchored_trigrams`, `air`, τ), le support macro n'est **pas défini** : `macro_documents = None`, jamais un ensemble calculé sur un pipeline particulier ; il ne dépend jamais de l'ordre des pipelines. (m2) `HistoryRecord` refuse une `principal_quality` hors domaine ou contraire à sa `failure_policy` (`principal_quality(failure_policy)` fait foi). (m3) La console de `cinoc history` suit le français, comme celle de la variance : « qualité opérationnelle / conditionnelle » ; l'aide CLI et `ANALYSE_COUCHE_5.md` décrivent la clé de série à six champs.
- **Hygiène (N12).** Un test devenu tautologique est réécrit ou retiré ; les commentaires qui citent un champ disparu sont corrigés ; les fautes d'accord et les identifiants bruts dans le texte FR sont corrigés.

**Où vit chaque état** (dépendance documentée avec la tranche 2) :
- **Adaptateur (couche 5)** : il classe les lignes à partir du rapport de la bibliothèque (`DecisionStage.status`, `reason.code`), sans lire de texte pour deviner, et déclare la complétude de son étape.
- **Exécuteur (couche 4)** : il porte cette déclaration dans `UnitOutcome = partial` avec ses comptes.
- **Évaluation** : elle **lit** l'état déclaré et ne le **reconstruit jamais**, ni à partir des textes ni à partir d'heuristiques.
- **Tranche 2** : en 1b, l'état est porté par unité. La tranche 2 le déplace dans le `StepRecord` de l'étape concernée, sans changer sa sémantique.

### 2.2 K3 : enregistrement par étape (point 6 ; P9, P10, P14)

```
StepRecord(step_id, outcome ∈ {ok, truncated, partial, failed}, reason, message,
           artifacts, usage, served_models | None (« inconnu » si distant),
           definition (§ 2.3 c), environment (§ 2.3 c), lookup_key, produced_in: (run_id, repetition_id))
DocumentExecution(steps: tuple[StepRecord, ...])      # issue, usage et pool déduits
RunContext.workspace_uri = <ws>/<pipeline>/<step_id>/   # isolation physique
lookup_key(k) = H(partie DÉCLARÉE de la définition de l'étape k (brique, version, réglages envoyés, modèle demandé),
                  [(type, content_hash) des artefacts consommés, triés], [(nom, sha256) des unit_inputs déclarés],
                  repetition_id)
validation(record) (N4) : toute la partie CALCULÉE de record.definition ET tout record.environment, re-calculés dans le
                   processus courant, en RÉSOLVANT chaque élément par son NOM et non par le chemin enregistré :
                   module -> résolution SANS IMPORT : pour chaque composant du nom, chercheurs de sys.meta_path
                   (finder.find_spec(nom, chemins du parent)), jamais importlib.util.find_spec, qui importe le parent ; fichier de poids -> chemin dérivé des réglages effectifs ;
                   binaire -> shutil.which(nom) puis ld.so --list ; chaque empreinte est comparée à celle enregistrée sous ce nom,
                   et toute sortie --version doit être identique
RunMode = Literal["fresh", "resume", "rescore"]
```

- **Deux temps (P10, N4).** La recherche ne porte que sur ce qui est connu **avant** l'exécution. Le record trouvé n'est réutilisé que si la validation passe, et elle couvre tout ce que la recherche ne contient pas : sources sur disque de la brique (N5), fichiers de poids, environnement.
  - **Résolution par nom.** Comparer le chemin enregistré laisserait passer un module que le processus courant résout ailleurs (autre venv, homonyme plus tôt dans `sys.path`).
  - **Échec de validation.** L'étape est réexécutée et le record remplacé, dans le cache seulement.
  - **Vérification.** `r2_p10_recherche_validation.py` doit refuser la réutilisation dans ses deux cas : poids remplacés, et module résolu dans un autre venv.
- **Ce qui est réutilisable (P9).** En `resume`, seuls `ok` et `truncated` sont réutilisés (la cause d'une troncature, `max_tokens`, est un réglage envoyé, donc dans la clé). `partial` et `failed` sont retentés. `rescore` relit tout, sans exécuter.
- **Répétitions.** `repetition_id` entre dans la clé. Une répétition ne relit jamais une autre ; chaque observation dit `produced_in` et `reread`.
- **Durabilité (P14, décision rendue).** À la fin de chaque étape, dans cet ordre : `fsync` des blobs ; record écrit dans un fichier temporaire puis `fsync` ; `os.replace` ; `fsync` du répertoire. À l'annulation, la file est arrêtée.
- **Analyses.** `correction`, `decisions` et `economics` lisent l'étape cible et son entrée déclarée, jamais le pool.

| | |
|---|---|
| **Supprime** | `billed`, `DocumentExecution.failed`, « échec ⇒ aucun artefact », reconstruction de l'échec dans l'orchestrateur, `pools`, `_two_stage_pipelines`, `unit_key`, `served_models` stocké, `repetition_dir` comme seul garde-fou |
| **Couche** | `pipeline` (4) pour `StepRecord` ; `app` (6) pour clés, modes et persistance ; `evaluation` (3) pour les consommateurs |
| **Ne fait pas** | Pas de DAG, pas de reprise à l'intérieur d'une étape, pas de record « sautée » |

**Précisions de la tranche 2 (29/11, réponses aux tests rouges).**
- **Modèle servi (I7).** C'est le module qui sait s'il a appelé un modèle distant : `StepOutput.served_models` vaut le ou les modèles lus dans la réponse ; `()` pour un moteur sans modèle servi (local) ; `None` quand un modèle **distant** a été appelé et que la réponse ne le dit pas, publié « inconnu ». Aucune autre copie n'est stockée : `ProvenanceRecord.served_models` par artefact est retiré, comme `served_models` du manifeste ; la provenance d'un artefact renvoie au record de son étape.
- **Modes et répétitions.** `RunMode` vit en `app` (`cinoc.app.resume`). `run(..., mode: RunMode = "fresh", repetition_id: int = 0)` ; `resume` et `rescore` exigent un cache ; la CLI et le web traduisent leurs options en un mode explicite, jamais déduit.
- **Records sur disque.** Un fichier par record (écrit selon P14), blobs adressés par SHA-256 ; aucun record pour les entrées initiales (ce sont des `unit_inputs`, pas une étape : pas de record « sautée »).
- **Forme.** `StepRecord` porte `step_issues` et `line_outcomes` sous ces noms ; `artifacts` est un mapping type → artefact ; issue, usage et pool sont des propriétés **déduites** de `DocumentExecution` ; un record à la fois tronqué et partiel a l'issue `partial` (comme l'unité).
- **`produced_in` et `reread`.** Publiés par étape, dans la ligne d'exécution du document et du pipeline ; chaque observation désigne l'étape qu'elle lit.
- **Espace de travail.** `<ws>/<nom du pipeline>/<step_id>/` (nom du pipeline, plus son indice), chemins validés.
- **Image dans la clé.** L'image d'une unité est un `unit_input` déclaré : son SHA-256 entre dans `lookup_key` dès la tranche 2. La tranche 3 retire seulement la lecture du fichier du corpus au moment du calcul de la clé (identité calculée, K4).
- **Cible d'une vue.** Une vue sans `target_step` lit l'étape finale : si celle-ci échoue, la disponibilité est `step_failed` ; `step_not_reached` est réservé aux étapes en aval d'une étape en échec.
- **Analyse `correction`.** L'entrée déclarée de l'étape cible joue le rôle du « avant », quel que soit son type (`RAW_TEXT` ou `CORRECTED_TEXT`).
- **Annulation.** Une étape interrompue laisse un record `failed` de motif `step_cancelled`, avec ce qu'elle a fait facturer, écrit durablement ; les étapes aval sont `step_not_reached` ; les unités non commencées n'ont pas de record.
- **« Produit ⊆ déclaré ».** Une sortie d'un type que l'étape ne déclare pas met l'étape en échec, motif `undeclared_output_type`, message nommant l'étape et le type.

**Après l'implémentation de la tranche 2 (29/11).**
- **Annexes.** `NATIVE_JSON` et `CONFIDENCES` sont des **annexes** (`domain.SIDECAR_TYPES`, ensemble fermé) : elles ne définissent aucune vue ni disponibilité, sont exemptées de « produit ⊆ déclaré » et enregistrées dans le record comme les autres artefacts. Tout autre type produit doit être déclaré.
- **Document dans la clé.** `lookup_key` inclut l'identifiant du document (un artefact porte son document : deux pages aux octets identiques ne partagent pas un record) ; il n'inclut pas le nom du pipeline : deux pipelines qui ont la même étape (même définition, même document, mêmes entrées) partagent son record. La tranche 3 (§ 2.3 b, mutualisation) confirme ou révise ce partage.
- **Binaires.** Ils restent provisoirement dans la définition et la clé, avec `binaries.json` ; la tranche 3 les range dans la validation (environnement résolu par nom).
- **Correcteur à entrée de mise en page.** Son « avant » est la mise en page déclarée en entrée, lue en texte par le projecteur de l'évaluation (`layout_to_text`) ; ce projecteur est celui que la tranche 4 (K5) unifie.
- **`repetition_id`** est un entier strict ; `None` est refusé.

**Après la CI de la tranche 2 (29/11).**
- **Empreinte déclarée = octets écrits.** Le `content_hash` d'un artefact est celui des octets du fichier, sur toutes les plateformes : un module écrit ses fichiers en octets (pas de traduction de fin de ligne) ; `commit` refuse un artefact dont l'empreinte déclarée diffère des octets (erreur typée), au lieu de corriger en silence. La clé lit l'empreinte du blob consommé.
- **Types de sortie fonction des réglages, jamais de la réponse.** Un module ne produit un type que si sa définition (réglages) le déclare (`OUTPUTS_BY_SETTING`, calculé par le planificateur). Un OCR distant qui renvoie des blocs ne produit une mise en page que si un réglage la demande ; sinon les blocs restent dans l'annexe `NATIVE_JSON`. Demandée et absente de la réponse : l'étape est `partial`, avec l'issue de ce type manquant.
- **Durabilité sous Windows.** La séquence P14 s'applique partout ; seul le `fsync` d'un répertoire est omis là où l'OS ne le permet pas (Windows : NTFS journalise les renommages). Limite écrite, testée par le disque factice.

**Après la contre-expertise de la tranche 2 (29/11).**
- **Records par pipeline (B3 ; révise « Document dans la clé »).** `lookup_key` inclut le **nom du pipeline** : une brique reçoit `RunContext.pipeline_name`, c'est une entrée de l'étape ; et un record partagé entre pipelines était exécuté deux fois en `fresh` ou en parallèle, payé deux fois, le dernier écrivain gagnant — l'archive ne contenait plus ce que l'autre pipeline avait noté. Les **blobs** restent mutualisés par contenu (§ 2.3 b) ; les records, jamais.
- **Annulation par SIGINT (D6).** Un Ctrl-C déclenche le `RunControl` : aucune unité en vol ne démarre d'étape après le signal ; l'étape en cours finit ou est interrompue comme une annulation (record `step_cancelled` durable).
- **Analyse `correction` (D4).** Une étape est un correcteur si elle **déclare** `CORRECTED_TEXT` ou `DECISIONS` en sortie ; une projection (`LAYOUT → RAW_TEXT`) n'en est pas un. Jamais par la forme des seuls types d'entrée.
- **Modèle servi d'une étape en échec (D8).** Ce que l'erreur du module déclare ; à défaut, `None` (« inconnu ») si l'étape a facturé (un appel distant a eu lieu), `()` sinon.
- **`produced_in` / `reread` affichés (« publié veut dire affiché »).** La section d'exécution du rapport (FR/EN) dit, par étape relue, le run et la répétition qui l'ont produite.
- **Fichiers de contrôle du cache (D7, D9).** `cache.json` est écrit selon P14 et seul témoin du format ; aucun autre fichier ne sert à reconnaître un format. Les fichiers temporaires d'une écriture interrompue sont retirés à l'ouverture du cache (jamais référencés).
- **`DocumentUsage.steps` obligatoire (D10)**, sans branche de repli « ligne sans étapes ».
- La clé contient la partie déclarée complète de l'étape (`id`, `kind`, `inputs_from`, `output_types`) : assumé.

**Réponses du 29/11 aux tests rouges de la contre-expertise de la tranche 2.**
- **Temporaire mort ou vivant (D7 × D9).** Un fichier temporaire est nommé `.<nom>.<hôte>.<pid>.<aléa>.tmp`. À l'ouverture, il est retiré seulement s'il est **mort** : même hôte et processus `pid` absent (vérifiable sous POSIX) ; sinon (autre hôte, ou plateforme où la vivacité ne se vérifie pas) seulement s'il a plus de 24 heures. Jamais un temporaire d'écrivain vivant.
- **SIGINT (D6).** Le gestionnaire est posé par la CLI et le serveur, qui déclenchent le `RunControl` ; `run()` ne pose aucun gestionnaire de signal.
- **Modèle servi en échec (D8).** `AdapterStepError.served_models: tuple[str, ...] | None` porte ce que le module sait ; sans déclaration, la règle facturé → `None`, sinon `()`.
- **Correcteur (D4) :** si et seulement si l'étape déclare `CORRECTED_TEXT` ou `DECISIONS`.
- **Dossier sans marqueur (option 3 × D7).** `cache.json` est écrit **en premier**, avant tout autre fichier. Un dossier **vide**, ou ne contenant que des temporaires Cinoc, s'ouvre comme un cache neuf ; un dossier **non vide sans `cache.json`** (cache de format 3, archive historique, dossier étranger) est **refusé** par une erreur typée qui nomme le marqueur absent sans prétendre reconnaître un format, et rien n'y est écrit.

**Clôture de la tranche 2 (29/11, seconde passe : « validable »).** Quatre défauts non bloquants, corrigés avant la tranche 3.
- **Refus avant de payer (F8).** La validation préalable (couche `app`, `--check` compris) confronte les types déclarés de chaque étape aux types que ses réglages font produire (`OUTPUTS_BY_SETTING`, statique) : une incohérence est refusée avant tout appel. « Produit ⊆ déclaré » reste vérifié à l'exécution pour le reste.
- **Intégrité indépendante du cache.** L'exécuteur vérifie l'empreinte déclarée de chaque artefact contre ses octets, avec ou sans cache : la même spec donne la même issue.
- **Type déclaré absent d'une réponse (révise « demandée et absente : partial »).** Quand un réglage demande un type que la réponse ne contient pas, l'étape n'est pas `partial` : le record porte l'issue `output_missing` **pour ce type** ; les vues qui lisent ce type ont la disponibilité `output_missing`, les autres vues de l'étape restent disponibles et valides. Un texte complet ne sort pas du conditionnel parce qu'une mise en page manque.
- **Motif des temporaires.** `.<nom>.<hôte>.<pid>.<32 hex>.tmp`, hôte non vide : un fichier d'utilisateur ne se confond pas avec un temporaire Cinoc.
- **Forme (réponses du 29/11).** Le `StepRecord` porte `missing_outputs: tuple[ArtifactType, ...]` (trié) : les types déclarés que la réponse n'a pas contenus ; son issue reste `ok` (l'étape est allée au bout) et `step_issues` ne change pas. La vérification F8 vit dans la chaîne de validation préalable d'`app` que `--check` et `run` appellent (à côté de `check_spec_settings`).
- Reste de D10 : la branche de repli de `scoring.py` (ligne sans étapes) est retirée.

### 2.3 K4 : identité calculée ; cache et archive séparés (points 7 et 9 ; R9, R10, P11-P13, P15)

#### a. Intégrité, pas authenticité

BagIt vérifie l'intégrité ; il ne garantit ni l'immuabilité ni l'authenticité. Conséquences :
- Cinoc n'écrit jamais dans une archive scellée et la vérifie à chaque lecture ;
- l'authenticité tient à l'empreinte du `tagmanifest`, publiée hors de l'archive et comparée quand elle est fournie ;
- la signature est hors 1.0 (O9).

#### b. Mutualisation (P13)

| Mécanisme | Risque | Règle |
|---|---|---|
| Lien dur | une écriture en place altère toutes les copies ; impossible entre systèmes de fichiers ; invisible pour un test de lien symbolique (`st_nlink = 2`) ; le mode 0444 n'arrête pas root | seulement sur option ; sinon, `st_nlink > 1` est refusé comme un lien |
| Reflink (copie-sur-écriture) | dépend du système de fichiers | par défaut quand il est disponible |
| Copie | place | repli |
| Tous | un blob altéré touche chaque archive qui le partage | re-hachage à chaque lecture d'une archive scellée |

#### c. Identité d'exécution : définition et environnement (R9, R10, P10, P11, P15)

```
StepDefinition (portable) :
  brique, version déclarée, réglages ENVOYÉS, modèle demandé, served_model | inconnu,
  sha256 des SOURCES SUR DISQUE (N5) : tous les .py du paquet déclaré par la brique et de sa fermeture d'imports STATIQUE
    (graphe AST des `import`, résolu sans import par les chercheurs de sys.meta_path, composant par composant ;
    un paquet qui modifie son __path__ à l'exécution est étiqueté `resolution_statique`), limitée à sa distribution (pour une brique first-party :
    les paquets cinoc atteints), chemins relatifs triés ; INDÉPENDANT de ce que le processus a chargé,
  sha256 des fichiers de poids chargés (P15),
  {distribution tierce chargée : version},
  {binaire : sortie complète de --version}
StepEnvironment (dépend de la plateforme) — instantané du PROCESSUS à la fin de l'étape (R9) :
  sha256 de chaque fichier de module hors stdlib présent dans sys.modules (.py, .so, .pyd) ;
  sha256 de chaque bibliothèque partagée mappée (/proc/self/maps sous Linux ; ailleurs « partiel », écrit) ;
  pour chaque binaire lancé : sha256 de l'exécutable et des bibliothèques qu'il charge (ld.so --list / otool -L) (R10) ;
  plateforme, implémentation et version de l'interpréteur
```

- L'instantané est une **sur-approximation** : il contient aussi ce que d'autres étapes ont chargé. Il ne dépend donc ni de l'ordre des étapes ni de l'ordre des documents. Il est mémoïsé par run.
- **Pourquoi deux mécanismes (N5).** Ce qui est **chargé** dépend de l'histoire du processus : trois processus qui calculent le même CER chargent 68 ou 69 modules (`r2_p11_definition_chargee.py`). Le chargé ne sert donc qu'à l'**environnement**, qui valide le cache. La **définition**, qui identifie le protocole et la brique, ne hache que les sources sur disque de la fermeture statique.
  - Coût assumé : toute modification d'un `.py` de cette fermeture change la définition, donc invalide le cache des briques concernées.
  - Un import dynamique (`importlib.import_module(nom_calculé)`) échappe à la fermeture statique. La brique qui en fait doit déclarer ces modules ; à défaut, la vérification (A, I1) échoue.
- Il sert à **valider** le cache (§ 2.2) et à **qualifier** une reproduction. Il ne fait jamais partie de l'identité de définition.
- Les bibliothèques ouvertes par `dlopen` dans un sous-processus échappent à `ld.so --list` : la limite est écrite (O4).

#### d. Protocole, corpus, observation (R9, P11, P12)

```
ProtocolDefinition (portable) = H(spec de vue, définition de chaque métrique (famille, finalisation, règle canonique P1, version de définition),
                                  contenu du profil de normalisation, unicodedata.unidata_version,
                                  sha256 de TOUS les .py SUR DISQUE de cinoc.domain, cinoc.formats et cinoc.evaluation
                                  (fermeture statique d'evaluation) et des profils de normalisation, chemins relatifs triés (N5))
ProtocolEnvironment = extensions compilées chargées (rapidfuzz, numpy, scipy…), leurs versions, plateforme
CorpusIdentity      = H(liste triée de (id, sha256 image, {type: sha256 VT}))          # séparée (P12)
ObservationId       = H(sha256 de la sortie notée, sha256 de la VT DE CE document, ProtocolDefinition)
```

| Opération | Exécute | Résultat exigé | Coûts publiés |
|---|---|---|---|
| Relecture des observations | rien | octets identiques, hors horodatages | historiques, attribués à leur run |
| Reproduction sous **définition** identique | évaluation (et moteurs en rejeu) | mêmes statistiques et scalaires (arithmétique exacte, P1 canonique), **quel que soit l'environnement** ; un environnement différent est publié comme qualification. Les sorties inférentielles qui reposent sur des tirages ne sont reproductibles que sous **environnement et protocole identiques** (B8) : `ProtocolDefinition` identique et environnement complet identique (plateforme, interpréteur, toutes les bibliothèques chargées), et pas seulement NumPy et SciPy | coûts du rejeu séparés |
| Réévaluation sous nouvelle définition | évaluation | nouvelles identités, filiation vers l'archive, jamais sous l'identité d'origine | aucun coût moteur |

#### e. Archive (P13)

```
Archive = sac BagIt dont TOUT le contenu est sous data/ (objects/<sha>, ground_truth/<sha>, spec.json, run_result.json, observations) ;
lecture = bagit.Bag.validate() + refus de tout fichier hors des manifestes et des fichiers de tags standard
          + refus des liens (symboliques, ou st_nlink > 1 hors option) + refus de fetch.txt + empreinte racine comparée à l'ancre
read_verified(artifact) ; BlobStore (reflink > copie ; lien dur sur option) ; Cache = BlobStore + index mutable {lookup_key: StepRecord}
GroundTruthRef.content_sha256, DocumentRef.image_sha256, RunManifest.corpus (CorpusSpec avec empreintes)
```

| | |
|---|---|
| **Supprime** | `_rebased`, `_store_image`, `binaries.json`, rôle d'archive du `ResumeStore`, téléchargement hors ligne, clé lisant l'image du corpus, `RECORD` comme preuve |
| **Couche** | empreintes en `domain` (1) ; `StepDefinition`/`StepEnvironment` en `pipeline` (4) ; `ProtocolDefinition` en `evaluation` (3) ; `BlobStore` et archive en `app` (6), avec `bagit` (décidé) |
| **Ne fait pas** | Pas d'OCFL, pas de signature en 1.0, pas de RO-Crate, pas de `fetch.txt` |

**Précisions de la tranche 3 (29/11, réponses aux tests rouges).**
- **Archive (verbes).** `Archive.seal(cache=, spec=, result=, destination=, sharing="auto"|"lien_dur") -> Archive` ; `Archive.open(path, anchor=None, allow_links=False)` ; `.run_result`, `.root_fingerprint`, `.rescore(registry=, spec=None)`, `.reproduce(registry=)` ; `read_verified(artifact) -> bytes`, qui re-hache et lève une `CinocError` sur écart. Les erreurs de `bagit` (`BagError`, `BagValidationError`) sont traduites en `CinocError`.
- **Identité publiée.** `RunManifest.protocol`, `.protocol_environment`, `.corpus_identity`, `.corpus` (`CorpusSpec` avec empreintes) ; `MetricScore.observation_id` par observation (document × métrique) ; une réévaluation porte `RunManifest.derived_from` = empreinte racine de l'archive source.
- **Empreinte racine.** Rendue par `seal`, égale au SHA-256 du `tagmanifest`, jamais écrite dans le sac ; publiée hors de l'archive : sortie de `cinoc archive seal` et fichier voisin `<archive>.anchor`. Une campagne de référence la cite dans sa provenance.
- **Capacité CLI.** Un seul groupe de commandes, `cinoc archive seal|verify|rescore|reproduce`, qui appelle la capacité de couche `app` ; aucune route web (une archive est un objet de fichiers, pas une page) : la garde de parité ne demande rien de plus.
- **Instantané d'environnement.** Celui d'un record est pris à la fin de son étape : c'est un sur-ensemble de ce que l'étape a chargé. La validation vérifie, par nom, **chaque** entrée enregistrée ; l'ensemble enregistré peut donc dépendre de l'ordre sans changer le verdict. L'indépendance à l'ordre vaut pour l'environnement **du run** (union, publiée dans le manifeste, mémoïsée : chaque fichier haché une fois par run).
- **Fermeture de la brique.** Le paquet de premier niveau du module de la brique ; seuls comptent les `.py` **atteints** par le graphe des imports depuis ce module, dans sa distribution ; un `.py` du paquet que personne n'importe n'y entre pas.
- **Poids.** Un module déclare ses fichiers de poids par `weight_paths(settings) -> tuple[Path, ...]` (facultatif, statique : chemins dérivés des réglages effectifs) ; absent, la définition dit « poids non déclarés ». Le socle le fournit (Tesseract, Kraken…).
- **Binaires.** Un module déclare des **noms** (`system_binaries()`) ; Cinoc résout par `shutil.which`, lance lui-même `--version` et garde la sortie complète, hache l'exécutable et ses bibliothèques.
- **`RECORD`.** Aucun contenu n'est jamais prouvé par `RECORD` : l'intégrité vient du hachage sur disque. `dependencies_lock` (versions) reste une déclaration, pas une preuve.
- **Validation sémantique d'une archive.** Chaque scalaire par document se recalcule exactement depuis sa statistique, et chaque agrégat publié depuis les observations (arithmétique exacte, puis la conversion flottante unique) : **égalité stricte**, aucune tolérance.
- **Dépendance `bagit` (révisée par le mainteneur le 29/11).** Une API commune ne résout pas un conflit de distributions qui fournissent le même module. `bagit` est une dépendance de Cinoc ; dinglehopper et OCR-D (qui tirent `ocrd-fork-bagit`) sont **isolés dans l'environnement des oracles**, un venv séparé, et invoqués **par sous-processus** depuis les tests d'oracle. Ce qui est vérifié : la stabilité de l'installation (aucune distribution ne réécrit le module d'une autre ; `pip check` propre dans chaque environnement), pas seulement la compatibilité des appels.

**Arbitrages du mainteneur du 29/11 sur la tranche 3.**
- **Coût de l'identité calculée.** L'ambition reste entière ; on mesure **séparément** le coût initial (fermetures, sources, binaires, bibliothèques, poids), le coût **marginal par document** et le coût de la **validation du cache**. Rien n'est re-haché à chaque page sans nécessité. La mémoïsation n'affaiblit jamais silencieusement l'intégrité : toute empreinte mémoïsée a une portée écrite (par run, par processus), et un fichier modifié pendant la portée est détecté (contrôle de taille, `mtime_ns` et inode au moins en fin de run, re-hachage s'ils changent) ou la limite est publiée.
- **Quatre opérations distinctes.** *Relecture* : octets identiques. *Reproduction métrologique* : sous le **même protocole**, égalité **stricte** des statistiques suffisantes et des agrégats métrologiques recalculés depuis les sorties archivées. *Réévaluation* : nouveau protocole, nouvelles identités, filiation. *Réexécution des moteurs* : nouvelles sorties ; aucune identité n'est promise pour un moteur stochastique (LLM, échantillonnage), seulement pour un moteur déterministe sous définition et environnement identiques.
- **Coûts.** Les coûts historiques de production des observations réutilisées et les coûts réellement engagés pendant le nouveau run sont deux grandeurs publiées séparément, jamais additionnées.
- **Intégrité ≠ authenticité.** Le fichier voisin `<archive>.anchor` est une commodité : altérable avec l'archive, il n'est **pas** un ancrage de confiance indépendant. `verify` sans ancre fournie par l'utilisateur conclut « intégrité seulement » ; l'authenticité exige une ancre transmise par un canal indépendant (citée dans un commit, une provenance publiée, ou gardée par l'utilisateur), comparée seulement quand elle est fournie. Le rapport et la CLI le disent.
- **Réponses du 29/11 aux tests des arbitrages.** (1) La réexécution des moteurs est `Archive.rerun(registry=)` ; `reproduce` est la reproduction métrologique (aucun moteur appelé). (2) `open`/`verify` rendent un verdict dont le champ `authenticity` vaut `"confirmed"` ou `"not_checked"` ; un écart à l'ancre lève une `CinocError`. (3) La CLI d'archive suit la langue des autres messages CLI : « intégrité seulement », « authenticité confirmée » ; son aide nomme les quatre opérations par leur nom : relecture, reproduction métrologique, réévaluation, réexécution. (4) Le fichier voisin `<archive>.anchor` passé en `--anchor` n'est pas un canal indépendant : verdict « intégrité seulement », avec un message qui le dit. (5) Un fichier mémoïsé modifié pendant le run est publié dans `RunManifest.modified_during_run` (chemins) ; le cache se répare de lui-même au run suivant (la définition recalculée ne valide plus le record). (6) L'environnement des oracles est défini par `tests/oracles/requirements.txt` et le job `oracle` de la CI. (7) Les coûts historiques sont publiés **par run d'origine** (§ 2.3 d : « attribués à leur run ») ; le coût engagé d'un run qui ne fait que relire est nul.
- **Archives historiques E3 et E4 (rappel de l'option 3).** Leurs états partiels n'étaient pas enregistrés (replis de Dresden E3 : 129 lignes sur 132 ; BNL E3+E4 : 110 sur 218) : leurs qualités conditionnelles v5, v6 et v7 restent **non conformes et non citables**, ce que leurs `PROVENANCE.md` disent. Avant la relance de S30 sous le code final, la cause de ces replis (« producer_output … contains a line separator ») est diagnostiquée par rejeu déterministe sur les entrées archivées : un défaut de l'adaptateur se corrige avant la relance, une limite de la bibliothèque s'écrit ; la relance ne doit pas reproduire un repli massif dû à un défaut connu. **Diagnostic établi le 29/11** (rejeu déterministe, `scratchpad/diag-replis/`) : défaut de **Cinoc**, dans le fan-out et non dans l'adaptateur — avant D-311, une région reconnue en texte seul devenait une `Line` unique portant les `\n` du bloc ; saknussemm refuse par règle documentée toute ligne contenant un séparateur (invariant ALTO/PAGE « un `CONTENT` est mono-ligne »), et la validation par lot entraîne les lignes voisines (Dresden : 91 lignes multi-lignes, 38 victimes collatérales). Le correctif (D-311, `FANOUT_VERSION = "2"`) est dans le commit gelé `aba0fe7` de la branche `claude/gele-s31l-local`, **pas encore dans la refonte** (correction du 30/11 : le diagnostic avait rejoué une copie qui le contenait) : avec lui, au rejeu, 0 repli sur Dresden (354 lignes) et BNL (1 056), comptes identiques à ceux de la campagne réelle S31L. **Intégration des commits gelés (mainteneur, 30/11)** : leurs correctifs utiles entrent dans la refonte, portés sur le code actuel avec leurs tests — `aba0fe7` (fan-out ligne par ligne), `50cad9f` (délai d'un appel Ollama de saknussemm réglable dans la spec : réglage **opérationnel**, hors de la définition et de la clé), `58fd37f` (specs locales S31L), et `ee33f0a` (archivage de chaque unité dès sa fin) examiné contre la durabilité par étape de la tranche 2 : ce qu'il garantit encore et qui manquerait est porté, le reste est déclaré couvert. Les écarts E3/E4 publiés de S30 mesurent donc ce défaut, pas la correction. Reste à surveiller : la branche `_greffer` du fan-out ne filtre pas les séparateurs d'une `LAYOUT` rendue par un reconnaisseur par région (aucune spec actuelle ; vu en tranche 4).

**Après l'implémentation de la tranche 3 (29/11).**
- **Champ mort.** `RunManifest.artifacts_dir` est retiré (le cache n'est plus l'archive) ; les tests qui le lisent vérifient son absence.
- **`modified_during_run` portable** : il publie le **nom de module** (ou de distribution, de binaire, de fichier de poids relatif à sa racine déclarée) et les deux empreintes, jamais un chemin absolu.
- **Économie : par run, jamais additionnée.** L'analyse `economics` publie deux grandeurs : le coût **engagé pendant ce run**, et le coût **historique de production** des observations réutilisées, attribué à son run d'origine ; une campagne qui veut un total compte chaque run d'origine une fois. Aucun préfixe ne somme les deux.
- **Environnement dédupliqué.** L'environnement d'un record est un blob adressé par contenu, référencé par son SHA-256 ; un même environnement n'est stocké qu'une fois par cache. La validation lit ce blob.
- **Imports dynamiques déclarés.** Un module qui importe dynamiquement déclare ces modules par l'attribut facultatif `dynamic_modules: tuple[str, ...]`, racines supplémentaires de sa fermeture.
- **Résolution.** Un module déjà chargé dans le processus courant est comparé par le fichier **chargé** (c'est lui qui s'exécute) ; un module non chargé est résolu par nom (chercheurs de `sys.meta_path`). Jamais par le chemin enregistré.
- **Format du cache.** `CACHE_FORMAT` passe à 5 : un cache de la tranche 2 est refusé par le marqueur, pas par une erreur de validation silencieuse.
- **`rescore`, `reproduce` sans module.** Ni la relecture ni la reproduction métrologique ne construisent un module de moteur (ils lisent les records et la spec archivée) ; seule `rerun` les construit.
- **Identité indépendante du cache.** La définition calculée (sources, poids, binaires) est calculée avec ou sans cache : l'identité publiée d'un run ne dépend pas de la présence d'un cache.
- **Analyses de coût sur un run qui relit (29/11).** Le débit (`pages_per_hour`) porte sur les seules unités que le run a exécutées entièrement. Les analyses qui comparent des coûts entre pipelines (Pareto, coût marginal) ne lisent jamais le coût engagé d'un run qui a relu des étapes : elles exigent le coût de production de chaque unité, qu'un run partiellement relu répartit sur plusieurs runs ; sur un tel run, elles sont publiées « non calculé : coûts répartis sur plusieurs runs », avec le renvoi aux coûts par run d'origine. Un pipeline ne paraît jamais gratuit parce qu'il a été relu.
- **Signatures.** `Archive.rescore(spec=None)` et `Archive.reproduce()` ne prennent pas de registre (ils ne construisent aucun module) ; seule `rerun(registry=)` en prend. Un `rescore` de **cache** (`--offline`) construit encore ses modules sans les exécuter (la clé dérive de leurs réglages effectifs) : limite écrite.
- **Campagnes historiques.** Les `RunResult` v5 à v7 de `campaigns/` ne se chargent plus avec le code de la refonte (schéma et champs retirés) : ce sont des artefacts historiques (option 3), lisibles comme JSON, et leurs `PROVENANCE.md` le disent.

**Après la contre-expertise de la tranche 3 (29/11, première passe : non validable).**
- **Octets relus, octets notés (D1, D1b).** Tout artefact relu d'un cache passe par `read_verified` (re-haché à chaque lecture) ; une VT relue en `rescore` est hachée depuis ses octets. Un écart est refusé (`CinocError`). `ObservationId` et `CorpusIdentity` sont calculés sur les octets **notés**, jamais sur une empreinte déclarée ; l'empreinte déclarée ne sert qu'à **retrouver** un record.
- **Scellement cohérent (D2).** `seal` recalcule l'`ObservationId` de chaque score depuis l'artefact du record qu'il archive et refuse tout écart : une archive contient ce qui a été noté.
- **Résolution conclusive (D3).** La résolution par nom conclut toujours, espaces de noms imbriqués compris (parent non importé) ; un échec de résolution est un verdict typé (« non résolu »), jamais une exception non typée.
- **Bibliothèque standard par emplacement (D4, Q3).** Un module est « stdlib » si son fichier résolu est sous les répertoires de la bibliothèque standard de l'interpréteur (`sysconfig` `stdlib`/`platstdlib`) ; un homonyme placé ailleurs n'en est pas un et interdit la réutilisation.
- **Erreurs typées (D5).** Toute erreur de lecture d'une archive est une `CinocError`, fichiers de tags compris.
- **Relecture à l'octet (D6).** `data/run_result.json` est archivé tel que le run l'a écrit, sans re-sérialisation.
- **Jamais exécuter ce qu'on identifie (D7).** L'instantané d'environnement ne déclenche aucun chargement paresseux.
- **Modules locaux (D8).** Un module atteint qui n'appartient à aucune distribution installée (module local, hors du paquet de la brique) entre dans la définition par ses sources ; seuls les modules d'une distribution tierce sont résumés par `{distribution : version}`.
- **Environnement du run (D9, révise « publiée dans le manifeste »).** L'union est un blob du cache et de l'archive ; le manifeste en publie l'empreinte (`environment_sha256`), pas le contenu.
- **`ProtocolEnvironment` déterministe (Q4, révise « extensions compilées chargées »).** Il liste les extensions compilées de la **fermeture du protocole**, résolues par nom, avec leurs versions et la plateforme ; il ne dépend pas de ce que le processus a chargé, et deux runs de la même spec publient le même JSON hors horodatages.
- **Mêmes sources = mêmes octets (Q2).** `.gitattributes` impose `eol=lf` aux sources Python et aux profils : un checkout Windows donne les mêmes octets, donc la même `ProtocolDefinition`.
- **Le rapport le dit (Q1).** La méthodologie du rapport HTML (FR/EN) affiche l'identité du protocole et du corpus (empreintes abrégées), `derived_from`, `modified_during_run`, et, pour un résultat relu d'une archive, le verdict d'intégrité ou d'authenticité.
- **Réponses du 29/11 aux tests rouges de la contre-expertise.** (Q1) Un résultat produit depuis une archive (`rescore`, `reproduce`) porte `RunManifest.archive_verdict` ∈ {`"integrity_only"`, `"authenticated"`} à côté de `derived_from` ; la méthodologie l'affiche ; empreintes abrégées à 12 hexadécimaux. (D6) L'archive garde, octet pour octet, la sérialisation que produit `dump_run_result` (la forme sur disque d'un run) ; la relecture rend ces octets. (D5) Sans ancre, la mise en forme du `tagmanifest` n'est pas authentifiée (seules les empreintes qu'il liste sont vérifiées) : limite écrite, conforme à « intégrité seulement ».
- **Mineurs (D11, D13).** `DistributionIndex` n'existe qu'une fois (en `evaluation`, importé par `pipeline`) ; le commentaire de `test_layer_dependencies` nomme les deux modules qui importent `bagit` ; le rapport écrit « unités relues du cache » ; le crochet `identity_facts` est documenté dans `docs/PLUGINS.md` comme point du contrat de module ; un binaire identique résolu ailleurs dans le `PATH` est réexécuté (prudence, limite écrite).

**Après la seconde passe de la tranche 3 (30/11 ; un bloquant, D2-bis).**
- **Archive cohérente sur toute la chaîne (D2-bis).** Chaque `StepLine` publie `record_sha256`, l'empreinte canonique du record de l'étape que le run a produit ou relu ; `seal` vérifie, pour **chaque** étape de chaque unité (notée ou non), que le record archivé a cette empreinte, et refuse tout écart. Un `RunResult` auquel il manque ce qu'il faut pour cette vérification (protocole, ligne d'étape, vue) est **refusé**, jamais sauté.
- **Forme canonique de `record_sha256` (réponse du 30/11).** SHA-256 du JSON canonique (clés triées, sans espaces, UTF-8) du **contenu** du record : `step_id`, `lookup_key`, définition (déclarée et calculée), issue, motif, `step_issues`, `missing_outputs`, `line_outcomes`, `served_models`, consommation hors durées, et les artefacts réduits à leurs couples (type, `content_hash`) triés. En sont exclus les champs de **qualification** : durées, horodatages, référence d'environnement et `produced_in`. Deux runs déterministes produisent donc le même `record_sha256` ; deux sorties différentes sous la même clé, deux empreintes différentes. Les artefacts y sont la liste triée des paires `[type, content_hash]` sous la clé `artifacts` ; le `message` (texte libre, caviardé) n'y entre pas.
- **Clôture de la tranche 3 (30/11, troisième passe : « validable »).** Deux mineurs. (V5) `seal` compare aussi `produced_in` de chaque record archivé à celui que la ligne d'étape du résultat publie, et refuse un écart (« cache réécrit par un autre run : scellez depuis le cache de ce run ») : une archive attribue la production et les coûts historiques au run qu'elle contient. `produced_in` reste hors de `record_sha256` (déterminisme A1). (`_IMPORTS`) Le cache de l'analyse AST du protocole a la même clé que les autres empreintes, `ctime` compris.
- **Déterminisme du JSON (A1, précise Q4).** Deux runs de la même spec publient le même JSON hors horodatages, **durées mesurées** **et `environment_sha256`** : l'environnement du processus est une qualification, comme l'horodatage, pas une identité.
- **Limites écrites (docs/PLUGINS.md et guide).** Un import dynamique **non déclaré** d'un nom de la bibliothèque standard échappe à la détection d'un homonyme apparu après le record (§ 2.3 c : la brique doit déclarer ses imports dynamiques) ; un binaire identique résolu ailleurs dans le `PATH` est réexécuté ; un interpréteur installé sous un chemin contenant `site-packages` voit sa bibliothèque standard traitée comme locale (prudence, coût).
- **Coût fixe.** L'analyse AST de la fermeture du protocole est mémoïsée par processus (clé : chemin, taille, `mtime_ns`, inode), comme les autres empreintes.
- Un blob altéré dans le cache fait échouer la reprise (refus typé), conformément à « un écart est refusé » : l'utilisateur purge le cache ou relance en `fresh`.

### 2.4 K5 : appariement unique, régions et empans (point 8 ; R3, R8, R11, P16-P20)

#### a. Objectif (R11, N6, P16, P17)

Un seul appariement sert les boîtes de régions et les empans NER (P20, R8). L'admissibilité est en arithmétique exacte (P17) : 2·\|∩\| ≥ \|∪\| (ou > selon O2), en entiers dans un repère commun, en `Fraction` si les dimensions des pages diffèrent. Le calcul se fait page par page.

**Étape 1 : paires héritées, fixées (C4).** Sous filiation vérifiée, chaque paire héritée est **fixée avant toute optimisation**. Elle ne participe ni au critère du nombre de paires ni aux suivants. Quatre conditions, toutes requises :
- la chaîne de `StepRecord` de l'hypothèse a consommé l'artefact de la VT (même `content_hash`) ;
- chaque étape de la chaîne est déclarée `preserves_region_ids` ;
- même id, même page ;
- **géométrie de l'hypothèse identique** à celle de la VT de même id : boîte et polygone égaux en entiers (N6).

Raison : une filiation démontrée par les empreintes, avec une géométrie inchangée, est une preuve de correspondance (arbitrage 6). Elle prime donc sur une coïncidence géométrique, qui peut l'emporter au critère du nombre de paires quand des régions de la VT se recouvrent (`r3_n6_heritage_hors_optimum.py` (b) : `region_cer` vaut 0,76 avec la paire gardée, 0,84 avec l'optimum). Un échange d'ids change la géométrie, donc ne crée aucune paire héritée (`r2_r11_filiation_permutee.py` : `region_cer` 0). Une transformation géométrique déclarée est hors 1.0 (O13).

**Étape 2 : le reste.** Sur les régions non héritées, l'appariement bijectif maximise, dans l'ordre lexicographique :
1. le nombre de paires admissibles ;
2. Σ IoU ;
3. − Σ distance d'édition des textes appariés, quand il y a du texte (P16) : la somme des distances est **minimisée** ;
4. l'ordre géométrique canonique (page, y0, x0, y1, x1).

Aucun identifiant n'intervient à l'étape 2. Sans filiation, l'appariement entier est l'optimum de l'énumération exhaustive (M8).

**Calcul exact (P17), par composante connexe** du graphe d'admissibilité d'une page :
- un poids **entier** par composante, où chaque critère est multiplié par une borne strictement supérieure au maximum de tous les suivants ;
- l'IoU est ramenée au dénominateur commun des seules unions des paires **admissibles** de la composante ;
- l'affectation hongroise se fait en entiers Python.

Le coût mesuré par la revue (ppcm de 63 334 bits à n = 100, `r2_p17_poids_entier_cout.py`) vient du ppcm pris sur toutes les unions de la page. Par composante, il est borné par la taille de la composante. `linear_sum_assignment` (flottants) reste l'oracle sur les instances sans ex æquo, avec l'énumération exhaustive sur les petites.

**Héritage.** Sous filiation, `region_detection` (et les fusions et scissions) sont `not_applicable` (`regions_inherited`). `line_identity_*` ne s'appliquent que sous filiation vérifiée des lignes : même règle, géométrie de ligne identique (P19).

#### b. Ordre partiel et linéarisation (R3, N7)

`LayoutPage.reading_order: tuple[str | OrderGroup, ...]`, avec `OrderGroup(ordered: bool, members)`. C'est un changement de domain (couche 1), mappé depuis les `OrderedGroup`/`UnorderedGroup` de PAGE (ALTO n'a que des groupes ordonnés). La référence ordonne (a, b) seulement à travers un groupe ordonné : c'est ce que mesure le τ.

**Linéarisation pour la vue texte (N7).** Les membres d'un groupe non ordonné sont rangés dans un **ordre géométrique canonique** : (y0, x0) de la boîte englobante du membre, puis id. Jamais dans l'ordre de déclaration XML. Un membre sans géométrie est rangé après les autres, par id, et l'observation porte l'étiquette `order_by_id`.

Invariant : permuter les déclarations d'un groupe non ordonné ne change ni la projection ni le CER (`r2_r3_groupe_non_ordonne_cer.py` : 0,919 contre 0,0 aujourd'hui, identiques après correction). La fiche de la vue texte publie que cette vue impose un ordre là où la VT n'en impose pas. La métrique insensible à l'ordre des lignes est `fca`. L'appariement des membres avant concaténation est l'option ouverte O14.

#### c. Fusions et scissions (P18)

Ce sont des relations distinctes de la bijection, calculées sur les matrices IoGT et IoDT avec le seuil θ_m. Elles sont publiées comme comptes et ne modifient pas tp/fp/fn. Une région de VT qui en recouvre une autre rend ses relations `not_applicable` (`ref_overlap`), et ce nombre est publié. La justification par Kirillov et al. est retirée.

| | |
|---|---|
| **Autres** | `formats.layout_text` est l'unique projection. Le fan-out refuse un layout multipage à image unique (décidé). La calibration juge par alignement (si O3) |
| **Supprime** | `_greedy_pairs`, `_true_positives`, `correspondance` « id d'abord », `_ids_partages`, branche id de `_ordres`, `_identified_boxes`, `_region_texts` global, une projection, `_judge`, `align_entities` glouton, IoU relative flottante |
| **Couche** | appariement en `evaluation` (3) ; ordre partiel en `domain` (1) et parseurs en `formats` (2) ; `preserves_region_ids` déclaré dans le `Module` (4) |

#### d. Précisions (tranche 4, 30/11, avant l'implémentation)

Réponses aux douze questions du premier commit rouge (`c788049`), déduites du corps et des recommandations du § 6.2 (O1, O2, O3, O6, O12, O13, O14 rendues ici).

- **Filiation, canal et empreinte (condition 1).** Fait foi l'empreinte des **octets** du fichier de VT du document, celle de l'`ObservationId` (`GroundTruthRef.content_sha256`). La condition 1 est satisfaite si une étape de la chaîne d'ancêtres du layout noté (les `StepRecord` du document, remontés par les artefacts consommés) a consommé ces octets, comme artefact ou comme `unit_inputs` dans sa `lookup_key`. `alto_source` lit la VT sans en changer la géométrie : il déclare `preserves_region_ids`. Les tests ne supposent aucun champ de `DocContext` ; l'implémentation porte le fait de filiation de la chaîne (conditions 1 et 2, lu sur les `StepRecord`) jusqu'à la notation par un booléen (`StepLine.layout_inherited` → `DocContext.inherited`), puisque deux mises en page identiques se notent différemment selon leur filiation.
- **`regions_inherited` est au niveau de la chaîne.** Dès que les conditions 1 et 2 tiennent, `region_detection`, `region_merge_rate`, `region_split_rate` et `region_ref_overlap` sont `not_applicable` (`regions_inherited`), même si aucune paire ne satisfait les conditions 3 et 4 : les régions de l'hypothèse viennent de la VT, et les mesurer contre elle ne mesure aucune segmentation. `region_cer` reste applicable (paires héritées fixées, puis l'optimum sur le reste). `regions_inherited` est une valeur de l'axe 1 (`Applicability`).
- **Surface de publication des relations (P18).** Cinq métriques de famille `proportion` (dénominateur de référence), dans la vue de structure (trois à l'origine ; les fusions et scissions admissibles, comptées à part par **D-337**) :
  - `region_ref_overlap` : k = régions feuilles de VT qui recouvrent une autre région feuille de VT de la même page pour la moitié au moins de la plus petite des deux (`2·|a ∩ b| ≥ min(|a|, |b|)`, en entiers ; **amendé par D-336**, le 06/12 : la règle d'origine, aire d'intersection > 0, écartait des fusions et scissions 32 % des zones d'une VT de presse tracée à la main, voisines qui se touchent de quelques pixels — le nouveau seuil est le plus faible chevauchement qui puisse, à lui seul, faire compter une segmentation identique à la VT comme une fusion ou une scission) ; n = régions feuilles de VT ; les séparateurs (`SeparatorRegion` PAGE, `GraphicalElement` ALTO) ne sont des unités d'appariement d'aucun côté (D-336) ;
  - `region_merge_rate` : k = régions de VT non `ref_overlap` couvertes par une région d'hypothèse qui couvre au moins deux telles régions, avec 2·\|g ∩ d\| ≥ \|g\| (IoGT ≥ θ_m = 1/2, inclusif, exact), **hors fusions admissibles** ; n = régions de VT non `ref_overlap` ;
  - `region_split_rate` : k = régions de VT non `ref_overlap` couvertes par au moins deux régions d'hypothèse avec 2·\|g ∩ d\| ≥ \|d\| (IoDT ≥ θ_m), **hors scissions admissibles** ; n = idem ;
  - `region_merge_allowable_rate`, `region_split_allowable_rate` (**D-337**, le 07/12) : k = les régions de VT non `ref_overlap` que **seules** des fusions admissibles couvrent / scindées admissiblement ; n = idem. Une fusion (une région d'hypothèse et les régions qu'elle couvre) est **admissible** s'il existe un ordre de ces régions où chacune **suit directement** la précédente dans un même groupe **ordonné** de l'ordre de lecture de la VT (la suite racine l'est ; les feuilles d'un id nommé dans l'ordre déclaré ; un groupe imbriqué rompt la suite ; un groupe non ordonné ou une région non nommée n'en forment aucune ; séparateurs et régions non localisées sautés) **et** lui est **empilée** : étendues horizontales communes sur la moitié au moins de la plus étroite (`2·recouvrement ≥ min(largeurs)`, en entiers). Une scission est admissible si les régions d'hypothèse qui la font sont empilées deux à deux (coupe horizontale ; l'ordre de l'hypothèse n'est pas lu). Motif : le cadre de PRImA (Clausner, Pletschacher, Antonacopoulos, ICDAR 2011), qui a jugé les VT d'Europeana Newspapers, tient pour admissibles les fusions de paragraphes voisins d'une même colonne, que l'OCR lit sans dommage ; compter toutes les fusions comme des erreurs comptait 82 % de fusions de paragraphes consécutifs d'un même article chez Docling, sur la presse BnF. Leurs poids par usage ne sont pas repris : deux comptes séparés. L'oracle énumératif cherche l'ordre par toutes les permutations.
  Elles ne touchent ni tp, ni fp, ni fn de `region_detection`.
- **`order_by_id`** : champ par document `qualifiers: tuple[Literal["order_by_id"], ...]` (trié, vide par défaut) du `MetricScore` de toute métrique d'une vue texte dont la projection, de la référence ou de l'hypothèse, a rangé un membre sans géométrie par id. Rien sur l'agrégat.
- **Séparateur de blocs (O12) : `\n`.** Une ligne par ligne, aucune ligne vide entre blocs. Les deux chemins existants convergent vers `formats.layout_text` ; le test qui épingle `\n\n` est inversé dans le commit du correctif.
- **Nom et signature** : `cinoc.formats.layout_text.layout_text(layout: CanonicalLayout) -> str`, le projecteur de vue et l'étape `projection` l'appellent.
- **`line_identity_*` sous filiation (P19).** Une ligne de VT et une ligne d'hypothèse de même id ne sont homologues que si leurs géométries sont identiques en entiers. Sinon, la ligne de VT est **perdue** (toute sa longueur au numérateur, comme en M4) et la ligne d'hypothèse est **insérée** (O1 : les lignes fantômes comptent leurs insertions). `line_identity_coverage` le dit.
- **Critère 3** : minimiser la somme des distances (coquille corrigée au § a).
- **O2 : inclusif**, 2·\|∩\| ≥ \|∪\| pour boîtes et empans, θ_m = 1/2. **O6** : boîtes (l'identité de géométrie de la condition 4 compare boîte et polygone ; l'IoU, les boîtes). **O13** : hors 1.0. **O14** : ordre canonique.
- **Forme du `reading_order`.** La suite racine est ordonnée. Un PAGE dont la racine est un `OrderedGroup` se mappe à plat ; un `UnorderedGroup` racine, en un seul `OrderGroup(ordered=False)`. Un membre de groupe qui est lui-même un groupe se range (N7) par le (y0, x0) de l'union des boîtes de ses régions, puis par le plus petit id de région qu'il contient ; sans géométrie, après les autres et `order_by_id`. Le `reading_order` d'une hypothèse peut porter des groupes : le τ ne compte que les paires que la **référence** ordonne, et lit la position des régions d'hypothèse dans la linéarisation N7 de l'hypothèse.
- **Régions imbriquées.** L'appariement (détection, `region_cer`, relations) porte sur les régions **feuilles** (`leaf_regions()`) : un seul ensemble pour toutes, conformément à l'appariement unique. Un bloc composé n'est pas une unité d'appariement en 1.0.
- **NER, critère 3.** Le texte d'un empan est sa forme lue aux offsets dans **son** texte (`_surface`) ; `Entity.text` reste informatif. L'IoU d'empan se calcule après reprojection des empans d'hypothèse en coordonnées de la référence (R14), en entiers. Labels comparés `casefold`, règle de Cinoc.
- **Calibration (O3) : alignement.** Les mots préparés des jetons, dans l'ordre des jetons, sont alignés aux mots préparés de la VT par l'alignement canonique de M1 au niveau du mot (DP lexicographique). Un jeton est juste si chacun de ses mots est aligné en égalité. Le multi-ensemble (`_judge`) est supprimé.
- **`_greffer` (fan-out).** Une ligne d'un sous-layout dont le texte contient un séparateur de ligne (`str.splitlines`) est scindée en une ligne par partie non blanche, ids `<id de ligne>.<k>`, sans géométrie ni mots (la géométrie par ligne est inconnue), et l'étape porte l'issue `line_split`. C'est la règle de la branche `RAW_TEXT` (D-311) : la vue texte est inchangée, la ligne reste une ligne pour les consommateurs dont le contrat est la ligne, et rien n'est caché.
- **IoU flottante** : gardée par le comportement (balayage des largeurs, grands entiers), pas par l'AST.
- **Second complément (après `d152057`).** Les suffixes de `line_split` commencent à 1 (comme la branche `RAW_TEXT`). `line_split` est une issue informative : rien n'est perdu, le record reste `ok` et l'axe 3 n'en dit rien. Une paire n'est admissible que si \|∩\| > 0 (en plus de 2·\|∩\| ≥ \|∪\|). Une région sans géométrie, ou d'aire nulle, n'est admissible à aucune paire : côté hypothèse, elle compte en fp et son texte en texte non apparié ; côté VT, en fn et son texte en texte perdu. Elle est hors des trois métriques de relations (ni dans k ni dans n). La reprojection R14 des empans n'est pas sous test en tranche 4.
- **Troisième complément (après l'implémentation).** Le **fan-out** conserve par construction les ids et la géométrie des régions de son layout d'entrée : une étape de fan-out est filiale si son entrée l'est, sans que le module de reconnaissance ait à déclarer `preserves_region_ids`. Une **VT distincte de l'entrée** de la correction structurée (OCR `p1.xml`, VT `p1.gt.xml`) n'établit aucune filiation : `line_identity_*` y sont `not_applicable`, même si la VT a été dérivée de l'OCR en gardant ses ids (M8 : un id n'est jamais une preuve sans filiation démontrée par les empreintes ; une dérivation déclarée de la VT est hors 1.0). Quand **aucune** région de VT d'une page n'est géolocalisable, les métriques de structure sont `not_applicable` (niveau absent) ; la règle « fn » vaut pour les régions isolées d'une page qui en a de géolocalisables. Une page sans dimensions entières n'a pas de repère : ses régions sont sans géométrie. Une paire héritée exige une géométrie non nulle. Dans l'ordre de lecture, les régions que l'ordre ne nomme pas viennent après celles qu'il nomme, dans l'ordre canonique N7. `reading_order_coverage` = régions de VT appariées / régions de VT.
- **Quatrième complément (après la contre-expertise de `dca07e9`).** Il remplace, là où ils divergent, le second et le troisième complément.
  - **Critère 4, défini.** clé(r) = (page, y0, x0, y1, x1, texte, rang de r dans la linéarisation N7 de son côté) — le rang, invariant par permutation des déclarations, rend la clé unique de chaque côté, si bien que τ et `reading_order_coverage`, qui lisent l'ordre, sont eux aussi invariants ; les paires admissibles sont rangées par (clé(g), clé(d)) croissantes ; parmi les optima des critères 1 à 3, on retient celui dont le vecteur indicateur, dans cet ordre, est lexicographiquement maximal (la première paire possible est prise). Les poids de départage se calculent sur les **rangs canoniques** des clés, jamais sur l'indice de déclaration ; deux régions de même clé ont le même rang et sont interchangeables (aucune métrique ne les distingue). M8 « invariant par permutation » vaut donc pour le résultat de toutes les métriques.
  - **Texte absent = `""`** partout : au critère 3 comme dans `region_cer`.
  - **Régions sans géométrie** (absente, d'aire nulle, ou page sans repère), d'un côté comme de l'autre : **hors de toutes les métriques de structure** (ni paire, ni fp, ni fn, ni texte apparié, perdu ou inséré, ni relations), et le document porte le qualificatif `unlocalized_reference` ou `unlocalized_hypothesis`. Une page dont aucune région de VT n'est localisée est hors des métriques de structure ; si c'est le cas de toutes les pages, elles sont `not_applicable` (niveau absent). Ainsi M7 (layout identique → CER nul) et M4 (perdre une région n'est jamais mieux noté qu'une coquille) valent sans exception, et produire du texte non localisé n'est jamais pire que ne rien produire. Les vues texte, elles, comptent tout le texte. Une paire héritée exige une géométrie localisée des deux côtés.
  - **Condition 1 : octets lus.** Seuls les octets effectivement lus par une étape comptent comme consommés ; un emplacement seulement sondé (`<stem>.xml` puis `<stem>.alto.xml`) peut entrer dans la `lookup_key`, jamais dans les lectures qui fondent la filiation.
  - **Régions que l'ordre ne nomme pas** : la référence ne les ordonne pas. Le τ exclut toute paire qui en contient une. La linéarisation les place après les régions nommées, dans l'ordre canonique N7 (y0, x0, id), jamais dans l'ordre de déclaration. Un ALTO, dont l'ordre est celui des blocs du fichier, est mappé avec un `reading_order` explicite. Un `reading_order` qui cite deux fois un id est refusé à la validation du domaine (VT ou sortie illisible).
  - **Portée de « hors des métriques de structure »** : `region_detection`, `region_cer` (numérateur **et** longueur de référence), les trois relations, `reading_order_tau` et `reading_order_coverage` (régions de VT localisées appariées / régions de VT localisées). Le qualificatif `unlocalized_*` est porté par le `MetricScore` de chacune de ces métriques du document.
  - **Niveau texte absent** (CLAUDE.md § 3 ; remplace la règle par le contenu de `1ca98a7`, contre-expertise de `5284a00`) : le niveau texte d'une sortie `LAYOUT` est un fait **déclaré**, jamais lu dans son contenu — sinon une page vide, ou du texte seulement non localisé, échapperait à `region_cer` et un pipeline qui perd tout serait mieux noté (M4, A1). Un module dont la mise en page n'a pas de texte (un segmenteur) déclare `segmentation_only = True` (déclaratif, dans la définition calculée) ; la sortie de l'étape qui le porte n'a pas de niveau texte, et les métriques de structure à texte (`region_cer`, `line_identity_*`) y sont `not_applicable`. Toute autre sortie `LAYOUT` (reconnaissance, fan-out, `alto_source`, correction) a un niveau texte : une page vide y perd toutes ses régions. Sans déclaration (appel direct d'une fonction de notation), le niveau texte existe. Côté **VT**, le niveau texte se lit dans son contenu, qui ne dépend d'aucun pipeline : une VT dont aucune région localisée ne porte de ligne n'a pas de niveau texte, et ces métriques y sont `not_applicable`. « Texte absent = `""` » vaut région par région. Une boîte de largeur ou de hauteur non positive est d'aire nulle, donc non localisée.
  - **Après la troisième contre-expertise (`2fdc568`).** Le niveau texte déclaré devient un fait à trois valeurs, `layout_text_level: Literal["absent", "present", "inherited"]` (il **remplace** `segmentation_only`, sans alias) : `absent` pour un segmenteur, `present` (défaut) pour ce qui produit ou lit du texte (reconnaissance, fan-out de reconnaissance, `alto_source`, correction), `inherited` pour une transformation de mise en page qui n'ajoute ni ne retire de texte (`reading_order`, et toute étape analogue) : le niveau de sa sortie est celui de son entrée, remonté le long des `StepRecord`. Le fait est dans la définition calculée. Il peut dépendre des réglages, jamais de la réponse : `cli_layout` et `ocrd`, qui segmentent ou reconnaissent selon la configuration, **exigent** le réglage `layout_text_level` dans la spec (refus avant exécution sinon) ; `precomputed_layout` (mise en page pré-calculée, régions seules) déclare `absent` ; `tesseract_layout` reste `present`. L'**étiquette affichée** d'une catégorie NER se calcule sur toutes les entités de la VT du corpus de la vue, quel que soit ce qu'un pipeline a noté. **Limite écrite** : deux blocs composés de même union de boîtes et de même texte, dont l'un porte une ligne non localisée, restent départagés par l'id (une violation de M8 sur 5 000 tirages de la revue).
  - **Après la seconde contre-expertise (mineurs)** : les comptes par catégorie NER (`cat_tp`, `cat_fp`, `cat_fn`, `missed`, `hallucinated`) sont indexés par le label `casefold`, comme l'appariement. La clé N7 de linéarisation devient (y0, x0, y1, x1, texte, id) : l'id ne départage que des régions de même boîte et de même texte. Pour un **membre composé** (groupe ou bloc composé), la boîte est l'union de celles de ses régions, le texte est celui de ses feuilles dans leur linéarisation, joint par `\n`, et l'id est le plus petit id de région qu'il contient. Les comptes NER par catégorie sont indexés par le label `casefold` ; l'**étiquette affichée** d'une catégorie est la graphie la plus fréquente parmi les entités de la VT de cette catégorie (ex æquo : ordre des points de code), ou, si la VT n'en a aucune, parmi celles de l'hypothèse — une fonction des données, stable d'un pipeline à l'autre pour toute catégorie présente dans la VT. Un PAGE sans `ReadingOrder` n'a pas d'ordre : toutes ses régions sont non nommées (aucun ordre écrit depuis l'ordre XML). Un ALTO dont deux blocs portent le même `ID` est invalide (illisible). Sans le hook `files_read`, un module n'a **rien** lu au sens de la filiation (défaut sûr : aucune filiation), jamais tout son `unit_inputs`. `rescore` relit la déclaration enregistrée avec le record (relecture de ce qui a été exécuté) ; `resume` refuse un record produit sous une autre déclaration.
  - **Unité d'appariement** : toute région feuille, et toute région qui porte elle-même des lignes (un bloc composé à texte propre est une unité, d'où `ref_overlap` avec ses enfants).
  - **Projection unique, sans exception** : la standardisation de dataset (`<id>.gt.txt`) passe par `formats.layout_text`.
  - **Calibration (O3)** : le chemin est celui de la DP lexicographique de M1, retracé depuis la fin, préférence diagonale, puis suppression (mot de VT sauté), puis insertion ; jamais le chemin d'une bibliothèque.
  - **Limite écrite** : une composante dense de 300 × 300 boîtes presque confondues coûte environ 48 s ; 300 régions disjointes, 0,06 s.
  - **Schéma** : la refonte achevée écrit le schéma **8** (fusion des tranches 4 et I, `5284a00`) ; un document v7 ou antérieur est refusé avec « schéma vN, attendu v8 ». Les `RunResult` v5-v7 commités sous `campaigns/` sont des artefacts historiques, lus seulement comme JSON brut.
  - **Critère de fin « CER par région E1/E3/E4 re-notés »** : établi à la relance de S30 sous le code final, dont la spec porte une vue de structure (validation d'intégration) ; les v7 commités n'en ont pas.

### 2.5 Bilan de lignes

Indicatif seulement ; il n'a motivé aucun choix. L'ordre de grandeur est un total nul, à ±50 %.

---

## 3. Invariants

Vérification :
- **P** = propriété (`hypothesis`, extra `dev`, profil déterministe) ;
- **O** = oracle externe ;
- **A** = test adversarial.

La colonne **Revue** nomme le contre-exemple de `rapports/revue_contre_exemples/` (ou de `revision2_verifications/`) que l'invariant doit satisfaire. Il est porté en test adversarial rouge au premier commit de la tranche indiquée (T).

**Nature des invariants.**
- **Métrologiques, inconditionnels** : tous les M, A1, A2, A4, A6, A7, A11, A12, tous les I et tous les F. Ils valent pour toute observation.
- **Inférentiels, conditionnels à une procédure validée** : A3, A5, A8, A9, A10. Ils s'énoncent « pour une procédure validée (SF, permutation des rangs, Holm sur une famille déclarée), alors … ; sinon, la sortie est « inférence non estimable » ou « exploratoire » ».
- **Recherche** : A13.

### Par métrique (M) (point 5)

| # | Invariant | Vérif. | Revue | T |
|---|---|---|---|---|
| M1 | **Taux d'édition.** (S, D, I) canoniques (max S), égaux à la DP lexicographique. CER/WER micro égaux à jiwer quand Σ n_réf > 0 (S+D+I seulement) ; MER s'en écarte sur les ex æquo d'alignement, comme écrit. Une page à référence vide ajoute \|h\| au numérateur, avec scalaire `zero_denominator`. Corpus entièrement vide : micro indéfini pour tous, écart volontaire à jiwer (qui rend 3 et 0), Σ insertions publiée. `not_transcribed` est hors des attendus. | P ; O DP, jiwer | `k1_editops_egalites.py`, `r2_p1_mer_parite_jiwer.py` | 1a |
| M2 | **Exactitudes** : valeur corpus = max(0, 1 − Σe/Σn), plancher au niveau du corpus (B1), jamais une moyenne de planchers par page. Les comptes (Σe, Σn) et le taux d'erreur **non tronqué** Σe/Σn sont publiés à côté. | P | — | 1a |
| M3 | **F1/P/R, agrégation** : F1(Σtp, Σfp, Σfn) ; un document sans référence contribue ses fp ; une catégorie présente seulement en prédiction a P = 0, R indéfini, sans erreur ; tout vide : indéfini. Oracle : énumération par IoU d'empan, règle de Cinoc ; pas nervaluate. (La propriété d'appariement relève de M8.) | P ; O énumération | `k1_ner_oracle_nervaluate.py` | 1a |
| M4 | **Texte par région** : le numérateur compte les éditions sur paires, le texte d'hypothèse non apparié et le texte de référence non apparié ; perdre une région n'est jamais mieux noté qu'une coquille. `line_identity_*` sont `not_applicable` sans filiation. | P | `k1_region_cer_reference_non_appariee.py` | 4 |
| M5 | **τ** : seules les paires que la référence ordonne comptent ; les paires d'un groupe non ordonné sont exclues ; avec un ordre total sans ex æquo, la valeur égale (1 − τ)/2 de scipy. | P ; O scipy | `k1_tau_groupe_non_ordonne.py` | 4 |
| M6 | **ECE/MCE** : pour toute partition et tout ordre des documents, l'histogramme combiné est égal (`==`) à celui des jetons poolés, et l'ECE identique bit à bit. | P | `k1_fsum_non_associatif.py`, `r2_r1_fraction.py` | 1a |
| M7 | **Projection unique** : un layout identique donne un CER nul sous toute vue. **Linéarisation canonique** (N7) : permuter les déclarations d'un groupe non ordonné ne change ni la projection ni le CER ; un membre sans géométrie est étiqueté `order_by_id`. | P | `r2_r3_groupe_non_ordonne_cer.py`, `r3_n7_rejeu.py` | 4 |
| M8 | **Appariement** (régions et empans NER). **Sans filiation** : optimum lexicographique égal à l'énumération exhaustive, quels que soient les ids. **Sous filiation vérifiée** : paires héritées (même id, géométrie identique) fixées, plus l'optimum de l'énumération sur le reste (C4). Un échange d'ids ne crée aucune paire héritée. Admissibilité exacte, indépendante de la largeur de page ; invariant par permutation ; `region_detection` `not_applicable` sous héritage ; fusions et scissions hors bijection, `ref_overlap` signalé ; calcul exact par composante connexe. | P ; O énumération, `linear_sum_assignment` | `k5_filiation_declaree.py`, `k5_objectif_lexicographique.py`, `k5_seuil_iou_flottant.py`, `r2_r11_filiation_permutee.py`, `r2_p17_poids_entier_cout.py`, `r3_n6_heritage_hors_optimum.py` | 4 |

### Par analyse (A)

| # | Invariant | Vérif. | Revue | T |
|---|---|---|---|---|
| A1 | **Agrégat conditionnel** sur D^μ_P et D^M_P, couverture ventilée par axe ; plus d'échecs, de régions perdues ou de troncatures ne l'améliorent jamais sans que la couverture le dise ; aucune part manquante n'est notée par défaut. | P ; A | `k2_partial_impute_en_silence.py` | 1b |
| A2 | **Quatre axes** : attendus = applicables ; `not_transcribed` distinct d'une référence vide ; statistique présente ⇔ axes 1 à 3 au vert ; `partial_output` et `truncated_output` à l'axe 3. | P ; A | `k2_partial_impute_en_silence.py` | 1b |
| A3 | **Δ micro et Δ macro, inférence conditionnelle** (§ 2.1 d).<br>• Pour les familles où SF s'applique (dénominateur de référence pour le micro ; toute famille à macro publié pour le macro) : rejet ≤ α sous échangeabilité à tout seuil, y compris les seuils de Holm. L'IC par inversion est d'un seul tenant, cohérent avec p, sous le modèle déclaré d'effet constant. « Aucun rejet possible dans la famille » si max n₀ < 1 + log₂(m/α) ; « IC non borné » si m_unités ≤ 5. En tirages, B + 1 ≥ m/α.<br>• Pour les familles à dénominateur d'hypothèse (micro) : « **inférence non estimable** », le Δ ponctuel étant publié ; BA, bootstrap-t et PS ne sont jamais publiés.<br>• Hors de la famille déclarée : au plus « exploratoire », jamais « significatif ».<br>• Un pipeline pire, par invention, ne change jamais un « estimable » en « non estimable » : le diagnostic est calculé sur la référence (D3). | P (simulation SF, énumération) ; O scipy | `k1_permutation_cer_temoin.py`, `n1_n2_procedure_unique.py` (a), `r3_sf_inversion.py`, `r4_sf_holm_dresden.py`, `r4_levier_echappatoire.py`, `d1_d3_options.py` (1) ; pour la famille non estimable : `k1_permutation_ratio_niveau.py`, `r2_r4_inversion_bootstrap.py`, `r3_ps_niveau_scenarios.py`, `r3_ba_n_min_scenarios.py`, `r4_ba_kish_confirmation.py` | I |
| A4 | **Macro et invention hors référence** (métrologique). Le macro est calculé sur D^M, fixé par la référence, avec la pondération des grappes déclarée (B3). Il ne voit pas l'invention sur un document sans référence (N3). **« Invention hors référence »** (C5) : calculée sur le support apparié (et global pour le tableau), avec la couverture des pages sans référence par pipeline. Deux pipelines identiques sur ce support ont la même valeur, quoi que chacun ait fait hors du support. L'unité inventée est déclarée par famille, et vaut « non définie » pour les proportions à dénominateur de référence. Pas de macro pour les familles dont le scalaire dépend de l'hypothèse. | A | `k2_support_macro_depend_du_pipeline.py`, `r2_r5_support_reference.py`, `r3_invention_hors_reference.py` | 1b |
| A5 | **Analyses de rangs** (conditionnel : permutation explicite validée). Nommées comme telles, distinctes des tests du micro et du macro (B5). `zero_method="wilcox"` et `method=PermutationMethod`, jamais `"auto"` ; p égale à l'énumération faite à la main sur rangs moyens ; ex æquo exacts préservés ; Friedman seulement si k ≥ 3 ; variance nulle → « non calculé » avec place gardée. | O énumération, scipy ; A | `k1_rangs_ex_aequo.py`, `r2_p4_wilcoxon_auto.py`, `n8_wilcoxon_methode_explicite.py` | I |
| A6 | **Classement** (métrologique) : deux pipelines ne s'ordonnent que sur leur support apparié ; aucun classement n'est composé à partir des ordres appariés ; seul le support global trie (B7). | A | `k2_ordres_apparies_intransitifs.py`, `k2_support_macro_depend_du_pipeline.py` | 1b |
| A7 | **Échecs** : aucune imputation par défaut ; `empty_page` note vide toute part manquante (unité, région, fin tronquée) et porte ce nom. | A | `k2_partial_impute_en_silence.py` | 1b |
| A8 | **Grappes** (conditionnel : SF par grappe). Échange A/B par grappe déclarée ; grappes triées par leur plus petit id, donc en singletons SF par grappe = SF par document, bit à bit ; deux groupements donnent deux résultats ; une répétition n'est jamais une unité d'inférence ; population cible et pondération déclarées (B3). | P ; A | `k1_grappes_singletons_ordre.py` | I |
| A9 | **Famille de Holm** (conditionnel) : composée des seules hypothèses principales et secondaires **déclarées avant l'expérience** (B4) ; taille et membres indépendants des résultats ; un test non calculable, ou à variance nulle, garde sa place ; sans déclaration, aucune inférence confirmatoire n'est publiée. | P | `k1_rangs_ex_aequo.py` (cas 2), `r4_sf_holm_dresden.py` | I |
| A10 | **Invariance par ordre** (conditionnel) : p et IC de SF (et des rangs) invariants par permutation de l'ordre des documents de la spec, que ce soit en énumération ou en tirages triés par id. | P | — (constaté sur `micro_ratio_ci` : [0,0953 ; 0,7596] → [0,1032 ; 0,7403]) | I |
| A11 | **Analyses d'une vue** : étape cible et son entrée déclarée seulement. | A | — | 2 |
| A12 | **Coûts** : coût d'un préfixe ; facture de l'étape fautive comptée ; coûts historiques jamais additionnés aux coûts du rejeu. | A | — | 2, 3 |
| A13 | **Quantiles par ligne** (recherche). Les quantiles eux-mêmes sont métrologiques (multi-ensemble par document) ; leur IC n'a pas de procédure validée en 1.0. Piste : tirer des documents, couverture mesurée à 0,92 contre 0,25 en tirant des lignes (P3). | P (simulation) | `k1_quantiles_grappes.py` | R |

### Identité, provenance, archive (I)

| # | Invariant | Vérif. | Revue | T |
|---|---|---|---|---|
| I1 | **Identité d'exécution** : modifier un fichier chargé dans le processus (même importé par une autre étape, ou paresseusement), une bibliothèque partagée, une bibliothèque d'un binaire, un fichier de poids, une source de la brique sur disque ou un réglage envoyé interdit la réutilisation. Il en va de même d'un module que le processus courant **résout ailleurs** (autre venv, homonyme dans `sys.path`) : la validation résout par nom. L'environnement enregistré ne dépend ni de l'ordre des étapes ni de celui des documents. La version du paquet et les réglages opérationnels n'entrent pas dans la définition. | A | `k4_fichiers_executes_sys_modules.py`, `k4_binaire_bibliotheque_partagee.py`, `r2_p10_recherche_validation.py`, `r3_n4_n5_rejeu.py`, `n5_resolution_sans_import.py` | 3 |
| I2 | **Identité du corpus** : un octet changé d'une image ou d'une VT change `CorpusIdentity`. | A ; P | — | 3 |
| I3 | **Identité du protocole** : `ProtocolDefinition` hache les sources **sur disque** de la fermeture statique. Elle est identique pour trois processus qui chargent des ensembles de modules différents, et identique sur deux plateformes aux mêmes sources. Corriger la VT de d2 ne change pas l'`ObservationId` de d1. Changer de profil, de métrique ou de version Unicode change la définition. | A | `k4_observation_id_depend_du_corpus.py`, `k4_protocole_depend_de_la_plateforme.py`, `r2_p11_definition_chargee.py`, `r3_n4_n5_rejeu.py`, `n5_resolution_sans_import.py` | 3 |
| I4 | **Relecture** : octets identiques. | P | — | 3 |
| I5 | **Reproduction** : à définition identique (sources sur disque), statistiques et scalaires identiques quel que soit l'environnement ou l'historique du processus, l'écart d'environnement étant publié ; réévaluation = nouvelles identités avec filiation. | A | `k4_protocole_depend_de_la_plateforme.py`, `r2_p11_definition_chargee.py` | 3 |
| I6 | **Intégrité** : refus d'une archive altérée, d'un fichier non listé (même ajouté à la racine), d'un lien symbolique ou dur hors option, d'un `fetch.txt`, ou d'une empreinte racine différente de l'ancre. Aucune authenticité revendiquée au-delà. | O `bagit` ; A | `k4_bagit_fichiers_hors_manifeste.py` | 3 |
| I7 | **Provenance** par unité et par étape (servi ou « inconnu »). | A | — | 2 |

### Fonctionnels (F)

| # | Invariant | Vérif. | Revue | T |
|---|---|---|---|---|
| F1 | **Isolation physique** + empreinte vérifiée. | A | — | 2, 3 |
| F2 | **Conservation de l'amont**. | A | — | 2 |
| F3 | **Reprise** : recherche sur le déclaré et les artefacts consommés ; validation sur la partie calculée de la définition et sur l'environnement, résolus par nom ; en `resume`, un record `partial` ou `failed` est retenté, même après un réglage opérationnel relevé. | A | `k3_reprise_record_non_ok.py`, `k4_fichiers_executes_sys_modules.py`, `r2_p10_recherche_validation.py` | 2, 3 |
| F4 | **Répétitions indépendantes**. | A | — | 2 |
| F5 | **Durabilité** : panne simulée après chaque appel de la séquence `fsync`/`replace` (système de fichiers factice, panne externe) ; jamais de record pointant un blob absent ou partiel. | A | — (argument P14) | 2 |
| F6 | **Relecture autonome** : ni réseau ni corpus. | A | — | 3 |
| F7 | **Archive scellée** jamais écrite ; un blob partagé altéré en place est détecté dans chaque archive qui le partage ; le mode 0444 n'est jamais compté comme une protection. | A ; O `bagit` | `k4_bagit_fichiers_hors_manifeste.py` | 3 |
| F8 | **Refus avant de payer**. | A | — | 1b |
| F9 | **Parité** des capacités nouvelles. | garde existante | — | 3 |

**37 invariants** (8 M, 13 A, 7 I, 9 F).
- **31 métrologiques**, inconditionnels.
- **5 inférentiels**, conditionnels : A3, A5, A8, A9, A10.
- **1 de recherche** : A13.

La révision n° 6 change la **nature** de A3, A5, A8, A9, A10 (désormais conditionnels), de A4 (devenu métrologique, son Δ passant à A3) et de A13 (recherche). Elle change le contenu de M2 (B1). Les révisions antérieures sont dans l'annexe.

---

## 4. Tests

Les chemins sont relatifs à `tests/adversarial/`. **ms** = `metriques_stats/test_ms_aggregation.py` ; **app** = `applicabilite_echecs/test_ce_applicabilite.py` ; **mx** = `applicabilite_echecs/test_ce_max_error.py` ; **st** = `metriques_stats/test_ms_statistics.py`.

### 4.1 Tranches 1a et 1b : tests rouges

**1a · Valides importés tels quels (9)**, aujourd'hui rouges :

| Test | Invariant |
|---|---|
| ms `::test_reference_vide__hallucination_comptee_au_numerateur[cer-4.4]`, `[wer-7.0]`, `[ins_rate-7.0]` | M1 |
| ms `::test_reference_vide__pipeline_qui_hallucine_est_classe_apres` | M1 |
| ms `::test_ner_f1__micro_sur_tp_fp_fn[ner_f1]`, `[ner_f1_exact]` | M3 |
| ms `::test_ner_f1__faux_positifs_sur_document_sans_entite_gt` | M3 |
| ms `::test_region_detection__micro_sur_tp_fp_fn` | M3 (agrégation ; boîtes disjointes, sans dépendance à l'appariement) |
| ms `::test_bow_f1__micro_sur_tp_hyp_ref` | M3 |

**1a · Discutables, attendu fixé par B1 (3)** :

| Test | Attendu reformulé |
|---|---|
| ms `::test_reference_vide__hallucination_comptee_au_numerateur[char_accuracy-0.0]` | `char_accuracy` corpus = max(0, 1 − 44/10) = 0,0, et le taux d'erreur non tronqué 4,4 est publié à côté avec ses comptes (44, 10). |
| ms `::…[fca-0.0]` | `fca` corpus = 0,0 (plancher au corpus), avec ses comptes et son taux non tronqué publiés à côté. |
| ms `::test_char_accuracy__vaut_un_moins_cer_corpus` | `char_accuracy` corpus = 1 − 0,5 = 0,5 (plancher appliqué au corpus, non atteint), et non 0,833 ; comptes publiés. |

**1a · À écrire** :
- `k1_editops_egalites.py` et `r2_p1_mer_parite_jiwer.py` (M1 : S/D/I canoniques, écart volontaire à jiwer) ;
- M1 sur un corpus entièrement vide (micro indéfini, Σ insertions publiée) ;
- `k1_ner_oracle_nervaluate.py` (M3 : oracle par énumération) ;
- `k1_fsum_non_associatif.py` et `r2_r1_fraction.py` (M6) ;
- M2 : comptes et taux non tronqué publiés ;
- propriétés P de M1, M2, M3 et M6.

Test à inverser : `tests/evaluation/test_metrics_text.py::test_cer_weight_is_reference_length`.

**1b · Valides importés (6, dont 1 reformulé par la révision n° 7)**, plus **2 valides reformulés** :

| Test | Invariant | Attendu |
|---|---|---|
| app `::test_applicabilite__artefact_sans_contenu_dune_unite_reussie_reste_attendu` | A2 | tel quel |
| app `::test_applicabilite__artefact_reference_mais_absent_du_disque_nabat_que_son_unite` | A2 | tel quel |
| app `::test_applicabilite__fanout_entierement_en_echec_nest_pas_une_unite_ok` | A2 | tel quel |
| app `::test_applicabilite__sortie_incompatible_refusee_ou_attendue` | A2, F8 | tel quel |
| mx `::test_max_error__un_echec_compte_comme_note_deplace_lagregat` | A7, § 2.1 f | **reformulé (rév. 7)** : `max_error` est retiré. Sous `empty_page`, l'échec est une hypothèse vide (tp 0, fp 0, fn 7). `bow_precision` (dénominateur : l'hypothèse) **ne bouge pas** (14/14), par construction ; `bow_recall` bouge de 14/14 à 14/21, `bow_f1` vaut 0,8. Par défaut : 1,0 sur 2 notés sur 3 attendus, couverture `step_failed` : 1 ; l'agrégat **opérationnel** vaut 14/21 (rappel). |
| ms `::test_ner_payload__label_absent_de_la_gt__ne_plante_pas` | A2 (rappel indéfini à l'axe 4) | tel quel |
| app `::test_applicabilite__reference_vide_nest_pas_comptee_notee` | A1, A4 | **reformulé (T1)** : micro de A = 12/120 = 0,100 ; 12 documents au support micro, 6 au macro (pages blanches hors de D^M). |
| app `::test_applicabilite__pipeline_non_applicable_nannule_pas_le_test_des_autres` | A6 | **reformulé (support)** : C, non applicable, ne change pas le support apparié de (A, B), qui compte 8 documents. La p (0,0078) relève de la tranche I. |

**1b · Discutables, attendu fixé par les arbitrages (6)** :

| Test | Conv. | Attendu reformulé |
|---|---|---|
| app `::test_applicabilite__gt_referencee_mais_absente_refusee_avant_de_payer` | C13 | Refus typé avant le premier appel de moteur (F8). |
| app `::test_applicabilite__fanout_sans_aucune_region_reconnue_reste_attendu` | C13 | La page reste attendue (2 attendus). Elle porte `partial_output`, n'est pas notée par défaut, et vaut 1,0 sous `empty_page`. |
| app `::test_applicabilite__reference_vide_nentre_pas_dans_le_test_apparie` | C01 | **Partie support (1b)** : les 6 pages blanches sont hors de D^M, donc hors de toute analyse par document. La p (0,031) relève de la tranche I. |
| mx `::test_max_error__un_echec_ne_note_jamais_mieux_quune_reponse` | C08 | Aucune imputation par défaut (couverture 2/3). Sous `empty_page`, l'échec vaut la valeur d'une hypothèse vide (CER 1,0), sous ce nom. |
| mx `::test_max_error__echec_note_comme_une_page_vide[ins_rate]` | C08 | Non noté par défaut ; sous `empty_page`, `ins_rate` de l'échec = 0,0, sous ce nom. |
| st `::test_echec_non_aleatoire__classement_sur_documents_communs` | C07 | A et B ne sont ordonnés que sur leur support apparié (B 0,040 devant A 0,050), et le tri multi-pipelines se fait sur le support global (B7). La couverture 7/8 de A est publiée. |

**1b · À écrire** :
- `k2_partial_impute_en_silence.py` (A1, A2, A7) ;
- `k2_support_macro_depend_du_pipeline.py`, `r2_r5_support_reference.py`, `r3_invention_hors_reference.py` (A4) ;
- `k2_ordres_apparies_intransitifs.py` (A6) ;
- A2 : troncature aval sous une vue amont complète ; unité saknussemm en repli total (`partial`) ; `not_transcribed` distinct d'une référence vide ;
- B3 : population cible et pondération des grappes publiées, macro par grappe différent du macro par document ;
- propriétés P de A1 et A2.

**1b · Tests de la révision n° 7** (écrits, rouges ; formes d'API fixées dans `tests/adversarial/_contrat.py`) :

| Fichier | Test | Invariant / ligne de la rév. 7 |
|---|---|---|
| `applicabilite_echecs/test_ce_observations_partielles.py` | `test_f_observation_partielle__conservee_avec_sa_statistique[cer, bow_recall]` | § 2.1 f, une observation partielle est conservée (`stat_partielle`), jamais jetée |
| id. | `test_f_deux_agregats__conditionnel_et_operationnel_avec_couverture[cer, bow_recall]` | § 2.1 f, deux qualités (CER : 1/28 et 21/56 ; rappel : 9/10 et 3/5) et couverture 2 / 1 / 1 / 4 |
| id. | `test_f_sans_partielle_ni_echec__les_deux_qualites_coincident` | § 2.1 f, sans part manquante les deux qualités sont égales |
| id. | `test_f_evaluation_lit_letat_declare__etape_complete_texte_identique`, `…__etape_partielle_texte_complet` | § 2.1 f, l'évaluation lit l'état déclaré, ne le reconstruit pas |
| id. | `test_f_persistance__aller_retour_json_conserve_partielle_agregats_couverture` | § 2.1 f, persistance |
| `applicabilite_echecs/test_ce_saknussemm_issues.py` | `test_f_quatre_classes__comptees_par_unite_et_par_pipeline` | § 2.1 f, quatre classes comptées par unité et par pipeline (corrigée, `review_required`, abstention, refus par code, repli par code) |
| id. | `test_f_seul_le_repli_rend_lunite_partielle` | § 2.1 f, seul le repli rend l'unité `partial` |
| id. | `test_f_unite_entierement_en_repli__jamais_ok_et_observation_partielle[chunk_error_absorbed, all_attempts_exhausted]` | § 2.1 f, 100 % en repli n'est jamais `ok` (la seconde variante dure ≈ 12 s : délais d'attente de la bibliothèque) |
| id. | `test_f_le_cer_ne_depend_pas_de_la_classe` | § 2.1 f, même texte sorti des trois décisions et du repli : même statistique, seul l'axe 3 change |
| id. | `test_f_unite_partielle_mixte__statistique_partielle_sur_le_texte_produit` | § 2.1 f, `stat_partielle` (2, 0, 0, 75) |
| id. | `test_f_persistance__aller_retour_json_conserve_les_comptes_de_classes` | § 2.1 f, persistance |
| `metriques_stats/test_ms_exploratoire_alignement.py` | `test_exploratoire__le_payload_dinference_porte_son_statut[wilcoxon, friedman]` | rév. 7, statut `exploratory` du payload ; p publiées comme nombres |
| id. | `test_exploratoire__aucun_libelle_de_verdict_dans_les_sections[…]` (16 cas) | rév. 7, aucun verdict dans `cross_engine` et `key_measures`, FR et EN |
| id. | `test_exploratoire__le_texte_dinference_n_emploie_aucun_verdict[…]` (4 cas) | rév. 7, `_inference_text` |
| id. | `test_alignement__confusions_et_taxonomie_portent_leur_chemin`, `…__les_comptes_portent_la_convention_canonique` | rév. 7, `alignment_path` `"rapidfuzz"` / `"canonical"` |
| id. | `test_alignement__confusions_sans_concordance_…`, `…__taxonomie_sans_concordance_…`, `…__concordance_vraie_…` | rév. 7, « ab » → « ba » : la concordance avec les comptes canoniques vaut faux ; vraie sans ex æquo |

**Inversés par la révision n° 7** (verdict « significatif » remplacé par l'étiquette « exploratoire » ; assertions numériques inchangées) : `tests/reports/test_cross_engine_section.py::{test_significant_verdict_and_parsed_columns, test_verdict_reads_the_holm_corrected_p, test_inference_block_renders_ranks_posthoc_and_intervals, test_renders_english_labels}` ; `tests/reports/test_key_measures_section.py::{test_significance_as_neutral_fact_wilcoxon, test_three_engines_are_a_friedman_with_its_pairs, test_a_friedman_not_rejected_after_holm_says_so}` ; `tests/interfaces/test_real_corpus_bnl.py::test_bnl_posthoc_shows_the_pair_that_differs` ; `tests/interfaces/web/test_history_trends.py::{test_history_says_when_a_slope_is_not_significant, test_history_says_when_a_slope_is_significant, test_history_renders_significant_change_point}`.

Tests à inverser :
- `tests/app/test_unit_outcome.py::test_max_error_is_zero_for_a_higher_is_better_metric` ;
- `…::test_max_error_scores_the_failure_like_an_empty_page`, qui devient le test de `empty_page` ;
- `applicabilite_echecs/…::test_troncature__notee_attendue_et_signalee` (vert), qui devient « exclu par défaut, noté sous `empty_page` ».

**Bilan 1a + 1b** : 17 valides (14 importés tels quels, 3 reformulés) et 9 discutables reformulés, plus les tests de la révision n° 7 (42 cas écrits, 11 tests inversés).

Les autres tests sont répartis ainsi :
- **valides** (34) : 3 coûts d'échec partiel, 5 `correction`/`decisions` et 5 `a5` en tranche 2 (`a5` aussi en 3) ; 2 `a7` et 7 de provenance en tranche 3 ; 12 de mise en page en tranche 4 ;
- **discutables** (30) : C05×2, C06×2 et C09 en tranche I ; C12×3 et C18×2 en 2 ; C14×4, C15×3 et C17×2 en 3 ; C03, C04, C10×2, C11×2 et C16 en 4 ; C19×4 hors code (plan d'expérience).

### 4.2 Autres reformulations (tranches I et 3)

| Test | Conv. | T | Attendu reformulé |
|---|---|---|---|
| st `::test_test_omnibus__meme_sens_que_le_cer_micro_affiche` | C05 | I | Le test SF du Δ micro du CER va dans le sens du Δ micro ou n'est pas significatif (p = 1). Le Wilcoxon n'est publié que comme analyse de rangs. |
| st `::test_test_omnibus__p_du_ratio_micro_par_permutation_appariee` | C05 | I | La p de SF du Δ micro est égale au changement de signe exact (1,0). Elle est corrigée par Holm seulement si la comparaison est déclarée. |
| st `::test_intervalles__ic_apparie_sur_la_difference_micro` | C06 | I | L'IC du Δ micro du CER par inversion de SF exclut 0 (Δ constant de 0,01). |
| st `::test_intervalles__meme_documents_que_le_test` | C06 | I | L'IC du Δ porte sur D^μ_AB, les mêmes documents que le test ; aucun IC marginal n'est publié en 1.0. |
| st `::test_bootstrap__grappes_documentaires_declarables` | C09 | I | Deux groupements donnent deux résultats SF ; en singletons, résultat identique à SF par document. |
| `version_manuelle__brique_modifiee…`, `identite_saknussemm__prompt…` | C17 | 3 | Inchangés par rapport à la révision 2 : la définition change avec les sources sur disque et avec les réglages envoyés. |

### 4.3 Tests qui figent un défaut

À inverser dans le commit du correctif.

| Test | Défaut figé | T |
|---|---|---|
| `test_metrics_text.py::test_cer_weight_is_reference_length` | page blanche hors du micro | 1a |
| `test_unit_outcome.py::test_max_error_is_zero_for_a_higher_is_better_metric`, `::test_max_error_scores_the_failure_like_an_empty_page` | `max_error` | 1b |
| `adversarial/…::test_troncature__notee_attendue_et_signalee` (vert) | troncature notée par défaut (R6) | 1b |
| `adversarial/…::le_type_interdit_bien_les_artefacts_dune_unite_failed` (vert) | « échec ⇒ aucun artefact » | 2 |
| `test_appariement_geometrique.py::test_identifiants_partages_inchanges` | id prioritaire sans filiation | 4 |
| `test_calibration.py::test_analysis_scores_tokens_against_reference_multiset` | multi-ensemble (si O3) | 4 |
| `test_micro_interval.py::test_zero_weight_documents_weigh_nothing` | IC marginal du micro (procédure retirée) | I |
| `test_inference_scipy_parity.py` (`family_size == len(computed)`) ; `test_inference.py::test_not_computed_says_why` (`family_size == 0`) | famille dépendante des résultats | I |

### 4.4 Autres tests à écrire

Tous les scripts de la revue (`revue_contre_exemples/`) et de l'auteur (`revision2_verifications/`), dans la tranche que leur donne le § 3, et :
- A12 (coûts historiques contre rejeu) ;
- I7 (modèle distant sans modèle servi) ;
- F2 (annulation) ;
- F4 (même dossier) ;
- F5 (panne simulée) ;
- F9 (entrées de parité) ;
- M8 (filiation vérifiée conservée) ;
- les propriétés P de M4, M5, M7, M8, A8, A9, A10, I2, I4 et F3.

---

## 5. Tranches

**État de reprise** (tenu à jour à chaque clôture ; une session qui reprend lit cette ligne, puis le § 2 de la tranche ouverte) : **1a + 1b closes** le 29/11 à `e3745ae` (cinq passes de contre-expertise, la dernière « validables » ; contre-exemples sur `claude/contre-expertise-04a1c17b`, `tests/adversarial/rapports/revue-1ab*`). **Tranche 2 close** le 29/11 à `6ea4ee6`, CI verte sur les 14 jobs (deux passes de contre-expertise, la seconde « validable » ; critère de fin établi : `tesseract → deskew → tesseract` réel, 61 pannes SIGKILL sans étape payée perdue ni repayée ; contre-exemples sur `claude/contre-expertise-04a1c17b`, `tests/adversarial/rapports/revue-2`). **Tranche 3 close** le 30/11 à `404f661`, CI verte sur les 14 jobs (trois passes de contre-expertise, la dernière « validable » ; `record_sha256` recalculé indépendamment, D2-bis refusé dans ses variantes, A1 déterministe, garde des fichiers récents exacte ; `aba0fe7` et `50cad9f` portés, rejeu S30 sans repli ; contre-exemples sur `claude/contre-expertise-04a1c17b`, `tests/adversarial/rapports/revue-3`). **Tranches 4 et I closes** le 02/12 à `f193130`, CI : les 9 jobs de test n'échouent que sur `test_prevision_bnl__v8…` (attendu : la v8 de S30 n'existe pas encore), les 5 autres jobs verts. Tranche 4 : quatre passes de contre-expertise, la dernière « validable » (énumération exacte, invariances par permutation sur toutes les métriques, niveau texte déclaré à trois valeurs ; limite écrite des blocs composés jumeaux). Tranche I : trois passes, la dernière « validable » (SF exact en entiers, IC par inversion seule, rangs exacts sous grappes, A10 bit à bit, niveau sous H0 0,0508 à α ; Wilcoxon tiré par lots de 1 000). Les tranches ont été fusionnées (`181b18a`) et le schéma `RunResult` est passé à 8. Contre-exemples sur `claude/contre-expertise-04a1c17b`, `tests/adversarial/rapports/revue-4` et `revue-i`. **Aucune tranche ouverte.** **Validation d'intégration close** le 02/12 à `362c244` (+ `fb16f40`, provenance) : trois passes de contre-expertise globale, la dernière « refonte validable pour une demande de fusion » ; suite complète verte ; v8 relancée à `f193130` et réévaluée sous le code final `7ccb9de` ; commits gelés vérifiés (`aba0fe7`, `50cad9f` portés avec leurs tests ; `58fd37f` préservé ; `ee33f0a` remplacé) ; scripts sur `claude/contre-expertise-04a1c17b`, `tests/adversarial/rapports/revue-finale`. **Reste au mainteneur** : la décision de fusion dans `main`, et tout tag, release ou publication. Historique de la validation : relance S30 (v8) sous le code final (`f193130`, gratuite, Ollama local), qui porte aussi le critère de fin de la tranche 4 « CER par région E1/E3/E4 re-notés » (par re-notation de l'archive v8 avec une vue de structure) et la prévision BNL de la tranche I (`test_prevision_bnl__v8`). **Validation d'intégration finale** (avant toute demande de fusion) : elle vérifie en outre la récupération sélective des commits gelés de `claude/gele-s31l-local` (puce « Intégration des commits gelés ») — `aba0fe7` et `50cad9f` portés sur les nouveaux contrats avec leurs tests ; `58fd37f` : configurations et protocole de S31L préservés ; `ee33f0a` déclaré remplacé par les `StepRecord` et le cache de la tranche 2 (aucun mécanisme obsolète réintroduit). **Arbitrage rendu le 29/11 (option 3)** : un cache au format 3 est **refusé** (aucun lecteur ni convertisseur, garde-fou n° 1) ; les archives S30/S31 restent des artefacts historiques avec leur provenance (v5, v6, v7) ; S30 est **relancée** sous le code final pour produire la campagne de référence de la refonte — à condition que la relance ne coûte rien (à vérifier avant ; sinon arrêt et estimation soumise au mainteneur). S31 (Mistral, payante) n'est pas relancée sans accord. C'est une reproduction, pas une réévaluation : les sorties non déterministes peuvent différer, et les chiffres d'origine restent cités comme tels.

**Validation d'intégration (02/12, contre-expertise globale de `31677e3`)** — aucun bloquant ; trois majeurs et des mineurs, tranchés ainsi :
- **M1 (`line_identity_*`)** : le niveau texte est **déclaré** pour elles comme pour `region_cer` (§ 2.4 d) ; sous filiation des lignes, une sortie dont le niveau texte est présent et qui perd toutes ses lignes les perd toutes (numérateur = toute la longueur de la VT), elle ne sort jamais des attendus.
- **M2 (affichage)** : « publié veut dire affiché » (D7) vaut pour les qualificatifs : le rapport montre, pour une vue dont des observations sont non applicables, le motif (`not_in_view` / `level_absent`) et les qualificatifs (`unlocalized_reference`, `unlocalized_hypothesis`, `order_by_id`) avec leur nombre par pipeline. Une vue entièrement non applicable reste visible avec ce motif.
- **Vocabulaire de l'axe 1** : `not_in_view` est une propriété du **pipeline** (aucune étape ne rend un type candidat de la vue) ; le **niveau absent d'un document** (VT ou sortie non localisée, niveau texte absent, VT sans le niveau lu) a sa propre valeur, `level_absent`. Une valeur, une situation.
- **M3 (I7, modèle servi)** : une étape qui a facturé (jetons ou coût) sans déclarer `served_models` publie `None` (inconnu), en succès comme en échec ; `()` (local) exige une étape qui ne facture rien. `docs/PLUGINS.md` documente `served_models`, `partial` et `line_outcomes` du `StepOutput`.
- **`archive rescore --spec`** : la spec ne remplace que les vues ; si elle déclare une VT absente de l'archive (type ou document), la réévaluation est **refusée** avec ce motif, jamais notée `no_ground_truth` en silence ; les références de VT publiées sont les références déclarées (comme les images, `59fad32`), jamais `sha256:…`.
- **Limites écrites dans la doc produit** (`docs/guide.md`, section « Limites connues ») : `dlopen` (O4), blocs composés jumeaux, composante dense (52 s à 300 × 300, chiffre mesuré à `de98c5f` ; 3,4 s après le départage par rangs, `0da5e6f`), SF macro exact (≈ 1,3 s à 500 unités, 6 s à 2 000), intégrité ≠ authenticité.
- **Pas de consommateur** : `PageMatch.matched_refs` est retiré.
- **Passe de clôture (`3f9a935`)** : une étape qui déclare `served_models=()` (local) mais facture (jetons ou coût) publie `None` : la facture contredit la déclaration, l'inconnu est publié. `archive rescore --spec` ne lit que les vues de la spec : il n'exige pas que ses VT existent sur disque. Les artefacts v8 sont **réévalués** sous le code final (les sorties des moteurs restent celles de `f193130`, dans les archives) : nouvelles identités avec `derived_from`, provenance mise à jour.

**Ordre.** Les tranches **métrologiques** passent d'abord : 1a, 1b, 2, 3, 4. Elles ne dépendent d'aucune question statistique ouverte. La tranche **I**, inférence conditionnelle, suit 1a et 1b et ne dépend pas de 2 à 4. La rubrique **R** (recherche, § 6.3) n'a pas d'échéance. Le premier commit de chaque tranche ne contient que des tests rouges (§ 4).

| Tranche | Nature | Invariants | Préalables (scripts portés en tests rouges) | Critère de fin |
|---|---|---|---|---|
| **1a · Statistiques suffisantes et agrégation** (K1) | métrologique | M1, M2, M3, M6 | § 4.1 (1a) ; `k1_editops_egalites.py`, `r2_p1_mer_parite_jiwer.py`, `k1_ner_oracle_nervaluate.py`, `k1_fsum_non_associatif.py`, `r2_r1_fraction.py` | Invariants établis contre les oracles (DP, jiwer, énumération). Prévisions vérifiées en re-notant les deux `RunResult` commités : CER/WER micro BNL et Dresden inchangés ; `char_accuracy` Dresden E5 de 0,3125 à 0,0, avec le taux d'erreur non tronqué 1,8614 publié à côté. |
| **1b · Non-mesure et supports** (K2) | métrologique | A1, A2, A4, A6, A7, F8 | § 4.1 (1b) ; `k2_partial_impute_en_silence.py`, `k2_support_macro_depend_du_pipeline.py`, `r2_r5_support_reference.py`, `r3_invention_hors_reference.py`, `k2_ordres_apparies_intransitifs.py` | Invariants établis. Dresden E5 publié « conditionnel 3/10 » (correction du 28/11 : 4/10 était le chiffre v5, où la page tronquée 177 était notée ; R6 la sort du conditionnel), opérationnel 10/10, la page 177 dans l'opérationnel. Grappes, population cible et pondération déclarées (B3). Amendement CLAUDE.md §3 (B6). |
| **2 · Étape** (K3) | métrologique et fonctionnelle | A11, A12 (préfixe), I7, F1, F2, F3 (recherche, réutilisabilité), F4, F5 | `k3_reprise_record_non_ok.py` | Socle `tesseract → deskew → tesseract` : chaque vue garde sa lecture. Une panne simulée ne perd aucune étape payée. |
| **3 · Identité et archive** (K4) | métrologique et fonctionnelle | I1 à I6, A12 (historique/rejeu), F3 (validation), F6, F7, F9 | `r2_p10_recherche_validation.py`, `r2_p11_definition_chargee.py`, `r3_n4_n5_rejeu.py`, `n5_resolution_sans_import.py`, scripts `k4_*` | Une archive de campagne est scellée, validée, relue et reproduite sous la même définition, réseau et corpus retirés. Son empreinte racine est publiée. |
| **4 · Correspondance** (K5) | métrologique | M4, M5, M7, M8 | `r2_r11_filiation_permutee.py`, `r2_r3_groupe_non_ordonne_cer.py`, `r2_p17_poids_entier_cout.py`, `r3_n6_heritage_hors_optimum.py`, `r3_n7_rejeu.py`, `r4_c4_c5_rejeu.py`, scripts `k5_*` | Optimum égal à l'énumération ; ordre partiel représenté ; NER sous l'appariement unique ; CER par région E1/E3/E4 re-notés. |
| **I · Inférence conditionnelle** | inférentielle (après 1a, 1b) | A3, A5, A8, A9, A10 | § 4.2 ; `k1_permutation_cer_temoin.py`, `n1_n2_procedure_unique.py` (a), `r3_sf_inversion.py`, `r4_sf_holm_dresden.py`, `k1_rangs_ex_aequo.py`, `r2_p4_wilcoxon_auto.py`, `n8_wilcoxon_methode_explicite.py`, `k1_grappes_singletons_ordre.py` ; pour la non-estimabilité : `k1_permutation_ratio_niveau.py`, `r2_r4_inversion_bootstrap.py`, `r3_ps_niveau_scenarios.py`, `r3_ba_n_min_scenarios.py`, `r4_ba_kish_confirmation.py`, `r4_levier_echappatoire.py`, `d1_d3_options.py` | Seules SF, la permutation des rangs et Holm sur la famille **déclarée** produisent des sorties confirmatoires ; toute autre sortie est « non estimable » ou « exploratoire ». Prévision : Δ micro du CER E5−E0 BNL par SF, par document (37 unités), p et IC par inversion calculés avant le correctif ; par grappe (5 unités), « aucun rejet possible ; IC non borné ». Chaque spec de campagne déclare sa famille, et son n₀ requis est publié. |
| **R · Recherche** | sans échéance | A13 et § 6.3 | `c1_c2_levier_calibration.py`, `r4_ba_kish_calibration.py`, `r4_diagnostic_non_ancillaire.py`, `d1_d3_options.py` (2), `k1_quantiles_grappes.py` | Aucun critère de livraison. Une procédure ne quitte R qu'en devenant validée, par une décision du mainteneur. |

---

## 6. Arbitrages

### 6.1 Rendus (intégrés au corps, retirés des questions ouvertes)

| # | Décision | Où |
|---|---|---|
| B1 | Plancher des exactitudes au niveau du corpus, explicitement documenté ; comptes et taux d'erreur non tronqués conservés et publiés à côté. | § 2.1 a, M2 |
| B2 | Bootstrap percentile et bootstrap-t sont distincts ; la cohérence de leurs p et IC n'est pas présumée ; toute procédure non validée reste exploratoire. | § 2.1 d |
| B3 | Grappes déclarées par le corpus ; population cible et pondération des grappes documentées. | § 2.1 c, A8 |
| B4 | Pas de famille exhaustive comme défaut confirmatoire. La spec déclare avant l'expérience les hypothèses principales et secondaires ; le reste est descriptif ou exploratoire ; Holm s'applique à la famille confirmatoire déclarée ; sans déclaration, aucune inférence confirmatoire. | § 2.1 d, A9 |
| B5 | Méthode de permutation explicite, jamais `auto` ; analyses de rangs distinctes des tests du micro et du macro. | § 2.1 d, A5 |
| B6 | Amendement de CLAUDE.md §3 (niveau absent → axes, `not_transcribed`, `partial`), validé. | tranche 1b |
| B7 | Tri multi-pipelines sur le support global seulement, validé. | § 2.1 c, A6 |
| B8 | Reproductibilité sous environnement **et** protocole identiques, pas seulement les versions de NumPy et SciPy. | § 2.3 d |
| B9a | Kish(réf) est utile et descriptif ; il ne mesure pas directement l'influence ; ce n'est pas une garantie de validité. | § 2.1 d, § 6.3 |
| B9b | Calibration empirique validée en principe, pas comme preuve générale ; une calibration à α = 0,05 ne démontre rien aux seuils extrêmes de Holm. | § 6.3 |
| B9c | Aucune solution validée : les familles à dénominateur d'hypothèse rendent « inférence non estimable » ; les options vont en recherche. | § 2.1 d, § 6.3 |
| O1 | **C04** : lignes fantômes → insertions comptées (30/11, tranche 4) | § 2.4 d |
| O2 | **C10 + P20** : seuil inclusif ou strict, unique pour boîtes et empans ; θ_m → inclusif (2·\ (30/11, tranche 4) | § 2.4 d |
| O3 | **C11** : jugement d'un jeton en calibration → alignement LCS (30/11, tranche 4) | § 2.4 d |
| O6 | **H2** : `shapely` → boîtes, faute de consommateur exigeant des polygones (30/11, tranche 4) | § 2.4 d |
| O12 | **Séparateur de blocs** de la projection unique → `\n` (30/11, tranche 4) | § 2.4 d |
| O13 | **Filiation sous transformation géométrique déclarée** (redressement, recadrage) → hors 1.0 : sans géométrie identique, pas de filiation (N6) (30/11, tranche 4) | § 2.4 d |
| O14 | **Groupe non ordonné dans la vue texte** (N7) : ordre géométrique canonique (retenu) ou appariement des membres à l'hypothèse avant concaténation → ordre canonique en 1.0, publié dans la fiche de la vue ; `fca` comme lecture insensible à l'ordre ; appariement des membres seulement si un consommateur l'exige (30/11, tranche 4) | § 2.4 d |
| Q1 | **Principales et secondaires** (B4) → deux familles, chacune corrigée par Holm ; secondaires publiées comme telles ; pas de procédure hiérarchique (30/11, tranche I) | § 2.1 d |
| O4 | **C17** (résiduel) : stdlib et interpréteur, `dlopen` des sous-processus → stdlib non hachée, version de l'interpréteur dans l'environnement ; limite `dlopen` écrite (tranche 3, close le 30/11) | § 2.3 |
| O7 | **H4** : images IIIF → empreinte obligatoire, octets selon la licence (tranche 3, close le 30/11) | § 2.3 |
| O8 | **H5** : faces des capacités d'archive et des modes → options de `cinoc run` ; web `front-absent` déclaré (tranche 3, close le 30/11) | § 2.3 |
| O9 | **Authenticité** → ancrage de l'empreinte racine en 1.0 ; signature hors 1.0 (tranche 3, close le 30/11) | § 2.3 |
| O10 | **Mutualisation** par défaut → reflink, sinon copie ; lien dur sur option (tranche 3, close le 30/11) | § 2.3 |
| O11 | **Archives S30/S31** → script de conversion ponctuel hors produit, ou réexécution des parties gratuites (tranche 3, close le 30/11) | § 2.3 |

Décisions antérieures, toujours en vigueur :
- BagIt ;
- Hypothesis ;
- plancher SciPy ;
- rupture du schéma `RunResult` ;
- enregistrements par étape ;
- persistance atomique immédiate ;
- RO-Crate reporté à la publication ;
- fan-out multipage à image unique refusé en 1.0.

### 6.2 Encore ouverts (aucun ne bloque 1a ni 1b)

| # | Question | Tranche | Recommandation |
|---|---|---|---|
| O5 | **C19** : plan d'expérience | hors code | témoin obligatoire ; `max_tokens` aligné ou montré non limitant ; recopie `repetition-1 → 2…5` retirée |

### 6.3 Recherche (sans échéance de livraison)

| # | Sujet | État au moment de la révision n° 6 |
|---|---|---|
| R1 | **Procédure pour les familles à dénominateur d'hypothèse** (F1, MER, cMER, exactitudes, précisions, τ) : BA percentile, bootstrap-t apparié, diagnostic de queue | Niveaux mesurés (`d1_d3_options.py` (2), chiffres inchangés après correction du générateur ; revue n = 25 / lognormal n = 60 / lognormal n = 100) :<br>• BA : 0,062 / 0,082 / 0,073 ;<br>• bootstrap-t : 0,055 / 0,071 / 0,060 ;<br>• BA + kurtosis ≤ 10 : 0,062 / 0,075 / 0,063 ;<br>• bootstrap-t + kurtosis ≤ 10 : 0,055 / 0,062 / 0,054.<br>La revue mesure BA jusqu'à 0,096 (§ 8.2). Aucune n'est validée (B9c). |
| R2 | **Critère de calibration** : tolérance sur le niveau vrai, nombre de simulations | Proposé : borne de Clopper-Pearson à 95 % ≤ τ_niveau = 0,06, avec N ≥ 4 600 jeux retenus par case. C'est une calibration en principe, pas une preuve (B9b). Elle ne dit rien des seuils extrêmes de Holm, α/m. |
| R3 | **Diagnostic d'influence** propre aux ratios à dénominateur d'hypothèse, au-delà de Kish(réf) (B9a) | à concevoir |
| R4 | **IC marginaux** d'un pipeline, IC de l'ECE, IC des quantiles (A13) | aucune procédure validée ; pour les quantiles, la piste est le tirage par documents (P3) |
| R5 | **Puissance** perdue par la non-estimabilité | chiffrée par la revue : MER n = 20, 0,43 → 0 sous Kish(den) ; corrélé n = 30, 0,41 → 0,08 ; à mesurer sous la règle finale |

---

## Annexe : historique des révisions 1 à 5

Ces tables sont conservées telles qu'elles ont été arrêtées à chaque révision. Leurs chiffres et leurs recommandations ont été remplacés par le corps du document et par les arbitrages de la révision n° 6 (§ 6.1).

### Révision n° 5 (clôture de la révision n° 4, `REVUE_CONTRATS.md` § 8)

La revue conclut que rien n'empêche la tranche 1a, sauf le paramétrage de B9. Un script a été ajouté : `revision2_verifications/d1_d3_options.py`, 2 000 jeux par case, qui reprend les générateurs de la revue.

| Point | Section | Ce qui change |
|---|---|---|
| **D3** échappatoire par invention | § 2.1 d, A3, B9a | Le diagnostic porte sur des **quantités de référence**, les mêmes pour les deux pipelines : n_eff_réf = (Σ r_d)² / Σ r_d². r_d vaut tp+fn pour les F1 et rappels, n_réf pour les taux d'édition, MER et exactitudes, la taille de la référence (mots, entités, régions, paires ordonnées) pour les précisions et τ, et le nombre de mots de référence pour l'ECE. Ce diagnostic ne dépend d'aucune sortie et ne peut donc pas être contourné. Vérifié sur l'exemple de la revue : B, qui invente 2 000 entités, reste jugé (Kish(réf) = 40, aucun réplicat de signe contraire sur 4 999, soit p < 2·10⁻⁴), alors que Kish(den) tombait à 1,4 (chiffres du générateur corrigé en révision n° 6). Effet secondaire : pour MER à n = 20 (n_réf constant), Kish(réf) = n = 20, donc la comparaison redevient publiable. La perte de puissance chiffrée par la revue (0,43 → 0) disparaît par construction pour ce cas. |
| **D4** seuils de SF sans Holm | § 2.1 d, A3, B4 | Seuil écrit à l'échelle de la famille. Holm compare la plus petite p à α/m : **un rejet est possible dans une famille de taille m ssi max_i n₀,i ≥ 1 + log₂(m/α)**. Le test i n'est jamais rejeté si 2^(1−n₀,i) > α. La phrase sur Dresden est corrigée : avec la famille par défaut B4 sur `dresden.yaml` (m = 720), il faut **n₀ ≥ 15** ; les 10 pages Dresden **ne permettent aucun rejet** (p minimale corrigée 1,0, `r4_sf_holm_dresden.py`). Chaque campagne publie le n₀ requis par sa famille. **La composition de la famille (B4) décide donc directement de ce qui est publiable.** |
| **D2** critère d'A3 dépendant du nombre de simulations | A3, B9b | Le critère porte sur le **niveau vrai** : tolérance τ_niveau. Règle de décision : une case passe si la borne supérieure unilatérale à 95 % (Clopper-Pearson) du taux de rejet observé est ≤ τ_niveau, avec un nombre de jeux retenus N tel qu'un niveau vrai de 0,05 passe avec une probabilité d'au moins 0,9 lorsque τ_niveau = 0,06 : **N ≥ 4 600** par case. Calcul binomial exact de Clopper-Pearson : 0,905 à 4 600, 0,886 à 4 400. Un niveau vrai de 0,06 n'est accepté qu'avec une probabilité ≤ 0,05, à tout N, par construction. Les valeurs sont proposées, non décidées (B9b). |
| **D1** BA anticonservateur sous queue lourde | § 2.1 d, B9c | Rien n'est décidé. Les options sont présentées dans B9c avec leur niveau mesuré (Kish(réf) ≥ 20, 2 000 jeux, erreur Monte-Carlo ≈ 0,005-0,006), sur la revue (n = 25) puis le lognormal (n = 60 et 100) :<br>• (a) BA tel quel : 0,062 / 0,082 / 0,073 ;<br>• (b) **bootstrap-t apparié** (studentisé par l'écart-type linéarisé, une seule linéarisation pour tous les ratios de sommes ; p et IC des mêmes réplicats) : 0,055 / 0,071 / 0,060 ;<br>• (c) BA + diagnostic de queue (kurtosis des tailles de référence ≤ 10) : 0,062 / 0,075 / 0,063, avec 35 % à 65 % de jeux refusés sur le lognormal ;<br>• (b)+(c) : 0,055 / **0,062** / **0,054**. |

**Prêts pour la tranche 1a** (tests rouges dès maintenant) : M1, M2, M3, M6, A4, A5, A8, A9, A10, A13 ; et **A3**, avec les sept scénarios de la revue (§ 8.2) et ceux de `d1_d3_options.py`. Le correctif d'inférence des familles à dénominateur d'hypothèse attend B9a-c. SF, les rangs et Holm n'attendent que B4 (taille de la famille).

### Révision n° 4 (clôture de la révision n° 3, `REVUE_CONTRATS.md` § 7)

La revue lève 6 points de la révision n° 3 (N2, N3, N4, N5, N7, N8). Elle en lève 2 en partie, N1 et N6, et relève 5 contradictions nouvelles. Toutes sont traitées et **aucune n'est rejetée**. Deux scripts ont été ajoutés dans `revision2_verifications/` :
- `c1_c2_levier_calibration.py` : 5 scénarios, 8 valeurs de n, 600 simulations par case ;
- `n5_resolution_sans_import.py`.

Les 7 scripts `r3_*.py` de la revue deviennent des tests des tranches indiquées.

| Point | Section | Ce qui change |
|---|---|---|
| **C1** PS hors niveau sous fort levier (0,35-0,54) et dénominateurs lognormaux (0,10-0,14) | § 2.1 d, A3, B9 | **PS est retirée du contrat.** Sous le seuil du diagnostic, aucune procédure ne tient, ni PS ni BA (C2). Au-dessus, BA tient et fournit en plus l'IC. Les familles à dénominateur d'hypothèse n'ont donc qu'une procédure, BA, conditionnée au diagnostic. |
| **C2** BA hors niveau sous levier et lognormal, même à n = 50-100 | § 2.1 d, A3, B9 | **Diagnostic de levier déclaré** : taille effective de Kish n_eff = (Σ_d den_d)² / Σ_d den_d², calculée pour chaque pipeline de la paire, et l'on garde le minimum. On a toujours n_eff ≤ n, et n_eff ≈ 1/(part maximale) quand une unité domine. La p et l'IC de BA ne sont publiés que si **n_eff ≥ 20**, quel que soit n ; sinon « non estimable (levier ou effectif) ». Valeur calibrée sur les scénarios à levier borné (F1, levier r0 = 10, lognormal, MER) : au seuil 20, aucune case ne dépasse α + 3 erreurs Monte-Carlo, ni pour BA ni pour PS. La case la plus serrée est F1 à n = 50 (BA 0,073 pour une borne de 0,077). À 15, des cases dépassent : F1 n = 20 (BA 0,108) ; levier r0 = 60 à n = 100 (BA 0,116). Le scénario à levier **non borné** (r0 = 60) est déclaré non estimable dans 100 % des jeux jusqu'à n = 100 (n_eff médian 16,7). Le seuil sur n_eff remplace n_min, puisque n ≥ n_eff ≥ 20. |
| **C3** seuil « n ≤ 5 » de SF | § 2.1 d, A3 | Deux comptes distincts. **Rejet possible** ssi n₀ = #{unités à r_d(0) ≠ 0} ≥ 6, car la p minimale vaut 2^(1−n₀). **IC borné** ssi m = #{unités à n_d > 0} ≥ 6, car p(δ → ±∞) → 2^(1−m). Dans le contre-exemple n = 8 dont 3 pages vides, p(0) = 0,016 rejette, mais m = 5 donne un IC non borné, et c'est ce qui est publié. **Avec au plus 5 unités** (les 5 grappes BNL), **aucun Δ d'aucune famille ne peut être déclaré significatif** : SF a p ≥ 2^(1−5) = 1/16, BA est non estimable (n_eff ≤ 5 < 20), et la PS retirée aurait eu p ≥ 2/32. La même borne vaut pour le Wilcoxon de la paire. |
| **C4** paire héritée hors de l'optimum quand la VT se recouvre | § 2.4 a, M8 | Choix : **les paires héritées sont fixées avant l'optimisation**, qui ne porte que sur les régions restantes. Une filiation démontrée par les empreintes, avec une géométrie identique, est une preuve de correspondance (arbitrage 6) ; elle prime sur une coïncidence géométrique. La phrase « appartient toujours à un optimum » est retirée, de même que le critère 4. Invariant M8 : sans filiation, l'optimum est égal à l'énumération ; sous filiation, les paires héritées plus l'optimum de l'énumération sur le reste. Dans `r3_n6_heritage_hors_optimum.py` (b), `region_cer` vaut 0,76 (paire gardée) et non 0,84. |
| **C5** « invention hors référence » | § 2.1 c, A4 | Calculée sur le **support apparié** de la paire, et sur le support global pour le tableau. La couverture des pages sans référence est publiée par pipeline. L'unité inventée est déclarée par famille : insertions pour les taux d'édition, MER et exactitudes ; fp pour les F1 et rappels ; texte d'hypothèse non apparié pour le texte par région. Pour les proportions à dénominateur de référence (`numseq_*`, `searchability`, `diacritic_err`, `mufi_err`, `hcpr`, préservation, couvertures), elle est « **non définie** » : leur statistique ne compte aucune unité de l'hypothèse. Leur macro reste publié, avec la mention « insensible à l'invention par construction ». |
| Remarque `find_spec` (N5) | § 2.2, § 2.3 c | `importlib.util.find_spec("pkg.sub")` importe `pkg`. La résolution interroge donc les chercheurs de `sys.meta_path`, composant par composant, avec les `submodule_search_locations` du parent, sans l'importer. Vérifié : un `__init__` à effet de bord n'est pas exécuté, et `cinoc.evaluation.metric`, installé en éditable, est résolu sans importer `cinoc`. Limite écrite : un paquet qui modifie son `__path__` dans son `__init__` est résolu statiquement, et l'observation porte l'étiquette `resolution_statique`. |
| N1 (partiel) | § 2.1 d | levé par C1, C2, C3 |
| N6 (partiel) | § 2.4 a | levé par C4 |

**Prêts pour la tranche 1a** (tests rouges dès maintenant) : M1, M2, M3, M6, A4, A5, A8, A9, A10, A13. **A3** l'est aussi, B9 étant reformulé ci-dessus ; le correctif d'inférence attend la décision du mainteneur sur B9.

### Révision n° 3 (clôture de la revue, `REVUE_CONTRATS.md` § 6)

La revue lève 25 points de la révision n° 2, en lève 6 en partie (R4, R5, R11, P4, P10, P11) et relève 8 contradictions nouvelles. Toutes sont traitées ci-dessous et **aucune n'est rejetée**. Trois scripts ont été ajoutés :
- `revision2_verifications/n1_n2_procedure_unique.py` (N1, N2) ;
- `revision2_verifications/n8_wilcoxon_methode_explicite.py` (N8) ;
- les scripts `r2_*.py` de la revue, qui deviennent des tests des tranches indiquées.

| Point | Section | Ce qui change |
|---|---|---|
| **N1** niveau de l'inversion du bootstrap aux petits n (0,188 à n = 5, 0,117 à n = 10) | § 2.1 d, A3 | *(Remplacé en révision n° 4 par C1-C3 : PS retirée, n_min remplacé par le diagnostic de levier.)* Procédure fixée selon la famille et n, l'effectif des unités de rééchantillonnage (grappes si elles sont déclarées). **Dénominateur fixé par la référence** : changement de signe exact, valable à tout n (rejet sous H0 mesuré à 0,000 à n = 5 et 0,037 à n = 10). Quand 2^(1−n) > α, soit n ≤ 5, on publie « aucun rejet possible ; IC non borné ». **Dénominateur d'hypothèse** : si n ≥ n_min = 30, bootstrap apparié, avec un niveau mesuré de 0,050 à n = 30 et 0,061 à n = 50, mais 0,087 à n = 20. Si n < n_min, p par **permutation studentisée** (rejet mesuré entre 0,000 et 0,060 pour n de 5 à 30) et **pas d'IC** (« IC non estimable : n < 30 »). n_min et le jeu de scénarios de calibration sont l'arbitrage bloquant B9. Le BNL à 5 grappes et le Dresden à 10 pages sont donc dans le régime petit n. |
| **N2** p et IC contradictoires pour un même Δ | § 2.1 d, A3 | **Une seule procédure par Δ.** Changement de signe : l'IC est l'**inversion du même test**, {δ : p(δ) > α}, sous un modèle d'effet de taux constant. Mesuré sur 800 jeux : l'IC est toujours d'un seul tenant, et p et IC ne se contredisent jamais. Bootstrap : p et IC percentile (`quantile(method="inverted_cdf")`) viennent des **mêmes réplicats** ; aucune contradiction sur 6 000 jeux. Sous n_min, le seul objet publié est la p de permutation. |
| **N3** A4 faux | § 2.1 c, A4 | A4 dit désormais que le macro **ne voit pas** l'invention sur un document hors de D^M. Elle est visible au **micro** (insertions, fp) et dans une analyse dédiée, « invention hors référence » : par pipeline, nombre de documents sans référence à sortie non vide, et somme des unités inventées. |
| **N4** clé en deux temps incomplète | § 2.2, § 2.3 c ; I1, F3 | La validation porte sur toute la partie **calculée** de la définition (sources de la brique, fichiers de poids) **et** sur l'environnement. Chaque module est **résolu par son nom** dans le processus courant (`importlib.util.find_spec(nom).origin`), puis haché et comparé à l'empreinte enregistrée sous ce nom, et non sous un chemin. De même, les poids sont résolus par les réglages effectifs et les binaires par `shutil.which`. |
| **N5** définition dépendante des modules chargés | § 2.3 c, d ; I3, I5 | La définition hache les sources **sur disque** : tous les `.py` du paquet déclaré par la brique et de sa fermeture d'imports **statique** (graphe AST, résolu par `find_spec` sans exécuter), limitée à sa distribution. Pour le protocole, ce sont tous les `.py` sur disque de `cinoc.domain`, `cinoc.formats` et `cinoc.evaluation` (fermeture statique d'`evaluation`), plus les profils de normalisation. Le résultat ne dépend pas de ce que le processus a chargé. Ce qui est chargé ne sert qu'à l'**environnement**. |
| **N6** filiation trompée par un échange d'ids | § 2.4 a, M8 | Sous héritage, une paire par id n'existe que si la géométrie de l'hypothèse est **identique** à celle de la VT de même id (boîte et polygone égaux). L'id n'intervient alors **qu'en 4ᵉ critère**, entre des ex æquo exacts des trois premiers. L'optimum reste celui de l'énumération (M8). Dans le contre-exemple, les géométries échangées ne sont plus identiques, donc l'optimum géométrique s'applique et `region_cer` = 0. |
| **N7** linéarisation d'un groupe non ordonné | § 2.4 b, M7 | Convention écrite : la vue texte linéarise les membres d'un groupe non ordonné dans un **ordre géométrique canonique** (y0, x0 de leur boîte), jamais dans l'ordre de déclaration XML. Un membre sans géométrie est rangé en dernier par id, et l'observation porte l'étiquette `order_by_id`. Invariant : permuter les déclarations ne change ni la projection ni le CER. La vue texte pénalise donc la liberté que laisse la VT, ce que publie la fiche de la vue. La métrique insensible à l'ordre des lignes est `fca`, qui apparie les lignes par le hongrois. L'appariement des membres avant concaténation reste ouvert (O14). |
| **N8** `method="auto"` de scipy mal décrit | § 2.1 d, A5, B5 | Ce que fait réellement scipy 1.18.1 (`_wilcoxon.py`, l. 128-242) : n > 50, asymptotique ; n ≤ 50 sans zéro ni ex æquo, loi exacte ; zéros ou ex æquo et n ≤ 13, énumération des 2^n ; zéros ou ex æquo et 13 < n ≤ 50, asymptotique avec correction de continuité. **Contrat** : `method=PermutationMethod` explicite, énumération exacte si 2^n ≤ 2^16, sinon 99 999 échanges avec une graine déclarée. Vérifié égal à une énumération écrite à la main sur rangs moyens (n = 7 : 0,2656, alors que `method="exact"` donne 0,2188 ; n = 20 : 0,4366, alors que `auto` donne 0,4271). |
| R4 (partiel) | § 2.1 d | levé par N1 et N2 |
| R5 (partiel) | A4 | levé par N3 |
| R11 (partiel) | § 2.4 a | levé par N6 |
| P4 (partiel) | B5 | levé par N8 |
| P10 (partiel) | § 2.2 | levé par N4 |
| P11 (partiel) | § 2.3 c-d | levé par N5 |
| Remarque P17 (coût du ppcm) | § 2.4 a | Calcul exact par **composante connexe** du graphe d'admissibilité. Le dénominateur commun ne porte que sur les unions des paires **admissibles** de la composante. |
| Remarque : un seul emplacement pour les scripts | en-tête | `revision2_verifications/` seulement |

### Révision n° 2 (revue adverse `rapports/REVUE_CONTRATS.md`)

Les 23 contre-exemples de la revue se reproduisent sur la copie (`run_all.sh` : 23/23). **Aucun point n'est rejeté.**

Trois points sont acceptés avec une précision vérifiable :
- **P1** : le départage canonique est calculé et vérifié (`revision2_verifications/p1_departage_canonique.py`) ;
- **R4** : niveau mesuré par `revision2_verifications/r4_bootstrap_niveau.py`, complété en révision n° 3 par N1 et N2 ;
- **R10** : la résolution des bibliothèques d'un binaire est précisée.

| Point | Section | Ce qui change |
|---|---|---|
| **R1** `fsum` non associatif | § 2.1 a, M6 | Statistiques réelles stockées **exactes** : entiers quand la grandeur est discrète (jetons, ns, micro-unités), sinon `Fraction`. Combinaison = addition exacte ; une seule conversion en flottant, à la finalisation. Propriété : pour toute partition et tout ordre des documents, la statistique combinée est égale (`==`). |
| **R2** régions de référence non appariées | § 2.1 a, M4 | Le numérateur compte aussi le texte des régions de référence non appariées (suppressions), comme le code actuel (`layout.py:103-108`). |
| **R3** ordre partiel | § 2.4 b, M5 | `LayoutPage.reading_order` devient un arbre de groupes ordonnés et non ordonnés (domain, couche 1). Le τ ne compte que les paires que la référence ordonne. M5 passe en tranche 4. |
| **R4** inférence du Δ micro | § 2.1 d (table par famille), A3 | Permutation (changement de signe) seulement si le dénominateur est fixé par la référence. Sinon, bootstrap apparié par document, et p par inversion du bootstrap. Niveau mesuré sur le scénario de la revue : 0,063 (n = 30 et 100, 300 simulations) contre 0,30 pour la permutation. La H0 de chaque test est nommée. |
| **R5** support macro | § 2.1 c, A4, A6 | D^M est fixé **par la référence** (n_réf > 0, ou tp + fn > 0), le même pour tous les pipelines. Pas de macro publié quand le scalaire dépend de l'hypothèse (précisions, τ). |
| **R6** `partial`/`truncated` imputés en silence | § 2.1 b, e ; A1, A2, A7 | La part manquante porte un motif d'axe 3 (`partial_output`, `truncated_output`). L'observation est exclue par défaut et notée telle quelle sous la seule sensibilité `empty_page`, qui couvre toute part manquante. |
| **R7** jiwer sur référence vide | M1 | « Égal à jiwer quand Σ n_réf > 0, pour S+D+I seulement ». Les écarts volontaires sont écrits : jiwer rend `cer([""], ["xyz"]) = 3` et `cer([""], [""]) = 0` ; Cinoc rend « indéfini ». |
| **R8** oracle NER | M3, M8 | nervaluate est retiré. L'oracle devient l'énumération exhaustive de l'appariement par IoU d'empan, la règle même de Cinoc. Constat associé : l'appariement NER actuel est glouton (`ner.py`, `align_entities`), donc il passe sous l'appariement unique de K5. |
| **R9** différence de `sys.modules` | § 2.3 c, I1 | Instantané du **processus entier** à la fin de chaque étape : modules hors stdlib et bibliothèques partagées mappées. C'est une sur-approximation sûre, indépendante de l'historique, mémoïsée par run. |
| **R10** binaire coquille | § 2.3 c, I1 | Sont hachés l'exécutable **et** les bibliothèques qu'il charge (`ld.so --list` sous Linux, `otool -L` sous macOS ; Cinoc exécute déjà ce binaire, donc aucune frontière de confiance nouvelle). La sortie complète de `--version` reste tracée. |
| **R11** filiation déclarée | § 2.4 a, M8 | La filiation est **vérifiée** : chaîne d'empreintes jusqu'à la VT, plus déclaration du module, plus id identique **et** paire admissible. Les ids ne font que choisir parmi des paires admissibles. `region_detection` est `not_applicable` quand les régions sont héritées de la VT. |
| **P1** départage S/D/I | § 2.1 a, M1 | Règle canonique : parmi les alignements optimaux, **maximiser S**. Les comptes (S, D, I) deviennent uniques et indépendants de la bibliothèque. Calcul : deux appels `rapidfuzz` (distance d, distance pondérée W avec (K, K, K−1), K = \|r\|+\|h\|+1, S = K·d − W). Vérifié contre une DP lexicographique sur 3 000 cas. |
| **P2** réplicats dégénérés | § 2.1 d, A3 | Un réplicat dont la finalisation est indéfinie est écarté et compté. Au-delà d'un taux ε, IC et p sont « non estimables ». Méthode percentile nommée (§ 6, B2). |
| **P3** quantiles | § 2.1 a, A13 | La statistique d'un document est le multi-ensemble de ses lignes ; on tire des **documents**. |
| **P4** analyses de rangs | § 2.1 d, A5, A9 | `zero_method` et `method` fixés (§ 6, B5). Rangs calculés sur des scalaires exacts (`Fraction`, convertis une fois). Friedman seulement si k ≥ 3. « Non calculé » si la variance est nulle, et le test garde sa place dans la famille. |
| **P5** grappes et ordre | § 2.1 d, A8 | Les grappes sont triées par le plus petit id de document qu'elles contiennent : en singletons, l'IC est identique bit à bit à l'IC par document. |
| **P6** grappes et répétitions dans l'inférence | § 2.1 d, A8 | Une répétition n'est jamais une unité d'inférence ; la grappe d'une répétition est son document. Sous grappes déclarées, les analyses de rangs portent sur les moyennes par grappe, ou ne sont pas publiées. |
| **P7** VT non transcrite | § 2.1 b, A2, M1, M4 | Axe 1 : `not_transcribed`, déclaré par l'importeur, distinct d'une référence vide (page blanche). Hors des attendus. |
| **P8** ordres appariés intransitifs | § 2.1 c, A6 | Les ordres appariés ne composent pas un classement. Seul le support global trie. |
| **P9** reprise d'un record `partial` | § 2.2, F3 | Seuls les records `ok` et `truncated` (cause de la coupure incluse dans la clé) sont réutilisables en `resume`. `partial` et `failed` sont retentés ; ils ne sont relus qu'en `rescore`. |
| **P10** clé circulaire | § 2.2, § 2.3 c, F3 | Clé en deux temps : **recherche** sur la partie déclarée et les entrées consommées ; **validation** du record trouvé sur l'environnement enregistré à la première exécution. |
| **P11** protocole dépendant de la plateforme | § 2.3 c, d ; I3, I5 | Deux identités : **définition** (portable : sources `.py`, réglages, profils, Unicode, règles de calcul) et **environnement** (extensions compilées, bibliothèques, plateforme). Elle est enregistrée, qualifie une reproduction sans la bloquer, et sert à valider le cache sur la même machine. |
| **P12** `ObservationId` dépendant du corpus | § 2.3 d, I3 | Les VT du corpus sortent de l'identité du protocole. L'`ObservationId` ne contient que la VT de son document. `CorpusIdentity` est séparée. |
| **P13** BagIt : fichiers hors manifeste, liens durs, 0444 | § 2.3 b, e ; I6, F7 | Tout le contenu est sous `data/`. Tout fichier non listé dans un manifeste est refusé. Un « lien » est un lien symbolique ou un fichier avec `st_nlink > 1` hors option. Le mode 0444 n'est pas présenté comme une protection. |
| **P14** durabilité | § 2.2, F5 | Ordre imposé : `fsync` des blobs → record écrit et `fsync` → `os.replace` → `fsync` du répertoire. |
| **P15** poids | § 2.3 c | Les fichiers de poids chargés sont hachés, pas seulement le commit du Hub. |
| **P16** ex æquo géométriques | § 2.4 a, M8 | 3ᵉ critère lexicographique : Σ distance d'édition des textes appariés ; ensuite l'ordre géométrique canonique, sans le texte. |
| **P17** IoU flottante au seuil | § 2.4 a, M8 | Admissibilité en arithmétique exacte : 2·\|∩\| ≥ \|∪\| en entiers, dans un repère commun, en `Fraction` si les dimensions des pages diffèrent. |
| **P18** justification Kirillov | § 2.4 c, § 6 | Justification retirée. Les relations de fusion et de scission entre régions de VT qui se recouvrent sont `not_applicable` (`ref_overlap`), et leur nombre est publié. |
| **P19** `line_identity_*` sans filiation | § 2.4 a, M4 | Applicables seulement sous filiation vérifiée des lignes ; `not_applicable` sinon. |
| **P20** deux conventions de seuil | § 2.4 a, § 6 (O2) | Un seul appariement et une seule règle d'admissibilité pour les boîtes et les empans NER. |

Les deux mécanismes à re-spécifier, signalés par la revue, sont l'**inférence du Δ micro par famille** (R4, § 2.1 d) et l'**identité d'exécution** (R9, R10, P10, P11, § 2.3 c-d). Le correctif le plus transversal, **R5**, est propagé dans K2 et dans A4 à A6.

### Révision n° 1 (rappel)

Statistiques par famille (point 1) · micro et macro chacun avec son inférence, rangs à part (2) · quatre axes (3) · trois supports (4) · propriétés par métrique (5) · clé sur artefacts consommés et répétitions (6) · intégrité contre authenticité, liens, fichiers exécutés (7) · appariement lexicographique et filiation (8) · relecture, reproduction et réévaluation (9) · familles de Holm a priori (10).

Décisions rendues et intégrées :
- BagIt ;
- Hypothesis (extra `dev`) ;
- `scipy>=1.15` ;
- rupture du schéma `RunResult` (v6, un JSON antérieur est re-noté depuis son archive) ;
- enregistrements par étape ;
- persistance atomique immédiate ;
- RO-Crate reporté à la publication ;
- refus du fan-out multipage à image unique en 1.0 ;
- K1 et K2 conçus ensemble.
