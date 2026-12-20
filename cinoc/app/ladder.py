"""L'échelle de taux : une vue par échelon (couche 6, D-451).

Un taux d'erreur dépend des conventions qu'on replie avant de compter. Une vue
peut déclarer ``ladder:``, une liste ordonnée d'identifiants de
``conventions.yaml`` ; chaque **échelon** est la vue elle-même avec les
conventions ``1..k`` repliées **en plus** de son profil. Le dernier échelon replie
donc toutes celles de l'échelle, et la suite des taux dit ce que chaque
convention coûte, une à une, avec le rang des chaînes à chaque pas.

Un échelon n'est **pas un concept du moteur** : c'est une ``EvaluationView``
ordinaire, au profil défini en données (``custom_profile`` : les champs du profil
de départ, plus ``conventions``), donc enregistrée par contenu au protocole comme
n'importe quel profil sur mesure. Le moteur la note, classe les chaînes et passe
les tests appariés comme pour toute vue ; seule différence, il ne lui calcule que
ses taux (``cer`` et ``wer_words``, jamais d'analyse). Les échelons sont **générés
ici**, avant le run, par :func:`expand_ladders` — idempotente : une spec déjà
développée (relue d'un manifeste) ne change pas.

Sans ``ladder:``, c'est l'échelle des conventions que le corpus **déclare**
(``transcription.conventions``, K3b) qui s'applique à la première vue texte à
profil ; ``ladder: []`` l'éteint. Le coût est celui des deux métriques par
échelon (un rapport de quelques secondes contre des minutes d'analyses : D-313).
"""

from __future__ import annotations

import hashlib

from cinoc.app.spec_coherence import SpecCoherenceError
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.evaluation import EvaluationView, LadderRung
from cinoc.domain.frozen import frozen_mapping
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.representations import view_profile
from cinoc.formats.text.conventions import ConventionError, load_conventions
from cinoc.formats.text.normalization import NormalizationProfile

#: Les métriques qu'un échelon calcule, dans l'ordre de la vue de départ : le taux
#: de caractère et le taux de mot sans ponctuation (K1). Une vue qui n'en note
#: aucune n'a pas d'échelle.
LADDER_METRICS = ("cer", "wer_words")

_TEXT = frozenset({ArtifactType.RAW_TEXT, ArtifactType.CORRECTED_TEXT})
_MAX_NAME = 128


class LadderError(SpecCoherenceError):
    """Une échelle invalide : convention inconnue ou répétée, vue sans profil ni
    taux, profil qui se contredit, nom d'échelon déjà pris."""


def _eligible(view: EvaluationView) -> str | None:
    """Pourquoi la vue n'a pas d'échelle, ou ``None`` si elle peut en avoir une."""
    if view.rung is not None:
        return "c'est déjà un échelon d'une autre vue"
    if view.normalization_profile is None:
        return (
            "sa comparaison est brute (`normalization_profile: null`) : il n'y a "
            "pas de profil sur lequel replier les conventions"
        )
    if not (view.candidate_types & _TEXT):
        return "elle ne note aucun texte"
    if not set(LADDER_METRICS) & set(view.metric_names):
        return f"elle ne note aucune des métriques {list(LADDER_METRICS)}"
    return None


def _name(base: str, index: int, convention: str) -> str:
    name = f"{base} + {convention} (échelon {index})"
    if len(name) > _MAX_NAME:
        raise LadderError(
            f"vue {base!r} : le nom de l'échelon {index} dépasse {_MAX_NAME} "
            "caractères ; donnez un nom plus court à la vue."
        )
    return name


def _profile_name(profile: str, conventions: tuple[str, ...]) -> str:
    name = "+".join((profile, *conventions))
    if len(name) <= _MAX_NAME:
        return name
    digest = hashlib.sha256(name.encode()).hexdigest()[:8]
    return f"{profile}+{len(conventions)}conventions-{digest}"


