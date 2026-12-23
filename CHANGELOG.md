# Changelog

Tous les changements notables de Cinoc. Format inspiré de
[Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) ; versionnage SemVer.
La version est dérivée des tags git (`setuptools_scm`) ; le journal **décisionnel
granulaire** vit dans [`MIGRATION_PLAN.md`](MIGRATION_PLAN.md).

## [Non publié]

Préparation de la `1.0.0` : réécriture propre de Picarones sous le nom **Cinoc**,
architecture en 8 couches concentriques vérifiée mécaniquement, moteur de
benchmark déterministe, et **toutes** les familles de métriques jugées utiles.

**Aucune version n'est publiée** : le dépôt ne porte aucun tag. La décision de
publier, et son moment, appartiennent au mainteneur.

Pour qui suivait déjà la branche `main`, les changements qui cassent un usage
existant sont réunis sous **Ruptures**, juste en dessous ; les sections
suivantes ne les répètent pas.

### Ruptures (pour qui suivait `main`)

**Installation**

- `pytesseract` et l'extra `[tesseract]` disparaissent : Cinoc lance le binaire
  `tesseract` lui-même, seul le binaire est requis.
- Les SDK des moteurs distants sont épinglés par majeure : `openai>=3,<4`,
  `anthropic>=2,<3`, `mistralai>=3,<4`.
- `pydantic>=2.10` (les sommes exactes de la calibration sont des
  `fractions.Fraction`, D-313).
- `OPENAI_BASE_URL` n'est plus lue (un avertissement le dit si elle est posée) :
  un serveur compatible OpenAI se règle par instance, dans la spec.

**Ce que mesurent les chiffres**

- **`RunResult` passe au schéma 9 (D-454).** L'analyse `error_shares` (voir
  *Ajouté*) entre dans l'union des analyses. Aucune valeur existante ne change, mais
  la règle est celle des schémas précédents : un JSON d'un autre schéma (le 8
  compris) est **refusé** à la lecture, sans conversion — « Re-notez le run depuis
  son archive » (`cinoc run --resume-dir <archive> --offline`) ; `compare.js` attend
  le 9. Les trois `RunResult` de `campaigns/2026-11-26-reference/v8/` et
  `deploy/reports/demonstration.json` n'ont reçu que ce changement d'une ligne
  (`schema_version`), rien n'a été re-noté ; leurs empreintes sont dans
  `PROVENANCE.md`.

- **Inférence conditionnelle (refonte des contrats, tranche I, D-313).** Une p ou
  un IC n'est *confirmatoire* que pour une comparaison que la spec a **déclarée
  avant l'expérience** (`evaluation.hypotheses` : familles `primary` et
  `secondary` de `(view, metric, estimand, pair)`, plus une `seed`), par une
  procédure validée — le **changement de signe exact** par unité (document, ou
  grappe déclarée), Holm par famille, IC par inversion du même test — ; le payload
  `paired_inference` publie le Δ, la p, la p corrigée, l'IC, les unités, le
  diagnostic de levier et, par famille, `m` et le `n₀` requis. Le Δ micro à
  dénominateur d'hypothèse (exactitudes, F1, MER, cMER, précisions…) est « non
  estimable » : son Δ ponctuel est publié avec son motif. Sans déclaration, aucune
  p corrigée : la famille exhaustive par défaut (720 tests sur `dresden.yaml`)
  disparaît ; `--analyses toutes` ajoute les lignes exploratoires. Les analyses de
  rangs (Wilcoxon par paire, Friedman, Nemenyi par permutation exacte, `rank_analyses`)
  ont leur payload propre. **Supprimés** : l'ancien payload `inference`, les IC
  bootstrap par pipeline (`micro_ratio_ci`, `PipelineInterval`), `MIN_SUPPORT`, la
  famille de Holm « tests calculés », le dot plot du CER, et le scalaire
  `significance_p` avec `RunResult.cross_engine` et `MetricScore.status` (aucun
  lecteur dans le produit : la p de l'analyse globale est celle de la ligne
  `rank_analyses`). Les campagnes déclarent
  leur famille. `scipy>=1.15`.
  Contre-expertise de la tranche I : SF en **arithmétique exacte** (macro compris, sans
  tolérance flottante) ; `n_nonzero` remplace `n_informative` (« aucun rejet possible » ssi
  2^(1 − n_nonzero) > α/m) ; les rangs portent sur les agrégats par grappe et sur des
  unités triées par id ; le Wilcoxon retire les différences nulles avant la permutation,
  énumérée ou tirée (coût borné par les non-nulles), le tirage par lots de 1 000
  (`PERMUTATION_BATCH`, mémoire en O(lot × n), p inchangée) ; l'effectif du test se
  nomme par son unité (« n=4 grappes », « n=12 documents ») ; sous la pondération `document`
  avec grappes, le rapport nomme le nombre (moyenne par document) et dit à part que
  l'unité du test est la somme par grappe ; la matrice tirée n'est plus mise en cache ; les specs BNL
  déclarent la page ALTO source de chaque page, README de la campagne : la famille est
  déclarée après S30. L'étiquette d'une catégorie NER est la graphie la plus
  fréquente de la VT. Un `RunResult` v7 qui porte l'ancien payload
  `inference` ne se relit plus : on le re-note depuis son archive.
- Le banc est **rapide par défaut** : seules les métriques déclarées sont
  calculées. Les analyses (inférence détaillée, bilans de correction, décisions
  du correcteur…) se réclament par `analyses: "toutes"` dans la spec,
  `cinoc run --analyses toutes`, ou la case *Mode détaillé* de la page.
- La vue `texte` compare désormais sous une normalisation par défaut : NFC,
  caractères invisibles retirés, tout blanc (sauts de ligne compris) réduit à
  une espace, bords retirés. Une seconde vue `texte (lignes)`, où le saut de
  ligne compte, s'ajoute quand la vérité terrain tient sur plusieurs lignes.
  Les CER d'avant, calculés sur le texte brut, ne se comparent pas à ceux-ci.
- Une unité en échec est enregistrée, **exclue** de la moyenne et montrée
  (n notés / n attendus à côté de chaque agrégat) ; elle comptait jusqu'ici
  comme une absence muette.
- La métrique `hallucination` s'appelle `unanchored_trigrams` (même calcul) ;
  un ancien score se relit sous son ancienne clé, sans glossaire, et
  `cinoc compare` ne l'apparie pas au nouveau nom. Le champ
  `n_hallucination_heavy` du bilan de correction devient `n_heavy_insertion`,
  et un bilan d'avant est refusé.
- Seules les métriques **établies** classent les moteurs et entrent dans les
  tests de significativité ; les métriques adaptées et exploratoires passent
  dans une table *Diagnostic*.
- Le test affiché est corrigé de Holm sur les tests du run, et le post-hoc ne
  dit que ce qu'il sait.
- **Statistiques suffisantes** (refonte des contrats, tranche 1a, D-313) :
  chaque observation porte les comptes de sa famille — (S, D, I, n_réf),
  (erreurs, n_réf), (tp, fp, fn) ou (k, n) — et l'agrégat d'un moteur est la
  métrique calculée sur leur **somme**, non plus une moyenne pondérée des
  valeurs par document. Valeurs qui changent, et pourquoi :
  - une page à **référence vide** entre au CER, au WER, à `ins_rate`,
    `del_rate`, `cer_diplo`, `region_cer` et `line_identity_cer` du corpus par
    ses insertions (elle en était exclue) ; son propre scalaire est
    **indéfini** (il valait 1 ou 0) ; un corpus entièrement vide a un CER
    indéfini, le total des insertions publié ;
  - les comptes S, D, I sont **canoniques** (parmi les alignements de coût
    minimal, celui qui maximise S) : `ins_rate`, `del_rate`, MER et cMER
    changent sur les alignements ex æquo (« a b »/« b a » : MER 1,0, jiwer
    0,667), CER et WER jamais ;
  - F1 NER, `region_detection` et `bow_f1` au corpus sont le F1 des comptes
    cumulés ; un document sans entité de référence apporte ses faux positifs ;
    une catégorie seulement prédite a un rappel indéfini, sans erreur ;
  - `char_accuracy`, `word_accuracy` et `fca` au corpus : max(0, 1 − Σe/Σn),
    le plancher appliqué au corpus et non page par page ; le taux d'erreur
    non tronqué et ses comptes sont publiés à côté ;
  - `reading_order_tau` au corpus : Σ discordantes / Σ paires ; une
    proportion à dénominateur nul (`mufi_err` sans glyphe MUFI…) est
    indéfinie, plus « non applicable » ;
  - ECE et MCE en arithmétique exacte (au dernier chiffre près), identiques
    quel que soit l'ordre des jetons et des documents.
- `failure_policy: max_error` est **retiré** : « la pire valeur de l'échelle »
  n'est la statistique d'aucune sortie. `failure_policy: empty_page` le
  remplace : l'unité en échec est notée comme une page vide (un CER de 1, une
  exactitude de 0, un taux d'insertion de 0), sous ce nom.
- L'intervalle du micro d'un MER ou d'un cMER, dont le dénominateur dépend de
  la sortie, n'est plus publié : « inférence non estimable ».
