# Relance v8 de la campagne de référence (S30), évaluée sous le code final de la refonte — provenance

Ces fichiers sont une **reproduction** de la partie sans clé de S30, **réexécutée**
sous le code qui clôt les tranches 4 et I de la refonte des contrats
(`tests/adversarial/CONTRATS.md` § 5, arbitrage « option 3 » du 29/11). Ce n'est
ni une réévaluation des archives S30 (format 3, refusé), ni une expérience
indépendante : les chiffres d'origine (`../`, `../v6/`, `../v7/`) restent cités
comme tels, et les sorties non déterministes peuvent différer.

Deux temps, deux codes. Les **moteurs** ont tourné une fois, à `f193130` ; leurs
sorties sont scellées dans les archives (et le `RunResult` de ce run y reste, en
`data/run_result.json`). Les fichiers publiés ici sont la **réévaluation** de ces
sorties sous le **code final** de la refonte (`7ccb9de`) : protocole
`ff76e6ea7592…` pour BNL et Dresden, `10be516a…` pour la structure (sa spec a une
vue de plus, et le protocole couvre les vues) ; nouvelles identités d'observation,
filiation `derived_from` = empreinte racine de l'archive (BNL et Dresden). Toutes les statistiques sont égales à celles du run
de `f193130` (2 035 pour BNL, 440 pour Dresden, 3 330 pour la structure) ; seul le
vocabulaire de l'axe 1 a changé entre-temps (`level_absent`, § 5 du contrat).

| fichier | `RunResult` | moteurs | évaluation | unités | SHA-256 |
|---|---|---|---|---|---|
| `bnl-sans-cle.run_result.json` | schéma 9 (restampé, voir ci-dessous) | `f193130` | `0.1.1.dev443+g7ccb9ded7`, `archive rescore` (dérivé de `08f3a160…`) | 185/185, aucune en échec | `875b5a17…` |
| `dresden-sans-cle.run_result.json` | schéma 9 (restampé) | `f193130` | idem (dérivé de `f8fe0ddb…`) | 40 ; 6 « arrêtée (délai) » (E5), 1 tronquée | `47bc630a…` |
| `bnl-structure.run_result.json` | schéma 9 (restampé) | `f193130` | `7ccb9de`, relecture `--offline` du cache scellé, spec `bnl-structure.yaml` | 185/185, relues (aucun appel) | `335df573…` |
| `bnl-structure.yaml` | spec de la relecture de structure | — | — | — | `ccda214e…` |

**Restampage au schéma 9 (D-454).** Ces trois `RunResult` ont été écrits au schéma 8.
Le schéma 9 n'ajoute qu'une analyse facultative (`error_shares`) : aucune valeur
publiée ne change, et le code refuse tout autre entier. Plutôt que de les rendre
illisibles aux tests et aux requêtes qui s'y appuient, **une seule ligne** a changé
dans chacun (`"schema_version": 8` devenu `9`), d'où les nouvelles empreintes
(anciennes : `3b55e31e…`, `8988ba0d…`, `565e91bc…`). Rien n'a été re-noté.

**Unité de caractère explicite (D-455).** Le défaut de `character_unit` devient
`grapheme`, et le champ est toujours écrit. Ces trois fichiers ont été notés en
**points de code**, à une époque où le champ n'existait pas : leurs vues
(`manifest.view_specs`) déclarent maintenant `"character_unit": "codepoint"`
(une ligne par vue : 4, 5 et 4), faute de quoi elles se liraient au nouveau
défaut, en graphèmes. Aucune valeur n'a changé. `manifest.protocol.views` est
laissé tel qu'il fut haché : l'empreinte du protocole (`ff76e6ea…`, `10be516a…`),
recalculable du corps stocké, reste vraie, et les identités d'observation qui la
citent aussi ; une vue du protocole sans le champ est, pour ces fichiers, en points
de code. Nouvelles empreintes des fichiers : celles du tableau ci-dessus ; la
même opération vaut pour `deploy/reports/demonstration.json`.

## Comment