def _rungs(view: EvaluationView, ladder: tuple[str, ...]) -> list[EvaluationView]:
    """Les échelons de ``view`` : la vue + les conventions ``1..k``, k = 1..n."""
    reason = _eligible(view)
    if reason is not None:
        raise LadderError(f"vue {view.name!r} : pas d'échelle de taux, {reason}.")
    if len(set(ladder)) != len(ladder):
        repeated = sorted({c for c in ladder if ladder.count(c) > 1})
        raise LadderError(
            f"vue {view.name!r} : convention répétée dans l'échelle : {repeated}."
        )
    known = load_conventions()
    try:
        for convention in ladder:
            known.get(convention)
        base = view_profile(view)
    except (ConventionError, EvaluationError) as exc:
        raise LadderError(f"vue {view.name!r} : échelle : {exc}") from exc
    assert base is not None  # garanti par ``_eligible``
    fields = {
        key: value
        for key, value in base.as_dict().items()
        if key not in ("name", "description")
    }
    metrics = tuple(m for m in view.metric_names if m in LADDER_METRICS)
    rungs: list[EvaluationView] = []
    for index in range(1, len(ladder) + 1):
        folded = ladder[:index]
        name = _profile_name(str(view.normalization_profile), folded)
        definition = {**fields, "conventions": list(folded)}
        try:
            NormalizationProfile.from_declaration(name, definition)
        except (ValueError, ConventionError) as exc:
            raise LadderError(
                f"vue {view.name!r} : échelon {index} ({ladder[index - 1]!r}) : "
                f"{exc}"
            ) from exc
        rungs.append(
            view.model_copy(
                update={
                    "name": _name(view.name, index, ladder[index - 1]),
                    "metric_names": metrics,
                    "normalization_profile": name,
                    "custom_profile": frozen_mapping(definition),
                    "ladder": None,
                    "rung": LadderRung(base=view.name, conventions=folded),
                    "warnings": (),
                }
            )
        )
    return rungs


def _ladders(spec: RunSpec) -> list[tuple[EvaluationView, tuple[str, ...]]]:
    """Les vues qui ont une échelle, avec ses conventions : celle que la vue
    déclare, sinon — pour la **première** vue éligible seulement — celle que le
    corpus déclare."""
    declared = spec.corpus.transcription
    default = () if declared is None else tuple(declared.conventions)
    found: list[tuple[EvaluationView, tuple[str, ...]]] = []
    defaulted = False
    for view in spec.evaluation.views:
        if view.rung is not None:
            continue
        if view.ladder is not None:
            if view.ladder:
                found.append((view, view.ladder))
        elif default and not defaulted and _eligible(view) is None:
            found.append((view, default))
            defaulted = True
    return found


def expand_ladders(spec: RunSpec) -> RunSpec:
    """``spec`` avec, après ses vues, les échelons des échelles qu'elle déclare.

    Idempotente : un échelon déjà présent et identique est laissé, un échelon de
    même nom mais autre définition est refusé (:class:`LadderError`). Rend ``spec``
    elle-même quand il n'y a rien à ajouter.
    """
    views = list(spec.evaluation.views)
    existing = {view.name: view for view in views}
    added = False
    for view, ladder in _ladders(spec):
        for rung in _rungs(view, ladder):
            present = existing.get(rung.name)
            if present is None:
                views.append(rung)
                existing[rung.name] = rung
                added = True
            elif present != rung:
                raise LadderError(
                    f"vue {rung.name!r} : ce nom est déjà pris par une vue "
                    "d'une autre définition ; renommez-la."
                )
    if not added:
        return spec
    return spec.model_copy(
        update={
            "evaluation": spec.evaluation.model_copy(update={"views": tuple(views)})
        }
    )


def check_ladders(spec: RunSpec) -> None:
    """Refuse, au chargement, une échelle invalide (levée de :func:`expand_ladders`)."""
    expand_ladders(spec)


__all__ = [
    "LADDER_METRICS",
    "LadderError",
    "check_ladders",
    "expand_ladders",
]
