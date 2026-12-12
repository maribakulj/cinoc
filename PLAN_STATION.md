# PLAN_STATION.md — Cinoc Station : un banc qu'un agent pilote et qu'une personne relit

> **Statut : axe ouvert (D-343), plan resserré.** Il découle de l'analyse
> [`ANALYSE_STATION.md`](ANALYSE_STATION.md), qu'il ne recopie pas. Une version
> précédente prévoyait dix-neuf phases et une cinquantaine de sessions : elle ajoutait
> de la surface avant tout besoin, ce que `CLAUDE.md` § 2 et § 5.3 interdisent. Celle-ci
> garde six étapes, chacune utile seule, chacune entière avant la suivante.

---

## 0. L'idée

Un **agent** pilote Cinoc par MCP : il lit les runs, cherche les erreurs, lance un
run ou un recalcul. Une **personne** relit ce qu'il a trouvé, dans son navigateur,
sur l'image. Les deux voient les mêmes données et les mêmes chiffres.

**Le banc juge, la station indexe.** Le `RunResult` et les archives restent la seule
source des chiffres. La station en tire un **index** des erreurs, reconstructible à
l'identique, et un **carnet** séparé (statuts, notes) qui ne change aucun chiffre.
Aucun changement de schéma du `RunResult` n'est nécessaire.

**Le serveur MCP n'ajoute aucune logique.** Une capacité reste une fonction de la
couche `app` ; la CLI, le web et MCP en sont trois transports minces (`CLAUDE.md`
§ 8.4, étendu à un troisième transport par D-343).

**La fiabilité d'abord.** Un agent lance beaucoup de runs : un défaut silencieux s'y
multiplie. L'étape E0 ferme donc les défauts d'identité et d'archivage relevés par
une relecture extérieure du code et vérifiés un par un (§ 3, E0).

Ce que la station **n'est pas** : un agent embarqué (Cinoc n'appelle aucun LLM pour
se piloter) ; un éditeur d'annotation ; un service hébergé ; un générateur de prose
(`CLAUDE.md` § 12).

---

## 1. Garde-fous

| # | Principe | Comment il mord |
|---|---|---|
| G1 | **Tout chiffre a sa provenance** (run, vue, mesure, n, intervalle). | Aucun outil MCP ne renvoie un nombre sans provenance (test sur chaque outil). |
| G2 | **L'index ne contredit jamais le banc.** Pour chaque (document, pipeline, vue), les occurrences comptées retombent exactement sur les substitutions, suppressions et insertions du `RunResult`. | Vérifié à chaque construction ; refus sinon. |
| G3 | **L'index est déterministe.** | Deux constructions, une empreinte (test). |
| G4 | **Compté et toléré ne se mélangent pas.** Une différence repliée par le profil de la vue est montrée à part, jamais dans un taux. | Champ obligatoire, filtré par les agrégats (test). |
| G5 | **Le carnet ne change aucun chiffre.** | Aucune fonction de mesure n'importe le carnet (garde-fou d'import). |
| G6 | **Toute action est journalisée** (qui : personne ou agent ; quoi ; résultat). | Journal en ajout seul ; une action sans ligne est un défaut (test). |
| G7 | **La VT ne change pas en silence.** Un agent **propose** ; une personne tranche. | Les statuts qui tranchent sont « humain seulement » au garde-fou de parité. |
| G8 | **Le coût est annoncé avant.** | Dépassement du budget refusé, pas averti (test). |
| G9 | **On regarde les images.** | Les outils de page rendent des images ; la procédure d'agent l'exige. |

---

## 2. Étapes

Une étape = une ou plusieurs tranches verticales (`CLAUDE.md` § 4, § 9), sur sa
propre branche, chaque défaut d'abord reproduit par un test rouge. Elle se termine
sur le paquet installé.

| Étape | Ce qu'on obtient | Sessions |
|---|---|---|
| **E0 Fiabilité** | les défauts d'identité et d'archivage fermés (§ 3) | 2 |
| **E1 L'agent lit** | `cinoc mcp` : runs, mesures, pires pages et lignes, statistiques, comparaisons, images de page. **Utile dès ici** sur les runs existants. | 2 |
| **E2 Tout voir** | chaque erreur indexée, sans plafond, localisée sur sa ligne ; G2, G3, G4 | 3 |
| **E3 Revue humaine** | une page web par page de corpus et une page « Erreurs » filtrable ; carnet ; constats de l'agent avec leur preuve | 3-4 |
| **E4 L'agent agit** | lancer, recalculer, annuler, par un seul cas d'usage `run` ; estimation et budget ; journal | 2-3 |
| **E5 Types d'erreurs** | règles patrimoniales en données, chacune avec ses exemples, ajoutées une à une depuis les cas réels | au fil de l'eau |

Environ **quinze sessions**. Après E1, un agent est déjà utile ; après E3, la
station est relisible par une personne ; après E4, elle est agentique.

---

## 3. Le détail des étapes

