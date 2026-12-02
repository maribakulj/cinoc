"""Ce qu'une re-notation depuis une archive refuse et republie (couche 6, K4).

Séparée de :mod:`cinoc.app.archive` (budget). ``rescore`` ne remplace que les
**vues** : la spec qu'on lui donne ne peut pas déclarer une vérité terrain que
l'archive n'a pas (:func:`refuse_undeclared`), et le résultat cite les références de
vérité terrain **déclarées** du run, comme les images (:func:`with_declared_truths`).
"""

from __future__ import annotations

from pathlib import Path

from cinoc.app.archive_check import ArchiveError
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.result import RunResult


def refuse_undeclared(path: Path, archived: RunSpec, spec: RunSpec) -> None:
    """Refuse (``ArchiveError``, nommé) un document, ou une vérité terrain d'un type,
    que ``spec`` déclare et que ``archived`` n'a pas : jamais noté
    ``no_ground_truth`` en silence."""
    known = {document.id: document for document in archived.corpus.documents}
    for document in spec.corpus.documents:
        found = known.get(document.id)
        if found is None:
            raise ArchiveError(
                f"{path} : la spec déclare le document {document.id!r}, que "
                "l'archive n'a pas (la spec ne remplace que les vues)."
            )
        for truth in document.ground_truths:
            if found.gt_for(truth.type) is None:
                raise ArchiveError(
                    f"{path} : la spec déclare une vérité terrain "
                    f"{truth.type.value!r} pour le document {document.id!r}, que "
                    "l'archive n'a pas (la spec ne remplace que les vues)."
                )


def with_declared_truths(result: RunResult, archived: RunResult) -> RunResult:
    """``result`` dont le manifeste cite la **référence déclarée** de chaque vérité
    terrain, celle que le run ``archived`` a publiée, et non le chemin du sac (ou son
    empreinte) par lequel la re-notation l'a lue. L'identité du corpus ne lit que des
    empreintes : elle ne change pas."""
    published = archived.manifest.corpus
    corpus = result.manifest.corpus
    if published is None or corpus is None:
        return result
    documents = []
    for document in corpus.documents:
        declared = published.doc_by_id(document.id)
        truths = tuple(
            truth.model_copy(update={"uri": known.uri})
            if declared is not None
            and (known := declared.gt_for(truth.type)) is not None
            else truth
            for truth in document.ground_truths
        )
        documents.append(document.model_copy(update={"ground_truths": truths}))
    manifest = result.manifest.model_copy(
        update={"corpus": corpus.model_copy(update={"documents": tuple(documents)})}
    )
    return result.model_copy(update={"manifest": manifest})


__all__ = ["refuse_undeclared", "with_declared_truths"]