- **Non-mesure et supports** (refonte des contrats, tranche 1b, D-313) :
  - une sortie **tronquée** n'est plus notée par défaut (elle l'était) : elle
    porte l'axe `truncated_output`, sa statistique est gardée à part
    (`stat_partielle`) et la couverture la compte ; une sortie **partielle**
    (régions perdues d'un fan-out, lignes de correction restées en repli) fait de
    même, l'unité devenant `partial` — jamais `ok` ;
  - chaque agrégat est publié en deux qualités, **conditionnelle** (observations
    complètes) et **opérationnelle** (partielles notées telles que produites,
    échecs comme une page vide), avec leur couverture ; `failure_policy` choisit
    la principale (`aggregate`) ; `empty_page` note désormais aussi les
    sorties partielles et tronquées telles que produites ;
  - le **macro** (moyenne sur D^M, par document ou par grappe), les supports
    apparié et global (`comparison`) et l'« invention hors référence » sont
    publiés ; `support` d'un agrégat est |D^μ|, les attendus sont les
    observations applicables (un artefact absent du disque ou une vérité
    terrain illisible compte, avec son motif, au lieu d'abattre le run) ;
  - une vérité terrain référencée mais **absente du disque** est refusée
    avant le premier appel de moteur ;
  - `not_transcribed` (vérité terrain vide non saisie) ≠ page blanche ;
    `DocumentRef.cluster`, `CorpusSpec.target_population` et
    `cluster_weighting` (B3) ;
  - les quatre issues d'une ligne de correction structurée (corrigée, à
    revoir, abstention, refus par code, repli par code) sont comptées par unité
    et par pipeline ; seul le repli rend l'étape partielle ;
  - tout résultat de test de l'ancienne inférence est **exploratoire**
    (`InferencePayload.status`, `significance_p`) : ni « significatif » ni « non
    significatif » ne qualifie un résultat, dans les sections inter-moteurs et
    mesures clés comme dans l'historique ; la rupture de Pettitt s'affiche dès
    que le test est calculable (au moins 3 runs, série non constante), avec sa
    p ;
  - le rapport **affiche** ce que le résultat publie : les deux qualités avec
    leur couverture, le tri du support global, une section « comparaison
    appariée » (supports par paire, invention hors référence), la population
    cible et la pondération du macro, les issues de lignes déclarées par
    l'adaptateur (classes disjointes : corrigée, à revoir, abstention, refus,
    repli) ; une sortie illisible (mise en page invalide, octets non UTF-8) est
    notée comme une sortie vide dans la qualité opérationnelle, et une vérité
    terrain illisible refuse le run avant le premier appel de moteur ;
  - les confusions, la taxonomie et le diff surligné portent leur
    `alignment_path` (`rapidfuzz`), de même que les cartes de mots, la fidélité
    textuelle et le bilan de correction, et le rapport l'écrit ; les confusions
    et la taxonomie portent `matches_canonical_counts` ; les comptes d'édition
    sont canoniques (`EditCounts.alignment_path`) ;
  - seconde revue : « Significativité inter-moteurs » et « Significativité &
    recouvrement » deviennent « Tests inter-moteurs (exploratoires) » et
    « Tests et recouvrement (exploratoires) » ; le texte d'un test nomme ses
    observations (« observations complètes » sous `exclude`, « observations
    opérationnelles (échecs notés comme une sortie vide) » sous `empty_page`, plus
    jamais « cas complets ») et écrit le CER micro de chaque moteur **sur le
    support du test** ; l'autre qualité est écrite à côté de l'agrégat principal
    (mesures clés, comparaison des moteurs, fiches moteur), avec sa couverture ;
    la flèche de tri suit le sens de la métrique ; une liste de confusions
    tronquée dit « les k plus fréquentes sur N » ; un sidecar sans classe de
    ligne s'écrit « classes non déclarées par l'archive », jamais des zéros ; un
    pipeline hors vue n'a aucune ligne dans les tableaux par document ; la
    comparaison de deux runs dit la politique et la qualité de chacun ;
  - un document sans grappe forme sa propre grappe, distincte d'une grappe
    déclarée de même nom (le macro par grappe ne les fusionne plus) ;
    `stat_partielle` est `None` pour une sortie illisible, même partielle ou
    tronquée (sa statistique vide va dans `stat_vide`).
  - troisième revue (29/11) : **la valeur suit l'estimande du test** — à côté
    d'un test de rangs (Wilcoxon, Friedman), le rapport écrit le CER **macro**
    sur les observations du test (moyenne par document, pages à référence vide
    écartées), avec leur nombre, et non plus le micro ; le tableau détaillé des
    tests inter-moteurs a une colonne « macro » à côté des rangs moyens ; un
    pipeline dont une unité produite ne déclare pas ses issues de lignes (cache
    de format 3, unité relue sans déclaration) ne publie **aucun** compte de
    lignes, ni dans le résultat ni dans le rapport, même si le sidecar porte des
    classes ; l'autre qualité s'écrit aussi dans la section structure, dans
    `cinoc compare` (pour chacun des deux runs) et dans le widget « comparer un
    run », avec sa légende ; le CSV n'a aucune ligne de document pour un pipeline
    hors vue ;
  - quatrième revue (29/11) : l'**historique** et la **variance** ne mêlent plus
    deux politiques d'échec — `HistoryRecord` porte `failure_policy` et
    `principal_quality` (`conditional` · `operational`), la clé de série les
    inclut (une régression ne se lit qu'à politique égale), la page `/history`
    (FR/EN), `cinoc history` et la sortie de `--repeat` nomment la qualité et la
    politique de chaque série ; **à côté d'un test de rangs**, la valeur écrite est
    la **moyenne par document** sur le support du test (« moyenne par document
    (unité du test) »), quelle que soit la pondération des grappes — le macro par
    grappe reste dans le tableau des moteurs ; le test de rangs porte sur D^M pour
    **toute** métrique (MER et cMER compris : une page à référence vide en sort) ;
    le pipeline dit s'il déclare ses classes de lignes (`line_outcomes_status`),
    et le rapport écrit « classes non déclarées par l'archive » sous les analyses
    par défaut ; `compare.js` dit en commentaire que `JSON.parse` confond `7.0`
    et `7` (le chargeur Python le refuse) ;
  - dette connue, antérieure : le texte du widget « comparer un run »
    (`compare.js`) n'existe qu'en français, hors les noms de qualités et la
    légende de l'autre qualité, qui suivent la langue du rapport.

- **La vue `structure` compare ses textes sous le profil qu'elle déclare
  (D-435).** Ses CER (`region_cer`, `reference_region_cer`, `reference_group_cer`,
  `line_identity_cer`) comparaient le texte brut des mises en page, alors que le
  résultat affichait le profil de la vue (`flat_text` par défaut) : dix runs sous
  cinq profils donnaient le même chiffre au caractère près. Le texte de chaque
  ligne (et de chaque mot) est maintenant préparé comme un texte, **ligne par
  ligne** — aucune césure n'est recollée d'une ligne à l'autre. Les chiffres d'un
  run noté avant changent (sous le défaut : NFC, invisibles retirés, blancs
  réduits) ; son cache se re-note, et l'index des erreurs d'un ancien résultat est
  refusé comme une mesure changée. Le lanceur passe à cette vue la normalisation
  et les caractères exclus choisis (`--normalization`, `--char-exclude`, web),
  qu'elle ignorait. L'index range à part, à leur ligne, les différences que le
  profil replie dans une mise en page, comme en texte (G4).

- **Les zones exclues sortent avant une projection en texte ; un côté texte est
  refusé (D-437).** Une vue qui compare en texte deux mises en page (projection
  `layout_to_text` d'une spec écrite à la main) gardait le texte des zones : elles
  n'étaient retirées qu'après la projection, quand plus rien ne se situe. Elles
  sortent maintenant des deux côtés avant. Un run dont un côté est un texte — une
  VT texte qui déclare des zones, une sortie texte face à une VT qui en a — est
  refusé avant le premier appel de moteur, au lieu de compter en insertions le
  texte que la VT a écarté.

**Format**

- **Enregistrement par étape** (refonte des contrats, tranche 2, D-313) :
  - l'**étape** est l'unité d'enregistrement : chacune laisse un `StepRecord`
    (issue, motif, message, artefacts, consommation, modèle servi, définition
    déclarée, `lookup_key`, `produced_in`) rendu **durable avant que la suivante
    ne démarre** (blobs et record `fsync`és, renommage atomique, dossier
    `fsync`é) : une panne, un `SIGINT` ou une annulation ne perd plus aucune
    étape payée, et l'annulation arrête la file (l'étape interrompue garde sa
    facture, motif `step_cancelled`) ;
  - un **échec** est le record `failed` de l'étape fautive : l'amont garde ses
    records et ses artefacts, l'aval n'est pas atteint. Une vue qui note l'étape
    fautive lit `step_failed`, celle d'une étape en aval `step_not_reached`
    (nouveau), celle d'une étape en amont garde sa lecture ; une unité en échec
    garde la facture de l'étape fautive. Un module qui rend un type que son étape
    ne déclare pas met l'étape en échec (`undeclared_output_type`) ;
  - le **mode** d'un run est explicite : `run(..., mode="fresh" | "resume" |
    "rescore", repetition_id=0)` remplace `offline=`. `fresh` exécute tout,
    `resume` relit les étapes `ok` et `truncated` et retente `partial` et
    `failed`, `rescore` relit tout sans rien exécuter ni écrire. `cinoc run
    --resume-dir` est `resume`, `--offline` est `rescore`, le web est `fresh` ;
  - la clé de reprise est **par étape** (`lookup_key` : définition déclarée,
    artefacts consommés, fichiers d'entrée déclarés — l'image comprise —,
    répétition) ; `--repeat` écrit toutes les répétitions dans **un** dossier
    (`<archive>/repetition-<k>` disparaît). Le **nom du pipeline** est dans la clé :
    un record n'est jamais partagé entre pipelines (chacun paie et garde le
    sien) ; seuls les blobs, adressés par contenu, sont mutualisés. Un cache
    d'un autre format est **refusé** (`CacheFormatError`), jamais relu ni
    converti ; `cache.json`, écrit comme un record (temporaire, `fsync`,
    `os.replace`, `fsync` du dossier) **avant tout autre fichier**, est le
    **seul** témoin du format — ni `binaries.json` ni un `index.json` d'unité
    n'en reconnaissent un : un dossier non vide sans `cache.json` est refusé
    sans qu'on y écrive, un dossier vide s'ouvre neuf —, et
    l'ouverture du cache retire les temporaires morts d'une écriture
    interrompue (`.<nom>.<hôte>.<pid>.<aléa>.tmp` : même hôte et processus
    absent, sinon plus de 24 h ; jamais celui d'un écrivain vivant) ;
  - sous Windows, remplacer un fichier qu'un autre processus a ouvert est
    réessayé ; un marqueur ou un blob déjà posé par un autre processus n'est
    pas un échec, et deux ouvertures simultanées d'un cache neuf s'entendent ;
  - un **Ctrl-C** sur `cinoc run`, `correct` ou `hybrid` annule le run comme le
    bouton Arrêt du web (aucune étape ne démarre après le signal, l'étape en
    cours laisse un record `step_cancelled` durable ; un second Ctrl-C tue le
    processus), et l'arrêt du serveur annule ses jobs ; `run()` ne pose aucun
    gestionnaire de signal ;
  - le modèle servi d'une étape **en échec** est celui que l'erreur du module
    déclare (`AdapterStepError.served_models`) ; à défaut, « inconnu » si l'étape
    a fait facturer, aucun sinon ; l'analyse `correction` ne lit comme
    correcteur que l'étape qui **déclare** `CORRECTED_TEXT` ou `DECISIONS` ; le
    rapport (Méthodologie, Environnement) dit, par étape relue, le run et la
    répétition qui l'ont produite ; `DocumentUsage.steps` est obligatoire ; l'archive ne
    copie plus l'image des pages ;
  - le **modèle servi** n'est plus au manifeste ni sur les artefacts : il est
    publié par étape (`StepLine.served_models` des lignes d'exécution du
    `RunResult` ; `[]` pour un moteur local, « inconnu » quand un modèle distant
    ne dit pas lequel l'a servi) ; chaque ligne d'étape dit `reread` et
    `produced_in` ;
  - les analyses `correction`, `decisions` et `economics` lisent l'étape notée et
    son entrée déclarée, jamais le pool ; le coût d'une vue est celui de son
    préfixe ; chaque étape écrit dans son dossier
    (`<workspace>/<pipeline>/<étape>/`, créé dans un workspace qui existe : un
    chemin arbitraire n'est jamais créé) ;
  - les étapes d'une recette **déclarent** ce que leur réglage fait produire :
    `ocr_simple` avec `ocr.alto=true` déclare l'`ALTO_XML` de Tesseract (le
    planificateur le calcule, `OUTPUTS_BY_SETTING`) ; les motifs d'échec
    `step_cancelled` et `undeclared_output_type` ont leurs libellés (FR/EN) ;
  - l'empreinte qu'un module déclare est celle des **octets écrits** : les
    adaptateurs écrivent en octets (jamais de traduction de fin de ligne sous
    Windows), l'**exécuteur** refuse un artefact dont l'empreinte déclarée
    n'est pas celle de son fichier (`ArtifactIntegrityError`, l'étape est
    `failed`, motif `engine`), **avec ou sans cache** : la même spec donne la
    même issue ; la clé de l'étape lit l'empreinte ainsi vérifiée ;
  - le type de sortie d'une étape est fonction de ses **réglages**, jamais de la
    réponse : Mistral OCR n'écrit un `LAYOUT` que si `layout` est demandé (réglage
    `layout`, éteint par défaut ; sinon les blocs restent dans l'annexe
    `native_json`) ; demandé et absent de la réponse (aucun bloc), l'étape reste
    `ok` : son record porte `missing_outputs` (les types déclarés que la
    réponse n'a pas contenus, triés), les vues qui lisent ce type ont la
    disponibilité `output_missing` et les autres restent disponibles et valides
    — un texte complet ne sort pas du conditionnel parce qu'une mise en page
    manque. Un type déclaré mais non produit, que ses réglages ne demandaient
    pas, reste un échec de l'étape ;
  - la validation préalable (`check_spec_settings`, donc `run --check` et `run`)
    confronte les types déclarés de chaque étape à ceux que ses réglages font
    produire : `alto=true` sans `alto_xml` déclaré, `layout=true` sans `layout`,
    sont refusés **avant tout appel** ; un fichier d'utilisateur ne se confond
    plus avec un temporaire de Cinoc (`.<nom>.<hôte>.<pid>.<32 hex>.tmp`, hôte
    non vide) ; plus aucune branche de repli « ligne sans étapes » à
    l'évaluation ;
- **Identité calculée ; cache et archive séparés** (refonte des contrats,
  tranche 3, K4, D-313) :
  - la **définition** d'une étape se partage en une partie **déclarée** (brique,
    version, réglages envoyés : elle seule entre dans la clé `lookup_key` et dans
    `parameters_hash`) et une partie **calculée** lue sur le disque par le
    processus courant : le SHA-256 des `.py` de la **fermeture statique des
    imports** de la brique (graphe lu à l'AST, résolu **par nom sans rien
    importer** — chercheurs de `sys.meta_path`, composant par composant —, limité
    à sa distribution, chemins relatifs triés ; un paquet qui réécrit son
    `__path__` est étiqueté `resolution_statique`), les fichiers de poids
    (`weight_paths(settings)`, facultatif ; sans lui « poids non déclarés »), les
    distributions tierces atteintes et la sortie **complète** de `--version` des
    binaires (`system_binaries()` ne donne plus que des **noms**, résolus par
    `shutil.which`). Les binaires **sortent de la clé** : changer un
    `fra.traineddata` ou un binaire ne change plus la clé, il fait **refuser** le
    record, réexécuter l'étape et le **remplacer** sous la même clé ;
  - le `StepRecord` porte l'`environment` : l'instantané du processus à la fin de
    l'étape (SHA-256 de chaque fichier de module hors stdlib de `sys.modules`, de
    chaque bibliothèque mappée — `/proc/self/maps`, « partiel » hors Linux —, de
    chaque binaire déclaré et de ses bibliothèques — `ld.so --list`, `otool -L` —,
    plateforme, interpréteur). C'est une sur-approximation, indépendante de
    l'ordre des étapes et des documents. En `resume`, un record n'est relu que si
    sa définition calculée et son environnement, **résolus par nom** dans le
    processus courant, égalent ceux d'aujourd'hui ; `rescore` ne valide rien et
    ne sonde rien ;
  - le **protocole** est identifié : `ProtocolDefinition` (portable : vues,
    métriques, profils, version Unicode, SHA-256 des `.py` de `domain`, `formats`
    et `evaluation`) et `ProtocolEnvironment` (extensions compilées de la fermeture du protocole, leurs
    versions, plateforme), publiés dans `RunManifest.protocol` et
    `.protocol_environment` ; le **corpus** aussi (`DocumentRef.image_sha256`,
    `GroundTruthRef.content_sha256`, `RunManifest.corpus`, `corpus_identity`) ; et
    chaque `MetricScore` par document porte son `observation_id`. Un octet changé
    d'une image ou d'une vérité terrain change l'identité du corpus ; corriger la
    vérité terrain d'un document ne change pas l'identité d'un autre ;
  - la **clé ne lit plus l'image du corpus** : elle dérive de l'empreinte
    déclarée ; `rescore` retrouve ses records sans l'image, et ne télécharge plus
    une image distante. Un `RunResult` ne porte plus jamais un chemin absolu local
    (avec ou sans racine) ; `RunManifest.artifacts_dir` est **retiré** (un JSON qui le porte est refusé : le champ est inconnu) ;
  - **cache et archive** sont deux objets. `BlobStore` (blobs adressés par
    SHA-256), `Cache` (= `BlobStore` + index mutable des records) et `ResumeStore`
    (= `Cache` + la règle de réutilisation) ; `binaries.json` et le rôle d'archive
    du cache disparaissent. L'**archive** (`cinoc.app.archive.Archive`) est un sac
    BagIt scellé (`bagit` devient une dépendance) dont tout le contenu est sous
    `data/` ; elle n'est jamais écrite et se vérifie à chaque lecture (re-hachage,
    fichier hors des manifestes, liens symboliques et durs, `fetch.txt`) et se
    valide **sémantiquement** (chaque scalaire et chaque agrégat se recalculent
    exactement) ; mutualisation par reflink, sinon copie, lien dur sur option ;
  - **intégrité ≠ authenticité** : l'empreinte racine (SHA-256 du `tagmanifest`)
    n'est comparée que si l'utilisateur la fournit (`--anchor`, reçue par un canal
    indépendant) ; `Archive.open` rend un verdict (`authenticity` : `confirmed` ou
    `not_checked`), `cinoc archive verify` conclut « intégrité seulement » sans
    ancre. `<archive>.anchor` n'est qu'une commodité (elle s'altère avec l'archive) :
    passée en `--anchor`, elle est écartée, avec un message ;
  - **quatre opérations, quatre noms**, `cinoc archive verify|reproduce|rescore|rerun` :
    la *relecture* (octets du run), la *reproduction métrologique* (`reproduce` :
    même protocole, égalité stricte des statistiques et agrégats, aucun moteur ; un
    autre protocole ou un nombre différent est refusé), la *réévaluation* (`rescore` :
    nouveau protocole, nouvelles identités, filiation `derived_from`) et la
    *réexécution des moteurs* (`rerun` : nouvelles sorties, aucune identité promise
    pour un moteur stochastique) ;
  - **coûts** : `DocumentUsage.usage` est ce que **ce run** a engagé (un run qui ne
    fait que relire n'engage rien), `historical_usage` publie à part, par run
    d'origine, le coût des étapes relues ; jamais une somme (A12) ; chaque
    `StepLine` porte sa `lookup_key`. L'analyse `economics` publie les mêmes deux
    grandeurs : la ligne d'un pipeline est l'**engagé** de ce run, `historical`
    (`HistoricalEconomics`) le coût de production par run d'origine, jamais ajouté
    à l'engagé, préfixes de vue compris ; le débit est celui des unités que ce run a
    entièrement exécutées, le débit effectif n'est publié que sans unité relue ;
  - **mémoïsation** : l'empreinte d'un fichier est mémoïsée pour le run (une fois) et,
    d'un run à l'autre, par clé de métadonnées (taille, `mtime_ns`, `ctime_ns`, inode) ;
    à la fin du run chaque fichier haché est re-contrôlé et ceux qui ont changé sont
    publiés (`RunManifest.modified_during_run`) par **nom** — module, bibliothèque,
    binaire ou fichier de poids relatif à sa racine — et les deux empreintes
    (`ModifiedFile`), jamais par chemin absolu ;
  - **l'environnement d'un record est un blob** adressé par contenu
    (`environments/<sha256>.json`), cité par son SHA-256 : le même environnement
    n'est écrit qu'une fois par cache et la validation relit (et re-hache) ce blob.
    `CACHE_FORMAT` passe à 5 : un cache de la tranche 2 est refusé par son marqueur ;
  - **contre-expertise (D1-D13, Q1-Q4)** : un artefact relu d'un cache est re-haché à
    chaque lecture (`read_verified`), une vérité terrain l'est toujours depuis ses
    octets (`rescore` compris), `ObservationId` se calcule sur les octets **notés** ;
    `seal` recalcule les `ObservationId` depuis le cache et refuse tout écart ; la
    résolution par nom conclut pour un espace de noms imbriqué dont le parent n'est
    pas importé ; la bibliothèque standard se reconnaît **par emplacement** (un
    homonyme placé plus tôt dans `sys.path` interdit la réutilisation) ; un module
    local (ni stdlib ni distribution) entre dans la définition par ses sources ;
    toute erreur de lecture d'une archive est une `CinocError` ; `run_result.json`
    est archivé octet pour octet ; l'instantané d'environnement n'exécute jamais un
    module paresseux ; `RunManifest.environment_sha256` publie l'empreinte du blob
    d'union des environnements du run (cache et archive) ; `ProtocolEnvironment`
    liste les extensions compilées de la **fermeture du protocole**, résolues par
    nom, et ne dépend plus de ce que le processus a chargé ; `.gitattributes`
    impose `eol=lf` aux `.py` et à `cinoc/formats/**` ; un résultat dérivé d'une
    archive porte `RunManifest.archive_verdict` et la méthodologie du rapport affiche
    protocole, corpus, `derived_from`, verdict et fichiers modifiés (empreintes
    abrégées à 12 hexadécimaux, FR/EN) ; `DistributionIndex` n'existe qu'une fois
    (`evaluation/distributions.py`) ;
  - **archive cohérente sur toute la chaîne (D2-bis)** : chaque `StepLine` publie
    `record_sha256` (empreinte canonique du record produit ou relu : contenu sans
    durées, horodatages, référence d'environnement, `produced_in` ni message ;
    artefacts en paires triées `[type, content_hash]`) ; `seal` la vérifie pour
    **chaque** étape, notée ou non, et refuse un `RunResult` auquel il manque le
    protocole, une ligne d'étape, une vue, un pipeline ou un document ; l'analyse AST
    de la fermeture du protocole est mémoïsée par processus (3 ms au lieu de ~160 ms
    à chaque run) ; un fichier écrit depuis moins de deux secondes n'entre pas dans
    le cache d'empreintes et est re-haché en fin de run (granularité des
    horodatages, `st_ctime` de création sous Windows) ; trois limites d'identité
    écrites dans `docs/PLUGINS.md` ; `seal` compare aussi `produced_in` de chaque record
    archivé à celui de sa ligne d'étape (cache réécrit par un autre run : refusé) ; le
    cache de l'analyse AST du protocole a la clé des autres empreintes (`ctime` compris) ;
  - **S31L (D-311), portée de la branche gelée** : un reconnaisseur par région qui ne
    rend que du texte (Tesseract, tout VLM) donne une `Line` par ligne de texte
    (`splitlines()` non vide, sauts de ligne exclus) au lieu d'une ligne portant les
    `\n` du bloc — la correction structurée refusait toute « ligne » multi-ligne ;
    `FANOUT_VERSION = "2"` entre dans la définition **déclarée** des seules étapes
    `fanout` ; le délai d'un appel `ollama` de `saknussemm` (`timeout`) se règle dans
    la spec, réglage **d'exploitation** (hors définition et clé) ; les specs locales
    de la campagne (`bnl-local`, `bnl-local-saknussemm`, `dresden-local`) et leur
    protocole (`campaigns/2026-11-26-reference/README.md`) sont portées. L'archivage
    de chaque unité dès sa fin (`ee33f0a`) est **remplacé** par la durabilité par
    étape (P14) et n'est pas porté ;
  - une re-notation ou une reproduction depuis une archive rend la **référence image
    déclarée** du run (`RunDocumentResult.image_ref`, lue dans le `RunResult` scellé),
    non un chemin du sac ni `None` : une archive à images locales relatives se
    reproduit (le format de l'archive ne change pas ; une archive déjà scellée se
    reproduit sans être rescellée) ;
  - une brique qui importe dynamiquement déclare ses modules par l'attribut
    facultatif `dynamic_modules: tuple[str, ...]`, racines supplémentaires de sa
    fermeture de sources (`docs/PLUGINS.md`) ;
  - `rescore` et `reproduce` d'une archive ne **construisent aucun module** (les
    identités se lisent dans les records et la spec archivée ; `Archive.rescore`
    et `Archive.reproduce` n'ont plus de paramètre `registry`) ; seule `rerun(registry=)` en construit (un `rescore` de cache construit encore ses modules, sans les exécuter). Pareto et coût marginal ne sont **pas calculés** sur un run qui a relu des étapes (`EconomicsPayload.not_computed`), jamais sur le seul engagé.
    La définition calculée (sources, poids, binaires) est lue **avec ou sans
    cache** : l'identité publiée d'un run ne dépend pas de la présence d'un cache ;
  - **isolement de bagit** : dinglehopper et OCR-D (qui tirent `ocrd-fork-bagit`,
    lequel fournit le même module `bagit`) vivent dans un **venv d'oracles**
    (`tests/oracles/requirements.txt`), invoqués **par sous-processus**
    (`CINOC_ORACLE_PYTHON`) ; le job CI `oracle` construit les deux
    environnements, vérifie `pip check` dans chacun et qu'aucun fichier n'est écrit
    par deux distributions (`tests/oracles/check_isolation.py`) ; l'extra `oracle` de
    Cinoc ne porte plus que `roman` ;
  - `cinoc archive` : une seule capacité, quatre verbes plus `seal` ; aucune route web ;
  - surcoût mesuré (50 pages factices, deux étapes, médiane de 7) : sans cache 50 → 84 ms
    (la fermeture des sources se lit désormais sans cache) ; avec cache 194 → 476 ms ;
    cache 140 → 297 Ko (l'environnement, ~125 Ko, n'est écrit qu'une fois : 12,5 Mo
    sans cette déduplication) ; reprise 56 → 242 ms ; `cinoc demo` 1 265 → 1 395 ms.
    Suite : `make check-fast` (Python 3.13) 4 466 passés, 214 ignorés, 0 échoué ; Python 3.11 : 4 452 passés, 216 ignorés, 0 échoué ; oracles (`-m oracle`, venv d'oracles) : 188 passés ; `tests/installed` : 7 passés, 1 ignoré.
- **Correspondance : un seul appariement, régions et empans** (refonte des contrats,
  tranche 4, K5, D-313) :
  - **un appariement unique** (`evaluation/matching.py`, `evaluation/regions.py`) sert
    la détection de régions, le CER par région, l'ordre de lecture, les fusions et
    scissions, et les empans d'entités nommées (P20, R8). Page par page, sur les
    régions **feuilles**, sans identifiant : le plus grand nombre de paires admissibles
    (`|∩| > 0` et `2·|∩| ≥ |∪|`, **exact**, en entiers dans un repère commun — l'IoU
    flottante `x / largeur` rendait tantôt 0,4999…, tantôt 0,5), puis Σ IoU, puis
    − Σ distance d'édition des textes appariés, puis l'ordre géométrique canonique ;
    exact **par composante connexe** du graphe d'admissibilité (poids entiers,
    affectation hongroise en entiers Python) ; `linear_sum_assignment` et
    l'énumération exhaustive sont les oracles des tests ;
  - **paires héritées** : sous filiation vérifiée (la chaîne de l'étape notée a lu les
    octets de la vérité terrain — `StepRecord.reads` — et chaque étape déclare
    `preserves_region_ids` — ce que font `alto_source`, `saknussemm_correct` et
    `reading_order` — ou est un **fan-out**, filial si son entrée l'est), les régions de même id, même page et même géométrie sont
    appariées **avant** l'optimisation ; `region_detection` et les relations sont alors
    `regions_inherited` (nouvelle valeur de l'axe 1) et `line_identity_*` ne
    s'appliquent que dans ce cas — une ligne dont la géométrie a changé est perdue, la
    ligne d'hypothèse insérée (lignes fantômes comptées). `StepLine.layout_inherited`,
    `StepDefinition.preserves_region_ids` (hors empreinte), `DocContext.inherited` ;
    `CACHE_FORMAT` passe à 7 ;
  - `region_cer` compte les éditions des paires **plus** le texte d'hypothèse non apparié
    **plus** le texte de référence non apparié (M4) ; trois métriques `proportion` hors
    bijection, `region_ref_overlap`, `region_merge_rate`, `region_split_rate`, dans la
    vue de structure ;
  - **ordre partiel** : `LayoutPage.reading_order : tuple[str | OrderGroup, ...]`,
    `OrderGroup(ordered, members)` en `domain` ; les `OrderedGroup`/`UnorderedGroup`
    de PAGE ne sont plus aplatis ; le τ ne compte que les paires que la référence
    ordonne ;
  - **projection unique** : `cinoc.formats.layout_text.layout_text` (une ligne par ligne,
    séparées par `\n`, aucune ligne vide entre blocs ; membres d'un groupe non ordonné
    rangés par `(y0, x0)` puis id, N7) ; le projecteur de vue, l'étape `projection` et
    la correction structurée l'appellent ; `MetricScore.qualifiers` (`order_by_id`) ;
  - **revue de la tranche 4** (quatrième complément, § 2.4 d) : le critère 4 a une clé
    — `(y0, x0, y1, x1, texte, rang de lecture)` — et ses poids de départage sont les
    **rangs canoniques** de cette clé, jamais l'indice de déclaration (le résultat de
    toutes les métriques est invariant par permutation) ; un texte absent vaut `""` ;
    les régions **non localisées** (sans géométrie, d'aire nulle, ou sur une page sans
    repère) sont hors de **toutes** les métriques de structure et le document porte
    `unlocalized_reference` / `unlocalized_hypothesis` ; une page sans région de VT
    localisée est écartée, et si ce sont toutes, les métriques sont `not_applicable` ;
    une paire héritée exige une géométrie localisée ; seuls les octets **lus** fondent
    la filiation (`files_read`) et `preserves_region_ids` entre dans la définition
    **calculée** (un record sous une autre déclaration est refusé à la reprise) ; une
    région que l'ordre ne nomme pas n'est ordonnée avec aucune autre (hors du τ) et se
    lit après les autres en ordre `(y0, x0, id)` ; un id cité deux fois dans
    `reading_order` est refusé par le domaine ; un bloc composé à texte propre est une
    unité d'appariement ; la standardisation de dataset passe par `layout_text` ; la
    calibration suit la DP lexicographique de M1 retracée depuis la fin ; une boîte de
    largeur ou de hauteur non positive est d'aire nulle, donc non localisée ; une
    hypothèse sans aucune ligne (segmentation seule) rend `region_cer` non applicable ;
    surcoût remesuré (médiane de 5) : les six métriques de structure sur 37 pages BNL
    3 ms, sur une page BnF de 62 régions 7 ms ; 100 régions en 50 composantes 9 ms et
    page aléatoire de 100 régions 10 ms ; `cinoc demo` 0,23 s en processus (1,5 s imports
    compris), sans vue de structure. Limite écrite : une composante dense de 100 × 100
    boîtes presque confondues coûte 0,7 s, 200 × 200 10,8 s et 300 × 300 52 s (les
    poids du critère 4 n'ont plus qu'un chiffre par référence, non un bit par arête :
    200 × 200 coûtait 56 s) ; 300 régions disjointes 0,04 s ;
  - **fan-out** : un layout multipage à image unique est refusé avant le premier appel ;
    une ligne de sous-layout à séparateurs est scindée en `<id>.<k>` (issue informative
    `line_split`, l'étape reste `ok`, `FANOUT_VERSION = "3"`) ;
  - **calibration** : un jeton est juste quand chacun de ses mots est aligné **en
    égalité** par l'alignement canonique de M1 au mot (O3), non plus présent dans le
    multi-ensemble de la VT ;
  - **supprimés** : `_greedy_pairs`, `_true_positives`, la correspondance « id d'abord »
    et `_ids_partages`, la branche id de `_ordres`, `_identified_boxes`, `_region_texts`
    global, la seconde projection (`_page_text`, `_flatten`), `_judge`,
    `align_entities` glouton, l'IoU relative flottante ;
  - **Correspondance, contre-expertises 2 et 3** (refonte des contrats, tranche 4) :
    - le **niveau texte** d'une sortie `LAYOUT` est un fait **déclaré**, à trois
      valeurs (`Module.layout_text_level` : `absent`, `present` par défaut,
      `inherited`), dans la définition calculée, publié par `StepLine.layout_text_level`
      (`inherited` résolu le long des records : `app.filiation.text_levels`) et lu par
      la notation comme la filiation ; il n'est plus lu dans le contenu. `absent` :
      `pp_doclayout`, `doclayout_yolo`, `remote_segmenter`, `precomputed_layout` (régions
      seules) ; `present` : `tesseract_layout`, la reconnaissance, `alto_source`, la
      correction ; `inherited` : `reading_order`, qui n'ajoute ni ne retire de texte.
      `cli_layout` et `ocrd` (segmentent ou reconnaissent selon l'outil branché)
      **exigent** le réglage `layout_text_level` (`absent` ou `present`) : refus avant
      toute exécution sinon, et la valeur entre dans la définition calculée. Pour un
      niveau `absent`, `region_cer` et `line_identity_*` sont `not_applicable` ; sinon
      une page vide ou sans ligne perd tout ce que la vérité terrain portait (dernière
      du classement, plus « non notée ») ; sans déclaration (appel direct), le niveau
      texte existe. Côté vérité terrain, aucune région localisée portant une ligne →
      `not_applicable`. **Specs à mettre à jour** : toute spec qui emploie `cli_layout`
      ou `ocrd` doit poser `layout_text_level` (aucune spec commitée n'en emploie) ;
    - NER : comptes par catégorie (`cat_tp`, `cat_fp`, `cat_fn`) indexés par le label
      `casefold`, comme l'appariement ; l'étiquette **affichée** est la graphie la plus
      fréquente de la VT de **tout le corpus de la vue** (égalité : points de code),
      sinon celle de la sortie — la même pour tous les pipelines, quoi qu'ils aient noté ;
    - linéarisation N7 : clé `(y0, x0, y1, x1, texte, id)` ; un PAGE sans `ReadingOrder`
      n'a aucun ordre (ses régions sont non nommées) ; sans hook `files_read`, un module
      n'a rien lu au sens de la filiation (plus de repli sur `unit_inputs`) ;
    - `CACHE_FORMAT` passe à **9** (la définition calculée porte `layout_text_level`) ;
      `demonstration.json` régénéré.
- **Validation d'intégration** (contre-expertise globale de `31677e3`, § 5 du 02/12) :
  - `line_identity_*` lisent le niveau texte **déclaré** comme `region_cer` ; sous
    filiation, une sortie de niveau `present` qui perd toutes ses lignes les perd
    toutes (numérateur = toute la VT) au lieu de sortir des attendus ;
  - axe 1 : nouvelle valeur `level_absent` d'`Applicability` — le niveau que lit la
    métrique manque **pour ce document** (VT ou sortie non localisée, niveau texte
    absent, VT sans le niveau, pas de filiation pour `line_identity_*`) ;
    `not_in_view` reste la propriété du pipeline. Une valeur Literal ajoutée : un
    JSON v8 existant se relit tel quel, le schéma reste **8** ;
  - rapport : section *Applicabilité et qualificatifs* — pour chaque vue qui a des
    observations non applicables ou qualifiées, le motif et les qualificatifs
    (`unlocalized_reference`, `unlocalized_hypothesis`, `order_by_id`) comptés en
    **documents** par pipeline ; une vue sans observation applicable reste visible ;
  - une étape qui facture (jetons, pages) sans déclarer `served_models` publie `None`
    (inconnu), en succès comme en échec ; `()` (local) exige une étape qui ne facture
    rien. `docs/PLUGINS.md` documente `served_models`, `partial`, `line_outcomes` ;
  - `archive rescore --spec` refuse (nommé) un document ou une vérité terrain d'un
    type que l'archive n'a pas, et republie les références de VT **déclarées** du run,
    jamais `sha256:…` ;
  - `docs/guide.md` : section « Known limits » ; `PageMatch.matched_refs` retiré.
- `RunResult` passe en version **8** (voir plus bas) : ajouts de la tranche 4
    (`qualifiers`, `layout_inherited`, `regions_inherited`, trois métriques) ;
  - surcoût mesuré (médiane de 5, machine au repos) : les six métriques de structure
    sur 37 pages BNL 2 → 8 ms, sur une page BnF de 62 régions 2 → 4 ms ; 100 régions
    en 50 composantes 9 ms et page aléatoire de 100 régions 7 ms (borne du test : 20 s ;
    le ppcm de toute la page, 63 334 bits à n = 100, n'est plus calculé) ; `cinoc demo`
    n'a aucune vue de structure : 0,26 → 0,25 s en processus, 1,40-1,77 → 1,48-1,86 s
    imports compris. `demonstration.json` régénéré (même script, même venv) : seuls
    changent `qualifiers` (vide), `layout_inherited` (faux), les `observation_id`, le
    `record_sha256` des étapes (la définition porte `preserves_region_ids`), la
    définition du protocole et les durées d'étape.
- `RunResult` passe en version **8** : la forme du JSON a changé depuis les v7
  commités (tranche 4 : `MetricScore.qualifiers`, `StepLine.layout_inherited`, la valeur
  `regions_inherited`, trois métriques de relations ; tranche I : plus de payload
  `inference`, de `cross_engine` ni de `MetricScore.status`, nouveaux payloads
  `paired_inference` et `rank_analyses`). Un JSON v7 est **refusé** comme les
  précédents (« schéma v7, attendu v8 », re-notation depuis l'archive) ; la version
  s'écrit en un point, `SCHEMA_VERSION` (`compare.js`, qui la répète, est tenu égal par
  un test) ; les v6 et v7 de `campaigns/` restent des artefacts historiques, non relus
  par `RunResult`. `CACHE_FORMAT` passe à 9 (la définition calculée d'un record porte
  `preserves_region_ids` et `layout_text_level`). Le détail de la v7, ci-dessous, vaut toujours :
- `RunResult` passe en version **7** (D-313) : `MetricScore` gagne `stat`
  (la statistique suffisante), `scalar_reason`, `untruncated_error_rate` et
  les axes de l'observation ; par document, `support` n'est plus un poids
  (les dénominateurs sont dans `stat`). Un JSON d'une version antérieure est
  **refusé** avec un message — ni relu, ni converti — et se re-note depuis son
  archive (`cinoc run --resume-dir … --offline`). Le CSV gagne les colonnes
  `statistic`, `scalar_reason` et `untruncated_error_rate`. Les versions 6 et 7
  n'ont jamais été publiées : `stat_partielle`, `stat_vide` (la statistique
  « sortie vide » de chaque unité notée vide), `macro`, `macro_support`,
  `coverage`, les agrégats `conditional_aggregate` et `operational_aggregate`,
  `line_outcomes`, `step_issues` (par étape, l'ensemble trié de ses issues),
  `cluster` (par document), `target_population`, `cluster_weighting`, les
  analyses `comparison` et `invention_outside_reference`, `status` de
  l'inférence et de `significance_p`. L'agrégat **principal** n'est plus
  stocké : il se dérive de `failure_policy` (`RunResult.principal_aggregate`),
  et un pipeline qui ne voit pas une vue (aucune étape ne déclare un type
  qu'elle note) n'a aucun agrégat dans cette vue. `PairwiseDifference` perd son
  booléen `significant`.
  Seconde revue de 1a + 1b : un JSON **sans** `schema_version` est refusé comme
  un JSON antérieur (le chargeur et le widget « comparer un run »), le CSV
  exporte les **deux qualités** (colonnes `quality` et `principal`), `diagnostics`
  porte `n_pairs` et `n_substitutions` par pipeline, obligatoires (une liste de confusions
  tronquée le dit), et `decisions` porte `status` : `not_declared` pour un
  sidecar sans `line_class`, sans aucun compte.
  Troisième revue : `PipelineDecisions.status` est **obligatoire**
  (`declared` ou `not_declared`) : un v7 produit avant la fusion, sans `status`,
  est refusé au chargement — seuls comptent les fichiers que produit le code
  fusionné ; `schema_version` doit être un **entier** (`7.0`, `"7"` et `true` sont
  refusés, avec un message qui le dit — le chargeur comme `compare.js`) ;
  `TrendResult` et `PettittResult` (historique) perdent leur booléen
  `significant`, sans consommateur : la p et `alpha` restent.
  Quatrième revue : `PipelineResult` gagne `line_outcomes_status` (`declared` —
  les comptes sont là, nuls si toutes les unités ont échoué —, `not_declared`, ou
  `null` sans étape qui déclare des classes de lignes) et le support global de
  `comparison` gagne `document_macro` (le macro par document sur D^M) ; le test
  de rangs de MER et de cMER change de support (D^M, la page à référence vide
  écartée) ; `HistoryRecord`, `SeriesKey`, `Regression` et `MetricSpread`
  (fourchette de variance) gagnent `failure_policy` et `principal_quality`.
  Clôture de 1a + 1b (cinquième passe) : `macro_documents` d'un support apparié
  ou global vaut `null` pour une métrique sans macro (précisions,
  `unanchored_trigrams`, `air`, τ) — il n'est plus un ensemble calculé sur le
  premier pipeline de la spec, donc ne dépend plus de leur ordre ; `()` reste un
  D^M défini mais vide (le champ est obligatoire, sans défaut) ; `principal_quality` et `PrincipalQuality` passent de
  `evaluation.result` à `domain.evaluation` (l'historique, en couche 5, doit
  les lire).

**Ce qui est désormais refusé au lieu d'être ignoré**

- Une ligne d'historique (`HistoryRecord`) dont la `principal_quality` est hors
  domaine ou contraire à celle que désigne sa `failure_policy`
  (`principal_quality(failure_policy)` fait foi) : `HistoryRecordError` (une
  `CinocError`), à la construction ; la page `/history` ne plante plus sur elle.
  Une `failure_policy` hors `FailurePolicy` est refusée de même :
  `principal_quality` lève `FailurePolicyError` (une `CinocError`) au lieu de la
  lire comme `exclude`.
- Une base d'historique écrite avant `failure_policy` et `principal_quality` :
  `HistorySchemaError` (une `CinocError`), qui dit de la reconstruire (déplacer le
  fichier pour en commencer un nouveau) ; ses valeurs ne sont jamais relues sous
  une politique inventée.
- Une étape qui ne déclare aucun type de sortie (`output_types` vide) ou une
  vue qui vise une étape inconnue : refusée au chargement, par son nom
  (`load_run_spec`, qui lève `RunSpecError`, `cinoc run --check`, dépôt de spec
  du web).
- Un réglage qu'une brique ne déclare pas, et un réglage pour une étape
  facultative non retenue.
- Une table « classe → réglage » qui ne parle pas la langue de son segmenteur
  (refusée avant le run).
- Une commande `cli_layout` qui contient un antislash (chemin Windows) : le
  découpage est POSIX, la forme à écrire est donnée.
- Une spec écrite à la main qui noterait un ALTO contre la vérité extraite de
  lui-même.
- Deux pipelines qui écriraient le même fichier ALTO (ils s'écrasaient).
- Deux pipelines de même nom dans une spec écrite à la main : leurs résultats se
  rangeaient sous la même clé (D-404).
- Un réglage d'étape, un `adapter_kwargs` ou une métadonnée de spec modifié après
  validation : les mappages d'une spec sont figés, `TypeError` (D-404).

**Ce qui change de sens (D-404)**

- `inputs_from: {image: __initial__}` lit désormais **la page d'origine**, comme
  le documente `PipelineStep`, et non la dernière image produite (un
  prétraitement). Sans source nommée, une étape lit toujours la dernière version
  du type. Les recettes nomment l'étape de prétraitement : leurs sorties ne
  changent pas (l'empreinte des étapes de `presse_ancienne` change, leurs
  records se recalculent une fois). Une spec écrite à la main qui comptait sur
  l'ancien sens doit nommer son étape de prétraitement.

**Ligne de commande**

- `cinoc run` sort en code **3** quand au moins une unité a échoué (rapport,
  JSON et CSV écrits quand même), **1** quand le run est impossible, **0**
  sinon ; il sortait en 0 sans bilan.
- `cinoc correct` : sans `--ocr-sidecar`, la vue `structure` n'est plus
  ajoutée (l'ALTO corrigé n'est plus sa propre vérité) ; `--no-ground-truth`
  ignore désormais toute vérité, `.gt.txt` compris.
- `cinoc corpus import zip` d'une archive sans extension `.zip` garde son nom
  entier (il était coupé au dernier point).
- L'identifiant de capacité de la post-correction structurée devient
  `structured_correction`.

**Fichiers produits**

- L'ALTO écrit par Cinoc s'appelle partout `<doc>.<pipeline>.alto.xml`
  (`cinoc run --alto-dir`, `cinoc hybrid`, `alto.zip` du web, qui portait un
  autre nom) ; l'identifiant de document y garde ses points.
- Les pipelines lancés depuis la page portent le nom de leur recette, comme en
  ligne de commande (`ocr_simple · tesseract`, `… #2` pour un homonyme).

**Application web**

- Sans `CINOC_DATA_DIR`, `cinoc serve` et `create_app()` écrivent sous un
  dossier **par utilisateur** (`~/.local/share/cinoc`,
  `~/Library/Application Support/cinoc`, `%LOCALAPPDATA%\cinoc`) au lieu d'un
  temporaire neuf à chaque lancement ; le mode public
  (`CINOC_PUBLIC_MODE=true`) reste éphémère. Les rapports déposés
  (`--reports-dir`) sont recopiés à chaque lancement : un rapport relancé est
  servi dans sa dernière version, un rapport retiré du dépôt n'est plus listé.
- Un corpus déposé `x.zip` s'appelle `x` (il gardait l'extension).
- L'état d'un job (`GET /api/runs/<id>`, SSE) gagne `pipeline`, `document_id`
  et `outcome`.
- Le message d'un modèle absent change de forme : il donne
  `--set <étape>.model=…` et la ligne `adapter_kwargs` d'une spec.

**API Python et extension**

- `ArtifactType.CANONICAL_DOCUMENT`, `READING_ORDER` et `ALIGNMENT`, jamais
  produits ni lus, sont retirés ; l'ordre de lecture vit dans
  `LayoutPage.reading_order`.
- La normalisation n'a plus qu'une entrée, `from_yaml_text` (`from_dict`,
  `from_yaml`, les raccourcis `nfc`/`diplomatic` et `default_name` sont
  retirés).
- Les trois clients de la post-correction structurée quittent
  `cinoc.adapters.llm` pour `cinoc.adapters.correction`.
- `cinoc.app.corpus_upload` : `MAX_ZIP_BYTES` s'appelle `PUBLIC_MAX_ZIP_BYTES`,
  le plafond d'un déploiement se lit par `upload_zip_limit(public_mode=…)` ;
  `extract_corpus_zip` lit un flux binaire positionnable (un fichier ouvert) et
  non plus des octets, et `CorpusStore.save` exige `max_zip_bytes`.

### Ajouté

- **Parts d'erreurs et profil de risque** (D-454, K4b et K5b ; `RunResult` schéma 9) :
  l'analyse `error_shares`, demandée par son nom (`--analyses error_shares`) ou en
  mode détaillé, range au run, depuis les textes notés et sans `cinoc errors build`,
  les occurrences d'erreur par chaîne, par type (les règles d'`error_types.yaml`) et
  par nature : leurs éditions somment, à l'unité, aux éditions du CER publié, et le
  taux sans les conventions est celui de `cinoc errors rates --without-nature
  convention`. Deux sections du rapport, après l'échelle de taux : « Ce que pèsent
  les conventions dans le taux », et « Profil de risque » — pour 10 000 caractères de
  vérité terrain, les mots remplacés, chiffres faux, orthographes modernisées ou
  archaïsées, passages perdus ou ajoutés, textes remplacés, et les sorties tronquées
  (moins de la moitié des caractères de la référence, seuil déclarable), à côté d'une
  chaîne de référence que la spec peut nommer (`evaluation.risk_profile`). Fiches
  FR/EN du glossaire. Le mode rapide, défaut, n'ajoute rien (D-313). Refusés au
  chargement : un `risk_profile` sans `error_shares` demandée, ou une chaîne de
  référence inconnue.
- **Le graphème devient l'unité de caractère par défaut** (D-455, décision A-C6
  du mainteneur, 2026-12-21) : `character_unit` vaut `grapheme` quand la vue ne
  le dit pas, et il est **toujours écrit** dans la vue sérialisée (manifeste,
  protocole), jamais omis ; un `RunResult` antérieur au schéma 9 est refusé, donc
  un fichier sans ce champ n'est jamais lu au nouveau défaut. Les `RunResult`
  restampés (campagne de référence v8, démonstration) déclarent explicitement
  `codepoint`, l'unité dont ils ont été notés. Aucun chiffre ne change sur du
  français NFC (22 138 points de code, 22 138 graphèmes sur `corpus/37-GT-BNL`).
  `error_shares` lit une vue au graphème tant qu'aucun texte noté n'a de graphème
  de plusieurs points de code, sinon le dit dans la section.
- **Le graphème comme unité de caractère** (D-453) : une vue peut déclarer
  `character_unit: grapheme` (défaut `codepoint`, absent du JSON : aucun chiffre
  publié ne change). Le CER, `cer_diplo`, `char_accuracy` et les confusions de
  caractères comptent alors des clusters de graphèmes étendus (UAX #29, comme
  OCR-D et dinglehopper) : `uͤ`, `q̃` ou un émoji ZWJ coûtent une édition, non deux
  ou davantage. Segmentation en bibliothèque standard
  (`formats/text/graphemes.py`, règles mises en œuvre et écarts documentés) ; l'unité
  entre dans le protocole avec la vue. Sur `corpus/37-GT-BNL` (français NFC),
  graphèmes et points de code coïncident, donc le CER aussi. Changer le défaut
  des nouvelles specs est la décision A-C6, au mainteneur. `RunResult` reste au
  schéma 8.
- **Sondes de fidélité : la part des formes diplomatiques que la sortie réécrit**
  (D-452, exploratoire) : un document du corpus peut déclarer `probes:`, des
  formes vérifiées sur l'image et gardées par la vérité terrain (`form`, `kind` :
  `misprint`, `old_spelling` ou `other`, `note` facultative). La métrique
  `rewrite_rate` donne la part des occurrences de sonde que la sortie n'a pas
  copiées (une coquille « corrigée », une graphie ancienne modernisée ou
  archaïsée, une forme omise), lue sur l'alignement au caractère des textes de la
  vue ; une forme qui revient deux fois compte deux occurrences. Une sonde absente
  de la vérité terrain est refusée au chargement, document et sonde nommés. Fiche
  FR/EN, effectifs à lire avec le taux ; `RunResult` reste au schéma 8. Le profil
  de risque des chaînes génératives (taux par 10 000 caractères) est différé avec
  K4b : il dépend du même typage des erreurs.
- **L'échelle de taux : ce que coûte chaque convention** (D-451) : une vue peut
  déclarer `ladder:` (des identifiants de `conventions.yaml`, dans l'ordre). Cinoc
  en tire une vue par échelon, cumulative, repliée par un vrai profil de
  normalisation défini en données (donc enregistré par contenu au protocole), et
  note le taux (`cer`, `wer_words`), le rang et le test de rangs de chaque
  échelon. Une nouvelle section du rapport, « Ce que coûte chaque convention »,
  les montre et **signale l'échelon où le classement change**. Sans `ladder:`, la
  première vue texte suit les conventions que la vérité terrain déclare
  (`ladder: []` l'éteint). Convention inconnue ou répétée, vue sans profil : refus
  au chargement. `RunResult` reste au schéma 8, aucun chiffre ne change sans
  échelle. Les parts par type sans index (K4b) sont différées.
- **La vérité terrain déclare ses conventions et son producteur** (D-450) : le
  corpus accepte un bloc `transcription:` (niveau OCR-D, forme employée pour
  chaque convention de `conventions.yaml`, signes jamais précédés d'une espace,
  producteur : personne, OCR ou modèle). Un identifiant ou une forme inconnus
  sont refusés au chargement de la spec. L'inventaire des signes distingue une
  convention déclarée (plus une question) d'une déclaration contredite par les
  données. Une chaîne dont une étape emploie le producteur déclaré, ou sa
  famille, est signalée « avantagée par construction » par `cinoc run --check`
  et dans les mesures clés du rapport. Une vue peut aussi définir son profil en
  données (`custom_profile`, avec une liste `conventions`) ; son contenu entre
  au protocole. Aucun chiffre ne change ; `RunResult` reste au schéma 8.
- **Conventions d'écriture déclarées une fois** (D-449) : `conventions.yaml`
  (couche 2) nomme 21 classes d'équivalence (apostrophe, tiret, s long, ligatures
  œ et æ, u/v, i/j, césure de fin de ligne…), chacune avec ses exemples rejoués
  au chargement. Les profils de normalisation intégrés bâtissent leur table
  depuis ces noms au lieu de la recopier ; leur sortie et l'empreinte du
  protocole ne changent pas (prouvé sur les 17 profils). Les types d'erreurs
  `nature: convention` nomment les leurs (champ `conventions`), et un test
  vérifie que les deux descriptions concordent. `error_types.yaml` change de
  texte : l'index des erreurs se reconstruit une fois, sans qu'aucun type ne
  change. Les constantes `DIPLOMATIC_*` et `DEHYPHENATE` du module disparaissent.
- **Inventaire des signes** (D-448) : l'analyse `sign_inventory`, demandée par
  son nom (`--analyses sign_inventory`) ou en mode détaillé, compte dans la
  vérité terrain et dans chaque sortie les signes hors lettres, chiffres et blancs,
  et les espaces collées à la ponctuation (`␣;`, `«␣`), puis signale ceux dont
  l'écart est à sens unique, fréquent et réparti (au moins 20 occurrences dans
  10 documents, rapport 8) : probablement une convention d'écriture, non une
  erreur de lecture. Le rapport l'affiche en tête, avant les scores. Heuristique,
  seuils écrits au résultat ; aucune métrique ne change.
- **Ponctuation à part** (D-447) : `wer_words` (WER sur les mots coupés aux
  blancs, ponctuation retirée en tête et en fin de mot, règle OCR-D : `trois ;`
  contre `trois;` ne coûte rien) et `punct_er` (distance d'édition sur la suite
  des signes de ponctuation, exploratoire). `wer` et les autres métriques au mot
  ne changent pas.
- **Page Runs de l'app web** (D-439) : chaque run servi avec son corpus, ses
  chaînes, ses pages, l'étendue de ses CER et ce qui lui manque ; une recherche ;
  deux runs côte à côte (`/compare`, les chiffres de `cinoc compare`) ; le run en
  cours, son avancement et son arrêt — hors mode public.
- **Relecture page par page** (D-440) : la liste des pages d'un run
  (`/reports/{nom}/pages`), les plus fautives d'abord si on veut, et celles qui
  restent à relire ; sur chaque page, la ligne choisie agrandie, la VT face à ce
  que lit chaque chaîne, l'avis à côté, la page suivante au clavier. L'index des
  erreurs passe au schéma 7 : un index existant est à reconstruire.
- **Synthèse d'un run** (D-441) : un run s'ouvre sur ses taux par chaîne avec un
  point par page, ses pages les plus fautives et cinq questions à déplier ; la
  page dit aussi quelles analyses manquent et comment les obtenir. Le rapport
  complet reste à un onglet de là.
- **Trier, recalculer, juger les erreurs d'un run** (D-443) : vingt-sept types
  d'erreurs au lieu de sept, chacun dit convention d'écriture, défaut de la VT ou
  erreur de lecture ; `cinoc errors search` filtre aussi par mot entier, par mot
  connu ou non de la VT, par ce qu'une autre chaîne lit au même endroit, et écrit un
  CSV ; `cinoc errors rates` et la page *Taux par type* décomposent le taux de
  chaque chaîne et le rendent sans ce qu'on écarte (lecture exploratoire, pas un
  score publié) ; `cinoc errors judge` et les cases de la page *Erreurs* donnent le
  même avis à plusieurs erreurs ; outil MCP `errors_rates`. L'index des erreurs
  passe au schéma 8 : un index existant est à reconstruire.
- **Mots remplacés** (D-444) : un type d'erreur `replaced_word` reconnaît un mot lu
  comme un autre mot réel que sa forme n'explique pas (« Monseigneur » lu
  « Monsieur »), par une distance entre lettres ; tri par distance
  (`--order distance`) et filtre « VT confirmée par » une autre chaîne
  (`--confirmed-by`). L'index des erreurs passe au schéma 9 : à reconstruire.
- **Nouveau run** (D-442) : la page part d'une question — comparer des chaînes,
  contrôler une segmentation (`--qc-segmentation`, jusque-là en ligne de commande
  seulement), corriger un ALTO —, n'offre que les corpus qui peuvent y répondre et
  les chaînes prêtes ici, et dit avant de lancer ce qui partira : unités, appels
  payants, avertissements, ou la raison d'un refus (`POST /api/runs/plan`). Un run
  lancé de la page peut porter un nom, se répéter (sa dispersion est dans la
  synthèse) et plafonner ses appels payants ; ce plafond est **0** par défaut dans
  la page.

**Le banc**

- **Profil `faithful_copy` (D-436)** : les conventions d'une vérité terrain en
  copie fidèle, qui garde ses césures, sa ponctuation et ses espaces. Apostrophe
  droite ou typographique, césure `¬`, `‐`, `‑` (U+2011) ou `-`, espace fine, insécable ou simple,
  forme composée ou décomposée y sont un même signe ; une césure, une apostrophe
  ou une espace absente reste une erreur, et aucun mot n'est recollé.

- **Interroger un run, pour une personne ou un agent (D-405).** `cinoc query
  run.json` rend les agrégats principaux avec leurs effectifs (*n notés / n
  attendus*) ; `--metric cer --order desc` les observations par document,
  triées, par pages ; `--document` tout ce que le run publie sur une page ;
  `--json` la réponse telle qu'un agent la reçoit. La même fonction sert
  `GET /api/reports/{name}/query` et le serveur MCP `cinoc mcp --reports-dir
  DOSSIER` (extra `[mcp]`), en **lecture seule** : liste des runs, vue
  d'ensemble, observations, détail d'un document, page en JPEG réduit,
  comparaison de deux runs, et une consigne `diagnostiquer` qui demande de
  citer, pour chaque constat, le run, la vue, la métrique et la page. Rien n'y
  est calculé : chaque nombre est un nombre du `RunResult`.
- **L'index des erreurs d'un run (D-406).** `cinoc errors build run.json
  --spec config.yaml --resume-dir cache/` re-note le run depuis son cache, sans
  appeler de moteur, et écrit `run.errors.sqlite` : chaque bloc d'éditions du
  CER, sur chaque page, sous chaque pipeline et chaque vue, avec le texte de la
  VT, le texte lu et leur contexte. L'index ne contredit jamais le run : les
  substitutions, suppressions et insertions des occurrences d'une page doivent
  retomber exactement sur la statistique CER publiée, sinon il est refusé et
  n'est pas écrit. Deux constructions des mêmes entrées ont la même empreinte.
  `cinoc errors search` le filtre (`--contains ſ`, `--kind deletion`) ou le
  groupe (`--group-by confusion` : les paires *VT → lu* les plus fréquentes),
  sans plafond ; les mêmes réponses par `GET /api/reports/{name}/errors` et
  les outils MCP `errors_search`, `errors_group`.
  Chaque occurrence porte sa ligne dans la VT quand le profil de la vue garde
  les lignes (sinon la ligne n'est pas devinée). Les différences que le
  profil **replie** (un « ſ » lu « s » sous un profil qui plie le s long) sont
  rangées à part, avec la règle qui les replie, et n'entrent dans aucun
  compte : `--tolerated`, `tolerated=true` sur la route et les outils MCP
  (D-407).
  Une campagne de contrôle de segmentation, qui ne note que la mise en page, a
  aussi son index : les éditions de son CER par région de la VT. Chaque vue a une
  métrique indexée, nommée dans chaque réponse (`metrics`) ; un run qui ne note
  aucun texte est refusé, jamais rangé vide (D-416).
  L'index est lié au résultat qu'il décrit : construit sur une VT, une sortie ou
  des réglages de vue changés depuis le run, il est refusé même si les comptes
  retombent ; lu à côté d'un autre résultat, ou après un changement des types
  d'erreurs, il se dit à reconstruire. Une ligne perdue est rangée à sa ligne,
  non à la précédente. L'index passe au schéma 5 (D-418).
  Un run d'avant D-404 dont la VT déclare des zones exclues se scelle et s'indexe
  encore. La page Erreurs n'épuise plus la limite de débit avec ses images de
  ligne (D-420).
- **Page « Erreurs » d'un rapport servi** (`/reports/<nom>/errors`) : l'index
  des erreurs lu côté serveur, sans script — filtres (vue, pipeline, type,
  texte, tolérées), regroupements (confusion, type, page, pipeline) dont chaque
  ligne ouvre ses occurrences, pagination ; tous les filtres sont dans l'URL.
  Un lien « Erreurs » apparaît dans la liste des rapports quand l'index existe ;
  sans index, la page donne la commande qui le construit (D-408).
- **Page « Document »** (`/reports/<nom>/document/<id>`) : l'image de la page,
  les deux textes comparés par moteur avec chaque occurrence marquée à sa place,
  et, quand la VT est une ALTO/PAGE dont le texte est exactement celui que la
  vue a noté, les lignes de VT dessinées sur l'image. L'image de la ligne d'une
  occurrence est servie (`/reports/<nom>/line/<id>`), montrée dans la page
  Erreurs, et rendue à un agent par l'outil MCP `line_image`. L'index des
  erreurs passe au schéma 2 (textes comparés, géométrie vérifiée des lignes) :
  un index du schéma 1 se reconstruit (D-409).
- **Carnet de revue** (`<run>.carnet.sqlite`, en ajout seul) : statuts (à voir,
  confirmé, tolérable, VT suspecte, VT fausse, à resegmenter), notes, constats
  d'agent avec leurs preuves et verdicts des personnes. `cinoc notes add|list`,
  formulaire sur la page Document (`POST /api/reports/<nom>/notes`, refusé en
  mode public), outils MCP `notes_list` et `note_add`. Un agent propose ;
  « confirmé » et « VT fausse » sont réservés aux personnes. Le carnet ne
  change aucun chiffre (D-410). Une note garde l'empreinte du résultat sur
  lequel elle a été écrite ; s'il est remplacé, elle se dit « autre résultat » et
  ne se juge plus (D-418).
- **Un agent, de bout en bout** : un scénario MCP joué en test sur une VT de
  mise en page (catalogue, vue d'ensemble, inférence, structure groupée et
  cherchée, page à calques, constat cité au carnet, puis export de la même
  valeur vers MLflow) et sur le corpus de référence (les éditions groupées
  retombent sur les comptes publiés du CER). Le guide décrit la séance
  (D-434).
- **`cinoc export mlflow`** (extra `[mlflow]`) : un run copié dans un suivi
  MLflow — un run parent, un enfant par pipeline ; chaque valeur avec ses
  effectifs, chaque absence en étiquette avec son motif, jamais en 0 ;
  l'expérience nommée par la série ; un run déjà exporté refusé ; la
  télémétrie de MLflow coupée par défaut (D-433).
- **Les variantes d'une spec** : à côté de `bench.yaml`, une personne pose
  `bench.variants.yaml` — les réglages qu'on peut faire varier
  (`pipeline.étape.réglage`, valeurs ou bornes), vérifiés contre les réglages
  déclarés des briques. `cinoc run bench.yaml --variant clé=valeur` et les
  outils MCP `run_plan`/`run_launch` (`settings`) ne choisissent que dedans ;
  le run porte un condensé des réglages, le journal les écrit, le budget ne
  bouge pas (D-431).
- **Les inspections, pour un agent** : outils MCP `inspections_list` et
  `inspection_image` (les découpages d'une page sans vérité terrain dessinés
  sur son image, par catégorie ou dans l'ordre de lecture, sans statut) ;
  `notes_list` et `note_add` prennent une `inspection` — statuts d'agent
  seulement, « découpage bon » reste aux personnes, et la page servie dit
  « constat d'agent, à juger » (D-430).
- **La page à calques** : les zones de l'index (vérité terrain, sorties)
  dessinées sur la page, colorées par statut, par catégorie ou numérotées dans
  l'ordre de lecture, avec leur légende — outil MCP `page_image` avec `layers`,
  section « Calques » de la page Document (D-429).
- **La structure, pour un agent** : outils MCP `structure_search` et
  `structure_group` (zones et événements de lignes de l'index, avec les
  statistiques publiées sur lesquelles ils retombent) ; la consigne
  `diagnostiquer` regarde la mise en page, puis la page, avant de conclure
  (D-428).
- **La structure dans l'index des erreurs** : `cinoc errors build` range aussi,
  pour toutes les pages, les zones de la vérité terrain et de chaque sortie
  (boîte, catégorie, statut, paire, rang de lecture, groupe) et les événements
  de lignes (manquée, coupée, fusionnée, traversante, parasite) ; leurs comptes
  doivent retomber sur `region_detection` et les métriques de lignes publiées,
  sinon l'index est refusé. `cinoc errors structure RUN` les cherche et les
  groupe. Un index construit avant doit être reconstruit (D-427).
- **Un run lancé par l'agent ou par le web a son index des erreurs** : il est
  construit à la fin du job depuis son archive, et après une re-notation par
  l'agent ; `run_status` dit s'il est construit, non indexable, ou en échec et
  pourquoi — un échec n'efface pas le run. `cinoc errors build` re-note la
  répétition que le rapport publie (la dernière de `--repeat`), plus la
  première. Le serveur MCP ne relit plus un run inchangé à chaque question
  (D-426).
- **L'incertitude publiée, lisible sans le rapport** : `cinoc query RUN --inference`
  et l'outil MCP `inference` rendent les tests appariés (Δ, p, p de Holm,
  intervalle, statut confirmatoire ou exploratoire) et les analyses de rangs que
  le run publie, sans rien recalculer. **Deux runs comparables ?** `cinoc compare`
  et l'outil MCP `compare` nomment ce qui les distingue au-delà de leurs
  pipelines : politique d'échec, corpus (ou identité non publiée), protocole,
  définition d'une vue (D-425).
- **Ce que l'installation sait faire, pour un agent** : outils MCP `engines_list`
  (moteurs, segmenteurs et briques, et pourquoi l'un est indisponible),
  `recipes_list`, `profiles_list`, `profile_preview` — ce qu'imprime `cinoc list`,
  par la même fonction. `cinoc mcp` ne charge plus la pile web : l'extra `[mcp]`
  suffit, y compris avec `--specs-dir` (D-424).
- **Juger des découpages dans `cinoc serve`** : `cinoc inspect --json` enregistre
  l'inspection ; posée sous `<rapports>/inspections/`, elle est servie
  (`/inspections/<nom>`) avec le même dessin que le fichier autonome et, sous chaque
  page, un avis par découpage : « découpage bon », réservé aux personnes, ou « à
  resegmenter ». L'avis va au carnet de revue, à côté de l'inspection, et se relit
  avec `cinoc notes list` ; un découpage refait le fait dire « autre résultat »
  (D-422).
- **Un run, un seul chemin** (`app.run_case`) : la CLI, l'app web et l'agent
  lancent un run par la même fonction — mêmes contrôles, même budget.
  `cinoc run --check` compte les **appels facturés** et chiffre ce qui se borne
  avant l'appel (les pages, le plafond de sortie d'un modèle au jeton) ;
  `--budget N` refuse, avant tout appel, un run qui en ferait plus (D-411).
- **L'agent agit, dans ce qu'une personne lui ouvre** : `cinoc mcp --specs-dir
  DIR --budget N` ajoute `run_plan`, `run_launch`, `run_status`, `run_cancel` et
  `run_rescore`. L'agent lance les specs déposées par une personne, sans en
  écrire ; le budget (zéro par défaut) est commun à tous les runs qu'il lance, et
  un run qui n'y tient plus est refusé avant tout appel, correcteur `saknussemm`
  sur Mistral compris (D-415) ; il est tenu aussi pendant le run, tentatives
  recommencées comprises (`cinoc run --budget` de même) ; un run ou une
  re-notation de l'agent ne remplace jamais un résultat existant ; le dossier des
  specs est dans celui des rapports, pour que leurs images s'y relisent (D-417) ;
  aucun outil ne relève le budget ; jamais en mode public. **Journal des
  actions** (`journal.jsonl`, en ajout seul) : chaque lancement, refus,
  annulation, re-notation et fin de run, de l'agent comme du web (D-412).
- **Types d'erreurs** (`cinoc/app/error_types.yaml`) : chaque occurrence de
  l'index reçoit le type de la première règle qui la reconnaît — ligature,
  s long, u/v, i/j, apostrophe, trait d'union de fin de ligne, diacritique — ou
  `other`. Une règle porte des exemples positifs et négatifs, rejoués au
  chargement : sans eux, ou si l'un échoue, elle ne se charge pas. Filtre et
  regroupement par type (page Erreurs, `cinoc errors --type`, `--group-by
  type`, MCP) ; la part non classée est toujours dite. L'index passe au
  schéma 3 : un index antérieur se reconstruit (D-413).
- **Événements de structure, une seule définition**
  (`evaluation/structure_events`) : ligne manquée, coupée, fusionnée,
  traversante, parasite, et lignes déplacées. Les métriques de lignes et le coût
  par région de la VT les lisent au lieu de les compter chacun ; aucun chiffre
  ne change (D-414).
- **Moteur déterministe** : pipelines OCR / HTR / VLM / OCR→LLM, exécutés par
  un orchestrateur unique (CLI **et** web), `RunManifest` reproductible,
  annulation et timeout coopératifs.
- **Recettes** (`cinoc list recipes`) : une forme de pipeline nommée par son
  intention — OCR seul, OCR puis LLM, VLM seul, segmentation puis lecture,
  vote de trois moteurs, ALTO corrigé… —, des briques et des réglages au choix,
  des étapes facultatives (`--with`) ; plusieurs recettes en file forment un
  run comparé. Un seul constructeur sert la page, `cinoc run --recipe`,
  `cinoc hybrid` et `cinoc correct`.
- **Réglages déclarés** par chaque brique : la page génère son pli de réglages,
  `cinoc list engines <brique>` dit ce qu'elle consomme, produit et exige (un
  nom mal tapé reçoit le plus proche), et l'empreinte d'archive ne bouge que si
  la sortie peut bouger.
- **Archive et reprise** : `--resume-dir` archive chaque unité, `--offline`
  re-note l'archive sans rappeler aucun moteur ; le manifeste dit quel modèle a
  servi et garde la réponse native de chaque moteur distant.
- **Métriques** : familles caractère/mot (CER/WER/MER/cMER…), philologiques
  (diacritiques, MUFI, abréviations, numéraux romains, archaïsmes), conformité
  HIPE, calibration (ECE/MCE), NER, inter-moteurs (Wilcoxon/Friedman/Nemenyi,
  oracle, Jensen-Shannon), distribution par ligne, longitudinal (OLS + Pettitt),
  qualité d'image, données structurées, bilan de correction. Chaque métrique a
  sa fiche (référence nommée, unité, catégorie établie / adaptée /
  exploratoire) ; jiwer, dinglehopper et `roman` sont exécutés en CI comme
  références, le scorer HIPE-OCRepair fournit un golden.
- **Moteurs first-party** : Tesseract, Kraken, Pero, Calamari, Mistral OCR,
  Google Vision, Azure Document Intelligence (OCR/HTR) ; OpenAI, Anthropic,
  Mistral, Ollama et tout serveur compatible OpenAI (LLM/VLM). Jetons — de
  cache et de raisonnement compris — et coûts remontés ; tarifs datés ; les
  modèles se demandent au fournisseur.
- **Des confidences par mot pour les moteurs qui n'en produisent pas** :
  `text_confidences` note chaque mot avec un modèle de langue d'époque, ce qui
  allume la calibration pour l'OCR Mistral, un VLM ou un texte corrigé. Ce
  n'est pas une confiance moteur (sûreté des pixels) mais la plausibilité du
  mot ; le rapport compare les deux sur le seul critère commun — laquelle
  prédit le mieux une erreur.

**Segmentation et mise en page**

- Segmenteurs : PP-DocLayout (local), endpoint object-detection HuggingFace
  (distant), `doclayout_yolo` (extra `[yolo]`, installable par pip, poids tirés
  du Hub au premier run), et `tesseract_layout` (l'analyse de page de
  Tesseract). Chacun déclare ses classes et son corpus d'entraînement, visibles
  dans `cinoc list engines`.
- **Brancher un segmenteur sans écrire de Python** : `cli_layout` lance un outil
  externe (eynollah, `kraken segment`, dhSegment…) et relit le PAGE-XML ou
  l'ALTO qu'il écrit ; `ocrd` fabrique le workspace METS d'un processeur
  OCR-D, le lance et relit son PAGE-XML. Ligne de commande seulement : le
  lanceur web les refuse, instance privée comprise.
- **La chaîne NDNP de la Library of Congress, exécutable telle quelle** :
  `tesseract_layout`, `--psm` choisi selon la classe de région, et `gap_fill`,
  qui croise la lecture par régions avec une passe page entière pour que ce
  qu'un détecteur rate ne disparaisse pas du texte.
- **Export ALTO XML** (option *Exporter l'ALTO*, `--alto-dir`) : un ALTO par
  document, téléchargeable depuis le rapport (`alto.zip`), ré-importable dans
  eScriptorium ou Transkribus. Les ALTO et PAGE écrits par Cinoc passent les XSD
  officiels (ALTO 4.4, PAGE 2019), vérifié en test.

**Contrôle qualité de la segmentation Gallica** (D-316 → D-342, guide
[`docs/qc-segmentation.md`](docs/qc-segmentation.md))

- `cinoc corpus qc <dossier>` lit un corpus rangé (image, ALTO Gallica, vérité
  terrain, zones exclues facultatives, CSV de strates et de grappes), exclut avec
  leur motif les pages non mesurables et **signale** les vérités terrain qui
  reprennent les lignes de Gallica (filiation).
- `cinoc run <corpus> --qc-segmentation` compare cinq chaînes à reconnaisseur
  constant — Gallica tel quel (G0), lignes Gallica relues (GG), blocs Gallica et
  lignes refaites (GN), tout resegmenté (NN), segmentation de la vérité terrain
  (VV) ; `--check` avertit d'un segmenteur que déclare la vérité terrain, d'une
  filiation, d'une page devenue non mesurable. Une vérité terrain à **régions
  seules** se mesure au grain du bloc (`--qc-unit region` : G0, GN, NN et VB, les
  blocs de la vérité terrain relus).
- Métriques de lignes (`line_*`, `baseline_deviation_rate`,
  `line_identity_cer`), types de régions ramenés à un vocabulaire commun,
  `reference_region_cer` (le texte de chaque région de la vérité terrain ; une
  ligne sans géométrie s'y range par la boîte de sa région — le texte d'un VLM lu
  bloc par bloc était perdu tout entier).
- Brique **`granite_docling`** : Granite Docling V2 (IBM) servi à une adresse
  compatible OpenAI (`vllm serve`), segmenteur **et** lecteur de bloc — la page
  découpée et lue d'une passe, sa sortie DocLang lue par `formats/doclang.py`.
  Refusée en mode public (elle poste la page à une adresse).
- Le fan-out ne lit plus une région que sa source **déclare** sans texte
  (illustration, graphique, image, séparateur) : une `Illustration` Gallica qui
  recouvre du texte se faisait relire, et ce texte comptait double. Le vocabulaire
  commun des types lit aussi les noms d'éléments PAGE (`ImageRegion`…) et gagne la
  catégorie `separator`.
- Métrique **`reference_group_cer`** : le CER par région de la VT, au grain que la
  sortie permet — les régions qu'un même texte de la sortie recouvre (la moitié de
  leur aire au moins) sont comparées d'un seul tenant. Un lecteur de bloc ne paie
  plus la taille de ses blocs, seulement ce qu'il lit mal ; c'est le coût du tri
  au grain du bloc (`--qc-unit region`).
- Les coordonnées des **PAGE d'avant 2013** (`<Coords><Point x= y=/></Coords>` :
  IMPACT, Europeana) sont lues. Ces pages passaient pour n'avoir aucune géométrie,
  sans avertissement : blocs non découpés, mesures de structure sans objet.
- `granite_docling` **déclare coupée** une réponse arrêtée par `max_tokens` : une
  page dense perdait ses derniers blocs sans un mot.
- Un bloc que la vérité terrain délimite **sans le transcrire** (un tableau) ne juge
  plus : le texte lu dedans comptait en insertions.
- `granite_docling` lit une grande page **par bandes** (`band_pixels`) à la définition
  que son entrée accepte, et les recoud ; par défaut, la page entière comme avant.
- **Tri par page** `keep` / `resegment` / `undetermined` sur une règle déclarée
  (`--triage-threshold`, `--triage-confidence`), avec intervalle par strate sur les
  grappes ; **attribution** des erreurs par région (lignes manquées, coupées,
  fusionnées, traversantes) ; exports `<csv>.regions.csv` et `<csv>.pages.csv`.
- Section **Segmentation (contrôle qualité)** du rapport : règle, strates,
  distribution des coûts, pages les plus coûteuses, coût de chaque type d'erreur,
  régions manquées par type, superposition des lignes sur six pages.
- Mesuré à 5 000 pages (synthétiques) et validé sur la presse ArGiMi
  ([`campaigns/qc-segmentation-argimi/`](campaigns/qc-segmentation-argimi/README.md)).
  Corrigés au passage : les blocs des **marges** ALTO sont lus (titre courant,
  folio) ; un **moteur absent** fait échouer l'étape à la première unité ; le
  rapport n'embarque plus les exports ni les fac-similés au-delà d'un budget
  d'octets (`--json`, `--csv`, saveur dossier) ; une page décodée une fois pour
  toutes ses lignes.

**La mise en page dessinée page par page** (D-400)

- Dans la fiche de chaque page, sur son image : la vérité terrain et chaque
  pipeline de la vue `structure` sont des **vues**, à zones remplies ; une ou deux
  montrées à la fois (la seconde en pointillés, d'un ton plus sombre), pour
  comparer la vérité terrain à un pipeline ou deux pipelines entre eux, zoom
  compris. Trois lectures : **erreurs** (chaque zone appariée, fusionnée,
  découpée, mal délimitée, manquée ou en trop, selon la bijection et les relations
  mêmes des métriques), **types de zones** (le type déclaré, en vocabulaire
  commun ; un pipeline sans type de zone de texte, sans OLR donc, le dit ; le
  texte sans type en bleu clair, du texte encore),
  **ordre et articles** (l'article de chaque zone, son rang, le chemin de lecture
  de chaque vue). Une zone qui en contient d'autres de sa vue (une illustration
  de la page entière) n'est qu'un contour, sous elles. Sous l'image, la
  **description logique** des vues montrées : ordre de lecture, articles, types,
  début du texte.
- La fiche d'une page lit le CER par moteur et le texte comparé dans la **première
  vue qui porte un CER** : un banc qui déclare `structure` avant `texte` avait des
  fiches sans CER ni texte.
- Section **Segmentation** : la typologie des zones appariées, par pipeline (même
  type, confusions les plus fréquentes).
- Analyse `layout_views`, en mode détaillé (`--analyses toutes`, ou nommée) ; au
  plus 60 pages dessinées, les moins bien segmentées d'abord.
- Les régions PAGE non textuelles sans `@type` (`ImageRegion`, `TableRegion`…) et
  l'étiquette `picture` sont rangées dans leur catégorie (`illustration`,
  `table`) au lieu de `other`.
- **Les séparateurs ne sont plus des zones** (D-401) : `SeparatorRegion` d'un
  PAGE et `GraphicalElement` d'un ALTO ne sont des unités d'appariement d'aucun
  côté. Ils comptaient comme zones à trouver — toujours « manquées » — et
  faisaient une zone sur cinq de la presse BnF (1 941 sur 9 291).
- **`region_ref_overlap` amendé** (D-401) : deux zones de la vérité terrain se
  recouvrent quand la moitié au moins de la plus petite est dans l'autre (la
  règle était : toute intersection). Des voisines qui se touchent de quelques
  pixels restent jugées pour les fusions et les scissions : la règle d'origine en
  écartait 32 % des zones de texte de la presse BnF, et le taux de scission en
  était sous-estimé. Le seuil est le plus faible chevauchement qui puisse, à lui
  seul, faire compter une segmentation identique à la vérité terrain comme une
  fusion ou une scission.
- **Fusions et scissions admissibles, comptées à part** (D-402) : réunir deux
  paragraphes qui se suivent dans un même article, l'un sous l'autre, ou couper
  une zone à l'horizontale, ne brouille pas la lecture. Ces fusions et scissions
  sont comptées par deux nouvelles métriques (`region_merge_allowable_rate`,
  `region_split_allowable_rate`) ; `region_merge_rate` et `region_split_rate` ne
  gardent que celles qui mêlent les textes ou tranchent les lignes. Règle du
  cadre d'évaluation de PRImA, sans ses poids. Dans le dessin, elles sont en bleu.

**Post-correction structurée** (`ALTO → ALTO`)

- Corrige un ALTO existant **dans** sa mise en page : chaque ligne garde son
  identifiant, donc l'appariement avant/après est connu au lieu d'être deviné.
  Producteurs : déterministe (règles, hors ligne), Ollama, Mistral sur le texte
  et `mistral_vision`, qui découpe chaque ligne dans l'image et la montre au
  modèle (lot scindé sous le plafond de huit images par appel). Le rapport
  montre ce qui a été changé **et ce que le correcteur a refusé de changer**
  (artefact `DECISIONS`), avec des métriques d'identité de ligne. CLI
  (`cinoc correct`, `--producer`) et web (recette `alto_corrige`).
- **Le scoreur de qualité D'AlemBERT** (extra `[qe]`) pour le routage sélectif :
  il note le besoin de correction d'une ligne sans punir l'orthographe d'époque
  (note prise sur une copie dé-glyphée, `ſ` → `s`, le document restant
  intact). AUC ligne 0,766, contre 0,500 pour l'heuristique de référence.

**Le rapport**

- **Rapport HTML autonome et interactif** : 4 onglets, graphes SVG serveur
  (zéro JS de calcul), tables triables, drill-in moteur/document, comparaison
  de 2 runs côté client, glossaire, **bilingue FR/EN** (`--lang en` sur
  `cinoc demo`, `cinoc run` et `cinoc compare`, la console restant en
  français ; nombres localisés à l'affichage, couches machine en point).
- **Saveurs** : fichier unique (images inline), dossier/ZIP (images séparées) ;
  le rapport prend tels quels des liens IIIF/HF (images chargées depuis
  HuggingFace), qu'aucune commande n'écrit encore.
- **Composition des chaînes** : les étapes réellement exécutées, la forme du
  graphe, le fan-out et les réglages effectifs de chaque brique, lus du
  manifeste. Deux chaînes de même nom disent ce qui les distingue à côté du nom
  (`ocr.lang=fra`), et `cinoc compare` avertit quand deux chaînes appariées par
  leur nom n'ont pas la même composition (`ocr.lang : fra -> eng`). Les noms ne
  changent pas : ils entrent dans la clé d'archive.
- Le rapport dit la convention de normalisation à côté de chaque chiffre, et
  une vue sans aucun chiffre dit pourquoi (pas de vérité, ou toutes ses unités
  en échec) au lieu d'un tableau vide.

**Corpus et application web**

- **Bibliothèque de corpus** : dépôt ZIP, imports IIIF (pleine résolution, par
  le service d'images) / Gallica / eScriptorium / HuggingFace, datasets curés
  Cinoc (import + découverte automatique par compte et tag), recherche
  HTR-United (qui renvoie vers la source et ne télécharge rien).
- **Interface web / Space** : composeur de recettes (SSE, journal par unité,
  arrêt qui coupe l'appel en vol), historique longitudinal, page de
  segmentation, mode public *fail-closed*.
- **Extensibilité** : un point d'extension unique (briques de pipeline) via
  entry-points `cinoc.modules`, découverte au lancement, fail-closed en mode
  public. `docs/PLUGINS.md` (en anglais) donne un module complet, le script
  qui l'emploie sans paquet et sa spec — tous trois exécutés par la suite ;
  `DeadlineExceeded` rejoint `cinoc.adapters.extension`.

**Ligne de commande**

- `demo`, `run`, `correct`, `corpus`, `list`, `hybrid`, `compare`, `history`,
  `serve` ; export JSON/CSV ; export JSONL conforme HIPE-OCRepair ; validation à
  blanc (`--check`, qui refuse aussi une langue Tesseract non installée) ;
  fourchette sur runs répétés (`--repeat`, `pipeline · vue · métrique`, écrite
  dans `<rapport>.variance.json`, le rapport HTML portant le dernier run).
  **Toute capacité de l'app web est accessible
  en ligne de commande**, et réciproquement — vérifié mécaniquement.
- Une ligne de progression par unité terminée (`[3/16] pipeline · document —
  fait`) sur la sortie d'erreur, pour `cinoc run`, `cinoc correct` et
  `cinoc hybrid`, puis un bilan ; une console cp1252 lit `->` pour `→`.
- **Noter des sorties d'un autre outil, sans moteur** : `precomputed` lit du
  texte, et le guide donne la spec qui note un ALTO (`alto_source` →
  `layout_to_text`), exécutée telle quelle par la suite et sur la roue
  installée.
- **Exemple exécutable** : `examples/config.yaml`, un run complet sans moteur
  ni réseau (ses images ne sont pas livrées, il le dit).

### Modifié

- **Tesseract lit chaque page une seule fois** : texte, confidences et ALTO
  sortaient de deux ou trois passes d'OCR ; le binaire est lancé une fois pour
  toutes les sorties — identiques à l'octet, 2 à 3 fois plus vite, en
  parallèle sans perdre d'unité. Les données de langue lues (`*.traineddata`,
  par leur empreinte) entrent au manifeste et dans la clé d'archive.
- **Mesuré : le mode rapide** fait 29 s contre 616 s sur trente unités ; une
  spec de six métriques produisait trente-quatre analyses (98 % du temps
  d'évaluation) et un rapport de plusieurs dizaines de mégaoctets.
- **Une seule définition du CER**, un seul alignement (celui du WER, de coût
  minimal) pour toutes les analyses qui disent *quelles* erreurs ; l'intervalle
  de confiance porte sur l'agrégat micro affiché ; le vote ne dépend plus du
  nom des sources ; l'ordre de lecture lit les colonnes ; la pente
  longitudinale porte son test.
- **Des noms qui ne promettent pas plus qu'ils ne mesurent** : `searchability`
  suit l'échelle `fuzziness: AUTO` de Lucene, `ner_f1_exact` (nouvelle) juge
  aussi la forme écrite des entités, et les numéraux romains ne prennent plus des mots
  pour des nombres.
- **Une inférence tracée** : les quatre fournisseurs LLM tournent sous les
  mêmes réglages, écrits au manifeste ; une page coupée par la limite de jetons
  se voit (`truncated`) ; des délais finis, une seule couche de nouvelles
  tentatives, chaque tentative facturable comptée ; un délai dépassé n'accuse
  plus le moteur ; Mistral OCR est noté sans sa syntaxe markdown, ses blocs
  arrivent en `LAYOUT` ; Azure et Google rendent leurs confidences.
- **Un arrêt coupe l'appel en vol**, chez Tesseract comme chez les sept moteurs
  distants ; une génération Ollama, désormais diffusée, s'interrompt en moins
  d'une seconde au lieu de deux minutes.
- `RunResult` est déterministe et ne cite aucun chemin local : images relatives
  au dossier de la spec, aucun chemin de la machine dans l'ALTO de Tesseract.
- **Le dépôt ZIP de la page accepte un gros corpus hors mode public** : 200 Mo,
  le plafond de `cinoc corpus import zip`, au lieu de 25 ; le mode public
  (`CINOC_PUBLIC_MODE=true`) garde 25 Mo — un Space qui ne le pose pas prend
  donc 200 Mo. La page dit le plafond qu'elle applique (elle annonçait 500 Mo),
  un refus le redit dans sa langue, et l'archive déposée n'est plus recopiée
  en mémoire.
- `cinoc correct` lit la vérité comme le dépôt ZIP : `<nom>.gt.txt` (ou
  `<nom>.txt`) pour le texte, `<nom>.gt.xml` pour la mise en page, et dit avant
  le run ce que mesureront les chiffres ; `--pipeline <p>` relit l'ALTO d'un
  run de Cinoc à côté de l'image.

### Corrigé

- **La version estampillée est celle du code qui tourne** (D-456). Une
  installation éditable (`pip install -e`) gardait dans chaque `RunResult` la
  version du jour de son installation, et `PYTHONPATH` vers un worktree faisait
  tourner un autre code sous la version installée (vécu : un run du worktree
  `51e79f1b` estampillé `0.1.1.dev918+g332bb4590`). `resolve_code_version` part
  désormais du module chargé : installé par une distribution → sa version ;
  sinon pris d'un arbre git → la version que `setuptools_scm` donnerait à ce
  commit (`.dAAAAMMJJ` si un fichier suivi est modifié), sans `setuptools_scm` à
  l'exécution ; sinon la métadonnée, puis le fallback. `dependencies_lock()` dit
  la même. La clé de reprise n'en dépend pas (D-279) : aucun cache n'est perdu.

- **Les formulaires de l'app web ne faisaient rien** (D-439) : la CSP
  `form-action 'none'` bloquait sans message le filtre de la page Erreurs et la
  recherche de corpus ; elle autorise désormais la même origine.
- **Archives fermées sur leurs entrées (D-404).** Une image distante (IIIF,
  Gallica) lue par un run est gardée dans le cache, par son empreinte, et copiée
  dans le sac : l'archive se relit et se reproduit sans réseau, même si le serveur
  a retiré l'image. Sceller une image distante que le cache n'a pas gardée est
  refusé, avec la marche à suivre. Le fichier des **zones exclues** d'une vérité
  terrain est haché avec elle (`exclusions_sha256`), copié dans le sac, et entre
  dans l'identité du corpus et de chaque observation qu'il touche — deux runs sur
  des zones différentes ne partagent plus d'identité. Sans zones, rien ne change.
- **Un secret déclaré par une brique n'entre plus au manifeste ni dans l'archive
  (D-404).** Le scellement ne masquait que les noms usuels (`token`, `api_key`…) ;
  un plugin qui nomme son secret autrement le voyait écrit en clair dans
  `spec.json`. Un module qui renvoyait un secret parmi ses réglages effectifs le
  faisait entrer au manifeste : il y est masqué.
- `cinoc run --check` avertit quand une vue n'a de vérité terrain pour aucun
  document : elle ne mesurera rien (D-404).

- **L'application web laissait ses dossiers temporaires sur le disque** : un
  `cinoc-seg-*` à chaque lancement, plus `cinoc-alto-*` et `cinoc-uploads-*` en
  mode public. Ils sont supprimés avec l'application. Le dossier de données
  temporaire (`cinoc-data-*`) reste, pour que ses rapports puissent être relus.
- **Le support macro d'une métrique sans macro dépendait de l'ordre des
  pipelines** : `air`, `unanchored_trigrams` et les précisions publiaient un
  D^M calculé sur le premier pipeline de la spec (`(d0,)` ou `()` selon qu'on
  écrivait `A, B` ou `B, A`). Il vaut désormais `null` ; le rapport n'écrit plus
  une taille de macro pour ces métriques.
- **La console de `cinoc history` écrivait le nom d'enum anglais** (« qualité
  operational ») : elle dit « qualité opérationnelle / conditionnelle », comme
  celle de la variance ; l'aide de la commande décrit la clé de série à six
  champs (corpus, profil, politique d'échec, qualité, pipeline, vue) et non plus
  quatre.
- **`cinoc correct` notait un ALTO contre lui-même** : sur un ALTO d'OCR, il
  affichait `F1 1,0 · CER 0,0` — la sortie comparée à sa propre entrée — et
  ignorait le `<nom>.gt.txt` posé à côté.
- **`cinoc serve` perdait ce qu'on faisait dans la page** au redémarrage
  (dossier de données temporaire, liste des corpus en mémoire seule) ; il dit
  désormais au démarrage quel dossier il utilise.
- **Un rapport de la CLI servi par `cinoc serve` retrouve ses images** : un
  rapport déposé se relit contre son dossier de dépôt (écrire `--json` à côté
  de la spec suffit) au lieu de retomber sur l'aperçu synthétique.
- `cinoc corpus import zip --dest corpus` (dossier relatif) écrivait des chemins
  absolus sous un message qui les disait relatifs.
- **Un bloc composé ne se projette plus en texte vide** : les lignes d'un ALTO
  `ComposedBlock` vivent dans ses enfants, et toute mise en page imbriquée — ce
  que Tesseract produit systématiquement — donnait un CER de 1,0 sans
  avertissement.
- **Les deux écritures de coordonnées ALTO sont lues** (`"x1,y1 x2,y2"` *et*
  `"x1 y1 x2 y2"`) : la seconde, celle de kraken entre autres, jetait en silence
  toute la géométrie.
- **Une reconnaissance par région peut rendre plusieurs lignes** : une page de
  trois blocs sortait avec trois lignes d'ALTO au lieu de vingt ; un
  reconnaisseur qui déclare `LAYOUT` voit ses lignes greffées, coordonnées
  retraduites.
- Les mots des PAGE-XML sont lus ; un import IIIF rapporte la vraie image (il
  écrivait parfois l'`info.json` du service).
- Une sortie pré-calculée corrigée sous la même image n'est plus resservie par
  la reprise.
- Le pont vers `saknussemm` pose `prev_line_id`/`next_line_id` : chaque ligne
  arrive au modèle avec ses voisines au lieu d'un contexte vide.
- Le catalogue des recettes ne peut plus ignorer une brique du registre (deux
  segmenteurs n'étaient proposés par aucun rôle) : un garde-fou confronte les
  deux listes.
- Ce que promettent les recettes de correction est atteignable : `ocr_puis_llm`
  et `alto_corrige` disent « en mode détaillé » pour leurs bilans, et la page
  reçoit la case *Mode détaillé* que `POST /api/runs` acceptait déjà
  (`detailed_analyses`). `cinoc hybrid --help` lit ses briques sur les rôles de
  sa recette (il oubliait `ollama`).
- Chaque test de significativité nomme la vue qu'il juge.
- La page : surtitre de la bibliothèque traduit (`Vitrine · bibliothèque`),
  apostrophe droite qui ne s'espace plus (page et rapport), vignettes entières
  au lieu de rognées, journal qui nomme chaque unité et traduit les états,
  champs de réglage avec `id`, `name` et `label for`.
- La recherche HTR-United du guide trouve (`"medieval"`), et un identifiant
  dérivé d'une URL n'emporte plus son fragment ni sa requête.
- `cinoc list engines` ne dit plus que `saknussemm` manque à PyPI
  (`pip install "cinoc[saknussemm]"` l'installe, 0.9.0) ; sans l'extra
  `[images]`, l'absence de Pillow se dit une fois au lieu d'une par vignette.

### Sécurité

- XML durci (`safe_parse_xml` : pas de DTD/DOCTYPE/entité externe ni réseau),
  validation systématique des chemins (anti-traversal), garde anti-SSRF sur les
  appels distants, plafonds d'upload, mode public sans secrets.
- Aucun secret dans un rapport ni dans un export de configuration : le
  manifeste remplace toute valeur de réglage secret par `<secret>`.
- Le serveur ne lit aucune image hors de la racine d'un rapport (`../` et
  absolus sortants perdent leur référence, vignette, fac-similé et `bundle.zip`
  compris).
- Le segmenteur distant se connecte à l'IP validée (plus de seconde
  résolution DNS) et n'envoie son authentification qu'à son origine ; l'hôte
  Ollama ne vient plus du client mais d'une liste blanche ; un téléchargement
  d'import n'écrit qu'une image.
- Un serveur compatible OpenAI ne reçoit la clé d'OpenAI que si on la nomme ;
  une URL d'endpoint portant identifiants, requête ou fragment est refusée.
- Une instance publique n'appelle plus aucune adresse donnée par un visiteur, par
  l'aperçu de segmentation non plus ; depuis le web, le serveur de Granite Docling
  doit être dans `CINOC_MODEL_HOSTS` ; le filtre d'adresses publiques refuse aussi
  `100.64.0.0/10` (D-421).

### Retiré

- `pytesseract` et l'extra `[tesseract]` ; la lecture d'`OPENAI_BASE_URL` ;
  trois `ArtifactType` jamais produits ; les raccourcis de la normalisation —
  détail sous *Ruptures*.
