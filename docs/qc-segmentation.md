# Contrôle qualité de la segmentation Gallica — guide de campagne

> Guide de l'axe décrit par [`PLAN_QC_SEGMENTATION.md`](../PLAN_QC_SEGMENTATION.md).
> Il suffit pour mener une campagne sans lire le code : ranger (§ 1), contrôler (§ 2),
> lancer et lire (§ 5), à l'échelle (§ 6), en connaissant ses limites (§ 7).

## 1. Ranger le corpus

Le corpus est constitué **hors de Cinoc** (téléchargement des pages, production de la
vérité terrain). Cinoc lit un dossier terminé, une page = trois fichiers :

| Fichier | Rôle |
|---|---|
| `<nom>.png` (ou `.jpg`, `.tif`…) | l'image de la page |
| `<nom>.xml` (ou `<nom>.alto.xml`) | l'ALTO **source**, tel que reçu de Gallica |
| `<nom>.gt.xml` | la vérité terrain de mise en page (ALTO ou PAGE) |
| `<nom>.exclusions.json` | *facultatif* : ce que la vérité terrain laisse de côté (§ 3) |

Et, facultatif, un CSV de métadonnées par document :

```csv
document,ark,stratum,siecle
f12,bpt6k1110784,monographie,17e
f13,bpt6k1110784,monographie,17e
```

- `document` : le `<nom>` de la page (obligatoire) ;
- `ark` : la **grappe** — les pages d'un même volume ne sont pas indépendantes, les
  intervalles et les tests en tiennent compte ;
- toute autre colonne devient une métadonnée du document ; `stratum` est la strate
  (type de document, siècle…) qui ventile les résultats.

Une précaution sur la vérité terrain : ses lignes **ne doivent pas** venir de l'ALTO
source, sinon elle juge Gallica contre lui-même. Cinoc le détecte (§ 2) mais ne peut
pas l'empêcher.

## 2. Lire et contrôler

```bash
cinoc corpus qc pages/ --metadata pages/meta.csv --output corpus.yaml
```

Le dossier est lu **en place**. Sortent :

- `corpus.yaml` : le corpus des pages retenues (clé `corpus`, chemins relatifs au
  fichier) ;
- `corpus.controle.json` : les pages **exclues**, chacune avec son motif, et les vérités
  terrain **suspectes de filiation**.

| Motif d'exclusion | Signification |
|---|---|
| `no_source` | ni `<nom>.xml` ni `<nom>.alto.xml` |
| `no_ground_truth` | pas de `<nom>.gt.xml` |
| `unreadable` | un ALTO ou un fichier de zones illisible, ou un ALTO qui ne décrit pas exactement une page |
| `no_frame` | une page sans dimensions (`WIDTH`/`HEIGHT`) |
| `frame_mismatch` | proportions incohérentes entre l'image, la source, la vérité terrain et les zones (écart > 1 %) : recadrage, page tronquée |

Une simple différence d'échelle ou d'unité (image réduite, ALTO en mm10) est neutre.

**Filiation suspecte** : au moins 70 % des lignes de la vérité terrain coïncident au
pixel près (IoU ≥ 0,9) avec des lignes de la source. La page est gardée mais signalée :
à vérifier avant de conclure quoi que ce soit sur elle.

## 3. Ce que la vérité terrain ne couvre pas

Une vérité terrain partielle n'est pas une faute de la segmentation jugée. Deux
protections se cumulent :

- **toujours** : les métriques de lignes ne jugent que l'intérieur des **blocs** de la
  vérité terrain. Une ligne de la sortie dont moins de la moitié de l'aire recouvre ces
  blocs (marge, titre courant, folio) n'est ni juste ni fausse ; elle est comptée dans
  `line_outside_reference_rate`. De même pour un bloc que la vérité terrain **délimite
  sans le transcrire** (un tableau de cours de Bourse, D-341) : le lire n'est pas
  inventer du texte. Les illustrations et les séparateurs, eux, restent jugés.
- **facultatif** : `<nom>.exclusions.json` déclare ce que le producteur de la vérité
  terrain a laissé de côté. Ce qui tombe dans une zone (pour moitié au moins de son
  aire) sort **des deux côtés** — lignes et régions de la vérité terrain comme de la
  sortie : ni manqué, ni en trop.

```json
{"width": 2480, "height": 3508,
 "zones": [{"box": [0, 3100, 2480, 3508], "reason": "illustration"},
           {"polygon": [[10, 20], [400, 20], [400, 90]], "reason": "ornement"}]}
```

