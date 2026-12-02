"""Tranche 4 · calcul exact par composante connexe (§ 2.4 a, P17).

« Un poids **entier** par composante, où chaque critère est multiplié par une
borne strictement supérieure au maximum de tous les suivants ; l'IoU est ramenée
au dénominateur commun des seules unions des paires **admissibles** de la
composante ; l'affectation hongroise se fait en entiers Python. » Le coût mesuré
par la revue (``r2_p17_poids_entier_cout.py`` : ppcm de 63 334 bits à n = 100)
vient d'un ppcm pris sur **toutes** les unions de la page ; par composante, il
est borné par la taille de la composante.

Deux tests de **comportement**, pas de micro-benchmark : (1) à n = 100, la page
est apparie exactement (optimum connu par construction : cinquante pièges
indépendants, que le glouton résout à moitié) ; (2) sur la page aléatoire de la
revue, l'optimum de cardinalité est celui de ``linear_sum_assignment`` (matrice
0/1 exacte) et le calcul tient dans une borne **très** généreuse — centuple de
ce que coûte une implémentation par composante, bien en deçà de ce que coûterait
le ppcm global.
"""

from __future__ import annotations

import random
import time

import numpy as np
import pytest
from scipy.optimize import linear_sum_assignment

from tests.adversarial.correspondance._correspondance import (
    Boite,
    admissible,
    detection,
    erreurs_region_cer,
    relative,
    une_page,
)

pytestmark = pytest.mark.tranche("4")

PAGE = (3000, 4000)
#: Très au-delà du coût d'une résolution par composante (de l'ordre de la
#: centaine de millisecondes), très en deçà de celui d'un ppcm global à n = 100.
BORNE_SECONDES = 20.0


def _piege(
    cellule: tuple[int, int], echelle: int, hauteur: int
) -> tuple[list[Boite], list[Boite]]:
    """Le piège du glouton, à l'échelle ``echelle`` : A, B (référence) et
    X, Y (hypothèse), IoU(A,X) = IoU(B,X) = 9/11, IoU(A,Y) = 7/13,
    IoU(B,Y) = 1/3. L'optimum fait deux paires (A↔Y, B↔X), le glouton une."""
    cx, cy = cellule
    x, y = cx * 300, cy * 800

    def boite(a: int, b: int) -> Boite:
        return (x + a * echelle, y, x + b * echelle, y + hauteur)

    return [boite(3, 13), boite(5, 15)], [boite(4, 14), boite(0, 10)]


