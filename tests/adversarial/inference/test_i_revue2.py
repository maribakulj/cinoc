"""Tranche I · seconde passe de la contre-expertise (`2fdc568`, ``CONTRATS.md`` § 2.1 d,
puce « Après la seconde passe »).

Régression bloquante de `3e66bed` : le Wilcoxon garde les **zéros** dans
l'échantillon passé à scipy, dont ``PermutationMethod(n_resamples=inf)`` énumère
alors 2^n_total vecteurs (10 non-nulles + 12 zéros : 36 s, 11,5 Go ; 37 pages
BNL-like : ``MemoryError``). Contrat : ``zero_method="wilcox"`` écarte les
différences nulles, **retirées avant** l'appel à la permutation, qui énumère
2^n_nonnulles vecteurs (ou tire), jamais 2^n ; la p est inchangée ; |D^M_AB| et
``n_nonzero`` restent publiés ; coût borné par les non-nulles, quel que soit le
nombre de zéros.

Scripts de la revue : ``s20b_wilcoxon_zeros.py``, ``s20c_bnl_like.py``,
``s20d_run_complet.py``. Les tests ne lancent jamais un cas qui épuiserait la
mémoire dans le processus de pytest : les cas lourds tournent **dans un
sous-processus** borné en temps (et en mémoire quand le système le permet), les
cas en processus restent à 8 zéros (1,6 s, 0,7 Go avant correction).

Libellés (même puce) : sous pondération ``document``, la valeur par grappe est la
**somme** des différences de ses documents et se nomme ainsi, pas « macro par
grappe » ; la population cible des specs BNL se dit « les pages ; unité de
rééchantillonnage : la grappe (page ALTO source) ».
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path

import pytest
import yaml
from scipy import stats

from cinoc.reports.renderer import default_report_renderer
from tests.adversarial.inference._inference import (
    Doc,
    analyse_de_rangs,
    doc_texte,
    monter,
    vue_texte,
    wilcoxon_exact,
)

pytestmark = pytest.mark.tranche("I")

PAIRE = ("A", "B")
LONGUEUR = 64  # e/64 exact en binaire
RACINE = Path(__file__).resolve().parents[3]
CAMPAGNE = RACINE / "campaigns" / "2026-11-26-reference"

#: Dix différences non nulles (ex æquo, des deux signes), en erreurs sur 64.
DIX_NON_NULLES = [1, -1, 2, 1, 3, -2, 1, 2, -3, 4]


def _docs(differences: list[int]) -> list[Doc]:
    """Un document de 64 caractères par différence : B fait 4 erreurs, A en fait
    4 + d ; les zéros sont des pages où A et B font la même chose."""
    return [doc_texte(i, LONGUEUR, A=4 + d, B=4) for i, d in enumerate(differences)]


def _avec_zeros(zeros: int) -> list[int]:
    """Les dix non-nulles, les zéros intercalés (un après chaque non-nulle puis en
    queue) : la place des zéros ne change pas la loi."""
    sortie: list[int] = []
    restants = zeros
    for d in DIX_NON_NULLES:
        sortie.append(d)
        if restants:
            sortie.append(0)
            restants -= 1
    return sortie + [0] * restants


def _oracle(differences: list[int]) -> float:
    p = wilcoxon_exact([Fraction(d, LONGUEUR) for d in differences])
    assert p is not None
    return p


def _rangs(tmp_path: Path, differences: list[int]) -> tuple[object, float]:
    debut = time.perf_counter()
    resultat = monter(tmp_path, _docs(differences), PAIRE).executer(
        vue_texte("cer"), analyses=None
    )
    return resultat, time.perf_counter() - debut


# --------------------------------------------------------------------------
# La p ne change pas ; les effectifs sont publiés
# --------------------------------------------------------------------------


@pytest.mark.parametrize("zeros", [0, 4, 8])
def test_wilcoxon__p_egale_l_oracle_exact_avec_des_zeros_et_effectifs_publies(
    tmp_path: Path, zeros: int
) -> None:
    """§ 2.1 d : écarter les zéros avant la permutation ne change pas la p. Dix
    non-nulles + ``zeros`` zéros : p = l'énumération exacte sur les seules dix
    différences (oracle sur ``Fraction``), |D^M_AB| = 10 + zéros et ``n_nonzero`` = 10
    publiés, énumération (``n_draws`` absent)."""
    differences = _avec_zeros(zeros)
    resultat, _ = _rangs(tmp_path, differences)
    rangs = analyse_de_rangs(resultat, "v", "cer", PAIRE)  # type: ignore[arg-type]
    assert rangs.p() == pytest.approx(_oracle(differences), abs=1e-12)
    assert (rangs.n_documents(), rangs.n_nonzero(), rangs.n_draws()) == (
        10 + zeros,
        10,
        None,
    )


def test_wilcoxon__scipy_ne_recoit_que_les_differences_non_nulles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§ 2.1 d : les zéros sont **retirés avant** l'appel à ``scipy.stats.wilcoxon`` :
    l'échantillon qu'il reçoit n'a que les dix différences non nulles (donc
    ``PermutationMethod`` énumère 2^10 vecteurs, non 2^18). Espion sur l'appel (il
    délègue : 8 zéros coûtent 1,6 s avant correction)."""
    tailles: list[int] = []
    reel = stats.wilcoxon

    def espion(x: object, *args: object, **kwargs: object) -> object:
        tailles.append(len(x))  # type: ignore[arg-type]
        return reel(x, *args, **kwargs)

    monkeypatch.setattr(stats, "wilcoxon", espion)
    resultat, _ = _rangs(tmp_path, _avec_zeros(8))
    assert tailles, "précondition : le Wilcoxon appelle scipy.stats.wilcoxon"
    assert max(tailles) == 10, f"échantillons passés à scipy : {tailles}"
    rangs = analyse_de_rangs(resultat, "v", "cer", PAIRE)  # type: ignore[arg-type]
    assert rangs.n_nonzero() == 10