Les coordonnées sont celles de la vérité terrain (`width` × `height` : son repère, dont
les proportions doivent être celles de la page). Une zone est une boîte
`[x0, y0, x1, y1]` ou un polygone, ramené à sa boîte englobante. `reason` est libre.
`"refused": true` refuse la page entière : elle n'est **pas mesurée** (motif
`gt_refused`), elle n'est pas notée zéro. Un fichier mal formé exclut la page au
contrôle (`unreadable`) ; lu au moment de noter, il rend la vérité terrain illisible
(`gt_unreadable`) — jamais une mesure qui l'ignorerait.

Les zones s'appliquent aux mises en page (vue `structure`). Le texte d'une sortie qui
n'est pas une mise en page (le texte Gallica seul) ne se situe pas sur la page : les
zones n'y peuvent rien retirer.

## 4. Les types de régions

La campagne publie les régions de la vérité terrain que chaque chaîne **manque**,
**par type** de région : une colonne de texte oubliée et une publicité écartée ne
pèsent pas pareil. Cinoc ne devine pas un type : il lit celui que la vérité terrain
**déclare** — ALTO `TYPE` ou `TAGREFS` (vers un `OtherTag`), PAGE `@type` — et le
ramène à un vocabulaire commun :

| Catégorie | Exemples d'étiquettes déclarées |
|---|---|
| `main_text` | SegmOnto `MainZone`, PAGE `paragraph` |
| `text` | bloc ALTO sans type déclaré (texte, sans précision) |
| `title` | `TitlePageZone`, `heading`, `Title1` |
| `running_title` | `RunningTitleZone`, `header` |
| `page_number` | `NumberingZone`, `page-number` |
| `note` | `MarginTextZone`, `footnote`, `marginalia` |
| `caption` | `caption` |
| `signature` | `QuireMarksZone`, `Signatures`, `catch-word` |
| `table` | `TableZone`, `table`, PAGE `TableRegion` |
| `illustration` | `GraphicZone`, `figure`, `image`, `picture`, PAGE `ImageRegion` |
| `decoration` | `DecorationZone`, `drop-capital` |
| `advertisement` | `advertisement` |
| `other` | toute autre étiquette |
| `untyped` | aucune étiquette |

Pour chaque type : les régions, celles **sans paire** dans la sortie, celles **non
couvertes** (moins de la moitié de leur aire sous une région de la sortie : le bloc
oublié ; deux colonnes fusionnées sont sans paire, mais couvertes), et leurs
caractères. Une vérité terrain sans types donne tout en `untyped` : la mesure reste
juste, la ventilation est perdue. Le producteur de la vérité terrain gagne donc à
écrire le type de chaque région.

## 5. Lancer la campagne

```bash
cinoc run corpus.yaml --qc-segmentation \
    --brick reco=tesseract_layout --set reco.lang=fra \
    --brick seg=doclayout_yolo --output qc.html
```

Depuis l'app web : *Nouveau run*, « Contrôler une segmentation », sur un corpus déposé
avec ses `<nom>.xml` et `<nom>.gt.xml` ; la page lance la même campagne (D-442).

Cinq chaînes, comparées dans un seul run, **toutes lues par le même reconnaisseur R** :

| Chaîne | Blocs | Lignes | Ce qu'elle mesure |
|---|---|---|---|
| `qc_g0` | Gallica | Gallica | le texte Gallica tel quel, sans R |
| `qc_gg` | Gallica | Gallica, figées, relues une à une | réocriser sans resegmenter |
| `qc_gn` | Gallica | refaites par R dans chaque bloc | garder les blocs, refaire les lignes |
| `qc_nn` | segmenteur S | refaites par R | tout resegmenter |
| `qc_vv` | vérité terrain | vérité terrain, relues une à une | le plafond, à segmentation idéale |

- `--brick reco=…` choisit R, `--set reco.…=…` le règle : pour **toutes** les chaînes.
  Un reconnaisseur de bloc qui refait ses lignes (`tesseract_layout`, le défaut) lit
  les lignes de GG et VV sous sa forme ligne (`tesseract`, `psm` 7) : même moteur,
  mêmes réglages.
- Une campagne où R diffère d'une chaîne à l'autre (un réglage visé par rang,
  `--set 3:reco.lang=deu`) est **refusée** : ses écarts de CER ne mesureraient plus la
  segmentation.
