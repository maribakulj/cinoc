# Reprise — pilote QC segmentation Gallica (état au 2026-12-10)

Ce fichier dit où en est le pilote et quelles sont les prochaines étapes, pour
pouvoir reprendre le travail sans contexte (redémarrage de Herdr, nouvelle
session). Session Claude d'origine : `907d6765-c157-437f-aadc-f0e4fd4df755`
(Herdr, espace « ~cinoc x ArGiMi », onglet 1). Pour la rouvrir à la main :
`claude --resume 907d6765-c157-437f-aadc-f0e4fd4df755`.

## Traitements en cours

**Aucun.** La récolte est terminée (100/100 documents). Aucun processus
`recolte.py`, `signaux.py` ou `notices.py` ne tourne, et aucune surveillance
(Monitor, attente en tâche de fond) n'est armée.

## Où sont les choses

| Quoi | Où |
|---|---|
| Outils (branche `claude/qcseg-pilote-gallica`, pas encore de PR) | `~/cinoc/campaigns/qc-segmentation-gallica/tools/` |
| Données du pilote (258 Mo) | `~/Num_Datasets/ArGiMi/recherche-OCR/qc-segmentation-gallica/pilote-1/` (`$D`) |
| Base d'échantillonnage (pièce jointe du wiki) + provenance | `$D/echantillon-fonds.csv`, `$D/PROVENANCE.md` |
| Notices SRU (335) / tirage (100 docs, 13 strates) | `$D/notices.csv`, `$D/tirage.csv` |
| Journal de récolte, une ligne par requête | `$D/recolte.jsonl`, `$D/recolte.log` |
| ALTO et images D | `$D/<ident>/alto/fNNNN.xml`, `$D/<ident>/img/fNNNN.jpg` |
| Analyse du wiki Gallica | `~/analyse-ocr/rapports/08-wiki-gallica-pour-qc-segmentation.md` |
| Mail à l'équipe Gallica (non envoyé) | `~/analyse-ocr/rapports/mail-equipe-gallica-acces-alto.md` |
| Inventaire par document (export d'un collègue) | `~/Downloads/documents_20261209.zip` (non copié ailleurs) |

## Bilan de la récolte

- 2 545 requêtes : 100 manifestes, **1 922 ALTO**, **496 images D**.
- **27 ALTO manquantes** : 22 refus 429 après 4 essais, 5 délais dépassés.
  Elles sont réparties sur 9 documents. Ce sont des échecs transitoires, à
  récupérer (étape 1).
- Rythme tenu : 1 ALTO toutes les 18 s. La limite constatée est d'environ
  5 ALTO par 80 s, puis 429.

## Prochaines étapes, dans l'ordre

Toujours lancer les jobs lourds sous
`systemd-run --user --scope -p MemoryMax=2G …`, depuis le dossier `tools/` et
avec `~/cinoc/.venv/bin/python`. Pour tuer un job, ne jamais utiliser
`pkill -f` avec un motif présent dans la ligne de commande du shell.

1. **Récupérer les 27 ALTO manquantes** (environ 10 min). La récolte reprend
   là où elle s'est arrêtée et saute les fichiers existants :
   `python recolte.py $D/tirage.csv $D --pages 20 --images 5 --delai 1.0 --delai-alto 18`
2. **Calculer les signaux** :
   `python signaux.py $D/tirage.csv $D --apercus 40`
   Sorties : `$D/pages.csv`, `$D/selection-annotation.csv` (100 pages
   suspectes et 100 témoins), `$D/rapport.md`, `$D/apercus/*.png`.
3. **Relire les aperçus** (blocs en vert, encre non couverte en rouge) pour
   écarter les faux positifs. Faux positif connu : les mouchetures de papier
   en haut de page.
4. **Rendre compte à l'utilisateur, en français** :
   - les résultats par strate (génération, tranche de NQA, format du master) ;
   - la corrélation de Spearman entre le NQA et l'encre non couverte ;
   - les pages les plus suspectes ;
   - la liste des 200 pages à annoter dans BBVLM. On la fournit telle quelle,
     sans coupler BBVLM à cinoc.
5. **Ouvrir la PR** de `claude/qcseg-pilote-gallica` et la fusionner quand la
   CI est verte. La CI ne lint pas `campaigns/`. Lancer quand même
   `ruff check campaigns/qc-segmentation-gallica/tools` avant de pousser.
6. **Exploiter les dumps ALTO déjà présents sur Num_Datasets** (découverts le
   2026-12-10, `~/Num_Datasets/api.bnf.fr/`, lecture seule), avant toute
   nouvelle récolte sur Gallica :
   - `jeux_de_donnees/OCR/Mono/Sonnets/Sonnets-{1,2}.zip` : 4 489 monographies
     en METS et ALTO. 78 documents sur 80 tirés au sort ont l'ALTO, avec
     environ 180 pages par document. L'en-tête donne souvent la date, le
     moteur et le taux d'OCR.
   - `jeux_de_donnees/OCR/Presse/EN-OCR/` : 12 titres de presse en METS et
     ALTO, environ 275 000 fascicules selon le readme (ABBYY 10 et 11). Index
     des zips illisible par `zipfile` sur les archives testées : lire en
     séquence.
   - `jeux_de_donnees/OCR/Presse/EN-OLR/XML/` : pas encore ouvert.
   - À vérifier : que ces ALTO sont bien ceux que Gallica diffuse aujourd'hui ;
     le biais de sélection du lot Sonnets.
   - `Gallica/Dumps/OCR/` est du texte sans géométrie : inutilisable ici.
   - Aucune image de page n'a été vue : l'image D reste à demander à Gallica.
7. **Pilote 2, sur l'inventaire complet.** C'est le zip ci-dessus : 730 000
   monographies, 8,5 millions de fascicules et 165 000 manuscrits, avec les
   champs pages, dewey, date, nqamoyen, mode_indexation, language, rights,
   source et datestamp. Il y a un fichier JSON par tranche de 20 000 documents.
   - **Strates :** corpus, préfixe (`bpt6k` ou `bd6t`), source (BnF ou non),
     tranche de NQA, siècle.
   - **Entrées à écarter :**
     - les 642 entrées `cb…/date`, qui sont des titres et non des fascicules ;
     - les 12 `bc6p…`, presque vides ;
     - 1 ark tronqué ;
     - environ 40 NQA supérieurs à 100.
   - **Ark du titre des périodiques :** il est absent de l'export. On le
     trouve dans `services/OAIRecord?ark=…`, au champ
     `<dc:relation>…/cbXXXX/date</dc:relation>`.
   - **Le préfixe `bd6t` est une population d'OCR à part :** fascicules
     intégrés en 2024-2026, dont 76 % des « source BnF » ont un NQA entre 85
     et 90.

## En attente de l'utilisateur

- **Mail à l'équipe Gallica**, deux choix à faire :
  - remplacer la question Médiateur/Cobalt par la version reformulée ;
  - y ajouter la limite de débit mesurée (recommandé).
- **Message au collègue de l'inventaire**, rédigé en conversation, à envoyer
  par l'utilisateur. Il lui demande :
  - d'ajouter `ark_titre` et `dc:source` ;
  - lui signale les anomalies de l'export ;
  - de déposer les mises à jour dans
    `Num_Datasets/ArGiMi/recherche-OCR/inventaire-gallica/`.
- **Copie du zip d'inventaire** dans `Num_Datasets/ArGiMi/…` avec un
  `PROVENANCE.md` : proposée, pas encore acceptée.

## Règles à respecter (rappel)

- **Num_Datasets :** écrire seulement dans `ArGiMi/` (OCR) et `Iconographie/`
  (images). Jamais dans `Experimentations_BnF_IA/` ni dans un dossier `INT-*`.
- **Gallica :**
  - ALTO et image D (`.highres`) seulement ;
  - jamais de taille IIIF ni `full/max` ;
  - une requête à la fois ;
  - 18 s entre deux ALTO.
- **Git :**
  - pousser seulement sur des branches dédiées ;
  - fusionner seulement les PR `claude/qcseg-*`, une fois la CI verte.
- **Interdits :**
  - pas de GPU sans accord ;
  - ne pas toucher à BBVLM ;
  - ne pas sonder le réseau ni contourner un refus ;
  - n'exposer aucun secret.
