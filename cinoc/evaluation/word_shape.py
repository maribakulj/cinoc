"""Deux mots se ressemblent-ils à l'œil ? (couche 3)

Un moteur qui lit des formes confond « u » et « n » : « jour » lu « jonr ». Un moteur
qui écrit ce qu'il juge probable remplace un mot par un autre : « Monseigneur » lu
« Monsieur ». Le compte des éditions ne les distingue pas ; leur **distance de forme**
aide à le faire.

C'est une distance de Levenshtein généralisée (Wagner et Fischer, 1974, pour le calcul ;
Brill et Moore, 2000, pour les confusions de plusieurs lettres) : le coût minimal pour
passer d'un mot à l'autre, où une édition que la forme explique coûte peu.

- la même lettre sous un autre accent ou une autre casse : :data:`SAME_LETTER` ;
- deux lettres ou groupes qui se ressemblent (:data:`_ALIKE`) : :data:`ALIKE` ;
- deux lettres voisines interverties, toute autre lettre fausse, perdue ou ajoutée : 1.

Le résultat se lit comme un nombre de lettres que la forme n'explique pas. Les paires
viennent des confusions de PERO, qui lit ligne à ligne, sur 820 blocs de presse
imprimée (BnL, français et allemand) : vues trois fois ou plus, conventions d'écriture
retirées. Elles sont figées ici : la même paire de mots a la même distance dans tous les
runs. Une autre écriture (manuscrite, grecque) a d'autres confusions, absentes d'ici.

**Une distance ne prouve rien.** « trouva » lu « trouvait » peut être une lettre mal lue
ou un mot réécrit : seule l'image tranche.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import cache

from cinoc.formats.text.normalization import strip_diacritics

#: La même lettre, à l'accent ou à la casse près.
SAME_LETTER = 0.2
#: Deux formes qui se confondent à la lecture.
ALIKE = 0.4
#: Au-delà de ce que deux confusions et une lettre fausse expliquent presque toujours.
FAR = 1.6
#: Part des lettres au-delà de laquelle deux mots n'ont plus rien en commun : un mot
#: perdu et son voisin, que l'alignement des caractères rapproche (« compagnie » et
#: « mais »).
UNRELATED = 0.6
#: En deçà, deux mots courts sont proches par hasard.
MIN_LETTERS = 3

_ALIKE = """
n/u l/t c/e e/o i/t a/e a/u e/s i/l f/t d/l f/s b/h b/d f/k f/l l/r n/r m/n i/r r/t r/x
r/z s/z h/p k/t k/l v/y o/u o/s n/s j/s f/j i/j i/u g/q a/d a/n e/u d/s
S/d B/V K/R N/R B/Z M/W I/S J/S B/P B/W B/L H/S L/T G/S D/O L/S E/S C/S C/E F/J F/H F/S
F/P E/L L/R I/P I/l J/l L/l m/nt s/tz g/tz m/rn n/ri h/li d/cl w/vv
"""

#: Écritures du même texte : elles ne comptent pas.
_SAME_TEXT = str.maketrans(
    {"œ": "oe", "Œ": "OE", "æ": "ae", "Æ": "AE", "ß": "ss", "ẞ": "SS"}
)
_LINE_END_HYPHEN = re.compile(r"(?<=[^\W\d_])[-‐‑⸗=¬]\s+(?=[^\W\d_])")

#: Un mot seul : des lettres, des apostrophes ou des traits d'union entre elles, et la
#: ponctuation qui l'entoure.
_WORD = re.compile(
    r"[^\w\s�]*([^\W\d_]+(?:[-‐‑'’ʼ][^\W\d_]+)*)[^\w\s�]*"
)


@cache
def _alike() -> frozenset[tuple[str, str]]:
    pairs = [tuple(pair.split("/")) for pair in _ALIKE.split()]
    return frozenset((x, y) for a, b in pairs for x, y in ((a, b), (b, a)))


@dataclass(frozen=True)
class WordPair:
    """Ce que la VT écrit et ce qui est lu, au même endroit."""

    #: Les mots entiers, de blanc à blanc.
    truth: str
    read: str
    #: Le mot lu existe-t-il dans la VT du run ? ``None`` : il n'a aucune lettre.
    known: bool | None

    @property
    def distance(self) -> float | None:
        return shape_distance(self.truth, self.read)

    @property
    def replaced(self) -> bool:
        """Un mot est-il lu comme un **autre mot réel**, que sa forme n'explique pas ?
        Un morceau du mot (« sommeil » lu « somme ») est un mot coupé, et un mot qui en
        contient un autre (« sulte » lu « résulte ») un mot complété ; deux mots sans
        rien de commun sont le plus souvent un mot perdu à côté d'un autre. Rien de
        cela n'est compté ici : un mot remplacé par un mot sans aucun rapport échappe
        donc."""
        truth, read = _letters(self.truth), _letters(self.read)
        if truth is None or read is None or not self.known:
            return False
        if min(len(truth), len(read)) < MIN_LETTERS:
            return False
        small, large = sorted((_plain(truth), _plain(read)), key=len)
        distance = _distance(truth, read)
        return small not in large and FAR <= distance <= UNRELATED * len(large)


def whole_words(text: str, start: int, end: int) -> str:
    """``text[start:end]`` étendu, de chaque côté, jusqu'au blanc."""
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    while end < len(text) and not text[end].isspace():
        end += 1
    return text[start:end]


def shape_distance(truth: str, read: str) -> float | None:
    """Les lettres que la forme n'explique pas entre deux mots ; ``None`` si l'un des
    deux côtés n'est pas un mot seul, fait de lettres."""
    a, b = _letters(truth), _letters(read)
    return None if a is None or b is None else _distance(a, b)


def _letters(word: str) -> str | None:
    """Les lettres d'un mot seul, une coupure de fin de ligne recollée ; ``None`` pour
    plusieurs mots, un chiffre, un signe dans le mot (« nid)t »), ou aucune lettre."""
    found = _WORD.fullmatch(_LINE_END_HYPHEN.sub("", word).strip())
    if found is None:
        return None
    text = unicodedata.normalize("NFKC", found[1]).translate(_SAME_TEXT)
    return "".join(c for c in text if c.isalpha())


def _plain(letters: str) -> str:
    return strip_diacritics(letters).casefold()


def _distance(a: str, b: str) -> float:
    rows = [[float(j) for j in range(len(b) + 1)]]
    for i in range(1, len(a) + 1):
        row = [float(i)]
        rows.append(row)
        for j in range(1, len(b) + 1):
            costs = [
                rows[i - 1][j] + 1,
                row[j - 1] + 1,
                rows[i - 1][j - 1] + _cost(a[i - 1], b[j - 1]),
            ]
            if i > 1 and (a[i - 2 : i], b[j - 1]) in _alike():
                costs.append(rows[i - 2][j - 1] + ALIKE)
            if j > 1 and (a[i - 1], b[j - 2 : j]) in _alike():
                costs.append(rows[i - 1][j - 2] + ALIKE)
            if i > 1 and j > 1 and a[i - 2 : i] == b[j - 2 : j][::-1]:
                costs.append(rows[i - 2][j - 2] + 1)
            row.append(min(costs))
    return round(rows[-1][-1], 2)


def _cost(a: str, b: str) -> float:
    if a == b:
        return 0.0
    if _plain(a) == _plain(b):
        return SAME_LETTER
    return ALIKE if (a, b) in _alike() else 1.0


__all__ = ["FAR", "WordPair", "shape_distance", "whole_words"]
