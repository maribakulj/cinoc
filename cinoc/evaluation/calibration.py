"""Calibration des confidences moteur : ECE / MCE + bins (couche 3).

Un moteur **calibré** a raison à hauteur de ce qu'il annonce : parmi les mots
déclarés à 0,9 de confiance, ~90 % sont corrects. ECE (Expected Calibration
Error) = Σ (n_b/N)·|acc_b − conf_b| sur des bins de confiance ; MCE = l'écart
maximal. Référence : Guo et al. 2017 (*On Calibration of Modern Neural
Networks*) — formules publiées, vérifiables à la main.

**Bins** : dix bins de largeur 0,1, le bin *b* = [b/10 ; (b+1)/10[, le dernier
**fermé** [0,9 ; 1,0]. Les **bornes** sont les binary64 les plus proches de
k/10 — les littéraux ``0.1`` … ``0.9`` — et la confiance leur est comparée
**exactement** (D14) : une confiance de 0,3 (le binaire ``0.3``) tombe dans
[0,3 ; 0,4[, ``0.8999999999999999`` dans [0,8 ; 0,9[, une de 1,0 dans le dernier.
Ni ``int(c·10)`` en flottant (il arrondit ``0.8999999999999999`` à la classe du
dessus), ni une borne rationnelle 3/10 (elle chasserait le ``0.3`` déclaré dans
la classe du dessous). Un bin vide n'entre ni dans l'ECE ni dans le MCE.

**Arithmétique exacte (M6, R1).** Chaque bin porte sa statistique suffisante :
``count`` et ``correct`` entiers, ``confidence_sum`` en ``Fraction`` (la somme
exacte des confiances). **Entrée** : une confiance est lue comme la valeur
exacte de son binaire IEEE 754, ``Fraction(c)`` — jamais un arrondi décimal à
k chiffres, convention de plus qui confondrait deux jetons distincts ; c'est
le flottant que le moteur a écrit et que le JSON a relu. **Sortie** : ECE =
(1/N)·Σ_b |correct_b − Σconf_b| et MCE = max_b |correct_b − Σconf_b| / n_b sont
calculés sur ces valeurs exactes, puis convertis **une** fois, au plus proche
(``float(Fraction)``, arrondi correct) ; de même la confiance moyenne et
l'exactitude d'un bin. Coût mesuré (D-313) : 0,37 s pour 200 000 jetons
(0,05 s en flottants), 1,9 ko de payload ; l'histogramme
est le même — et l'ECE identique bit à bit — quel que soit l'ordre des jetons
ou des documents. (Une moyenne flottante par bin, pondérée en flottants, rend
0,36666666666666664 là où la valeur exacte s'arrondit à 0,3666666666666667.)

« Correct » (O3) = chacun des mots du jeton est **aligné en égalité** sur la
référence du document par l'alignement canonique de M1 au niveau du mot (les mots
des jetons, dans l'ordre des jetons, contre ceux de la VT). Le proxy précédent —
la présence du mot dans le multi-ensemble de la VT — jugeait « juste » un mot
déplacé ou répété hors de sa place, et la confiance du moteur semblait mieux
calibrée qu'elle ne l'est. **Mot et référence sont préparés comme au scoring**
(``prepare_text`` de la vue) : sous le profil par défaut, un « é » décomposé du
moteur et le « é » composé de la GT sont le même mot, comme pour le CER (D-285).
Un jeton que la vue efface entièrement (``char_exclude``) n'est pas jugé.

**Quelle étape.** Les confiances sont celles de l'**étape que la vue note**
(``target_step``, sinon la plus aval qui produit un type candidat) : sous une
chaîne OCR → LLM, la vue note le texte corrigé, et l'ECE de l'OCR amont n'en
dit rien — il s'affichait pourtant sous le nom du pipeline corrigé (pilote BNL,
D-281 D9). Une étape notée sans sidecar ``CONFIDENCES`` ne donne pas de ligne ;
nommer l'étape OCR en ``target_step`` rend sa calibration.

Consomme le sidecar ``CONFIDENCES`` (``ConfidenceToken``) produit par les
moteurs qui s'auto-estiment (tesseract) ; aucun jeton sur le run → pas
d'analyse (``None``), jamais un score fabriqué.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Mapping
from fractions import Fraction
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.confidence import ConfidenceToken
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.evaluation import EvaluationView
from cinoc.evaluation._alignment import canonical_equal
from cinoc.evaluation.analysis import (
    Analysis,
    CalibrationBin,
    CalibrationPayload,
    PipelineCalibration,
)
from cinoc.evaluation.representations import prepare_text
from cinoc.formats.text import read_plaintext

#: Nombre de bins de fiabilité (convention usuelle).
N_BINS = 10

_TOKENS = TypeAdapter(list[ConfidenceToken])

#: { pipeline: { document_id: (étape notée, ses sorties) } } — ce que la vue
#: note de chaque unité, que le runner déduit de ``by_step``.
_Scored = Mapping[str, Mapping[str, tuple[str, Mapping[ArtifactType, Artifact]]]]


def load_confidence_tokens(artifact: Artifact) -> list[ConfidenceToken]:
    """Sidecar JSON → jetons ; illisible/invalide → ``[]`` (best-effort amont)."""
    if artifact.uri is None:
        return []
    try:
        return _TOKENS.validate_json(Path(artifact.uri).read_bytes())
    except (OSError, ValueError, ValidationError):
        return []


def calibration_from_pairs(
    pairs: list[tuple[float, bool]], n_bins: int = N_BINS
) -> tuple[float, float, tuple[CalibrationBin, ...]]:
    """``(ece, mce, bins)`` depuis des paires (confiance, correct), en
    arithmétique exacte (une conversion flottante par valeur publiée)."""
    counts = [0] * n_bins
    corrects = [0] * n_bins
    sums = [Fraction(0)] * n_bins
    #: Bornes intérieures : ``float(k / n_bins)``, comparées exactement (D14).
    bounds = [k / n_bins for k in range(1, n_bins)]
    for confidence, correct in pairs:
        index = min(bisect_right(bounds, confidence), n_bins - 1)
        counts[index] += 1
        corrects[index] += int(correct)
        sums[index] += Fraction(confidence)
    occupied = [index for index in range(n_bins) if counts[index]]
    gaps = {index: abs(corrects[index] - sums[index]) for index in occupied}
    ece = sum(gaps.values(), Fraction(0)) / len(pairs)
    mce = max((gaps[index] / counts[index] for index in occupied), default=Fraction(0))
    bins = tuple(
        CalibrationBin(
            lower=index / n_bins,
            upper=(index + 1) / n_bins,
            mean_confidence=float(sums[index] / counts[index]),
            accuracy=corrects[index] / counts[index],
            count=counts[index],
            correct=corrects[index],
            confidence_sum=sums[index],
        )
        for index in occupied
    )
    return float(ece), float(mce), bins


def _reference_words(
    document_id: str, corpus: CorpusSpec, view: EvaluationView
) -> list[str] | None:
    """Les mots de la GT ``RAW_TEXT`` préparée par la vue, dans l'ordre."""
    for document in corpus.documents:
        if document.id != document_id:
            continue
        for truth in document.ground_truths:
            if truth.type is ArtifactType.RAW_TEXT and truth.uri:
                try:
                    text = read_plaintext(Path(truth.uri).read_bytes())
                except (OSError, ValueError):
                    return None
                return prepare_text(text, view).split()
    return None