### E0 — Fiabilité

Chaque point est vérifié dans le code de `main` (`6c3a487`) avant d'être retenu.

| # | Défaut | Correction | Preuve |
|---|---|---|---|
| F1 | Deux pipelines de même nom passent la validation d'une spec écrite à la main ; l'orchestrateur indexe ses résultats par (pipeline, document). Les recettes, elles, départagent déjà en `#n`. | `RunSpec` refuse deux noms identiques, en les nommant. | test rouge : deux pipelines `p` acceptés |
| F2 | `inputs_from: __initial__` est documenté comme « les entrées initiales », mais lit la dernière version du type (`executor._resolve_inputs`). | La référence explicite lit les entrées initiales ; l'absence de référence garde la dernière version. Les recettes livrées sont relues : aucune ne doit changer de sortie, ou le changement est nommé. | test rouge : image prétraitée reçue sous `__initial__` |
| F3 | Une image distante n'entre pas dans l'archive : seule son URL est gardée. | L'image téléchargée pour le run est conservée par empreinte et copiée dans le sac ; l'archive se rejoue sans réseau. | test rouge : sac sans l'image d'un document distant |
| F4 | Le fichier des zones exclues de la VT (`GroundTruthRef.exclusions`, D-322) n'est ni haché, ni copié, ni résolu à la réouverture, alors qu'il change les mesures de segmentation. | Haché avec la VT, copié dans le sac, résolu à la réouverture ; un changement après le run est refusé au scellement. | test rouge : archive rejouée sans le fichier |
| F5 | Les dictionnaires des modèles « figés » (réglages d'étape, `adapter_kwargs`, métadonnées) restent modifiables après validation. | Mappages en lecture seule après validation ; sérialisation inchangée. | test rouge : réglage modifié après validation |
| F6 | Le scellement masque les secrets aux noms standards, pas ceux qu'un plugin déclare. | Le scellement reçoit les noms de secrets déclarés par les briques. | test rouge : plugin à secret non standard |
| F7 | `cinoc run --check` se tait quand une vue n'a de VT pour aucun document. | Avertissement nommant la vue (pas un refus). | test |

Laissé de côté, consigné : la fenêtre entre le hachage d'une image locale et sa
lecture par un moteur (le scellement revérifie déjà l'empreinte) ; l'empreinte du
protocole qui suit le code source (prudente, assumée).

### E1 — L'agent lit

- `cinoc mcp` : transport stdio, SDK MCP officiel en extra `[mcp]` ; sans l'extra, la
  commande dit quoi installer.
- Outils de lecture, chacun une fonction `app` déjà appelée par la CLI ou le web, ou
  ajoutée là et donnée aux deux : runs disponibles ; résumé d'un run (vues, mesures,
  n, intervalle) ; pages triées par une mesure ; détail d'une page (mesures par
  moteur, texte comparé, pires lignes) ; comparaison appariée de deux pipelines ;
  **image d'une page** avec zones (VT et sortie) en PNG.
- Jamais le `RunResult` entier ; des réponses paginées.
- Garde-fou de parité : une table MCP, dans les deux sens.
- Procédure « diagnostiquer » (servie comme invite MCP) : regarder les pires pages en
  image avant de conclure.

### E2 — Tout voir

- **Occurrences** : pour chaque (run, page, pipeline, vue), l'alignement canonique de
  la vue est rejoué sur les textes du cache ; chaque opération devient une occurrence
  comptée (G2) ; la même chose avant le profil de la vue donne les occurrences
  tolérées, avec la règle qui les replie (G4).
- **Localisation** : la projection du texte (`formats/layout_text.py`) rend aussi une
  table de positions (caractère → ligne → zone de la VT).
- **Index** SQLite (`adapters/storage`), construit par une capacité `app`,
  incrémental, déterministe (G3). Requêtes par un modèle typé (filtres, tri,
  groupement, curseur), jamais de SQL donné à l'agent.
- Les plafonds du rapport autonome restent les siens ; l'index n'en a pas.
- Outils MCP : chercher des occurrences, les grouper par type, rendre une ligne en
  image.

### E3 — Revue humaine

- Dans l'application web existante (`cinoc serve`), deux pages nouvelles, rendues par
  le serveur avec le même JS mince que le reste :
  - **Page** : l'image, les zones de la VT et de chaque moteur, le texte comparé, les
    occurrences à leur place ;
  - **Erreurs** : occurrences filtrables par type, moteur, page ; vignettes de lignes ;
    un clic ouvre la page à l'endroit.
- **Carnet** (`carnet.sqlite`, à côté de l'index) : statuts (à voir, confirmé,
  tolérable, VT suspecte, VT fausse, à resegmenter), notes, auteur et date. « VT
  fausse » et « confirmé » sont réservés aux personnes (G7).
- **Constats de l'agent** : une note d'agent cite ses preuves (page, ligne, occurrence) ;
  elle s'affiche avec un lien vers chacune, et la personne la marque « juste » ou
  « faux ».
