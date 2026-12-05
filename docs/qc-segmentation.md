# Contrôle qualité de la segmentation Gallica — guide de campagne

> Guide de l'axe décrit par [`PLAN_QC_SEGMENTATION.md`](../PLAN_QC_SEGMENTATION.md).
> Il grandit avec les phases ; la version complète, de bout en bout, vient en Q12.

## 1. Ranger le corpus

Le corpus est constitué **hors de Cinoc** (téléchargement des pages, production de la
vérité terrain). Cinoc lit un dossier terminé, une page = trois fichiers :

| Fichier | Rôle |
|---|---|
| `<nom>.png` (ou `.jpg`, `.tif`…) | l'image de la page |
| `<nom>.xml` (ou `<nom>.alto.xml`) | l'ALTO **source**, tel que reçu de Gallica |
| `<nom>.gt.xml` | la vérité terrain de mise en page (ALTO ou PAGE) |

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
| `unreadable` | un ALTO illisible, ou qui ne décrit pas exactement une page |
| `no_frame` | une page sans dimensions (`WIDTH`/`HEIGHT`) |
| `frame_mismatch` | proportions incohérentes entre l'image, la source et la vérité terrain (écart > 1 %) : recadrage, page tronquée |

Une simple différence d'échelle ou d'unité (image réduite, ALTO en mm10) est neutre.

**Filiation suspecte** : au moins 80 % des lignes de la vérité terrain coïncident au
pixel près (IoU ≥ 0,9) avec des lignes de la source. La page est gardée mais signalée :
à vérifier avant de conclure quoi que ce soit sur elle.