# --------------------------------------------------------------------------
# Le coût est borné par les non-nulles
# --------------------------------------------------------------------------


def test_wilcoxon__cout_independant_du_nombre_de_zeros(tmp_path: Path) -> None:
    """§ 2.1 d : « coût borné par le nombre de non-nulles, quel que soit le nombre de
    zéros ». Le même run à dix non-nulles, avec 0 puis 8 zéros : le second ne coûte
    pas plus de deux fois le premier (+ 0,4 s de marge) ; avant correction il
    énumère 2^18 vecteurs (1,6 s, 0,7 Go, contre ~0,1 s). Mesure relative, sans
    seuil absolu."""
    _, base = _rangs(tmp_path / "a", _avec_zeros(0))
    _, avec = _rangs(tmp_path / "b", _avec_zeros(8))
    assert avec <= 2 * base + 0.4, f"{avec:.2f} s avec 8 zéros contre {base:.2f} s sans"


#: Exécute un run complet (mode rapide, sans hypothèse) de ``differences`` (en
#: erreurs sur 64) dans un processus séparé, et en rend la durée et les analyses de
#: rangs en JSON.
_SCRIPT = """
import json, sys, tempfile, time
from pathlib import Path
from tests.adversarial.inference._inference import doc_texte, monter, vue_texte
differences = json.loads(sys.argv[1])
docs = [doc_texte(i, 64, A=4 + d, B=4) for i, d in enumerate(differences)]
debut = time.perf_counter()
resultat = monter(Path(tempfile.mkdtemp()) / "b", docs, ["A", "B"]).executer(
    vue_texte("cer"), analyses=None
)
rangs = [
    (r.test, r.n_documents, r.n_nonzero, r.n_draws, r.p)
    for a in resultat.analyses if a.payload.kind == "rank_analyses"
    for r in a.payload.rows
]
print(json.dumps({"secondes": time.perf_counter() - debut, "rangs": rangs}))
"""


def _limite_memoire() -> None:  # pragma: no cover - exécuté dans le sous-processus
    """6 Go d'espace d'adressage pour le sous-processus (Linux ; macOS refuse
    `RLIMIT_AS`, le délai de 120 s y suffit) : un cas qui
    énumère 2^30 vecteurs échoue par ``MemoryError`` dans **lui**, jamais dans le
    worker de pytest."""
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (6 * 2**30, 6 * 2**30))


