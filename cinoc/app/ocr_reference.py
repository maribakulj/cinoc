"""Une sortie d'OCR **désignée** comme référence de comparaison (couche 6, D-438).

Sans transcription manuelle, on peut encore mesurer l'**écart** de plusieurs chaînes
à l'une d'elles. Ce module fait d'une chaîne déjà exécutée la ``REFERENCE_TEXT``
d'un corpus : il relit ses textes au cache du run (``mode="rescore"``, aucun moteur),
les écrit, et note dans les métadonnées du corpus quelle chaîne les a produits.

Ce n'est **jamais** une vérité terrain. Deux pièges en découlent, vus avant le run :

* noter la chaîne de référence elle-même donne zéro par construction — refusé, comme
  un ALTO lu contre sa propre extraction (D-307) ;
* une chaîne qui **part** d'elle (un correcteur derrière le même OCR) obtient zéro en
  ne corrigeant rien, et s'éloigne à chaque bonne correction — annoncé.

Une chaîne se reconnaît à ses étapes : la brique et ses réglages, le label excepté
(il nomme l'instance, il ne change pas la sortie).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from cinoc.app.analyses_demandees import AUCUNE, appliquer_analyses
from cinoc.app.modules import ModuleRegistry
from cinoc.app.orchestrator import PipelineOutputs, run
from cinoc.app.resume import ResumeStore
from cinoc.app.security import validated_path
from cinoc.app.spec_coherence import SpecCoherenceError
from cinoc.domain.artifacts import ArtifactType, latest_by_type
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import GroundTruthRef
from cinoc.domain.errors import CinocError
from cinoc.domain.pipeline import PipelineSpec
from cinoc.domain.run import RunManifest
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.representations import load_representation

#: Métadonnées du corpus : la chaîne de référence, ses briques (lisibles) et les
#: empreintes de ses étapes (comparées).
REFERENCE_PIPELINE_KEY = "ocr_reference_pipeline"
REFERENCE_BRICKS_KEY = "ocr_reference_bricks"
REFERENCE_CHAIN_KEY = "ocr_reference_chain"


class OcrReferenceError(CinocError):
    """La chaîne nommée ne peut pas servir de référence."""


class OcrReference(BaseModel):
    """Le corpus muni de sa référence, et les documents qui n'en ont pas."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    corpus: CorpusSpec
    without_reference: tuple[str, ...]


def _chain(pipeline: PipelineSpec, spec: RunSpec) -> list[str]:
    """L'empreinte de chaque étape : sa brique et ses réglages, sans le label."""
    prints = []
    for step in pipeline.steps:
        settings = dict(spec.adapter_kwargs.get(step.adapter_name, {}))
        settings.pop("label", None)
        kind = step.adapter_name.split(":", 1)[0]
        payload = json.dumps([kind, settings], sort_keys=True, ensure_ascii=False)
        prints.append(hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16])
    return prints