- `--brick seg=…` choisit le segmenteur S de NN. Sans `--brick seg`, S est
  `tesseract_layout` : sa langue se règle à part (`--set seg.lang=…`), `--set
  reco.…` ne touche que R ; `--check` refuse une langue non installée.
- VV part de la vérité terrain : sa structure est reconnue comme héritée et n'est
  jamais notée comme une segmentation ; seul son texte compte.

**Une vérité terrain à régions seules** (presse OLR, IMPACT : le texte porté par
la région, sans ligne localisée) n'a pas de lignes à relire : VV n'y lit rien. On
déclare alors l'unité de la campagne, `--qc-unit region` — G0, GN, NN et **VB**
(`qc_vb` : chaque bloc de la vérité terrain découpé et relu par R, le plafond au
grain du bloc), le coût `CER(GN) − CER(VB)`. `--check` signale une telle vérité
terrain dans une campagne au grain ligne. Son texte se range par la boîte de sa
région, et le texte d'un lecteur de bloc qui ne rend pas de lignes localisées (un
VLM) par celle du bloc qu'il a lu (D-335).

```bash
cinoc run corpus.yaml --qc-segmentation --qc-unit region \
    --brick reco=tesseract_layout --brick seg=doclayout_yolo --output qc.html
```

Un VLM qui découpe et lit sert de R et de S à la fois : `granite_docling`
(Granite Docling V2 servi par `vllm serve`, D-336) lit chaque bloc découpé et, en
segmenteur, refait les blocs de la page. Les requêtes partent en parallèle avec
`--workers` et `CINOC_NETWORK_CONCURRENCY` (le plafond par serveur, 3 par défaut) :

```bash
CINOC_NETWORK_CONCURRENCY=16 cinoc run corpus.yaml --qc-segmentation \
    --qc-unit region --workers 16 \
    --brick reco=granite_docling --set reco.endpoint=http://127.0.0.1:8000/v1 \
    --brick seg=granite_docling --set seg.endpoint=http://127.0.0.1:8000/v1 \
    --set seg.max_tokens=20480
```

Une page de presse dense dépasse les 8 192 jetons par défaut : sans
`seg.max_tokens`, la réponse du segmenteur est coupée, et l'unité déclarée
`truncated` (non notée par défaut, D-340). Image et réponse doivent tenir ensemble
dans le contexte du serveur (`--max-model-len`).

Granite réduit toute image de plus de 8,4 Mpx (32 tuiles de 512 px) : une page de
presse de 35 Mpx perd la moitié de sa définition dans chaque sens.
`--set seg.band_pixels=8388608` la fait lire par **bandes** horizontales à pleine
définition, recousues ensuite (D-342). Les blocs que la coupe traverse retrouvent leur
boîte entière ; l'ordre de lecture, lui, suit les bandes et non les colonnes.

À réserver aux pages **denses** (au moins 10 000 caractères). Sur 20 pages de presse de
ce genre, les bandes ont ramené le CER par groupe de 23,8 à 14,2 % ; sur 11 pages peu
denses, elles l'ont porté de 3,8 à 37,9 % (Granite y rend parfois, pour chaque bloc, une
boîte de la taille de la bande). Les blocs de Gallica relus par le même modèle restent
devant sur les pages denses.

Le coût de la segmentation Gallica se lit `CER(GG) − CER(VV)`, le gain de la
resegmentation `CER(GG) − CER(NN)`. Le CER est ici `reference_region_cer` (vue
`structure`) : chaque ligne de la sortie rejoint la région de la vérité terrain
qu'elle recouvre le plus, et le texte de chaque région est comparé au sien. Deux
colonnes fusionnées en un bloc gardent ainsi leur texte ; une ligne oubliée, coupée,
fusionnée ou rangée dans la mauvaise colonne coûte ses éditions. Les lignes hors des
blocs de la vérité terrain ne sont pas jugées (§ 3).

Au grain du bloc, le CER est `reference_group_cer` (D-338). Un lecteur de bloc ne
rend pas de lignes localisées : son texte entier rejoint **une** région de la
vérité terrain, et un bloc Gallica qui couvre trois paragraphes laisserait les deux
autres vides, même lu sans faute. Les régions qu'un même bloc recouvre (au moins la
moitié de leur aire) forment donc un groupe, comparé d'un seul tenant : le bloc n'y
coûte que ce qu'il lit mal, perdu, inventé ou mêlé entre groupes.
`reference_region_cer` reste publié à côté : l'écart entre les deux est le prix de
la granularité des blocs. Le fan-out ne relit pas une région déclarée sans texte
(illustration, graphique, séparateur ; D-337).

