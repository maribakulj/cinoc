"""Identité des modules d'un run et son ``RunManifest`` (couche 6).

Une seule lecture de « ce qui produit les sorties », faite **une fois** au début
du run et servie à trois consommateurs qui doivent dire la même chose :

- l'**exécuteur**, qui en tire l'empreinte de chaque étape (``parameters_hash``
  de la provenance) ;
- le **cache de reprise**, dont la clé de chaque étape dérive de sa définition ;
- le **manifeste**, qui écrit les mêmes réglages et versions.

Ce que le disque dit de la brique (sources, poids, binaires) est la partie
**calculée** de son identité (``ModuleIdentity.computed``) : lue une fois, par
la sonde du run, pour **valider** un record qu'on veut relire — elle n'entre ni dans
la clé ni dans l'empreinte.

Avant, trois lectures divergeaient : la clé hachait la saisie et la version du
paquet, la provenance les seuls ``params`` de l'étape, le manifeste la saisie
complétée des réglages d'inférence et des binaires sondés **à la fin** du run.

Les valeurs **secrètes** n'entrent ni dans l'identité ni au manifeste : le
manifeste voyage (JSON, rapport), et l'empreinte nomme un dossier d'archive.
"""

from __future__ import annotations

import logging
import unicodedata
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Literal

from cinoc.app.modules.params import operational_names, secret_names
from cinoc.app.versioning import dependencies_lock
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.errors import CorpusSpecError
from cinoc.domain.identity import CorpusIdentity
from cinoc.domain.run import ModifiedFile, RunManifest
from cinoc.domain.run_spec import RunSpec
from cinoc.pipeline.environment import IdentityProbe
from cinoc.pipeline.fingerprint import ComputedDefinition, ModuleIdentity
from cinoc.pipeline.params import declared_params
from cinoc.pipeline.protocols import Module
from cinoc.pipeline.types import StepRecord

logger = logging.getLogger(__name__)

#: Réglages qui portent une **valeur secrète** (jeton d'un endpoint privé…). Le
#: module la reçoit pour s'authentifier ; le manifeste, lui, voyage — dans le
#: JSON ``RunResult``, dans la section « composition » du rapport, chez qui on
#: partage le rapport. Il garde donc le **fait** qu'un secret a été fourni,
#: jamais sa valeur. Un seul point de passage : tout ce qui sort d'un run sort
#: du manifeste.
#:
#: Une brique **déclare** ses secrets (``Param.secret``, ``pipeline.params``) ;
#: cette liste de noms reste le filet d'une brique qui ne déclare rien (un
#: module tiers écrit avant la déclaration) : un ``token`` y est masqué même
#: sans qu'on le sache secret.
SECRET_KWARGS = frozenset({"token", "api_key", "key", "secret", "password"})
SECRET_PLACEHOLDER = "<secret>"


def sans_secrets(
    kwargs: Mapping[str, object], declared: frozenset[str] = frozenset()
) -> dict[str, object]:
    """Les kwargs saisis, valeurs secrètes (par nom, ou ``declared``)
    remplacées par ``<secret>``."""
    secrets = SECRET_KWARGS | declared
    return {k: SECRET_PLACEHOLDER if k in secrets else v for k, v in kwargs.items()}


def secret_values(
    adapter_kwargs: Mapping[str, Mapping[str, object]],
    modules: Mapping[str, Module] | None = None,
) -> tuple[str, ...]:
    """Valeurs secrètes du run — à caviarder dans tout message d'échec : celles
    des noms de ``SECRET_KWARGS`` et celles que chaque module déclare secrètes."""
    values: set[str] = set()
    for name, kwargs in adapter_kwargs.items():
        module = (modules or {}).get(name)
        secrets = SECRET_KWARGS | secret_names(
            declared_params(module) if module is not None else None
        )
        values.update(str(v) for k, v in kwargs.items() if k in secrets and str(v))
    # Le plus long d'abord : un secret qui en contient un autre reste masqué.
    return tuple(sorted(values, key=lambda v: (-len(v), v)))


def _hook(module: Module, name: str) -> dict[str, object]:
    """Un hook de provenance **optionnel**, détecté par duck-typing.

    Hors du ``Module`` Protocol : le contrat d'exécution reste unique, et un
    module qui n'a rien à déclarer n'a rien à implémenter. Le hook est
    best-effort côté module (binaire absent → ``{}``).
    """
    probe = getattr(module, name, None)
    return dict(probe()) if callable(probe) else {}


def module_identities(
    spec: RunSpec,
    modules: Mapping[str, Module],
    *,
    probe: IdentityProbe | None = None,
) -> dict[str, ModuleIdentity]:
    """L'identité de chaque module construit pour ``spec``.

    ``settings`` = la saisie (sans secret) complétée de ``effective_settings()``
    — ce que le module applique vraiment : défauts, prompt, modèle demandé,
    endpoint lu dans l'environnement. Les réglages saisis que la brique déclare
    d'**exploitation** (``affects_output=False``) vont à ``operational`` : au
    manifeste, hors de l'empreinte. ``computed`` : ce que ``probe`` lit sur le
    disque (sources, poids, binaires) ; sans sonde — ``rescore``, qui n'exécute
    rien et ne sonde donc pas la machine qui relit — la partie calculée est vide.
    """
    identities: dict[str, ModuleIdentity] = {}
    for name in sorted(modules):
        module = modules[name]
        params = declared_params(module)
        secrets = secret_names(params)
        saisis = sans_secrets(spec.adapter_kwargs.get(name, {}), secrets)
        exploitation = operational_names(params)
        # Masqué **après** la fusion : un module qui renvoie un secret parmi ses
        # réglages effectifs ne le fait pas entrer au manifeste (D-404, F6).
        settings = sans_secrets(
            {
                **{k: v for k, v in saisis.items() if k not in exploitation},
                **_hook(module, "effective_settings"),
            },
            secrets,
        )
        identities[name] = ModuleIdentity(
            version=module.version,
            settings=settings,
            operational={k: v for k, v in saisis.items() if k in exploitation},
            computed=(
                probe.computed_definition(module, settings)
                if probe is not None
                else ComputedDefinition()
            ),
        )
    return identities


