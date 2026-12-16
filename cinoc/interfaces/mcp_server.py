"""Serveur MCP (couche 8) : un agent lit les runs d'un dossier, en lecture seule.

Troisième transport, après la CLI et le web, des **mêmes** capacités : chaque
outil appelle une fonction que ``cinoc query``, ``cinoc compare`` ou une route
de ``cinoc serve`` appellent déjà (D-405). Le serveur ne calcule rien : il
cherche un ``RunResult`` dans ``reports_dir`` et le passe à la couche ``app``.

**Lecture seule, sauf ce qu'une personne ouvre.** Les outils de lecture
n'écrivent rien, ne lancent aucun moteur et ne joignent pas le réseau ; seul
``note_add`` écrit, au carnet. Les outils d'action (lancer, suivre, annuler,
re-noter un run : ``_mcp_actions``) n'existent que si la personne qui lance le
serveur donne un dossier de specs et un budget (D-412).
Les images sont des **vignettes JPEG** produites à la demande, bornées en
taille, jamais les octets d'origine — même voie que le web
(``thumbnail_bytes``), mêmes références confinées au dossier
(``confine_image_refs``).

**Provenance.** Chaque nombre rendu vient avec son run, sa vue, sa métrique et
ses effectifs ; la consigne ``diagnostiquer`` demande à l'agent de les citer.
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from cinoc.adapters.images import crop_bytes, thumbnail_bytes
from cinoc.adapters.storage.error_index_store import GroupBy, OccurrenceOrder
from cinoc.app.document_errors import line_box
from cinoc.app.error_rates import RatesQuery, error_rates
from cinoc.app.error_search import MAX_LIMIT as ERRORS_MAX
from cinoc.app.error_search import (
    OccurrenceQuery,
    group_occurrences,
    search_occurrences,
)
from cinoc.app.error_types import Nature
from cinoc.app.layered_page import LayerQuery, Reading, layered_page
from cinoc.app.notebook import Evidence, NoteInput, Status, add_note, list_notes
from cinoc.app.portable_paths import confine_image_refs
from cinoc.app.report_images import image_ref_for
from cinoc.app.results import RunResultCache
from cinoc.app.run_inference import InferenceQuery, run_inference
from cinoc.app.run_query import (
    MAX_LIMIT,
    ObservationQuery,
    RunQueryError,
    document_detail,
    query_observations,
    run_overview,
)
from cinoc.app.security import PathSecurityError
from cinoc.evaluation.occurrences import OccurrenceKind
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.run_comparability import comparability
from cinoc.interfaces._mcp_actions import ACTION_TOOLS, AgentActions, register_actions
from cinoc.interfaces._mcp_catalog import CATALOG_TOOLS, register_catalog
from cinoc.interfaces._mcp_inspections import (
    INSPECTION_TOOLS,
    inspection_path,
    register_inspections,
)
from cinoc.interfaces._mcp_structure import STRUCTURE_TOOLS, register_structure
from cinoc.interfaces.web.catalog import available_reports, resolve_report
from cinoc.reports.compare import compare_runs
from cinoc.reports.composition_diff import paired_differences

if TYPE_CHECKING:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP

#: Plus grand côté d'une page rendue à l'agent : celle du fac-similé du web.
PAGE_PX = 1100

#: Outils exposés → la capacité qu'ils transportent. Lu par le garde-fou de
#: parité (``tests/guardrails/test_web_cli_parity.py``, table ``MCP``) : un
#: outil sans pendant CLI ou web serait une capacité propre à l'agent.
READ_TOOLS: tuple[str, ...] = (
    "runs_list",
    "run_overview",
    "query",
    "document_detail",
    "page_image",
    "compare",
    "inference",
    "errors_search",
    "errors_group",
    "errors_rates",
    "line_image",
    "notes_list",
    "note_add",
) + STRUCTURE_TOOLS + INSPECTION_TOOLS + CATALOG_TOOLS

#: Tous les outils : ceux d'action n'existent que si une personne a donné un
#: dossier de specs (``cinoc mcp --specs-dir``), jamais en mode public.
TOOLS: tuple[str, ...] = READ_TOOLS + ACTION_TOOLS

#: Les statuts qu'un agent peut poser : le schéma de ``note_add`` n'offre pas
#: les autres (G7) — un agent propose, une personne tranche.
AgentStatus = Literal["a_voir", "tolerable", "vt_suspecte", "a_resegmenter"]

_INSTRUCTIONS = (
    "Cinoc, banc d'essai de transcription (OCR, HTR, VLM) sur des corpus "
    "patrimoniaux à vérité terrain. Ce serveur lit les runs d'un dossier. "
    "Commencez par runs_list puis run_overview ; inspections_list nomme les "
    "découpages sans vérité terrain à regarder (inspection_image) ; "
    "engines_list, recipes_list et "
    "profiles_list disent ce que cette installation sait faire. "
    "Si les outils run_* sont offerts, "
    "vous pouvez lancer une des specs déposées par une personne : run_plan "
    "d'abord (appels facturés, budget), puis run_launch et run_status ; le "
    "budget est celui que la personne a posé, il ne se relève pas. Chaque valeur a "
    "une provenance : run, vue, métrique, pipeline, effectifs (support = "
    "observations notées, expected = attendues). Citez-la avec le nombre ; une "
    "valeur absente a un motif (absent), ce n'est jamais un zéro."
)

_DIAGNOSE = """Diagnostiquer le run {run}.

