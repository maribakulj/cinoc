# PLAN_CONVENTIONS — mesurer une transcription sans se faire piéger par les conventions

> Plan exécuté par une boucle autonome, phase par phase (§ 5). L'**état** de chaque
> phase est tenu au § 6, dans le même commit que la phase. Décision fondatrice :
> D-446 (`MIGRATION_PLAN.md`).

## 0. La question

Un taux d'erreur dépend de cinq choix :
- l'unité : point de code ou graphème ;
- le découpage en mots ;
- les équivalences admises ;
- le niveau de transcription de la vérité terrain (VT) ;
- l'agrégation.

Quand ces choix sont tacites, deux chiffres ne se comparent pas. Plusieurs travaux le montrent :
- en OCR, Neudecker et al. 2021 (HIP '21) et Moe et Roald 2026 (Stringalign, arXiv 2606.16015) ;
- en traduction, Post 2018 (sacreBLEU) ;
- en reconnaissance vocale, Radford et al. 2022 (Whisper) et Manohar et al. 2024.

Cinoc a déjà trois des réponses que donne la littérature :
- **le profil de normalisation est une donnée,** inscrite au protocole et dans son empreinte ;
- **les statistiques sont rigoureuses ;**
- **les types d'erreurs sont des règles en données,** marquées `convention`, `truth` ou `error`, et le taux est recalculé sans eux (D-413, D-443).

Il lui en manque trois :

1. **Le découpage en mots.** Le WER, le MER, l'exactitude mot, le sac de mots et la taxonomie découpent aux espaces (`str.split`, comme jiwer). Or l'ISRI et ocreval, dinglehopper et la spécification d'évaluation OCR-D écartent la ponctuation des mots. Avec `str.split`, `trois;` contre `trois ;` coûte deux mots faux. Sur 820 blocs de presse BnL, le seul passage à la règle OCR-D inverse le classement de quatre chaînes au WER. Il existe aujourd'hui trois découpages différents dans `evaluation/` :
   - `str.split` ;
   - `textual_fidelity._TOKEN_RE` ;
   - les blocs d'édition au caractère.
2. **Une seule description des conventions.** Les mêmes conventions sont décrites deux fois, dans les tables des profils (`flat_apostrophes`, `faithful_copy`) et dans les règles `convention` d'`error_types.yaml`. La VT ne déclare pas les siennes. Un run ne peut nommer qu'un profil intégré, si bien que chaque nouvelle convention de corpus devient un profil dans le code (D-314).
3. **Voir les conventions avant le chiffre.** La part de chaque convention n'est visible qu'après `cinoc errors build`. Le rapport, lu en premier, ne la montre pas. Rien ne signale qu'un écart systématique est probablement une convention.

## 1. Contraintes de méthode

1. **Aucun chiffre publié ne change en silence.** Une métrique dont la définition change change de nom, ou bien le changement passe par une décision, l'empreinte du protocole et le CHANGELOG.
2. **Une convention n'est pas un pardon** (doctrine de D-314 et D-436). Une équivalence ne replie que deux formes d'un même signe. Un signe absent ou faux reste une erreur. Un profil qui efface la ponctuation (`hipe`) reste une lecture particulière, jamais un défaut.
3. **Chiffre strict et chiffre replié se publient ensemble.** Un normaliseur seul peut cacher de vraies erreurs (Manohar et al. 2024) ; l'échelle montre ce qu'il efface.
4. **Pas de circularité** (comme `PLAN_QC_SEGMENTATION.md` § 1). Une VT produite par un modèle avantage ce modèle et sa famille. La VT déclare son producteur, et cinoc avertit quand une chaîne candidate l'emploie.
5. **Les contraintes de `CLAUDE.md` s'appliquent :**
   - la liste blanche d'`evaluation/` (pas de `regex`, pas d'`uniseg` sans décision) ;
   - pas d'API sans consommateur ;
   - une capacité est la même pour le web et la CLI.

## 2. Ce qui est hors du plan

- Remplacer la distance d'édition par des tests réussi ou raté (olmOCR-Bench). Ils sont utiles pour des risques précis, ce que couvre K5a.
- Un profil par défaut plus indulgent. Le défaut reste `flat_text`.

## 3. Littérature

Les sources principales, chacune avec ce qu'on lui emprunte :