def archived_identities(
    spec: RunSpec,
    archived: Mapping[tuple[str, str], tuple[StepRecord, ...]],
) -> dict[str, ModuleIdentity]:
    """L'identité de chaque module **lue dans les records d'une archive** : aucun
    module n'est construit (relire ou reproduire n'exécute rien, et la machine qui
    relit n'a pas forcément le moteur). Version et réglages effectifs sont ceux de
    la définition du record ; les réglages d'exploitation, ceux de la spec
    archivée (secrets déjà masqués) que la définition ne porte pas."""
    identities: dict[str, ModuleIdentity] = {}
    for records in archived.values():
        for record in records:
            definition = record.definition
            name = definition.step.adapter_name
            if name in identities:
                continue
            saisis = sans_secrets(spec.adapter_kwargs.get(name, {}))
            identities[name] = ModuleIdentity(
                version=definition.version,
                settings=definition.settings,
                operational={
                    k: v for k, v in saisis.items() if k not in definition.settings
                },
                computed=definition.computed,
            )
    return dict(sorted(identities.items()))


def binaries_lock(computeds: Iterable[ComputedDefinition]) -> dict[str, str]:
    """``{nom : version}`` des binaires, des fichiers de poids (``sha256:…``) et des
    faits que les briques déclarent — ce que le manifeste écrit sous
    ``system_binaries_lock``. Lu des définitions **calculées** (celles des records :
    ce qui a produit les sorties), la première ligne de ``--version`` seule."""
    lock: dict[str, str] = {}
    for computed in computeds:
        for binary, output in computed.binaries.items():
            lock[binary] = output.splitlines()[0] if output else output
        for weight, digest in computed.weights.items():
            lock[weight] = digest if digest == "absent" else f"sha256:{digest}"
        lock.update(computed.facts)
    return dict(sorted(lock.items()))


def _identity(corpus: CorpusSpec | None) -> CorpusIdentity | None:
    """L'identité du corpus, ``None`` si une empreinte manque (image distante
    injoignable : un corpus dont un fichier n'a pas été lu n'a pas d'identité)."""
    if corpus is None:
        return None
    try:
        return CorpusIdentity.of(corpus)
    except CorpusSpecError as exc:
        logger.warning("[manifeste] identité du corpus non calculée : %s", exc)
        return None


def build_manifest(
    spec: RunSpec,
    identities: Mapping[str, ModuleIdentity],
    code_version: str,
    started_at: datetime,
    completed_at: datetime,
    *,
    run_id: str,
    binaries: Mapping[str, str] | None = None,
    corpus: CorpusSpec | None = None,
    derived_from: str | None = None,
    archive_verdict: Literal["integrity_only", "authenticated"] | None = None,
    environment_sha256: str | None = None,
    modified_during_run: tuple[ModifiedFile, ...] = (),
) -> RunManifest:
    """Le manifeste : ce que les identités ont haché, plus l'environnement.

    ``adapter_kwargs`` = les réglages **effectifs** de l'identité (pas la seule
    saisie : la température d'un run ne doit pas dépendre du défaut de la
    version qui l'a produit), réglages d'exploitation compris (``self_hosted``,
    que l'économie lit) ; ``system_binaries_lock`` = ``binaries`` (voir
    :func:`binaries_lock`). ``corpus`` : le corpus **lu**, avec les empreintes de
    ses octets, dont l'identité se déduit ; ``derived_from`` : l'empreinte racine de
    l'archive dont ce run dérive (réévaluation, reproduction).
    """
    names = sorted(identities)
    return RunManifest(
        run_id=run_id,
        corpus_name=spec.corpus.name,
        n_documents=len(spec.corpus.documents),
        pipeline_specs=spec.pipelines,
        adapter_kwargs={
            name: {**identities[name].operational, **identities[name].settings}
            for name in names
        },
        module_versions={name: identities[name].version for name in names},
        system_binaries_lock=dict(binaries or {}),
        dependencies_lock=dependencies_lock(),
        unicode_version=unicodedata.unidata_version,
        view_specs=spec.evaluation.views,
        failure_policy=spec.evaluation.failure_policy,
        code_version=code_version,
        started_at=started_at,
        completed_at=completed_at,
        metadata=spec.metadata,
        corpus=corpus,
        corpus_identity=_identity(corpus),
        derived_from=derived_from,
        archive_verdict=archive_verdict,
        environment_sha256=environment_sha256,
        modified_during_run=modified_during_run,
    )


__all__ = [
    "SECRET_KWARGS",
    "SECRET_PLACEHOLDER",
    "archived_identities",
    "binaries_lock",
    "build_manifest",
    "module_identities",
    "sans_secrets",
    "secret_values",
]