- Pas de zoom profond ni de bibliothèque ajoutée tant que l'image entière suffit
  (D-094 reste valable pour le rapport autonome).

### E4 — L'agent agit

- **Un seul cas d'usage `run`** en `app` : planifier (étapes, briques, estimation),
  puis exécuter (run, rapport, indexation). La CLI cesse d'assembler un run
  (`ANALYSE_STATION.md` § 2.5) ; le web et MCP appellent la même fonction.
- **Estimation et budget** depuis `pricing.json` ; budget nul par défaut pour tout ce
  qui est facturé ; dépassement refusé (G8). Relever un budget est « humain
  seulement ».
- **Recalcul hors ligne** (`rescore --offline`) et **annulation** par MCP.
- **Journal** de toutes les actions (G6).
- Jamais d'outil d'action en mode public.

### E5 — Types d'erreurs

- Règles en YAML, comme les profils de normalisation : identifiant, libellés FR/EN,
  motif sur (attendu, lu) et contexte, **exemples positifs et négatifs** rejoués en CI.
  Une règle sans exemple ne se charge pas.
- Ajoutées depuis les cas réels relevés en E3, une à la fois : ſ/f/s, ligatures
  (dont ﬃ ﬄ ﬅ ﬆ et ct, absentes de la table actuelle), u/v et i/j, trait d'union de
  fin de ligne, apostrophes, chiffres romains.
- Événements de structure tirés de l'appariement existant (zone manquée, fusion,
  scission, colonne traversée, bloc déplacé), une seule définition.
- La part « autre » (non classée) est affichée partout.

---

## 4. Ce qui ne bouge pas

Le `RunResult` (schéma 8), les mesures, les statistiques, l'inférence confirmatoire,
les archives ; le rapport autonome (livrable d'un run, lu sans serveur) ; le mode
public ; le point d'extension unique (les briques).

## 5. Hors périmètre (décidé, pas oublié)

Huit pages d'interface et zoom profond ; typologie en cinq couches fixée d'avance ;
atelier d'essai interactif ; exécution distribuée (GPU multiples, grappes) ;
entraînement de modèles et jeux de données ; plusieurs VT admissibles pour un même
passage ; MCP par HTTP. Chacun revient quand un usage réel le réclame, par une
décision.

## 6. Limites connues

Relevées par la revue complète du 2026-12-11 ; ce qu'un garde-fou promet et ne tient
pas encore, ou pas partout.

- **G7 et G8 ne valent que pour un agent limité au MCP.** Un agent qui a un shell, ou
  qui atteint `cinoc serve` en HTTP, y est une personne : il peut lancer toute spec et
  écrire une note « de personne ». Rien ne l'authentifie.
- **G1, l'intervalle.** Par MCP, l'agent lit les moyennes et leur effectif, pas
  l'intervalle ni le test apparié, que seul le rapport montre. Un classement qu'il tire
  de moyennes voisines est à vérifier dans le rapport.
- **`compare` (MCP) ne dit pas si deux runs sont comparables** : ni le corpus, ni la
  définition des vues, ni le protocole ne sont confrontés. `cinoc compare` porte ces
  avertissements.
- **Un run lancé par l'agent ou par le web n'est pas indexé.** Une personne lance
  `cinoc errors build`, qui demande la spec YAML ; une campagne `--qc-segmentation`
  n'en écrit pas (D-416).
- **Les preuves d'un constat** : document, vue et pipeline sont vérifiés ; la ligne et
  le rang de l'occurrence ne sont pas confrontés à l'index.
- **`cinoc serve` ne valide pas l'en-tête Host** (antérieur à la Station). Une page
  hostile pourrait atteindre une instance locale par rebond DNS ; non prouvé par une
  attaque.
- **`cinoc run --repeat`** publie la dernière répétition ; `cinoc errors build` relit la
  première. Avec un moteur non déterministe, l'index est refusé, en accusant à tort la
  vérité terrain.
- **La re-notation d'un agent** ne porte pas, dans le résultat, le job dont elle part :
  seul le journal le dit.
- **Le budget repart de zéro** quand le serveur MCP redémarre, et les runs simultanés
  de l'agent ne sont pas plafonnés en nombre.

## 7. Critère de fin

- [ ] E0 : les sept points ont leur test rouge devenu vert.
- [ ] Un agent, par MCP seulement, diagnostique le banc de segmentation de presse
  (48 pages, trois moteurs) : d'où vient la perte de mots de chaque moteur, preuves en
  image ; une personne relit ses constats dans la page « Erreurs ».
- [ ] G2 et G3 verts sur le corpus de référence et le banc de presse.
- [ ] L'agent ne peut ni trancher un statut réservé, ni dépasser un budget, ni agir en
  mode public (tests).
- [ ] Parité CLI ⇄ web ⇄ MCP verte.
- [ ] Le rapport autonome d'un run est identique à celui d'avant la station.