| Source | Ce qu'on lui emprunte |
|---|---|
| Neudecker et al. 2021, *A survey of OCR evaluation tools and metrics*, HIP '21 | les chiffres ne se comparent pas entre outils |
| Moe et Roald 2026, *Stringalign* | découpeur et normaliseur déclarés et ordonnés ; graphèmes |
| Spécification d'évaluation OCR-D (`ocr-d.de/en/spec/ocrd_eval`) | WER : ponctuation retirée en tête et en fin de mot ; CER sur les graphèmes |
| Règles de VT OCR-D (niveaux 1 à 3) | niveau de transcription de la VT, compatibilité à sens unique |
| dinglehopper | graphèmes ; frontières de mots Unicode ; mais une table d'équivalences écrite en dur, à ne pas reproduire |
| ISRI et ocreval (Santos) | mots Unicode ; exactitude par classe ; listes de confusions |
| ocrevalUAtion ; sclite (fichiers GLM) ; Choco-Mufin | équivalences déclarées dans un fichier de données |
| Post 2018, sacreBLEU | signature imprimée avec chaque score |
| Gandhi et al. 2022 (ESB), Cui et al. 2023 (PC-WER) | ponctuation et casse mesurées à part |
| Vesalainen et al. 2026 (ICDAR) ; FaithC4 2026 | risque propre aux modèles qui lisent l'image ; taux de réécriture |

## 4. Les phases

L'ordre suit les dépendances : K1, K2 et K6 sont indépendantes ; K4 s'appuie sur K3.

### K1. Un découpage en mots déclaré, et la ponctuation à part