def calibration_analysis(
    view: EvaluationView,
    corpus: CorpusSpec,
    scored: _Scored,
) -> Analysis | None:
    """``Analysis`` calibration de la vue ; ``None`` sans jeton de confiance.

    Une ligne par (pipeline, étape notée) qui porte des confiances.
    """
    pairs_by_row: dict[tuple[str, str], list[tuple[float, bool]]] = {}
    for pipeline in sorted(scored):
        for document_id, (step, outputs) in sorted(scored[pipeline].items()):
            sidecar = outputs.get(ArtifactType.CONFIDENCES)
            if sidecar is None:
                continue
            tokens = load_confidence_tokens(sidecar)
            if not tokens:
                continue
            reference = _reference_words(document_id, corpus, view)
            if reference is None:
                continue
            # Les mots préparés des jetons, dans l'ordre des jetons, alignés à ceux
            # de la VT par l'alignement canonique de M1 au mot (O3) : un jeton est
            # juste si chacun de ses mots est aligné **en égalité** — un mot
            # déplacé ou répété hors de sa place n'est pas juste.
            judged = [
                (token.confidence, prepare_text(token.text, view).split())
                for token in tokens
            ]
            spoken = [word for _, words in judged for word in words]
            aligned = canonical_equal(reference, spoken)
            pairs = pairs_by_row.setdefault((pipeline, step), [])
            rank = 0
            for confidence, words in judged:
                if not words:
                    continue
                span = range(rank, rank + len(words))
                rank += len(words)
                pairs.append((confidence, all(k in aligned for k in span)))
    rows: list[PipelineCalibration] = []
    for (pipeline, step), pairs in sorted(pairs_by_row.items()):
        if not pairs:
            continue
        ece, mce, bins = calibration_from_pairs(pairs)
        rows.append(
            PipelineCalibration(
                pipeline=pipeline,
                step=step,
                n_tokens=len(pairs),
                ece=ece,
                mce=mce,
                bins=bins,
            )
        )
    if not rows:
        return None
    payload = CalibrationPayload(n_bins=N_BINS, pipelines=tuple(rows))
    return Analysis(scope="corpus", view=view.name, payload=payload)


__all__ = [
    "N_BINS",
    "calibration_analysis",
    "calibration_from_pairs",
    "load_confidence_tokens",
]