- **Code** : worktree détaché à `f193130` (CI : les 9 jobs de test n'échouent que
  sur `test_prevision_bnl__v8`, attendu faute de cette v8), installé dans un venv
  neuf (Python 3.13, `pip install -e ".[saknussemm,images]"`, sans paquet
  d'oracle). `dependencies_lock` : `bagit`, `cinoc`, `httpcore`, `httpx`, `lxml`,
  `numpy`, `pillow`, `pydantic`, `pyyaml`, `rapidfuzz`, `saknussemm` 0.9.0, `scipy`.
- **Specs** : `../bnl-sans-cle.yaml` et `../dresden-sans-cle.yaml` **à l'octet près**
  (vérifié par `cmp`) ; leurs grappes BNL et leur famille principale sont celles
  du commit.
- **Moteurs** : Tesseract (binaire local) ; E5 `qwen2.5vl:3b` par Ollama local
  (0.40.18, modèle déjà présent) ; aucun service payant, aucune clé. Images de
  Dresden lues sur le dépôt public Hugging Face (révision épinglée de la spec).
- **Commande**, depuis le dossier de chaque corpus : `cinoc run <spec> --workers 2
  --resume-dir <cache neuf> --json … -o …`. Durées : BNL 35 min, Dresden 48 min
  (CPU, 4 cœurs).
- **Archives** : chaque cache est scellé (`cinoc archive seal`), vérifié
  (`archive verify`) et **reproduit** (`archive reproduce --anchor`, égalité stricte
  des documents et des pipelines) sous le code de `59fad32`, qui corrige la
  référence d'image d'une re-notation (une image locale y redevenait `None`,
  défaut trouvé par cette validation). Sous le code final (`7ccb9de`), la
  reproduction stricte est **refusée** à raison — le protocole d'évaluation a changé
  (`100ac2d6…` → `ff76e6ea…`, vocabulaire `level_absent`) — et les fichiers
  publiés sont la réévaluation (`archive rescore --anchor`), avec filiation.
  Empreintes racines, publiées ici comme canal
  indépendant de l'ancre voisine :
  - BNL : `08f3a1601c44603fda2e4bef9cdbb68a1c663936c5aee6a377f599e74c76d185`
  - Dresden : `f8fe0ddbfed4e265d679d82015db3f3fca56b114381e61372c90002150bdd0f0`
  Les archives (109 Mo et 15 Mo) ne sont pas commitées.
- Les fichiers ne contiennent **aucun chemin local**.

## Ce que la v8 établit

- **Prévision de la tranche I (§ 5)** : Δ micro du CER, E5 − E0, BNL =
  −0,024257 (−537/22 138, égal à la v7) ; par les 5 grappes déclarées, p = 1/16,
  IC non borné, « aucun rejet possible » (`n_nonzero` = 5 < n₀ requis = 6). Dresden
  (pages, E5 notée sur 3 pages) : Δ = −0,2136, p = 0,25, IC non borné. Aucune
  ligne n'est rejetée. La famille a été déclarée **après** que les résultats de
  S30 ont été vus : cette reproduction n'est pas une confirmation indépendante
  (`../README.md`).
- **Échecs** : les 6 échecs E5 de Dresden sont des délais dépassés
  (`DeadlineExceeded`) du modèle local sur CPU, comme en S30 ; ils sont publiés
  dans la couverture, jamais imputés.
- **Critère de fin de la tranche 4 (« CER par région E1/E3/E4 re-notés »)** :
  `bnl-structure.yaml` est la spec commise, plus la VT ALTO de chaque page
  (`<id>.xml`) et une vue `structure` ; la relecture du cache v8 (`--offline`,
  aucun appel) laisse inchangées toutes les statistiques par document communes aux deux fichiers
  (2 035, toutes les vues de la spec commise). Résultat : les
  métriques de structure sont **non applicables** pour E1, E3 et E4 sur les 37
  pages — `level_absent`, qualifiées `unlocalized_reference`, et le rapport les
  affiche avec ce motif (E0 et E5 ne produisent pas de mise en page :
  `not_in_view`). Cause, dans la VT elle-même : ses ALTO sont en `mm10`, sans dimensions
  de page, et leurs 37 blocs n'ont pas de coordonnées — aucune région n'est
  localisable (§ 2.4 d). Le CER par région de BNL n'est donc pas mesurable sous
  le contrat final ; les vues texte, elles, le sont.