1. run_overview : les pipelines, les vues, l'agrégat principal de chacun, ses
   effectifs (n notés / n attendus) et les unités en échec. Un écart entre
   notés et attendus est une couverture incomplète : dites-le avant tout
   classement.
   Avant de classer deux pipelines : inference (tests appariés, intervalles,
   statut) ; une moyenne plus basse n'est pas un résultat.
2. query, trié par la métrique principale de la vue (order="desc" pour un taux
   d'erreur), limit 20 : les pages où chaque pipeline perd le plus.
3. Pour trois à cinq de ces pages : document_detail (toutes ses observations et
   l'issue de chaque étape), puis page_image pour regarder la page avant d'en
   dire quoi que ce soit.
4. Si le run a son index des erreurs : errors_rates, pour la part de chaque type
   dans le taux de chaque pipeline (``other`` est la part non classée : dites-la),
   et avec without_natures=["convention"] pour ce qui reste hors conventions
   d'écriture ; errors_search (same_as : l'autre pipeline) pour les endroits où deux
   lectures contredisent la VT ensemble, à vérifier sur l'image ; errors_group
   (by="confusion", ou by="word") pour les confusions les plus fréquentes, puis
   errors_search sur chacune pour en voir les occurrences en contexte et les pages
   où elles tombent ; line_image pour regarder la ligne d'une occurrence. Sans index,
   l'outil le dit : ne concluez rien sur les erreurs.
   Si une vue note la mise en page : structure_group (kind="lines", by="event")
   puis (by="document") pour les pages les plus touchées ; structure_group
   (by="types", side="output") pour les types de zones confondus ;
   structure_search sur ces pages pour les zones et les lignes en cause ; puis
   page_image sur chacune : regardez la page avant toute conclusion.
5. Rendez des constats, chacun avec sa preuve : run, vue, métrique, pipeline,
   document, valeur ou occurrence, et ce que montre l'image. Un constat sans
   preuve n'en est pas un ; un nombre qui n'est pas rendu par un outil ne
   s'écrit pas. Écrivez chaque constat au carnet (note_add, ses preuves
   citées) : une personne le relira sur la page du document et le jugera.
