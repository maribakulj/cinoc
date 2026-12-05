# Contrôle de segmentation — validation sur ArGiMi (Q11, 2026-12-05)

Validation **hors CI** de la campagne `cinoc run --qc-segmentation` sur des pages
réelles (`PLAN_QC_SEGMENTATION.md`, Q11 ; D-333). Données, sorties et rapports sous
`Num_Datasets/ArGiMi/benchmarks/qc-segmentation/` (rien de lourd dans ce dépôt).

## Lots

| lot | source | pages lues | VT |
|---|---|---|---|
| A — presse BnF « bloc » | `bnf.zip`, `EN/BNF.zip`, `bnus.zip` (via `bnf-presse-geo-cinoc/corpus-v2`) | 73 (72 retenues) | PAGE BnF ; 32 pages à lignes, 41 au niveau région |
| B — NewsEye ATR | `NewsEye/ATR_*_M2+.zip`, image et ALTO Gallica du lot A | 39 (38 retenues) | PAGE NewsEye, lignes et lignes de base |
| C — imprimés anciens | Gallicorpora, OCR17+ | — | **non mené** : l'ALTO Gallica de ces pages n'est pas sur le disque |

Préparation (copies : le montage rclone refuse les liens) :

```bash
cd Num_Datasets/ArGiMi/benchmarks/qc-segmentation
python3 tools/copy_lot_a.py ../bnf-presse-geo-cinoc/corpus-v2 lot-a
python3 tools/metadata_lot_a.py lot-a metadata-lot-a.csv      # strate, grappe = fascicule
python3 tools/build_lot_b.py ../../datasets/bnf/ocr-corrige-presse/raw/NewsEye lot-a lot-b
python3 tools/metadata_lot_a.py lot-b metadata-lot-b.csv
cinoc corpus qc lot-a --metadata metadata-lot-a.csv --name qc-lot-a --output lot-a.yaml
cinoc corpus qc lot-b --metadata metadata-lot-b.csv --name qc-lot-b --output lot-b.yaml
cinoc run lot-a.yaml --qc-segmentation --triage-threshold 2 --triage-confidence 0.95 \
  --resume-dir run-lot-a/cache -o run-lot-a/report.html --json run-lot-a/run_result.json
```

## Moteurs

Ni Tesseract ni kraken ne sont installés sur la VM, et rien n'y est installé depuis
le réseau (plan § 8.8). Seule la chaîne **G0** (l'ALTO Gallica tel quel) produit une
sortie ; GG, GN, NN et VV échouent **proprement**, au premier appel (moteur absent),
et le tri ne mesure aucune page (`unmeasured` : il lui faut GG et VV). La partie à
moteur se refait avec la même commande sur une machine qui a Tesseract.

## Ce qui marche

- **Contrôle du corpus** : 1 page exclue sur chaque lot, à raison
  (`frame_mismatch` : source 5850×8693 contre image 5964×8713, `presse-micro-7644869-001`).
- **Filiation** (après correction, ci-dessous) : **31/31** VT à lignes du lot A et
  **38/38** du lot B signalées — les lignes de `bnf.zip` et de NewsEye *sont* celles
  de Gallica (IoU médian de la meilleure ligne : 0,95–0,98 ; part au pixel près
  0,78–1,0). `--check` les nomme. Les 41 VT au niveau région n'ont pas de lignes à
  comparer : pas de verdict de filiation, et VV n'y a rien à lire (unités
  partielles, déclarées).
- **G0 contre la VT, lot A** (31 pages à lignes, 1 917 régions, 8 938 lignes, 336 536
  caractères) : texte des régions de la VT 15,5 % de CER ; lignes manquées 0,2 %,
  coupées 1,3 %, fusionnées 1,5 %, traversantes 0,7 %. **11 régions entièrement
  manquées** par Gallica, toutes vérifiées à la main : un titre
  (« PREMIER AVERTISSEMENT »), deux signatures, « (A suivre) », « VOIR PAGES
  SUIVANTES. », un folio, de la ponctuation isolée. La circularité des lignes rend
  coupures et fusions peu informatives ici ; le texte perdu par région, lui, l'est.
- **Échelle** : 360 unités (72 pages × 5 chaînes) en 7 min 30 ; `RunResult` 6,6 Mo ;
  rapport 17,8 Mo, dont l'essentiel en fac-similés plafonnés.

## Ce que la validation a corrigé (D-333)

1. **Filiation non vue sur les pages en colonnes** : les lignes de la source étaient
   triées par abscisse, la recherche des candidates supposait un tri par hauteur ;
   0 page signalée sur le lot A. Seuil ramené de 0,8 à **0,7** (deux VT reprises à
   0,78).
2. **Moteur absent, échec répété ligne à ligne** : chaque ligne de chaque page était
   découpée puis perdue (~ 90 unités en 14 min, une découpe écrite par ligne) ;
   `EngineUnavailableError` fait échouer l'étape dès la première.
3. **Marges ALTO ignorées** : FineReader range titre courant et folio dans
   `TopMargin`/`BottomMargin`, que le lecteur ALTO laissait de côté — G0 semblait
   oublier les en-têtes (titres courants à 100 % de CER, 68 régions « manquées »,
   120 lignes). Lues désormais, dans l'ordre de la page : 11 régions, 17 lignes,
   titres courants à 5 %.
4. **Rapport de 56 Mo** pour 72 pages : 60 fac-similés de ~400 Ko, chacun embarqué
   **deux fois** (image et lien « ouvrir », qu'un navigateur refuse d'ouvrir pour une
   image `data:`). Un seul exemplaire, et un budget de 8 Mo : 17,8 Mo.

## Limites

- Aucune chaîne à moteur mesurée (§ 8.8) : ni coût de segmentation (GG − VV), ni tri,
  ni plafond « sans resegmenter » (lot B).
- Lots A et B : VT **circulaires** pour les lignes (signalées comme telles) ; seul le
  lot C jugerait les lignes de Gallica sans circularité, et il lui manque l'ALTO
  Gallica.
- L'ALTO des dossiers `X` est l'OCR livré à la numérisation ; il peut différer de
  celui que sert Gallica aujourd'hui.
- Effectifs faibles (31 pages à lignes, 25 grappes) : aucune inférence.