def designate_reference(
    spec: RunSpec,
    pipeline: str,
    dest: Path,
    *,
    resume_dir: Path,
    registry: ModuleRegistry,
    code_version: str,
    repetition: int = 0,
    paths_root: Path | None = None,
) -> OcrReference:
    """Écrit sous ``dest`` les textes de la chaîne ``pipeline`` du run ``spec``, et
    rend le corpus qui les porte en ``REFERENCE_TEXT``.

    Les vérités terrain du corpus sont gardées (la vue ``texte`` et la vue référence
    se lisent alors côte à côte) ; une référence OCR antérieure est remplacée. Une
    unité qui n'a pas abouti (échec, sortie coupée) ne donne pas de référence : son
    document est nommé, pas complété par un texte vide.
    """
    chosen = next((p for p in spec.pipelines if p.name == pipeline), None)
    if chosen is None:
        raise OcrReferenceError(
            f"le run n'a pas de chaîne {pipeline!r} ; il porte "
            f"{', '.join(p.name for p in spec.pipelines)}."
        )
    texts: dict[str, str] = {}

    def keep(outputs: PipelineOutputs, manifest: RunManifest) -> None:  # noqa: ARG001
        for document, by_step in outputs.get(pipeline, {}).items():
            pool = latest_by_type(by_step)
            final = pool.get(ArtifactType.CORRECTED_TEXT) or pool.get(
                ArtifactType.RAW_TEXT
            )
            if final is not None and final.uri is not None:
                texts[document] = str(load_representation(final.uri, final.type))

    alone = appliquer_analyses(spec, AUCUNE)
    rescored = run(
        alone,
        registry=registry,
        code_version=code_version,
        resume_store=ResumeStore(resume_dir),
        mode="rescore",
        repetition_id=repetition,
        paths_root=paths_root,
        artifact_sink=keep,
    )
    complete = {
        u.document_id
        for u in rescored.usage
        if u.pipeline == pipeline and u.outcome == "ok"
    }
    if not complete & texts.keys():
        raise OcrReferenceError(
            f"la chaîne {pipeline!r} n'a produit aucun texte complet : rien à "
            "prendre pour référence."
        )
    documents, missing = [], []
    for document in spec.corpus.documents:
        truths = tuple(
            t for t in document.ground_truths if t.type != ArtifactType.REFERENCE_TEXT
        )
        if document.id in complete and document.id in texts:
            target = validated_path(f"{document.id}.reference.txt", dest)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(texts[document.id], encoding="utf-8")
            truths += (
                GroundTruthRef(type=ArtifactType.REFERENCE_TEXT, uri=str(target)),
            )
        else:
            missing.append(document.id)
        documents.append(document.model_copy(update={"ground_truths": truths}))
    metadata = {
        **spec.corpus.metadata,
        REFERENCE_PIPELINE_KEY: pipeline,
        REFERENCE_BRICKS_KEY: " → ".join(s.adapter_name for s in chosen.steps),
        REFERENCE_CHAIN_KEY: " ".join(_chain(chosen, spec)),
    }
    corpus = spec.corpus.model_copy(
        update={"documents": tuple(documents), "metadata": metadata}
    )
    return OcrReference(corpus=corpus, without_reference=tuple(missing))


def _reference_chain(spec: RunSpec) -> list[str]:
    """La chaîne de référence, si une vue de ``spec`` s'y compare ; sinon rien."""
    if not any(view.against_ocr_reference for view in spec.evaluation.views):
        return []
    return spec.corpus.metadata.get(REFERENCE_CHAIN_KEY, "").split()


def refuse_reference_as_candidate(spec: RunSpec) -> None:
    """Refuse de noter la chaîne de référence contre elle-même : zéro par
    construction, qui se lirait comme le meilleur résultat du run."""
    reference = _reference_chain(spec)
    for pipeline in spec.pipelines if reference else ():
        if _chain(pipeline, spec) == reference:
            raise SpecCoherenceError(
                f"la chaîne {pipeline.name!r} a produit la référence OCR de ce "
                "corpus : elle serait à zéro d'écart par construction. Retirez-la "
                "du run, ou désignez une autre référence."
            )


def reference_notes(spec: RunSpec) -> tuple[str, ...]:
    """Les chaînes qui **partent** de la référence : le sens de leur écart est
    inversé, et cela se lit avant le run."""
    reference = _reference_chain(spec)
    if not reference:
        return ()
    return tuple(
        f"chaîne {pipeline.name!r} : elle part de la référence OCR "
        f"({spec.corpus.metadata.get(REFERENCE_PIPELINE_KEY, '?')}) — ne rien "
        "changer y donne zéro d'écart, et chaque bonne correction l'en éloigne."
        for pipeline in spec.pipelines
        if _chain(pipeline, spec)[: len(reference)] == reference
        and len(pipeline.steps) > len(reference)
    )


__all__ = [
    "REFERENCE_BRICKS_KEY",
    "REFERENCE_CHAIN_KEY",
    "REFERENCE_PIPELINE_KEY",
    "OcrReference",
    "OcrReferenceError",
    "designate_reference",
    "reference_notes",
    "refuse_reference_as_candidate",
]