### Trier les pages

Le tri `garder` / `resegmenter` / `indéterminé` n'a **pas de seuil par défaut** : on
le déclare, ou les pages ne sont pas étiquetées.

```bash
cinoc run corpus.yaml --qc-segmentation --brick seg=doclayout_yolo \
    --triage-threshold 2 --triage-confidence 0.95 --output qc.html
```

- `--triage-threshold` : le coût, **en points de CER**, au-delà duquel la segmentation
  Gallica d'une page est à refaire (2 = 2 points) ;
- `--triage-confidence` : le niveau des bornes du coût de chaque page.

Une page est `keep` quand la borne haute de son coût ne dépasse pas le seuil,
`resegment` quand la borne basse le dépasse, `undetermined` sinon ; `unmeasured`
quand GG ou VV n'a pas de note complète, ou que la page n'a aucun caractère. Les
bornes d'une page traitent ses caractères comme indépendants : elles sont
**optimistes** (les erreurs d'une ligne se suivent). Par strate, le résultat donne
les effectifs de chaque étiquette, le coût médian des pages et le coût de la strate
avec son intervalle **par document** (changement de signe sur les grappes) : les pages
d'un même volume ne comptent pas comme des tirages indépendants. Seuil, niveau et
chaînes comparées sont publiés avec les étiquettes (analyse `segmentation_triage`).

### Attribuer les erreurs et exporter

Pour chaque région de la vérité terrain et chaque chaîne, la campagne publie
(analyse `region_attribution`) le texte de la région dans la sortie (éditions sur
ses caractères) et ses erreurs de segmentation : lignes **manquées** (aucune ligne
de la sortie ne les recouvre), **coupées** (plusieurs), **fusionnées** (une ligne de
la sortie en recouvre plusieurs) et **traversantes** (une ligne de la sortie touche
une autre région : colonnes ou blocs fusionnés). Comparer GG et VV sur la même
région donne le coût de chaque type d'erreur.

Avec `--csv qc.csv`, deux tableaux s'ajoutent au CSV des scores :

- `qc.regions.csv` : une ligne par (vue, chaîne, document, page, région) ;
- `qc.pages.csv` : une ligne par page triée — coût, bornes, étiquette, et la règle.

Les clés sont stables : `document_id` (l'identifiant du corpus : ark et folio),
`page` (le rang de la page dans le document), `region_id` (l'id de la vérité
terrain) ; strate et grappe accompagnent chaque ligne.

### Lire le rapport

La section **Segmentation (contrôle qualité)** du rapport, dans « Familles
d'erreurs », reprend ces analyses sans rien recalculer :

- la **règle de tri** telle que déclarée, puis, par strate, la part des pages de
  chaque étiquette, le coût médian et le coût de la strate avec son intervalle par
  document ;
- la **distribution des coûts** (une barre par point de CER) et les dix pages les
  plus coûteuses ;
- les **erreurs de segmentation par chaîne** (lignes manquées, coupées, fusionnées,
  traversantes) et le **coût de chaque type d'erreur** : sur les régions où la
  chaîne gardée commet l'erreur, son CER moins celui de la chaîne idéale ;
- les **régions manquées par type** (§ 4) ;
- la **superposition** des lignes de la vérité terrain (vert), de la segmentation
  gardée (rouge) et de la resegmentation (bleu) sur les six pages les plus
  coûteuses, sur leur vignette quand le rapport en a une. Au-delà de 400 lignes par
  calque, la légende dit « tronqué ».

Les coûts y sont en points de CER.

### Voir chaque page : la mise en page dessinée

En mode détaillé (`--analyses toutes`, ou `--analyses layout_views`), toute vue
`structure` — une campagne de contrôle comme un run ordinaire qui compare des
segmenteurs — dessine aussi ses pages (D-400). La fiche de chaque page montre, sur
son image, des **vues** : la vérité terrain et chaque pipeline, chacune à zones
remplies, au même titre. On en montre une ou deux (boutons au-dessus de l'image ;
le zoom reste celui du fac-similé) : la première en trait plein, la seconde en
pointillés et d'un ton plus sombre, pour comparer deux sources sur la même image —
la vérité terrain et un pipeline, ou deux pipelines entre eux. Trois lectures :

- **Erreurs** : chaque zone d'un pipeline est colorée par ce qu'elle est —
  appariée, fusionne plusieurs zones, fragment d'une zone découpée, mal délimitée
  (sans paire mais posée sur la vérité terrain), en trop — et, quand la vérité
  terrain est montrée avec un pipeline, chacune de ses zones par ce que ce
  pipeline en fait — appariée, fusionnée avec une voisine, découpée, mal
  délimitée, manquée (moins de la moitié de son aire couverte). Une même couleur
  par relation des deux côtés (vert appariée, bleu sans perte pour la lecture,
  orange fusion qui mêle les textes, violet découpage qui tranche les lignes,
  jaune mal délimitée, rouge manquée ou en trop). C'est la bijection et ce sont
  les fusions et découpages **des métriques** (`region_detection`,
  `region_merge_rate`, `region_split_rate` et leurs admissibles), jamais une
  seconde définition.

  **Admissible** (D-402) : une fusion de zones qui se suivent directement dans un
  même groupe ordonné de l'ordre de lecture de la vérité terrain — deux
  paragraphes d'un même article — et empilées dans la même colonne (étendues
  horizontales communes sur la moitié au moins de la plus étroite) ; un découpage
  en morceaux empilés, c'est-à-dire une coupe horizontale entre des lignes.
  L'OCR les lit sans dommage : le texte sort dans le bon ordre. C'est la règle du
  cadre d'évaluation de PRImA (Clausner, Pletschacher, Antonacopoulos, ICDAR
  2011), celui qui a jugé les vérités terrain d'Europeana Newspapers. Ses poids
  par usage (50 %, 10 %…) ne sont pas repris : les admissibles sont comptés à
  part (`region_merge_allowable_rate`, `region_split_allowable_rate`), les autres
  restent dans `region_merge_rate` et `region_split_rate`. Une vérité terrain
  sans ordre de lecture n'ordonne rien : toutes ses fusions y restent des
  erreurs. Une zone fusionnée à la fois admissiblement et non compte avec les
  erreurs.