def test_p17__cinquante_composantes_a_n_100_l_optimum_exact() -> None:
    """Page 3000×4000, 100 régions de chaque côté : cinquante composantes
    indépendantes de deux régions chacune, aux aires toutes distinctes (donc aux
    unions de grandeurs très différentes : un ppcm global serait énorme). Chaque
    composante a l'optimum A↔Y, B↔X : **tp = 100**, ni faux positif ni faux
    négatif. Le glouton en retrouve 50 (il laisse B sans vis-à-vis) ; l'optimum
    se calcule composante par composante, sans coût global."""
    refs: list[Boite] = []
    hyps: list[Boite] = []
    for k in range(50):
        r, h = _piege((k % 10, k // 10), echelle=3 + k % 10, hauteur=100 + 7 * k)
        refs += r
        hyps += h
    ref = une_page([(f"r{i}", b, "x") for i, b in enumerate(refs)], *PAGE)
    hyp = une_page([(f"h{j}", b, "x") for j, b in enumerate(hyps)], *PAGE)
    debut = time.perf_counter()
    comptes = detection(ref, hyp)
    duree = time.perf_counter() - debut
    assert comptes == (100, 0, 0), f"(tp, fp, fn) = {comptes}, attendu (100, 0, 0)"
    assert duree < BORNE_SECONDES, (
        f"{duree:.1f} s pour n = 100 (borne {BORNE_SECONDES} s)"
    )


def _page_aleatoire(n: int, graine: int) -> tuple[list[Boite], list[Boite]]:
    """``r2_p17_poids_entier_cout.py`` : boîtes de 100 à 2000 px de large, 30 à
    600 de haut, sur une page 3000×4000 ; l'hypothèse en est une copie décalée
    et déformée, de sorte que les paires admissibles existent."""
    hasard = random.Random(graine)
    refs, hyps = [], []
    for _ in range(n):
        w, h = hasard.randint(100, 2000), hasard.randint(30, 600)
        x, y = hasard.randint(0, 3000 - w), hasard.randint(0, 4000 - h)
        refs.append((x, y, x + w, y + h))
        # Écarts **proportionnels à chaque dimension** : la boîte reste à côtés
        # positifs (une boîte inversée est d'aire nulle, donc non localisée).
        dx0, dx1 = (hasard.randint(-w // 4, w // 4) for _ in range(2))
        dy0, dy1 = (hasard.randint(-h // 4, h // 4) for _ in range(2))
        hyps.append(
            (
                max(0, x + dx0),
                max(0, y + dy0),
                min(3000, x + w + dx1),
                min(4000, y + h + dy1),
            )
        )
    return refs, hyps


@pytest.mark.parametrize("n", [40, 100])
def test_p17__page_aleatoire_cardinalite_optimale_et_cout_borne(n: int) -> None:
    """Sur la page aléatoire de la revue, n = 40 puis 100 : le nombre de paires
    est celui de ``linear_sum_assignment`` sur la matrice d'admissibilité
    **exacte** (entiers, ``2·|∩| ≥ |∪|``), et le calcul tient dans la borne. Le
    coût d'un ppcm global (63 334 bits à n = 100) est ce que la revue a mesuré ;
    l'exactitude est ce que le contrat exige."""
    refs, hyps = _page_aleatoire(n, graine=0)
    rel_r = [relative(b, *PAGE) for b in refs]
    rel_h = [relative(b, *PAGE) for b in hyps]
    matrice = np.array([[1 if admissible(r, h) else 0 for h in rel_h] for r in rel_r])
    lignes, colonnes = linear_sum_assignment(matrice, maximize=True)
    tp = int(matrice[lignes, colonnes].sum())
    assert tp > 0, "instance sans paire admissible : à régénérer"

    ref = une_page([(f"r{i}", b, "x") for i, b in enumerate(refs)], *PAGE)
    hyp = une_page([(f"h{j}", b, "x") for j, b in enumerate(hyps)], *PAGE)
    debut = time.perf_counter()
    comptes = detection(ref, hyp)
    duree = time.perf_counter() - debut
    assert comptes == (tp, n - tp, n - tp), (
        f"(tp, fp, fn) = {comptes}, optimum de cardinalité = {tp}"
    )
    assert duree < BORNE_SECONDES, (
        f"{duree:.1f} s pour n = {n} (borne {BORNE_SECONDES} s)"
    )


def test_p17__le_texte_suit_l_appariement_par_composante() -> None:
    """Les trois critères sont portés **ensemble** par composante : dans une
    page de deux pièges aux échelles différentes, chaque composante est
    départagée par sa propre Σ IoU, et le CER par région est celui des deux
    optima (textes parfaits : 0)."""
    refs: list[tuple[str, Boite, str]] = []
    hyps: list[tuple[str, Boite, str]] = []
    for k, echelle in enumerate((3, 11)):
        r, h = _piege((k, 0), echelle, 100)
        refs += [(f"r{2 * k}", r[0], f"a{k}"), (f"r{2 * k + 1}", r[1], f"b{k}")]
        # X (h[0]) est en face de B, Y (h[1]) en face de A : ids à contresens.
        hyps += [(f"r{2 * k}", h[0], f"b{k}"), (f"r{2 * k + 1}", h[1], f"a{k}")]
    ref, hyp = une_page(refs, *PAGE), une_page(hyps, *PAGE)
    assert detection(ref, hyp) == (4, 0, 0)
    assert erreurs_region_cer(ref, hyp) == (0, 8)
