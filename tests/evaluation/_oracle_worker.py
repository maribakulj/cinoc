"""Le côté **oracle** de dinglehopper, exécuté dans son venv d'oracles (K4).

Lancé ``python -I _oracle_worker.py`` par ``_oracle_env.call`` avec le Python du venv
d'oracles (``CINOC_ORACLE_PYTHON``) : ce venv porte dinglehopper et OCR-D (donc
``ocrd-fork-bagit``, qui fournit le module ``bagit`` que Cinoc fournit aussi) ; Cinoc
n'y est **pas** installé et ce fichier n'importe rien de lui. Une requête JSON sur
l'entrée standard, une réponse JSON sur la sortie. Rien n'est calculé ici que
dinglehopper ne calcule : ce sont les fonctions des tests d'oracle d'avant, déplacées.
"""

from __future__ import annotations

import json
import sys
from importlib import metadata


def _scores(gt: str, ocr: str) -> dict[str, float]:
    from dinglehopper.character_error_rate import character_error_rate
    from dinglehopper.ocr_files import plain_extract
    from dinglehopper.word_error_rate import word_error_rate

    reference = plain_extract(gt, encoding="utf-8")
    compared = plain_extract(ocr, encoding="utf-8")
    return {
        "cer": float(character_error_rate(reference, compared)),
        "wer": float(word_error_rate(reference, compared)),
    }


def _side(lines: list[str]) -> dict[str, object]:
    """Ce que dinglehopper fait d'un texte : ``normalize_sbb`` ligne par ligne, puis
    ses graphèmes (``uniseg``) et ses mots (UAX #29). Les **distances** se calculent
    côté Cinoc : le pont n'a que ses morceaux de texte à rendre."""
    from dinglehopper.extracted_text import normalize_sbb
    from dinglehopper.word_error_rate import words_normalized
    from uniseg.graphemecluster import grapheme_clusters

    text = "\n".join(normalize_sbb(line.strip()) for line in lines)
    return {
        "text": text,
        "graphemes": list(grapheme_clusters(text)),
        "words": list(words_normalized(text)),
    }


def main() -> None:
    request = json.load(sys.stdin)
    op = request["op"]
    if op == "versions":
        answer: object = {
            "dinglehopper": metadata.version("dinglehopper"),
            "uniseg": metadata.version("uniseg"),
        }
    elif op == "import":
        __import__(request["module"])
        answer = True
    elif op == "scores":
        answer = _scores(request["gt"], request["ocr"])
    elif op == "pairs":
        answer = [
            {
                "scores": _scores(p["gt"], p["ocr"]),
                "reference": _side(p["reference_lines"]),
                "hypothesis": _side(p["hypothesis_lines"]),
            }
            for p in request["pairs"]
        ]
    else:
        raise SystemExit(f"opération inconnue : {op!r}")
    json.dump(answer, sys.stdout)


if __name__ == "__main__":
    main()