- **Types de zones** : le type déclaré de chaque zone, ramené au vocabulaire du
  § 4. Un pipeline qui ne déclare aucun type de zone de **texte** (titre, texte
  principal, titre courant…) le dit : il ne fait pas d'OLR, même s'il sépare le
  texte des illustrations (Tesseract, l'ALTO de Gallica). Un bloc de texte sans
  type est dessiné d'un bleu plus clair que le texte principal : c'est du texte,
  et la comparaison de deux vues ne fait ressortir que les vrais désaccords de
  type (un titre d'un côté, du texte de l'autre).
- **Ordre et articles** : la couleur de l'article de chaque zone (un groupe
  ordonné de l'ordre de lecture, `OrderedGroup` d'un PAGE), son rang dans
  l'article (`B3`) et le chemin de lecture de chaque vue montrée. Un ordre à plat
  (ALTO, la plupart des segmenteurs) donne un seul chemin, numéroté 1, 2, 3… Une
  zone que l'ordre ne nomme pas n'est ordonnée avec aucune autre (comme pour
  `reading_order_tau`) : elle est rangée à part, « sans ordre déclaré ».

Dans les trois lectures, une zone qui en contient une plus petite de la même vue
(une « illustration » de la page entière, que Tesseract rend parfois, ou un bloc
composé) n'est dessinée qu'en contour, sous les autres : remplie, elle voilerait
tout ce qu'elle contient.

Les séparateurs (filets) ne sont pas des zones (D-401) : ils ne sont ni dessinés
ni comptés.

Sous l'image, la **description logique** des vues montrées, côte à côte : leur
ordre de lecture en listes emboîtées (articles, zones, types, début du texte de la
vérité terrain ; pour une zone appariée de la sortie, celui de sa paire). La
section **Segmentation** ajoute la **typologie des zones appariées** : par
pipeline, la part des paires dont la sortie déclare le type de la vérité terrain,
et les confusions les plus fréquentes. Le reste de la fiche — CER par moteur,
texte comparé, pires lignes — vient de la première vue qui porte un CER (sa
légende la nomme quand il y en a plusieurs) : déclarer `structure` avant `texte`
ne les cache pas.

