"""Les 17 profils intégrés restent identiques au bit près (D-449).

Le fichier ``tests/fixtures/normalization_profiles_k3a.json`` a été enregistré
**avant** que les tables des profils ne soient construites depuis les
conventions (``conventions.yaml``). Il garde, pour chaque profil intégré :

- ``as_dict()`` en entier : c'est la définition du protocole, donc son empreinte ;
- la sortie de ``normalize`` sur une série de chaînes piégeuses ;
- l'empreinte SHA-256 des sorties sur le texte des pages de ``corpus/37-GT-BNL``.

Une divergence veut dire qu'un chiffre publié a changé : le test échoue, il ne
se met pas à jour en silence. Pour le régénérer (décision explicite, avec
empreinte du protocole et CHANGELOG) : ``python tests/formats/text/
test_profiles_bit_identical.py``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree

from cinoc.formats.text.normalization import NORMALIZATION_PROFILES

_ROOT = Path(__file__).resolve().parents[3]
_FIXTURE = _ROOT / "tests" / "fixtures" / "normalization_profiles_k3a.json"
_CORPUS = _ROOT / "corpus" / "37-GT-BNL"

#: Chaînes piégeuses : chaque forme des tables, leurs voisines proches, les
#: blancs, la casse, les invisibles, les césures de toute nature.
TRICKY = (
    "",
    "ainſi Froiſſart ſt ﬅ ﬁ ﬀ ﬃ",
    "œuvre Œuvre æ Æ Cæsar",
    "l’homme l'homme lʼan ‘x’ `y` ´z",
    "uiure Vne iour Iean jour vu uv UV IJ y Y yeux",
    "ꝑ ꝓ ꝗ & ỹ ß ꝛ veꝛbum Straße STRASSE",
    "haͤuser schoͤn muͤde haͤuser",
    "exem-\nple exem‐\nple exem‑\nple exem–\nple exem¬\nple",
    "exem⸗\nple exem—\nple exem⸗ ple exem­\nple exem-ple",
    "a_b _x_ Zeile_1",
    "tiret ¬ ‐ ‑ - – — ⸗ fin",
    "  plusieurs   espaces\n\nlignes\t\ttab  \r\nWindows\rMac  ",
    "trois ; puis trois; puis « Allons » «Allons» … ... 3° 2e",
    "É é é École ÉCOLE école Ǆ ǅ ǆ",
    "zero​width bom﻿x bidi‎y nbsp x thin x",
    "uv vu uuvv ſſ ſs sſ œœ oeoe ææ",
    "…\n¬\n-\n—\n_\n",
    "Zei—\nle Zei¬\nle Zei-\nle zeile",
    "ﬁn œuvre coœur nœud déjà",
)


def _corpus_pages() -> list[str]:
    pages: list[str] = []
    for path in sorted(_CORPUS.glob("*.xml")):
        root = ElementTree.parse(path).getroot()
        lines = [
            " ".join(s.get("CONTENT", "") for s in el if s.tag.endswith("}String"))
            for el in root.iter()
            if el.tag.endswith("}TextLine")
        ]
        pages.append("\n".join(lines))
    return pages


def snapshot() -> dict[str, object]:
    pages = _corpus_pages()
    out: dict[str, object] = {}
    for name, profile in sorted(NORMALIZATION_PROFILES.items()):
        digest = hashlib.sha256(
            "\x00".join(profile.normalize(p) for p in pages).encode()
        ).hexdigest()
        out[name] = {
            "as_dict": profile.as_dict(),
            "tricky": [profile.normalize(s) for s in TRICKY],
            "corpus_sha256": digest,
            "corpus_pages": len(pages),
        }
    return out


def test_the_seventeen_builtin_profiles_are_bit_identical() -> None:
    recorded = json.loads(_FIXTURE.read_text("utf-8"))
    current = json.loads(json.dumps(snapshot()))
    assert set(current) == set(recorded)
    assert len(current) == 17
    for name in recorded:
        assert current[name]["as_dict"] == recorded[name]["as_dict"], name
        assert current[name]["tricky"] == recorded[name]["tricky"], name
        assert current[name] == recorded[name], name


if __name__ == "__main__":
    _FIXTURE.write_text(
        json.dumps(snapshot(), ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        "utf-8",
    )