"""


def build_server(
    reports_dir: Path,
    actions: AgentActions | None = None,
    *,
    public_mode: bool = False,
) -> FastMCP:
    """Le serveur, ses outils et sa consigne, sur les runs de ``reports_dir``.
    ``public_mode`` tait les modules tiers du catalogue, comme le web.

    ``mcp`` est un extra (``pip install 'cinoc[mcp]'``) : importé ici, pas au
    chargement du module (gate ``no_side_effect_imports``)."""
    from mcp.server.fastmcp import FastMCP, Image

    server = FastMCP("cinoc", instructions=_INSTRUCTIONS)
    root = reports_dir.resolve()
    results = RunResultCache()

    def load(run: str) -> RunResult:
        """Un run du dossier, ses images confinées au dossier (un JSON ne fait
        lire aucun fichier hors de lui). Nom inconnu ou hors dossier : refusé
        sans distinguer les deux, comme le web."""
        try:
            path = resolve_report(root, run)
        except PathSecurityError as exc:
            raise RunQueryError(f"run {run!r} introuvable dans le dossier.") from exc
        return confine_image_refs(results.load(path), root)

    def indexed(run: str) -> Path:
        """Le ``RunResult`` du run, dont l'index des erreurs est voisin."""
        try:
            return resolve_report(root, run)
        except PathSecurityError as exc:
            raise RunQueryError(f"run {run!r} introuvable dans le dossier.") from exc

    @server.tool()
    def runs_list() -> list[str]:
        """Les runs du dossier (noms à passer aux autres outils)."""
        return available_reports(root)

    @server.tool(name="run_overview")
    def overview(run: str) -> dict[str, Any]:
        """Pipelines, vues, métriques, agrégats principaux et leurs effectifs,
        unités en échec."""
        return run_overview(load(run)).model_dump(mode="json")

    @server.tool()
    def query(
        run: str,
        view: str | None = None,
        metric: str | None = None,
        pipelines: list[str] | None = None,
        documents: list[str] | None = None,
        stratum: str | None = None,
        order: Literal["asc", "desc"] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Observations par document, filtrées ; triées par valeur si ``order``
        (exige ``metric``). Par pages de ``limit`` lignes (au plus 500) :
        ``next_offset`` dit où reprendre."""
        question = ObservationQuery(
            view=view,
            metric=metric,
            pipelines=tuple(pipelines or ()),
            documents=tuple(documents or ()),
            stratum=stratum,
            order=order,
            limit=min(max(limit, 1), MAX_LIMIT),
            offset=max(offset, 0),
        )
        return query_observations(load(run), question).model_dump(mode="json")

    @server.tool(name="document_detail")
    def detail(run: str, document: str) -> dict[str, Any]:
        """Tout ce que le run publie sur un document : ses observations sous
        chaque pipeline et l'issue de chaque étape."""
        return document_detail(load(run), document).model_dump(mode="json")

    @server.tool()
    def page_image(
        run: str,
        document: str,
        layers: list[str] | None = None,
        reading: Reading = "status",
        view: str | None = None,
        page: int = 1,
    ) -> Any:  # un `Image` du SDK, et la légende des calques
        """La page d'un document, en JPEG réduit (plus grand côté 1100 px).
        Avec ``layers`` (``truth`` et des noms de pipelines) : les zones de
        l'index de structure dessinées dessus — colorées par ``status``, par
        ``category``, ou numérotées dans l'``order`` de lecture —, suivies de la
        légende (couche, clé, couleur, nombre de zones dessinées ;
        ``truth_seen_by`` : le pipeline dont la VT porte les statuts)."""
        result = load(run)
        ref = image_ref_for(result, document, image_root=root)
        if not layers:
            raw = None if ref is None else thumbnail_bytes(ref, max_px=PAGE_PX)
            if raw is None:
                raise RunQueryError(f"pas d'image lisible pour {document!r}.")
            return Image(data=raw, format="jpeg")
        query = LayerQuery(layers=tuple(layers), reading=reading, view=view, page=page)
        drawn = (
            None
            if ref is None
            else layered_page(indexed(run), document, ref, query, max_px=PAGE_PX)
        )
        if drawn is None:
            raise RunQueryError(f"pas d'image lisible pour {document!r}.")
        legend = drawn.plan.model_dump(mode="json", exclude={"boxes"})
        return [Image(data=drawn.jpeg, format="jpeg"), legend]

    @server.tool()
    def compare(run_a: str, run_b: str) -> dict[str, Any]:
        """Deux runs côte à côte : par (pipeline, vue, métrique), la valeur
        principale de chacun, ses effectifs et l'écart B − A — ce qu'écrit
        ``cinoc compare``. ``comparability`` nomme ce qui distingue les deux runs
        au-delà de leurs pipelines (politique d'échec, corpus, protocole, vue) et
        ``composition`` les chaînes de même nom composées autrement : tant que
        l'une n'est pas vide, un écart n'est pas un écart de pipeline."""
        a, b = load(run_a), load(run_b)
        return {
            "run_a": a.manifest.run_id,
            "run_b": b.manifest.run_id,
            "failure_policy_a": a.manifest.failure_policy,
            "failure_policy_b": b.manifest.failure_policy,
            "comparability": [
                issue.model_dump(mode="json") for issue in comparability(a, b)
            ],
            "composition": [
                asdict(pair) for pair in paired_differences(a.manifest, b.manifest)
            ],
            "deltas": [asdict(d) for d in compare_runs(a, b)],
        }

    @server.tool()
    def inference(
        run: str,
        view: str | None = None,
        metric: str | None = None,
        pipelines: list[str] | None = None,
    ) -> dict[str, Any]:
        """L'incertitude que le run publie : tests appariés (Δ, p, p de Holm,
        intervalle, unité, famille) et analyses de rangs (Wilcoxon, Friedman,
        Nemenyi), chacun avec son ``status`` (confirmatory, exploratory,
        not_estimable et son motif). Rien n'est recalculé ; ``views_without``
        nomme les vues sans inférence publiée — ce n'est pas « aucune
        différence ». Lisez-la avant de classer deux pipelines."""
        return run_inference(
            load(run),
            InferenceQuery(
                view=view, metric=metric, pipelines=tuple(pipelines or ())
            ),
        ).model_dump(mode="json")

    register_structure(server, indexed)
    register_inspections(server, root, page_px=PAGE_PX)

    @server.tool()
    def errors_search(
        run: str,
        view: str | None = None,
        pipelines: list[str] | None = None,
        documents: list[str] | None = None,
        kinds: list[OccurrenceKind] | None = None,
        error_types: list[str] | None = None,
        natures: list[Nature] | None = None,
        reference: str | None = None,
        hypothesis: str | None = None,
        truth_word: str | None = None,
        read_word: str | None = None,
        contains: str | None = None,
        same_as: list[str] | None = None,
        unlike: list[str] | None = None,
        confirmed_by: list[str] | None = None,
        attested: bool | None = None,
        statuses: list[Status] | None = None,
        unjudged: bool = False,
        tolerated: bool = False,
        order: OccurrenceOrder = "text",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Les occurrences d'erreurs de texte, chacune à sa place : texte de la
        VT et texte lu, contexte, page, pipeline, vue, et ``metric``, la métrique
        dont elles sont les éditions (le CER, ou un CER par région de la VT).
        ``reference`` et ``hypothesis`` filtrent un texte exact, ``truth_word`` et
        ``read_word`` un mot entier ; ``contains``
        cherche dans l'un ou l'autre ; ``order="edits"`` met les plus longues d'abord,
        ``"distance"`` les mots lus les plus éloignés de celui de la VT ;
        ``tolerated`` rend les différences que le profil de la vue replie —
        jamais comptées. ``error_types`` : les types d'erreurs (``other`` = non
        classée) ; ``natures`` : convention d'écriture, défaut de la VT (``truth``) ou
        erreur. ``same_as`` : ce qu'une de ces chaînes lit aussi au même endroit (la
        VT est alors suspecte, à vérifier sur l'image) ; ``unlike`` : ce qu'aucune ne
        lit ainsi. ``confirmed_by`` : là où une de ces chaînes lit la VT.
        ``attested`` : le mot lu existe, ou non, dans la VT du run.
        ``statuses`` : ce qu'une personne a jugé ainsi ; ``unjudged`` : ce qui attend
        encore un avis.
        ``share`` dit toujours la part non classée de la sélection.
        Exige l'index du run (``cinoc errors build``)."""
        return search_occurrences(
            indexed(run),
            _occurrence_query(
                view=view,
                pipelines=pipelines,
                documents=documents,
                kinds=kinds,
                error_types=error_types,
                natures=natures,
                same_as=same_as,
                unlike=unlike,
                confirmed_by=confirmed_by,
                attested=attested,
                statuses=statuses,
                unjudged=unjudged,
                reference=reference,
                hypothesis=hypothesis,
                truth_word=truth_word,
                read_word=read_word,
                contains=contains,
                tolerated=tolerated,
                order=order,
                limit=limit,
                offset=offset,
            ),
        ).model_dump(mode="json")

    @server.tool()
    def errors_group(
        run: str,
        by: GroupBy = "confusion",
        view: str | None = None,
        pipelines: list[str] | None = None,
        documents: list[str] | None = None,
        kinds: list[OccurrenceKind] | None = None,
        error_types: list[str] | None = None,
        natures: list[Nature] | None = None,
        contains: str | None = None,
        same_as: list[str] | None = None,
        unlike: list[str] | None = None,
        confirmed_by: list[str] | None = None,
        attested: bool | None = None,
        statuses: list[Status] | None = None,
        unjudged: bool = False,
        tolerated: bool = False,
        order: OccurrenceOrder = "text",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Les occurrences groupées — ``confusion`` (VT → lu), ``word`` (mot de la
        VT → mot lu), ``kind``,
        ``type`` (d'erreur, ``other`` = non classée), ``document`` ou
        ``pipeline`` —, les plus fréquentes d'abord (``order="edits"`` : les plus
        lourdes), avec leur nombre et leurs éditions, et la part non classée
        (``share``). Mêmes filtres qu'errors_search."""
        return group_occurrences(
            indexed(run),
            _occurrence_query(
                view=view,
                pipelines=pipelines,
                documents=documents,
                kinds=kinds,
                error_types=error_types,
                natures=natures,
                same_as=same_as,
                unlike=unlike,
                confirmed_by=confirmed_by,
                attested=attested,
                statuses=statuses,
                unjudged=unjudged,
                contains=contains,
                tolerated=tolerated,
                order=order,
                limit=limit,
                offset=offset,
            ),
            by,
        ).model_dump(mode="json")

    @server.tool()
    def errors_rates(
        run: str,
        view: str | None = None,
        pipelines: list[str] | None = None,
        documents: list[str] | None = None,
        without_types: list[str] | None = None,
        without_natures: list[Nature] | None = None,
        without_same_as: list[str] | None = None,
        without_statuses: list[Status] | None = None,
    ) -> dict[str, Any]:
        """La part de chaque type d'erreur dans le taux de chaque chaîne
        (``share`` : ces parts somment à ``rate``), et ``kept_rate``, ce taux sans les
        erreurs écartées : par type, par nature, parce qu'une autre chaîne lit la même
        chose, ou parce qu'une personne les a jugées ainsi. ``kept_rate`` garde
        l'alignement et le dénominateur publiés : une lecture exploratoire, à dire
        comme telle — jamais un score publié ni un classement."""
        return error_rates(
            indexed(run),
            RatesQuery(
                view=view,
                pipelines=tuple(pipelines or ()),
                documents=tuple(documents or ()),
                without_types=tuple(without_types or ()),
                without_natures=tuple(without_natures or ()),
                without_same_as=tuple(without_same_as or ()),
                without_statuses=tuple(without_statuses or ()),
            ),
        ).model_dump(mode="json")

    @server.tool()
    def line_image(
        run: str, view: str, pipeline: str, document: str, line: int
    ) -> Any:  # un `Image` du SDK
        """L'image de la ligne de VT où tombe une occurrence (son ``line`` dans
        errors_search), découpée dans la page. Refusée quand l'index n'a pas
        vérifié que les lignes de cette unité sont celles de l'ALTO : alors
        regardez la page entière (page_image)."""
        box = line_box(indexed(run), view, pipeline, document, line)
        ref = image_ref_for(load(run), document, image_root=root)
        raw = (
            None
            if ref is None
            else crop_bytes(
                ref, (box.left, box.top, box.width, box.height), max_px=PAGE_PX
            )
        )
        if raw is None:
            raise RunQueryError(f"pas d'image lisible pour {document!r}.")
        return Image(data=raw, format="jpeg")

    def noted(run: str | None, inspection: str | None) -> Path:
        """Le fichier dont le carnet est lu ou écrit : un run, ou une inspection."""
        if run is not None and inspection is None:
            return indexed(run)
        if inspection is not None and run is None:
            return inspection_path(root, inspection)
        raise RunQueryError("nommez un run ou une inspection, pas les deux.")

    @server.tool()
    def notes_list(
        run: str | None = None,
        document: str | None = None,
        inspection: str | None = None,
    ) -> list[dict[str, Any]]:
        """Le carnet de revue d'un run ou d'une ``inspection`` (ou d'un de leurs
        documents) : statuts, notes, constats d'agent et verdicts des personnes,
        dans l'ordre écrit."""
        notes = list_notes(noted(run, inspection), document)
        return [n.model_dump(mode="json") for n in notes]

    @server.tool()
    def note_add(
        document: str,
        text: str,
        evidence: list[Evidence],
        run: str | None = None,
        inspection: str | None = None,
        status: AgentStatus | None = None,
        view: str | None = None,
        pipeline: str | None = None,
        line: int | None = None,
        rank: int | None = None,
        agent: str = "agent",
    ) -> dict[str, Any]:
        """Écrit un **constat** au carnet : ce que vous avez vu, et ses preuves
        (au moins une : document, et vue, pipeline, ligne ``line`` ou rang
        d'occurrence ``rank`` tels que les rendent errors_search). Vous
        proposez un statut ; « confirmé » et « VT fausse » appartiennent aux
        personnes, qui jugent votre constat juste ou faux. Le carnet ne change
        aucun chiffre. Sur une ``inspection`` (au lieu d'un ``run``) : ``view``
        est le découpage, et seuls « à voir » et « à resegmenter » s'y posent —
        « découpage bon » appartient aux personnes."""
        return add_note(
            noted(run, inspection),
            NoteInput(
                author=agent,
                document=document,
                view=view,
                pipeline=pipeline,
                line=line,
                rank=rank,
                status=status,
                text=text,
                evidence=tuple(evidence),
            ),
            author_kind="agent",
        ).model_dump(mode="json")

    @server.prompt(name="diagnostiquer")
    def diagnose(run: str) -> str:
        """Procédure de diagnostic d'un run, preuves à l'appui."""
        return _DIAGNOSE.format(run=run)

    register_catalog(server, public_mode=public_mode)
    if actions is not None:
        register_actions(server, actions)
    return server


def _occurrence_query(
    *,
    pipelines: list[str] | None,
    documents: list[str] | None,
    kinds: list[OccurrenceKind] | None,
    error_types: list[str] | None,
    natures: list[Nature] | None,
    same_as: list[str] | None,
    unlike: list[str] | None,
    confirmed_by: list[str] | None,
    statuses: list[Status] | None,
    limit: int,
    offset: int,
    **fields: Any,
) -> OccurrenceQuery:
    """La question d'un outil ``errors_*`` : listes en tuples, page bornée."""
    return OccurrenceQuery(
        pipelines=tuple(pipelines or ()),
        documents=tuple(documents or ()),
        kinds=tuple(kinds or ()),
        error_types=tuple(error_types or ()),
        natures=tuple(natures or ()),
        same_as=tuple(same_as or ()),
        unlike=tuple(unlike or ()),
        confirmed_by=tuple(confirmed_by or ()),
        statuses=tuple(statuses or ()),
        limit=min(max(limit, 1), ERRORS_MAX),
        offset=max(offset, 0),
        **fields,
    )


__all__ = ["PAGE_PX", "TOOLS", "AgentStatus", "build_server"]
