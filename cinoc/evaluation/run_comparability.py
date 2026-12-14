"""Deux runs sont-ils comparables ? (couche 3) — I2, D-425.

Un écart B − A ne dit un écart de pipeline que si le reste est égal. Ce module
confronte ce que les deux manifestes publient et **nomme** chaque différence qui
change le sens d'un Δ, sans rien refuser : la lecture appartient à qui compare.
``cinoc compare`` les écrit en tête du rapport, l'outil MCP ``compare`` les rend
à l'agent — une seule définition.

- ``failure_policy`` : conditionnelle contre opérationnelle, deux qualités
  différentes (N11) ;
- ``corpus`` : l'identité du corpus (empreintes de ses octets) diffère — même
  nom ou non ; ``corpus_unknown`` : un côté ne la publie pas (run antérieur),
  l'égalité des corpus n'est pas établie ;
- ``protocol`` : l'empreinte du protocole (vues, métriques, profils, sources du
  calcul, version Unicode) diffère — les mêmes sorties peuvent donner d'autres
  chiffres ;
- ``view`` : une vue de même nom n'a pas la même définition (profil,
  métriques…) des deux côtés.

La composition des chaînes de même nom (réglages, briques) est dite à part, par
``reports.composition_diff``, qui la lit dans les mêmes manifestes.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from cinoc.evaluation.result import RunResult

IssueKind = Literal["failure_policy", "corpus", "corpus_unknown", "protocol", "view"]


class ComparabilityIssue(BaseModel):
    """Une différence entre deux runs qui change le sens d'un Δ ; ``a`` et ``b``
    disent la valeur de chaque côté (``None`` : non publiée)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: IssueKind
    view: str | None = None
    a: str | None = None
    b: str | None = None


def comparability(run_a: RunResult, run_b: RunResult) -> tuple[ComparabilityIssue, ...]:
    """Ce qui distingue ``run_a`` de ``run_b`` au-delà de leurs pipelines ;
    vide quand rien de ce que publient les manifestes ne diffère."""
    a, b = run_a.manifest, run_b.manifest
    issues: list[ComparabilityIssue] = []
    if a.failure_policy != b.failure_policy:
        issues.append(
            ComparabilityIssue(
                kind="failure_policy", a=a.failure_policy, b=b.failure_policy
            )
        )
    id_a = None if a.corpus_identity is None else str(a.corpus_identity)
    id_b = None if b.corpus_identity is None else str(b.corpus_identity)
    if id_a is None or id_b is None:
        issues.append(ComparabilityIssue(kind="corpus_unknown", a=id_a, b=id_b))
    elif id_a != id_b:
        issues.append(ComparabilityIssue(kind="corpus", a=id_a, b=id_b))
    digest_a, digest_b = _digest(a.protocol), _digest(b.protocol)
    if digest_a != digest_b:
        issues.append(ComparabilityIssue(kind="protocol", a=digest_a, b=digest_b))
    views_b = {view.name: view for view in b.view_specs}
    for view in a.view_specs:
        other = views_b.get(view.name)
        if other is not None and other != view:
            issues.append(ComparabilityIssue(kind="view", view=view.name))
    return tuple(issues)


def _digest(protocol: dict[str, object] | None) -> str | None:
    value = None if protocol is None else protocol.get("digest")
    return value if isinstance(value, str) else None


__all__ = ["ComparabilityIssue", "IssueKind", "comparability"]