- **Livré :**
  - `formats/text/tokenization.py` : `ocrd_words` (couper aux blancs, puis retirer la ponctuation en tête et en fin de mot : catégories Unicode P, S et Z) et `punctuation_marks` (les signes de catégorie P, dans l'ordre) ;
  - la métrique `wer_words` : le WER sur `ocrd_words`, adaptée (règle de la spécification d'évaluation OCR-D, aucun oracle exécuté) ;
  - la métrique `punct_er` : distance d'édition sur la suite des signes de catégorie P, divisée par leur nombre dans la VT, finalisée comme le CER ; exploratoire, indéfinie sans signe en référence.
- **Inchangé :** `wer`, `mer`, `del_rate`, `ins_rate`, `word_accuracy`, `bow_*`, la taxonomie et la fidélité textuelle gardent le découpage aux blancs : aucun chiffre publié ne change en silence.
- **Décision A-C1, au mainteneur :** faire passer `wer` et les analyses au mot au découpage `ocrd` (proposé : `ocrd` par défaut des nouvelles specs, le WER actuel sous le nom `wer_split`). Ce serait un `Tokenizer` nommé, champ de la vue (`word_tokenizer`) écrit dans le `RunResult`, et un test d'architecture : plus aucun `.split()` dans les métriques au mot. Rien de cela n'est livré ici.
- **Écarté :** `uax29` complet, qui demande une bibliothèque hors liste blanche. Pour l'écriture latine, `ocrd` en est une bonne approximation (OCR-D), et l'écart sera mesuré.
- **Preuve :** cas écrits à la main (`trois;` et `trois ;`, `trois,` et `trois.`, `«Allons` et `« Allons`, `peut-être`, `l'an`) dans `tests/formats/text/test_tokenization.py` et `tests/evaluation/test_metrics_text.py`. Restent, avec A-C1 : la parité jiwer du découpage `whitespace` déclaré et les chiffres sur `corpus/37-GT-BNL`.

### K2. Un inventaire des signes : repérer les conventions avant le chiffre

- **Livré (D-448) :**
  - une analyse `sign_inventory`, demandée par son nom (`--analyses sign_inventory`) ou en mode détaillé. Elle compte, dans la VT et dans chaque sortie, les signes hors lettres et chiffres et les contextes d'espace autour de la ponctuation, avec le nombre de documents concernés ;
  - elle signale ce qui est à sens unique, fréquent et réparti (au moins 20 occurrences dans 10 documents, rapport 8). Les seuils sont déclarés et inscrits au résultat ; les signes présents dans la VT seule (`⸗`, `�`) sont distingués ;
  - le rapport la place en tête de la vue, avant les scores.
- **Pas livré :** son activation par défaut (le défaut des specs est le mode rapide : D-313 ; la rendre par défaut est une décision à part) et la seconde passe.
- **Seconde passe**, dans l'index des erreurs (suite de K2) : les occurrences `other` sont groupées par paire de formes, et celles qui sont répétées, réparties et à sens unique sont proposées comme règles, avec leurs exemples.
- **Preuve :** un corpus synthétique où l'on plante une convention et une vraie erreur : la première est signalée, la seconde non. Sur 820 blocs BnL, le comptage retrouve `'`, `—`, les espaces avant `; : ! ? ,`, `«␣`, `⸗` et `�`, et laisse `_` ; les faux positifs probables (`=` pour PERO, `"` pour Flash, `␣.`) sont affichés, non cachés : le rapport pose des questions, il ne tranche pas.
- **Littérature :** rien de publié trouvé. C'est une heuristique, présentée comme telle.

### K3. Les conventions déclarées une fois

#### K3a. Les conventions, les profils et les types reliés

- **Livré (D-449) :**
  - `formats/text/conventions.yaml` : 21 classes d'équivalence nommées (`apostrophe`, `dash`, `long_s`, `ligature_oe`, `ligature_ae`, `u_v`, `i_j`, `line_end_hyphen`…). Chacune donne son identifiant, ses libellés, ses `forms`, sa forme `canonical`, sa portée (`character` ou `spacing`) et ses exemples positifs et négatifs, rejoués au chargement. YAML, non Python : `yaml` est autorisé en couche 2 ;
  - les profils intégrés qui ont une table (neuf) la bâtissent depuis une liste d'identifiants (`BUILTIN_PROFILE_CONVENTIONS`), plus leurs réglages indépendants. Les noms sont gardés ; la sortie de chacun des 17 profils est identique au bit près (`as_dict()` donc empreinte du protocole, sorties sur des chaînes piégeuses et sur `corpus/37-GT-BNL`, golden HIPE) ;
  - chaque règle `nature: convention` d'`error_types.yaml` nomme ses conventions (`conventions:`) ou figure dans une liste fermée de types sans table de caractères (`quote`, `leader_dots`, `superscript`, `punctuation_space`) ; chaque convention est utilisée par un profil ou par un type ; un test vérifie que le type reconnaît chaque forme que sa convention replie.
- **Écart révélé :** la règle `line_end_hyphen` ne reconnaît pas `‐`, `‑` et `–` en fin de ligne, que le profil `dehyphenated` recolle. L'écart est listé dans le test (`KNOWN_GAPS`), non corrigé : changer la règle change l'index.
- **Pas livré :** `punctuation_space`, `quote`, `leader_dots` et `superscript` ne sont pas déclarées comme conventions (règles de contexte ou sans forme canonique ; `punctuation_space` entrera avec l'échelle de K4).

#### K3b. La vérité terrain déclare ses conventions

- **Livré (D-450) :**
  - le corpus déclare, en option, `transcription:` (`CorpusSpec`) : `level` (`ocrd-1`, `ocrd-2`, `ocrd-3`, `other`), `conventions` (identifiant de `conventions.yaml` → la forme que la VT emploie, une de ses formes ou sa forme canonique), `no_space_before` (les signes `, ; : ! ? . ) ] »` devant lesquels la VT ne met jamais d'espace) et `producer` (`kind` : `human`, `ocr` ou `model`, `name`, `family` facultative). Absent du JSON quand il n'est pas déclaré. Identifiants et formes vérifiés au chargement de la spec (`app/spec_coherence.py`, `cinoc run --check`, dépôt web), erreur typée `SpecCoherenceError` ;
  - l'inventaire des signes (K2) confronte la déclaration aux données, au rapport (`declaration_status`, aucun champ de plus au payload) : un signe signalé que la VT déclare est « convention déclarée », un signe signalé que les données contredisent est « déclaration contredite », le reste reste une question ouverte. Seuls les signes déjà signalés sont jugés ;
  - le producteur : `evaluation/producer.py`, une règle simple (le `name` ou la `family`, sans casse, est une sous-chaîne du nom d'adapter ou du réglage `model` d'une étape). `cinoc run --check` (et le plan web) en fait une note ; le rapport relit la même règle du manifeste (le corpus y est) et écrit l'avertissement et un repère ⚠ à côté des scores des mesures clés. Un producteur humain ne désigne rien ;
  - un profil sur mesure en données : `EvaluationView.custom_profile` (les champs d'un profil plus `conventions`) avec `normalization_profile` pour nom. `NormalizationProfile.from_declaration` développe les conventions en table ; le protocole enregistre le profil par contenu (`as_dict()`) et la vue par sa définition : deux runs de même définition ont même protocole. Un nom de profil intégré est refusé, deux vues qui définissent un nom autrement aussi ;
  - parité : une spec complète est la même pour le web et la CLI ; le formulaire web ne propose que des noms intégrés (déclaré au garde-fou de parité).
- **`RunResult` :** inchangé (schéma 8). Les champs ajoutés sont facultatifs et absents du JSON quand ils ne sont pas déclarés.
- **Pas livré :** la détection d'une déclaration contredite par un signe que nul écart ne signale ; un alias de modèle ou une famille nommée autrement échappe à la règle du producteur.
- **Lien :** avec D-438 (une sortie d'OCR désignée comme référence est un écart, jamais une erreur), si elle est fusionnée. Le producteur déclaré en est la généralisation.

### K4. Le coût de chaque convention, dans le rapport

#### K4a. L'échelle de taux (livrée, D-451)

- **Livré :**
  - une vue déclare `ladder:` (des identifiants de `conventions.yaml`, ordonnés). `app/ladder.py` en tire **une vue ordinaire par échelon** : la vue de départ plus les conventions 1..k, sous un profil défini en données (`custom_profile`), donc enregistré par contenu au protocole. Le moteur ne gagne aucun concept : il note, classe et, en mode détaillé, passe l'inférence appariée de chaque échelon comme de toute vue. Un échelon ne calcule que `cer` et `wer_words`, jamais d'analyse ;
  - sans `ladder:`, la première vue texte à profil prend les conventions que la VT déclare (`transcription.conventions`) ; `ladder: []` l'éteint. Le défaut reste le mode rapide : l'échelle ne coûte que deux métriques par échelon, et seulement si la VT déclare des conventions ;
  - une section du rapport, `ladder`, après les mesures clés : taux et rang publié de chaque chaîne à chaque échelon, p du test de rangs, et « Le classement change à cet échelon » quand le tri publié diffère de l'échelon précédent ;
  - refusés au chargement : convention inconnue ou répétée, vue sans profil, sans texte ou sans `cer`/`wer_words`, profil qui contredit une convention.
- **`RunResult` :** inchangé (schéma 8). `EvaluationView` gagne `ladder` et `rung`, absents du JSON quand ils valent `None`.
- **Pas livré :** `punctuation_space` comme convention (une convention n'a qu'une forme canonique : l'espace avant `; : ! ?` en a quatre ; il faut un mappage forme vers canonique, avec la seconde passe de K2) ; viser un échelon dans une hypothèse déclarée.
- **Preuve :** `tests/app/test_ladder.py` : le dernier échelon égale, à l'exactitude, le profil qui replie tout ; les taux ne croissent jamais ; un classement inversé est signalé à son échelon seulement ; protocole stable.

#### K4b. Les parts par nature et par type, sans index (livrée, D-454)

- **Livré :**
  - une analyse `error_shares` (un membre de plus dans l'union de `RunResult.analyses`), demandée par son nom (`--analyses error_shares`) ou en mode détaillé ; le mode rapide, défaut, ne la calcule pas (D-313). Calculée par `app/error_shares.py` après `evaluate_run`, depuis le même `scored_sink` que l'index : mêmes blocs d'éditions, mêmes types (`error_types.yaml`), mêmes mots de la VT ; les éditions de chaque unité retombent exactement sur sa statistique publiée, sinon le calcul est refusé ;
  - par vue qui note `cer` en points de code, par chaîne : documents, longueur de référence, éditions, et par type occurrences et éditions, avec la nature et les libellés FR/EN du type, écrits une fois au payload ;
  - une section du rapport, après l'échelle de taux : le taux de chaque chaîne, la part des conventions, de la VT et des lectures fausses, et le taux **sans les conventions** ; puis, par type, sa part du taux et ses occurrences.
- **`RunResult` :** schéma **9** (approuvé par le mainteneur). Politique inchangée : un JSON du schéma 8, ou d'un autre, est refusé, jamais converti (« Re-notez le run depuis son archive »). Aucune valeur existante ne change.
- **Pas livré :** les vues à CER par région (contrôle de segmentation), que l'index range par un autre chemin ; les vues au graphème (occurrences en points de code) ; une analyse par défaut en mode rapide.
- **Preuve :** `tests/app/test_error_shares.py` : cas écrits à la main, parts sommant exactement aux éditions publiées, parité avec `cinoc errors rates --without-nature convention` sur le même run ; `tests/reports/test_error_shares_sections.py`.

### K5. Les chaînes génératives : fidélité diplomatique et profil de risque

#### K5a. Les sondes de fidélité (livrée, D-452)

- **Constat :** Mistral 5 Flash, utilisé comme transcripteur, réécrit l'orthographe : il modernise un imprimé ancien (`priviléges`, `donneroit`, `estaffette`), archaïse un moderne (`avait` devenu `avoit`, 13 fois dans un bloc de 1845) et « corrige » des coquilles que la transcription diplomatique garde (`ponr`, `tronblé`, `constitutition`). Ces éditions d'un ou deux caractères se perdent dans le CER.
- **Livré :**
  - le document du corpus déclare, en option, `probes:` : une liste de `{form, kind, note}`. `form` est la forme diplomatique exacte, vérifiée sur l'image et gardée par la VT ; `kind` vaut `misprint`, `old_spelling` ou `other` ; `note` est libre. Absent du JSON quand il est vide ;
  - la métrique `rewrite_rate` (exploratoire, unité : l'occurrence de sonde) : la part des occurrences de sonde que la sortie n'a pas copiées. La forme et la référence passent par le profil de la vue ; chaque occurrence de la forme dans la référence (une forme deux fois compte deux occurrences) est située dans l'alignement au caractère, et la portion de sortie alignée dessus doit lui être identique. Une forme omise est une réécriture. `None` pour un document sans sonde. Comptes : (occurrences réécrites, occurrences), donc micro et macro comme une proportion ;
  - au chargement (`load_run_spec`, `--check`, la porte web « spec complète ») : une sonde dont la forme n'est pas dans la VT normalisée d'une vue qui note `rewrite_rate` est refusée, document et sonde nommés ; un `kind` inconnu aussi ;
  - une fiche FR/EN, qui dit ce que la métrique n'est pas : les sondes sont choisies par une personne, les effectifs sont petits, le taux se lit avec le nombre d'occurrences.
- **`RunResult` :** inchangé (schéma 8). `DocumentRef.probes` est absent du JSON quand il est vide ; l'identité du corpus (les octets) ne change pas.
- **Pas livré :** la ventilation par `kind` (une métrique par type, sans consommateur aujourd'hui ; seul le taux global est publié) ; une sonde cherchée par motif plutôt que par forme exacte.
- **Preuve :** des cas écrits à la main (`tests/evaluation/test_rewrite_rate.py` : copiée 0, coquille corrigée 1/1, graphie modernisée ou archaïsée, deux occurrences dont une réécrite 1/2, forme omise, déterminisme) et un run de bout en bout (`tests/app/test_probes_declaration.py`). Restent : une démonstration sur un corpus public, avec des sondes vérifiées à l'image.

#### K5b. Le profil de risque (livrée, D-454)

- **Livré :**
  - une section du rapport, relue du payload `error_shares` (rien n'est recalculé) : par chaîne, les occurrences pour 10 000 caractères de la VT de `replaced_word`, `digit`, `old_spelling`, `passage_lost`, `passage_added` et `text_replaced`, et le nombre de documents dont la sortie est **tronquée** ;
  - une déclaration facultative `evaluation.risk_profile` : `reference_pipeline` (la chaîne à côté de laquelle on lit les autres, par exemple l'OCR classique ; chaque taux est montré avec son rapport au sien) et `truncation_threshold` (défaut 0,5 : une sortie de moins de la moitié des caractères de la référence). Absente du JSON quand elle n'est pas posée, écrite au payload. Refusée au chargement sans `error_shares` demandée, ou avec une chaîne inconnue ;
  - fiches FR/EN du glossaire.
- **Pas livré :** un seuil par document ; un taux d'occurrences par type de document ; la désignation d'une chaîne de référence par recette web (le formulaire ne l'offre pas).
- **Preuve :** `tests/reports/test_error_shares_sections.py` (taux par 10 000 caractères, rapport à la référence, sorties tronquées), `tests/app/test_error_shares.py` (troncature selon le seuil, refus de la déclaration).

### K6. Le graphème comme unité de caractère (livrée, D-453)

- **Livré :**
  - `formats/text/graphemes.py` : `graphemes(text)`, clusters de graphèmes étendus (UAX #29) en bibliothèque standard seule (`unicodedata`). Mis en œuvre : GB3 à GB5 (CR LF, contrôles), GB6 à GB8 (jamos hangul), GB9 et GB9a (marques Mn, Me, Mc, ZWNJ, ZWJ, sélecteurs de variante, U+034F, modificateurs d'émoji, étiquettes), GB11 (séquences d'émoji ZWJ, pictogrammes décrits par des plages), GB12 et GB13 (paires d'indicateurs régionaux). Pas mis en œuvre : GB9b (Prepend), GB9c (conjonctions indiques), les exceptions d'UAX à `Mc` ;
  - un champ de vue `character_unit: codepoint | grapheme`, défaut `codepoint`, absent du JSON quand il vaut le défaut. Il entre dans le protocole avec la vue (`ProtocolDefinition.views`) ;
  - suivent l'unité : `cer`, `cer_diplo`, `char_accuracy` (la longueur de référence est le nombre de graphèmes) et les confusions de caractères du diagnostic (mêmes alignement et unité que le CER) ;
  - restent en points de code, et le rapport le dit : le CER par ligne et par région, `cmer`, `fca`, `diacritic_err`, `mufi_err`, `air` et `hcpr`, `punct_er`, la taxonomie, l'index des erreurs (positions dans le texte), le diff surligné, `rewrite_rate`.
- **Décision A-C6, prise par le mainteneur le 2026-12-21 (D-455) :** `grapheme` est le défaut des nouvelles specs. Pour que ce défaut ne change pas le sens des fichiers existants, `character_unit` est **toujours écrit** dans la vue sérialisée (manifeste, protocole, spec archivée) et le défaut tombe avec le `RunResult` schéma 9 (D-454), qui refuse tout schéma antérieur : un fichier sans le champ n'est jamais relu au nouveau défaut. Les `RunResult` restampés au schéma 9 (campagne de référence v8, démonstration) déclarent `codepoint`, l'unité dont ils ont été notés. Sur `corpus/37-GT-BNL` (37 pages, 22 138 points de code, tous en NFC) il y a 22 138 graphèmes : aucun chiffre ne bouge sur du français NFC ; l'écart ne vient que des marques combinantes sans forme précomposée. `error_shares` lit une vue au graphème tant qu'aucun texte noté n'a de graphème de plusieurs points de code, sinon le dit.
- **Preuve :** `tests/formats/text/test_graphemes.py`, `tests/evaluation/test_character_unit.py` (`uͤ` et `q̃` comptent pour un, français NFC identique, protocole différent selon l'unité, unité inconnue refusée, corpus de référence).

## 5. Exécution

- Une phase = une PR, sur une branche `claude/conventions-<n>`.
- Docs et code dans le même commit.
- `make check-fast` avant chaque poussée.
- Aucune fusion sans le mainteneur.

## 6. État

| Phase | État | PR |
|---|---|---|
| K0 (ce plan) | en revue | — |
| K1 | en revue | — |
| K2 | en revue (inventaire ; seconde passe à faire) | — |
| K3a (conventions, profils, types ; D-449) | en revue | — |
| K3b (`transcription:`, profils sur mesure ; D-450) | en revue | — |
| K4a (échelle de taux ; D-451) | en revue | — |
| K4b (parts par type sans index ; D-454) | en revue ; schéma 9 approuvé | — |
| K5a (sondes de fidélité, `rewrite_rate` ; D-452) | en revue | — |
| K5b (profil de risque ; D-454) | en revue ; livrée avec K4b | — |
| K6 (graphème, `character_unit` ; D-453) | en revue ; défaut `grapheme` = décision A-C6, prise le 2026-12-21 (D-455) | — |
| A-C6 (défaut `grapheme` ; D-455) | en revue | — |