Bornes : la première page de chaque document ; au plus 60 pages, les moins bien
segmentées d'abord (accord moyen des pipelines, `2 × paires / (zones de la vérité
terrain + zones de la sortie)`) ; au plus 1 000 zones par calque (la légende dit
« tronquée »). Une sortie qui hérite de la vérité terrain (VV) n'est pas dessinée :
elle n'est pas une segmentation. Sans fac-similé, le dessin se fait sur la
vignette ; pour un gros corpus, préférer `--report-dir`.

Avant de lancer, relire la campagne sans rien exécuter :

```bash
cinoc run corpus.yaml --qc-segmentation --brick seg=doclayout_yolo --check
```

En plus du plan, `--check` avertit (sans rien refuser) quand :

- le segmenteur S est celui que **déclare** la vérité terrain dans ses métadonnées
  (`softwareName` d'un ALTO, `Creator` d'un PAGE) : NN y serait jugé contre sa propre
  sortie ;
- une vérité terrain est **suspecte de filiation** avec l'ALTO Gallica (§ 2) ;
- une page n'est **plus mesurable** depuis `cinoc corpus qc` (fichier disparu ou
  illisible, repères incohérents) : relancer le contrôle ;
- aucune règle de tri n'est déclarée : les pages ne seront pas étiquetées.

## 6. Mener une campagne de milliers de pages

```bash
cinoc corpus qc pages/ --metadata pages.csv           # → pages/corpus.yaml + controle.json
cinoc run pages/corpus.yaml --qc-segmentation --brick seg=doclayout_yolo \
    --triage-threshold 2 --triage-confidence 0.95 --check
cinoc run pages/corpus.yaml --qc-segmentation --brick seg=doclayout_yolo \
    --triage-threshold 2 --triage-confidence 0.95 \
    --workers 4 --resume-dir cache/ \
    --json qc.json --csv qc.csv --report-dir qc-rapport/
```

- **`--resume-dir`** garde une trace de chaque étape terminée. Un run interrompu
  (Ctrl-C, machine arrêtée) se relance **avec la même commande** : ce qui est fait
  est relu (« relue de l'archive »), le reste est exécuté, et les chiffres sont les
  mêmes. `--offline` renote le cache sans rien exécuter (nouvelle règle de tri,
  nouvelle métrique).
- **`--workers`** : unités (chaîne × page) en parallèle. Tesseract tourne avec un
  fil par processus ; compter un *worker* par cœur.
- **Le rapport** reste lisible à l'échelle : six superpositions, dix pages les plus
  coûteuses, des fac-similés plafonnés. Au-delà de 4 millions de caractères, le
  JSON et le CSV ne sont plus embarqués dans le rapport : ils sont dans les
  fichiers de `--json` et `--csv`. `--report-dir` écrit le rapport avec ses images
  dans un dossier, avec des plafonds d'images relâchés (les octets sont sur disque).
- **Ordres de grandeur** mesurés sur une VM à 8 cœurs (corpus synthétique, hors
  moteur) : évaluation 0,11 s par page, `RunResult` ~28 Ko par page, rapport
  ~6 Ko par page, mémoire ≤ 0,8 Mo par page. `corpus qc` et `--check` : 0,004 s
  par page. Le temps des moteurs s'y ajoute : c'est lui qui domine.
- Un moteur **absent** (binaire non installé) fait échouer ses étapes dès la
  première unité, sans découper chaque ligne ; `--check` le dit avant le run.

## 7. Limites connues

Établies par la validation sur la presse ArGiMi
([`campaigns/qc-segmentation-argimi/`](../campaigns/qc-segmentation-argimi/README.md)) :

- Une vérité terrain **reprise de Gallica** (lignes au pixel près) ne juge pas les
  lignes de Gallica : coupures et fusions y sont circulaires. Le texte perdu par
  région, lui, reste informatif. `corpus qc` et `--check` les signalent ; les
  écarter ou non est une décision du mainteneur.
- Une vérité terrain **sans lignes** (texte au niveau de la région) n'a ni verdict
  de filiation ni chaîne VV : elle se mesure au grain du bloc (`--qc-unit region`,
  chaîne VB, D-335), où les erreurs de lignes (manquées, coupées, fusionnées) ne
  sont pas mesurables — seul le texte de chaque région l'est.
- Les **intervalles par page** traitent les caractères comme indépendants : ils
  sont optimistes. L'intervalle par strate, sur les grappes, ne l'est pas.
- L'ALTO livré à la numérisation peut différer de celui que Gallica sert
  aujourd'hui, si la page a été retraitée.