def _run_isole(differences: list[int]) -> dict[str, object]:
    try:
        sortie = subprocess.run(
            [sys.executable, "-c", _SCRIPT, json.dumps(differences)],
            cwd=RACINE,
            env={**os.environ, "PYTHONPATH": str(RACINE)},
            capture_output=True,
            text=True,
            timeout=120,
            preexec_fn=_limite_memoire if sys.platform.startswith("linux") else None,
            check=False,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("run complet : plus de 120 s (énumération de 2^n_total ?)")
    if sortie.returncode != 0:
        pytest.fail(
            "run complet échoué (MemoryError ?) : " + sortie.stderr.strip()[-400:]
        )
    return json.loads(sortie.stdout.strip().splitlines()[-1])  # type: ignore[no-any-return]


def _differences_creuses(pages: int, differences: dict[int, int]) -> list[int]:
    return [differences.get(i, 0) for i in range(pages)]


@pytest.mark.parametrize(
    ("pages", "differences"),
    [
        pytest.param(
            30, {0: 3, 5: 1, 10: 2, 15: 3, 20: 1, 25: 2}, id="30-pages-6-differences"
        ),
        pytest.param(
            37,
            {3: -2, 9: -1, 17: 3, 25: -4, 31: -1},
            id="37-pages-bnl-like-5-differences",
        ),
    ],
)
def test_run_complet__pages_quasi_identiques_en_quelques_secondes(
    pages: int, differences: dict[int, int]
) -> None:
    """§ 2.1 d, ``s20c_bnl_like``, ``s20d_run_complet`` : deux chaînes identiques sauf
    sur 5 ou 6 pages sur 30-37 (une correction qui ne touche que quelques pages) ;
    l'analyse de rangs, toujours calculée, doit énumérer 2^5 ou 2^6 signes, non 2^30.
    Run complet dans un sous-processus (6 Go, 120 s) : il se termine en moins de
    20 s, publie |D^M_AB| = pages et ``n_nonzero`` = le nombre de différences, et la
    p de l'oracle exact."""
    liste = _differences_creuses(pages, differences)
    mesure = _run_isole(liste)
    assert mesure["secondes"] < 20, mesure  # type: ignore[operator]
    (ligne,) = mesure["rangs"]  # type: ignore[misc]
    test, n_documents, n_nonzero, n_draws, p = ligne
    assert (test, n_documents, n_nonzero, n_draws) == (
        "wilcoxon",
        pages,
        len(differences),
        None,
    )
    assert p == pytest.approx(_oracle(liste), abs=1e-12)


# --------------------------------------------------------------------------
# Libellés
# --------------------------------------------------------------------------


def _trois_pipelines_en_six_grappes() -> list[Doc]:
    import random

    rng = random.Random(4)
    return [
        Doc(
            id=f"d{i:02d}",
            n=LONGUEUR,
            err={k: rng.randint(2, 12) for k in ("A", "B", "C")},
            cluster=f"g{i // 2}",
        )
        for i in range(12)
    ]


def _rapport(tmp_path: Path, ponderation: str, lang: str) -> str:
    resultat = monter(
        tmp_path, _trois_pipelines_en_six_grappes(), ("A", "B", "C")
    ).executer(vue_texte("cer"), ponderation=ponderation, analyses="toutes")
    return default_report_renderer().render(resultat, lang=lang)


@pytest.mark.parametrize(
    ("lang", "ancien", "nouveau"),
    [
        ("fr", "macro par grappe (unité du test)", r"somme[^<]{0,60}\(unité du test\)"),
        ("en", "per-cluster macro (test unit)", r"sum[^<]{0,60}\(test unit\)"),
    ],
)
def test_libelle__ponderation_document_la_valeur_par_grappe_est_une_somme(
    tmp_path: Path, lang: str, ancien: str, nouveau: str
) -> None:
    """§ 2.1 d : sous la pondération ``document``, la valeur par grappe écrite à côté
    de l'analyse de rangs est la **somme** des différences de ses documents et se
    nomme ainsi : ni « macro par grappe (unité du test) » (FR) ni « per-cluster
    macro (test unit) » (EN). Sous la pondération ``cluster``, le nom d'origine est
    conservé (garde)."""
    document = _rapport(tmp_path / "d", "document", lang)
    assert ancien not in document, f"« {ancien} » sous la pondération document"
    assert re.search(nouveau, document, re.IGNORECASE), (
        f"aucune « somme par grappe » (motif {nouveau!r}) dans le rapport"
    )
    par_grappe = _rapport(tmp_path / "c", "cluster", lang)
    assert ancien in par_grappe


@pytest.mark.parametrize(
    "nom", ["bnl", "bnl-local", "bnl-local-saknussemm", "bnl-sans-cle"]
)
def test_spec_bnl__population_cible_dit_l_unite_de_reechantillonnage(nom: str) -> None:
    """§ 2.1 d : la population cible des specs BNL se dit « les pages ; unité de
    rééchantillonnage : la grappe (page ALTO source) »."""
    corpus = yaml.safe_load((CAMPAGNE / f"{nom}.yaml").read_text(encoding="utf-8"))[
        "corpus"
    ]
    population = " ".join(str(corpus.get("target_population", "")).split()).lower()
    assert population.startswith("les pages"), population
    assert "unité de rééchantillonnage : la grappe" in population, population
    assert "page alto source" in population, population
