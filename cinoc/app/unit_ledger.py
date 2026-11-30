"""Le ledger d'**une unité** de run (couche 6, K3/K4) : la clé de chaque étape, ce
qu'on en relit selon le mode, et ce qu'on en rend durable.

Il applique à un :class:`~cinoc.app.resume.ResumeStore` la règle des deux temps
(P10, N4) décrite dans ``app.resume`` : la clé (``lookup_key``) avant l'exécution,
puis la validation de la définition calculée et de l'environnement du record trouvé.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from pathlib import Path

from cinoc.app.resume import ResumeStore, RunMode
from cinoc.domain.artifacts import Artifact, compute_content_hash
from cinoc.domain.documents import DocumentRef
from cinoc.domain.errors import CinocError
from cinoc.domain.pipeline import PipelineStep
from cinoc.pipeline.environment import IdentityProbe
from cinoc.pipeline.fingerprint import ComputedDefinition, StepDefinition, lookup_key
from cinoc.pipeline.protocols import Module
from cinoc.pipeline.types import StepRecord

logger = logging.getLogger(__name__)

#: Haché d'un fichier d'entrée déclaré qui n'existe pas (ou n'est pas un fichier).
ABSENT = "absent"
#: Haché d'un fichier d'entrée qui existe mais ne se lit pas.
UNREADABLE = "illisible"

#: Issues d'un record qu'un ``resume`` relit (les autres sont retentées).
_REREAD = frozenset({"ok", "truncated"})


class RecordMissing(CinocError):
    """``rescore`` : le record d'une étape manque au cache (jamais produit, blob
    disparu, fichier d'entrée changé, définition ou répétition différente)."""

    def __init__(self, unit: str, step_id: str) -> None:
        super().__init__(f"{unit} : étape {step_id!r}")
        self.unit = unit
        self.step_id = step_id


def _file_digest(path: Path, digests: dict[Path, str]) -> str:
    """Haché du contenu de ``path`` (mémoïsé pour le run), ou un marqueur."""
    if path not in digests:
        if not path.is_file():
            digests[path] = ABSENT
        else:
            try:
                digests[path] = compute_content_hash(path.read_bytes())
            except OSError:
                digests[path] = UNREADABLE
    return digests[path]


class UnitLedger:
    """Le ledger d'**une unité** (pipeline × document) : la clé de chaque étape,
    ce qu'on en relit selon le mode, et ce qu'on en rend durable.

    Implémente ``pipeline.StepLedger`` (couche 4). ``reread`` garde les étapes que
    **ce** run a relues plutôt qu'exécutées : le ``RunResult`` le publie, étape par
    étape, à côté de leur ``produced_in``. ``digests`` mémoïse les hachés de
    fichiers le temps d'un run (un sidecar commun au corpus n'est lu qu'une fois) ;
    ``computed`` est la partie calculée de la définition de chaque module, lue au
    début du run — ce que ``resume`` compare à celle du record trouvé.
    """

    def __init__(
        self,
        *,
        store: ResumeStore | None,
        mode: RunMode,
        unit: str,
        pipeline_name: str,
        document: DocumentRef,
        modules: Mapping[str, Module],
        repetition_id: int,
        digests: dict[Path, str],
        computed: Mapping[str, ComputedDefinition] | None = None,
        probe: IdentityProbe | None = None,
    ) -> None:
        self._store = store
        self._mode = mode
        self._unit = unit
        self._pipeline_name = pipeline_name
        self._document = document
        self._modules = modules
        self._repetition_id = repetition_id
        self._digests = digests
        self._computed = computed or {}
        self._probe = probe
        self.reread: set[str] = set()

    def key(
        self,
        step: PipelineStep,
        definition: StepDefinition,
        consumed: Sequence[Artifact],
    ) -> str:
        return lookup_key(
            definition,
            pipeline_name=self._pipeline_name,
            document_id=self._document.id,
            consumed=[(a.type.value, self._content_hash(a)) for a in consumed],
            unit_inputs=self._unit_inputs(step),
            repetition_id=self._repetition_id,
        )

    def reads(self, step: PipelineStep) -> tuple[str, ...]:
        """Les SHA-256 des octets que le module de ``step`` **lit** pour ce
        document : ceux de son hook ``files_read`` s'il en a un (un module qui sonde
        plusieurs emplacements dit lequel il lit), sinon de ``unit_inputs`` (tout
        ce qu'il déclare est lu). Un fichier seulement sondé n'en fait pas partie."""
        module = self._modules.get(step.adapter_name)
        hook = getattr(module, "files_read", None)
        if not callable(hook):
            hook = getattr(module, "unit_inputs", None)
        if not callable(hook):
            return ()
        digests = {_file_digest(Path(p), self._digests) for p in hook(self._document)}
        return tuple(sorted(digests - {ABSENT, UNREADABLE}))

    def reuse(self, key: str, step: PipelineStep) -> StepRecord | None:
        if self._mode == "fresh" or self._store is None:
            return None
        record = self._store.lookup(key)
        if record is not None and record.step_id != step.id:
            record = None
        if self._mode == "rescore":
            if record is None:
                raise RecordMissing(self._unit, step.id)
        elif record is None or record.outcome not in _REREAD:
            return None
        elif not self._valid(record, step):
            return None
        self.reread.add(step.id)
        return record

    def _valid(self, record: StepRecord, step: PipelineStep) -> bool:
        """Deuxième temps : le record trouvé se réutilise-t-il ? Sinon l'étape est
        réexécutée et son record **remplacé** (même clé), dans le cache seulement."""
        if self._store is None or self._probe is None:
            return True
        current = self._computed.get(step.adapter_name, ComputedDefinition())
        reasons = self._store.refusals(record, current, self._probe)
        if reasons:
            logger.info(
                "[resume] %s · étape %r : record refusé (%s) ; ré-exécutée.",
                self._unit,
                step.id,
                "; ".join(reasons[:3]),
            )
        return not reasons

    def commit(self, record: StepRecord) -> None:
        if self._store is not None and self._mode != "rescore":
            self._store.commit(record)

    def _content_hash(self, artifact: Artifact) -> str:
        """L'empreinte d'un artefact consommé : celle du blob que son étape a
        archivé — l'exécuteur a **vérifié** qu'elle est celle des octets du fichier
        (``ArtifactIntegrityError`` sinon) ; pour l'image d'une unité, celle que le
        corpus **déclare** (``DocumentRef.image_sha256``) : la clé ne relit jamais
        l'image. Sans empreinte du tout, le fichier est haché."""
        if artifact.content_hash is not None:
            return artifact.content_hash
        if artifact.uri is None:
            return ""
        return _file_digest(Path(artifact.uri), self._digests)

    def _unit_inputs(self, step: PipelineStep) -> list[tuple[str, str]]:
        """Les fichiers que le module de ``step`` déclare lire pour ce document
        (hook **facultatif** ``unit_inputs(document)``) : ``(nom, haché)``."""
        probe = getattr(self._modules.get(step.adapter_name), "unit_inputs", None)
        if not callable(probe):
            return []
        return [
            (path.name, _file_digest(path, self._digests))
            for path in (Path(p) for p in probe(self._document))
        ]


__all__ = ["ABSENT", "UNREADABLE", "RecordMissing", "UnitLedger"]
