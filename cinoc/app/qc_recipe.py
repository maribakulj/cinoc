"""La campagne de contrôle de la segmentation Gallica : cinq chaînes, **un seul**
reconnaisseur (QC segmentation Q7, D-323) — couche 6.

Les chaînes (``PLAN_QC_SEGMENTATION.md`` § 2) sont cinq recettes rangées à part
(``recipes/qc_segmentation/``) : elles supposent le corpus de campagne que lit
``cinoc corpus qc`` (ALTO Gallica et vérité terrain près de chaque image), elles
n'ont rien à faire dans le catalogue de la page.

==== ================================ =======================================
G0   ``alto_source``                  le texte Gallica tel quel
GG   ``alto_source`` → lignes         lignes Gallica figées, relues par R
GN   ``alto_source`` → blocs          blocs Gallica, lignes refaites par R
NN   segmenteur S → blocs             tout resegmenté
VV   ``truth_layout`` → lignes        lignes de la VT relues par R (plafond)
VB   ``truth_layout`` → blocs         blocs de la VT relus par R (plafond)
==== ================================ =======================================

**L'unité de la campagne** (D-335) se déclare (``--qc-unit``), elle ne se devine
pas : ``line`` (défaut) mesure la segmentation Gallica au grain de la ligne — G0,
GG, GN, NN, VV, le coût CER(GG) − CER(VV) ; ``region`` la mesure au grain du bloc,
pour une VT à **régions seules** (presse OLR, IMPACT : le texte porté par la région,
sans ligne localisée), qui n'a pas de lignes à relire — G0, GN, NN, VB, le coût
CER(GN) − CER(VB). ``--check`` signale les VT sans ligne localisée d'une campagne
au grain ligne : leur VV n'aurait rien à lire.

Toute la mesure tient à ce que R soit **le même** d'une chaîne à l'autre : même
moteur, même modèle, mêmes réglages. ``--brick reco=…`` et ``--set reco.…=…``
s'appliquent déjà aux quatre chaînes qui ont l'étape ``reco`` ; deux choses restent
à faire ici :

- un reconnaisseur de **bloc** qui refait ses lignes (``tesseract_layout``) a une
  forme **ligne** pour GG et VV (``tesseract`` en ``psm`` 7, une ligne de texte) :
  c'est le même moteur au même modèle, lu à l'unité que la chaîne impose ;
- une file où R diffère malgré tout (un réglage visé par rang, ``2:reco.lang=…``)
  est **refusée** : ses écarts de CER ne mesureraient plus la segmentation.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Literal

from cinoc.app.evaluation_views import STRUCTURE_VIEW, EvaluationOptions
from cinoc.app.qc_corpus import recheck_documents
from cinoc.app.recipe_queue import RecipeEntry, plan_recipe_run, recipe_entries
from cinoc.app.recipes import RECIPES_DIR, RecipeError, recipe_by_name, roles
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.errors import CinocError
from cinoc.domain.evaluation import EvaluationSpec, TriageRule
from cinoc.domain.layout import CanonicalLayout
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.representations import load_representation
from cinoc.formats.layout_xml import declared_software

QC_RECIPES_DIR = RECIPES_DIR / "qc_segmentation"

#: Chaîne → recette, dans l'ordre du plan (§ 2).
QC_CHAINS: Mapping[str, str] = {
    "G0": "qc_g0",
    "GG": "qc_gg",
    "GN": "qc_gn",
    "NN": "qc_nn",
    "VV": "qc_vv",
    "VB": "qc_vb",
}

#: Les unités d'une campagne (voir le module), et leurs chaînes dans l'ordre du
#: plan ; la première est le défaut.
QC_UNITS: Mapping[str, tuple[str, ...]] = {
    "line": ("G0", "GG", "GN", "NN", "VV"),
    "region": ("G0", "GN", "NN", "VB"),
}

#: Le tri compare, à chaque unité, la segmentation gardée à l'idéale.
_KEPT_IDEAL: Mapping[str, tuple[str, str]] = {
    "line": ("GG", "VV"),
    "region": ("GN", "VB"),
}

#: Les chaînes qui lisent **ligne par ligne** une segmentation donnée.
_LINE_CHAINS = frozenset({"qc_gg", "qc_vv"})

#: L'étape du reconnaisseur R, la même dans chaque recette.
RECOGNIZER_STEP = "reco"

#: Forme **ligne** d'un reconnaisseur de bloc : la brique, et les réglages que
#: l'unité impose (une ligne de texte). Un reconnaisseur absent d'ici est le même
#: aux deux unités.
_LINE_FORM: Mapping[str, tuple[str, Mapping[str, int]]] = {
    "tesseract_layout": ("tesseract", {"psm": 7}),
}

#: Réglages qui ne disent rien du reconnaisseur : l'identité d'instance et le mode
#: que la recette pose, et la découpe que l'unité impose.
_NOT_R = frozenset({"label", "source_label", "role"})
_UNIT = frozenset({"psm"})


def qc_segmentation_entries(
    *, unit: str = "line", bricks: Sequence[str] = (), settings: Sequence[str] = ()
) -> tuple[RecipeEntry, ...]:
    """La file des chaînes de l'unité ``unit`` (:data:`QC_UNITS`), pour
    ``--brick``/``--set`` de la ligne de commande (``[N:]étape=brique``,
    ``[N:]étape.réglage=valeur``, rangs dans l'ordre de ses chaînes), R mis sous sa
    forme ligne là où la chaîne lit des lignes."""
    if unit not in QC_UNITS:
        raise RecipeError(
            f"unité de campagne inconnue : {unit!r} (connues : "
            f"{', '.join(QC_UNITS)})."
        )
    entries = recipe_entries(
        tuple(QC_CHAINS[chain] for chain in QC_UNITS[unit]),
        bricks=bricks,
        settings=settings,
        directory=QC_RECIPES_DIR,
    )
    return tuple(_at_line_unit(entry) for entry in entries)


class SegmentationCampaign(RecipeEntry):
    """La campagne telle que la page la demande : une unité, **un** reconnaisseur,
    un segmenteur (ceux de NN, la seule chaîne qui ait les deux étapes), et la règle
    de tri si l'on en déclare une. Les chaînes ne se choisissent pas."""

    recipe: Literal["qc_nn"] = "qc_nn"
    unit: Literal["line", "region"] = "line"
    #: Seuil du tri en points de CER (2 = 2 points) et niveau de ses bornes.
    triage_threshold: float | None = None
    triage_confidence: float | None = None

    def entries(self) -> tuple[RecipeEntry, ...]:
        """La file des chaînes de l'unité : chacune prend, des briques et des
        réglages de la campagne, ceux des étapes qu'elle a."""
        known = {step.id for step in recipe_by_name(self.recipe, QC_RECIPES_DIR).steps}
        unknown = sorted({*self.choices, *self.params, *self.optional} - known)
        if unknown:
            raise RecipeError(
                f"contrôle de segmentation : étape inconnue {', '.join(unknown)} "
                f"(connues : {', '.join(sorted(known))})."
            )
        queue: list[RecipeEntry] = []
        for chain in QC_UNITS[self.unit]:
            recipe = recipe_by_name(QC_CHAINS[chain], QC_RECIPES_DIR)
            steps = {step.id for step in recipe.steps}
            withheld = tuple(
                mark
                for mark in self.withheld_secrets or ()
                if mark.partition(".")[0] in steps
            )
            queue.append(
                _at_line_unit(
                    RecipeEntry(
                        recipe=recipe.name,
                        choices={k: v for k, v in self.choices.items() if k in steps},
                        params={k: v for k, v in self.params.items() if k in steps},
                        withheld_secrets=withheld or None,
                    )
                )
            )
        return tuple(queue)


def declared_triage(
    threshold: float | None, confidence: float | None
) -> tuple[float, float] | None:
    """La règle de tri d'une campagne (seuil en points de CER), pour
    :func:`plan_qc_segmentation` ; ``None`` quand aucune n'est déclarée."""
    if threshold is None and confidence is None:
        return None
    if threshold is None or confidence is None:
        raise RecipeError(
            "--triage-threshold et --triage-confidence vont ensemble : une règle de "
            "tri déclare son seuil et son niveau."
        )
    return threshold / 100, confidence


def _at_line_unit(entry: RecipeEntry) -> RecipeEntry:
    if entry.recipe not in _LINE_CHAINS:
        return entry
    brick = (
        entry.choices.get(RECOGNIZER_STEP) or roles()["region_recognizer"].briques[0]
    )
    if brick not in _LINE_FORM:
        return entry.model_copy(
            update={"choices": {**entry.choices, RECOGNIZER_STEP: brick}}
        )
    line_brick, unit = _LINE_FORM[brick]
    params = {
        **entry.params,
        RECOGNIZER_STEP: {**entry.params.get(RECOGNIZER_STEP, {}), **unit},
    }
    return entry.model_copy(
        update={
            "choices": {**entry.choices, RECOGNIZER_STEP: line_brick},
            "params": params,
        }
    )


def _identity(spec: RunSpec) -> dict[str, tuple[str, tuple[tuple[str, object], ...]]]:
    """Chaîne → (moteur, réglages de R hors unité), pour celles qui ont R."""
    line_of = {line: block for block, (line, _) in _LINE_FORM.items()}
    out: dict[str, tuple[str, tuple[tuple[str, object], ...]]] = {}
    for pipeline in spec.pipelines:
        step = pipeline.step_by_id(RECOGNIZER_STEP)
        if step is None:
            continue
        recipe = pipeline.name.split(" ", 1)[0]
        kind = step.adapter_name.split(":", 1)[0]
        if recipe in _LINE_CHAINS:
            kind = line_of.get(kind, kind)
        ignored = _NOT_R | (_UNIT if recipe in _LINE_CHAINS else frozenset())
        settings = spec.adapter_kwargs.get(step.adapter_name, {})
        out[recipe] = (
            kind,
            tuple(sorted((k, v) for k, v in settings.items() if k not in ignored)),
        )
    return out


def check_constant_recognizer(spec: RunSpec) -> None:
    """Refuse une campagne où R n'est pas le même dans chaque chaîne (voir le
    module) ; la découpe d'une chaîne par ligne (``psm``) n'est pas comparée."""
    identity = _identity(spec)
    block = {r: i for r, i in identity.items() if r not in _LINE_CHAINS}
    line = {r: i for r, i in identity.items() if r in _LINE_CHAINS}

    def _bare(i: tuple[str, tuple[tuple[str, object], ...]]) -> object:
        return (i[0], tuple(kv for kv in i[1] if kv[0] not in _UNIT))

    groups = (
        set(block.values()),
        set(line.values()),
        {_bare(i) for i in identity.values()},
    )
    if any(len(group) > 1 for group in groups):
        detail = "; ".join(
            f"{r} : {kind} {dict(settings)}" for r, (kind, settings) in identity.items()
        )
        raise RecipeError(
            "contrôle de segmentation : le reconnaisseur diffère d'une chaîne à "
            f"l'autre ({detail}). Les écarts de CER ne mesureraient plus la "
            "segmentation — un même --brick reco=… et --set reco.…=… pour toutes."
        )


def plan_qc_segmentation(
    corpus: CorpusSpec,
    entries: Sequence[RecipeEntry],
    *,
    run_id: str | None,
    options: EvaluationOptions | None = None,
    triage: tuple[float, float] | None = None,
) -> RunSpec:
    """La spec de la campagne : les chaînes de ``entries``, R vérifié constant.

    ``triage`` : ``(seuil, niveau)`` de la règle de tri des pages (seuil en
    fraction de CER, 0,02 = 2 points) ; absent, les pages ne sont pas triées —
    aucun seuil par défaut (plan § 8.3)."""
    spec = plan_recipe_run(
        corpus, entries, run_id=run_id, options=options, directory=QC_RECIPES_DIR
    )
    check_constant_recognizer(spec)
    evaluation = _with_qc_analyses(spec.evaluation)
    if triage is not None:
        evaluation = evaluation.model_copy(
            update={"triage": _triage_rule(spec, *triage)}
        )
    return spec.model_copy(update={"evaluation": evaluation})


#: La métrique du coût de segmentation, par unité : le CER par région de la VT
#: (D-327) ; au grain du bloc, par groupe de régions (D-338) — un lecteur de bloc
#: sans géométrie de ligne ne peut répartir son texte entre les paragraphes.
TRIAGE_METRICS = {"line": "reference_region_cer", "region": "reference_group_cer"}


def _chain_pipeline(spec: RunSpec, chain: str) -> str | None:
    for pipeline in spec.pipelines:
        if pipeline.name.split(" ", 1)[0] == QC_CHAINS[chain]:
            return pipeline.name
    return None


def _triage_rule(spec: RunSpec, threshold: float, confidence: float) -> TriageRule:
    """Le coût CER(GG) − CER(VV) par région de la VT (``reference_region_cer``,
    vue ``structure``) — CER(GN) − CER(VB) par groupe de régions au grain du bloc
    (``reference_group_cer``) —, le gain par NN s'il est là."""
    unit = "region" if _chain_pipeline(spec, "VB") is not None else "line"
    metric = TRIAGE_METRICS[unit]
    kept_chain, ideal_chain = _KEPT_IDEAL[unit]
    kept, ideal = _chain_pipeline(spec, kept_chain), _chain_pipeline(spec, ideal_chain)
    if kept is None or ideal is None:
        raise RecipeError(
            f"règle de tri : les chaînes {kept_chain} et {ideal_chain} sont requises."
        )
    if not any(
        view.name == STRUCTURE_VIEW and metric in view.metric_names
        for view in spec.evaluation.views
    ):
        raise RecipeError(
            f"règle de tri : la vue {STRUCTURE_VIEW!r} et sa métrique "
            f"{metric!r} sont requises (une VT de mise en page)."
        )
    try:
        return TriageRule(
            view=STRUCTURE_VIEW,
            metric=metric,
            kept=kept,
            ideal=ideal,
            resegmented=_chain_pipeline(spec, "NN"),
            threshold=threshold,
            confidence=confidence,
        )
    except ValueError as exc:
        raise RecipeError(f"règle de tri invalide : {exc}") from exc


#: Les analyses que la campagne publie toujours : les régions de la VT manquées
#: par type (Q5c, D-326) et l'attribution des erreurs par région (Q8b, D-328) —
#: ses lectures essentielles, pas des détails.
QC_ANALYSES = ("region_types", "region_attribution")


def _with_qc_analyses(evaluation: EvaluationSpec) -> EvaluationSpec:
    wanted = evaluation.analyses
    if wanted == "toutes":
        return evaluation
    missing = tuple(a for a in QC_ANALYSES if a not in (wanted or ()))
    if not missing:
        return evaluation
    return evaluation.model_copy(update={"analyses": (*(wanted or ()), *missing)})


# --------------------------------------------------------------------------- #
# ``--check`` : ce qui fausserait la campagne sans l'empêcher (Q7b)
# --------------------------------------------------------------------------- #

#: Ce que le nom d'un segmenteur devient dans la déclaration d'une VT (minuscules,
#: lettres et chiffres seuls). Un segmenteur absent d'ici (``cli_layout``,
#: ``ocrd``, ``remote_segmenter`` : l'outil réel est un réglage) n'est pas comparé.
_DECLARED_AS: Mapping[str, tuple[str, ...]] = {
    "tesseract_layout": ("tesseract",),
    "doclayout_yolo": ("doclayout",),
    "pp_doclayout": ("ppdoclayout", "paddle"),
}

#: Pages nommées au plus dans un avertissement : le reste se compte.
_NAMED = 5

_STEM = re.compile(r"[^a-z0-9]+")


def _named(ids: Sequence[str]) -> str:
    shown = ", ".join(ids[:_NAMED])
    return shown + (f" et {len(ids) - _NAMED} autre(s)" if len(ids) > _NAMED else "")


def _segmenter(spec: RunSpec) -> str | None:
    for pipeline in spec.pipelines:
        if pipeline.name.split(" ", 1)[0] == QC_CHAINS["NN"]:
            step = pipeline.step_by_id("seg")
            return None if step is None else step.adapter_name.split(":", 1)[0]
    return None


def _declares(spec: RunSpec, segmenter: str) -> list[str]:
    """Les pages dont la VT déclare avoir été produite par ``segmenter``."""
    keys = _DECLARED_AS.get(segmenter, ())
    pages: list[str] = []
    for document in spec.corpus.documents:
        truth = document.gt_for(ArtifactType.LAYOUT)
        if not keys or truth is None or truth.uri is None:
            continue
        try:
            software = declared_software(Path(truth.uri).read_bytes())
        except OSError:
            continue  # illisible : le contrôle des pages le dit déjà
        if any(k in _STEM.sub("", name.lower()) for name in software for k in keys):
            pages.append(document.id)
    return pages


def _truths_without_lines(spec: RunSpec) -> list[str]:
    """Les pages dont la VT n'a aucune ligne localisée (une VT à régions seules)."""
    pages: list[str] = []
    for document in spec.corpus.documents:
        truth = document.gt_for(ArtifactType.LAYOUT)
        if truth is None or truth.uri is None:
            continue
        try:
            layout = load_representation(truth.uri, ArtifactType.LAYOUT)
        except CinocError:
            continue  # illisible : le contrôle des pages le dit déjà
        if isinstance(layout, CanonicalLayout) and not any(
            line.geometry is not None
            for page in layout.pages
            for region in page.leaf_regions()
            for line in region.lines
        ):
            pages.append(document.id)
    return pages


def qc_check_notes(spec: RunSpec) -> tuple[str, ...]:
    """Les avertissements de ``--check`` pour une campagne de contrôle de
    segmentation ; ``()`` pour toute autre spec. Ils n'empêchent rien : ils disent
    ce qui fausserait la lecture des résultats.

    - le segmenteur S de NN est celui que **déclare** la VT : NN serait jugé contre
      sa propre sortie (``PLAN_QC_SEGMENTATION.md`` § 1.2) ;
    - une VT suspecte de **filiation** avec l'ALTO Gallica (§ 1.1) ;
    - une VT sans ligne localisée dans une campagne au grain ligne (D-335) ;
    - une page qui n'est plus mesurable : fichier disparu ou illisible, repères
      incohérents (Q1) — le contrôle de ``cinoc corpus qc``, refait sur les
      fichiers tels qu'ils sont.
    """
    names = {p.name.split(" ", 1)[0] for p in spec.pipelines}
    if not names & set(QC_CHAINS.values()):
        return ()
    notes: list[str] = []
    segmenter = _segmenter(spec)
    if segmenter is not None and (pages := _declares(spec, segmenter)):
        notes.append(
            f"le segmenteur {segmenter!r} est celui que déclare la vérité terrain "
            f"de {len(pages)} page(s) ({_named(pages)}) : NN y serait jugé contre "
            "sa propre sortie."
        )
    if spec.evaluation.triage is None:
        notes.append(
            "aucune règle de tri déclarée : les pages ne seront pas étiquetées "
            "(--triage-threshold, --triage-confidence)."
        )
    if QC_CHAINS["VV"] in names and (pages := _truths_without_lines(spec)):
        notes.append(
            f"la vérité terrain de {len(pages)} page(s) ({_named(pages)}) n'a "
            "aucune ligne localisée : VV n'y a rien à relire. Une VT à régions "
            "seules se mesure au grain du bloc (--qc-unit region)."
        )
    excluded, suspects = recheck_documents(spec.corpus.documents)
    if suspects:
        notes.append(
            f"{len(suspects)} vérité(s) terrain suspecte(s) de filiation avec "
            f"l'ALTO Gallica ({_named([s.document for s in suspects])}) : leurs "
            "lignes coïncident au pixel près avec celles de la source."
        )
    if excluded:
        reasons = Counter(e.reason for e in excluded)
        detail = ", ".join(f"{r} : {n}" for r, n in sorted(reasons.items()))
        notes.append(
            f"{len(excluded)} page(s) ne sont plus mesurables ({detail} ; "
            f"{_named([e.document for e in excluded])}) : relancer cinoc corpus qc."
        )
    return tuple(notes)


__all__ = [
    "QC_CHAINS",
    "QC_RECIPES_DIR",
    "QC_UNITS",
    "RECOGNIZER_STEP",
    "SegmentationCampaign",
    "check_constant_recognizer",
    "declared_triage",
    "qc_check_notes",
    "plan_qc_segmentation",
    "qc_segmentation_entries",
]
