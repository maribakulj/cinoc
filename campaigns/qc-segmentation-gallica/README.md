# Contrôle de segmentation — ALTO Gallica sans vérité terrain (pilote 1, 2026-12-09)

Question : **un NQA élevé cache-t-il des blocs oubliés, et quels signaux les
repèrent ?** Avant toute campagne plus large ou toute annotation, on mesure sur un
petit lot des signaux calculables sans vérité terrain, puis on choisit les pages à
faire annoter (BBVLM, hors de ce dépôt) pour calibrer ces signaux.

Données, sorties et rapport sous
`Num_Datasets/ArGiMi/recherche-OCR/qc-segmentation-gallica/pilote-1/` (rien de lourd
dans ce dépôt ; `PROVENANCE.md` à côté des données).

## Chaîne

```bash
D=~/Num_Datasets/ArGiMi/recherche-OCR/qc-segmentation-gallica/pilote-1
python tools/notices.py $D/echantillon-fonds.csv $D/notices.csv   # NQA par le SRU
python tools/tirage.py  $D/notices.csv $D/tirage.csv --n 100       # strates génération × NQA
python tools/recolte.py $D/tirage.csv $D --pages 20 --images 5     # ALTO + images D
python tools/signaux.py $D/tirage.csv $D                           # signaux, rapport
python tools/controle_rappel.py $D                                 # rappel du détecteur
```

Le Python est celui de `.venv` (cinoc pour `safe_parse_xml`, numpy, scipy, Pillow).

- **Base de tirage** : l'échantillon du fonds gelé le 2026-12-03 par l'équipe Gallica
  (wiki interne, livre *Rendu des images dans Gallica*) : documents vérifiés en ligne
  et sur disque, au plus 1 000 vues. On en garde les monographies (NUMM) du domaine
  public, hors cas limites.
- **Tirage** : génération de rangement (G1-G4) × tranche de NQA (< 90, 90-98,
  98-99,5, ≥ 99,5), strates servies tour à tour dans l'ordre MD5(numéro + graine
  `cinoc-qcseg-gallica-pilote-1`). Les documents sans OCR (NQA nul) sont comptés,
  pas tirés.
- **Récolte**, depuis le réseau interne (pas de Cloudflare), une requête par seconde, et une ALTO toutes les 18 s au plus : `RequestDigitalElement` refuse (429) au-delà d’environ 5 ALTO par 80 s ; on respecte cette limite (environ 10 h pour 2 000 ALTO) :
  - le manifeste IIIF v2 ;
  - l'ALTO de 20 vues tirées par MD5 (`RequestDigitalElement`) ;
  - l'image **D** de 5 d'entre elles (`.highres`, JPEG d'environ 1 024 px préparé
    d'avance).

  **Jamais de taille IIIF ni de pleine résolution** : elles passent par le serveur de
  zoom et font fabriquer le JP2 depuis le master quand il n'est pas en cache.
- **Signaux par page** :
  - *Depuis l'ALTO* : nombre de blocs, de lignes et de mots ; confiance moyenne des
    mots et part sous 0,5 ; surface couverte par les blocs et chevauchements ; pages
    en colonnes et lignes trop larges pour leur colonne ; lignes hors de leur bloc.
  - *Depuis l'image D* : **lignes de caractères visibles qu'aucun bloc ne couvre**.
    Un caractère est une petite composante plus sombre que le papier autour d'elle ;
    une ligne en aligne au moins quatre.

    L'image D porte sous la page un bandeau « Source gallica.bnf.fr » d'environ
    30 px : même échelle en x et en y, sinon les blocs glissent vers le bas et
    fabriquent de faux oublis.

## Résultat

**Pilote.** Sur 496 pages imagées de 100 monographies, **19 portent un vrai texte sans
bloc de texte** (lecture sur aperçus, à confirmer par l'annotation) : presque toujours
une à quatre lignes, une case de tableau ou une note marginale ; aucune colonne
entière. Dix de ces pages viennent de documents au NQA ≥ 98. Sur trois pages, le texte
est couvert par un bloc « illustration » : un signal à part le compte. Détail :
`LECTURE-DES-APERCUS.md`, à côté des données.

**Dumps locaux (Sonnets).** 840 182 pages d'ALTO lues sans image. Sur 300 pages
vérifiées avec leur image, les signaux propres à l'ALTO (chevauchements, lignes trop
larges, grand vide) ne trouvent pas nettement plus d'oublis que le hasard : 4, 2 et
0 sur 75, contre 2 sur 75 au hasard. **Repérer un oubli demande l'image.** Détail :
`sonnets/LECTURE.md`.

`tools/controle_rappel.py` retire un bloc de l'ALTO par page et compte les signaux :
99 % des blocs de 4 lignes et plus sont retrouvés, 94 % de ceux de 2-3 lignes, 63 %
de ceux d'une ligne.

Dumps METS/ALTO de Num_Datasets, sans requête d'ALTO à Gallica :

```bash
python tools/dumps.py SORTIE.csv Sonnets-1.zip Sonnets-2.zip
python tools/controle_images.py SORTIE.csv inventaire.json DEST Sonnets-1.zip Sonnets-2.zip
```

## Ce que ce pilote ne dit pas

Il **signale**, il ne mesure pas un taux d'erreur. Il ne couvre que des monographies du
domaine public, sans les livres de plus de 1 000 vues.

Les seuils sont à calibrer sur les pages annotées (`selection-annotation.csv` : les
56 pages signalées et 144 témoins ; `selection-annotation-complement.csv` : 24 pages
au texte couvert par une illustration).
