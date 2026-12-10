"""Fan-out par région — le cœur net-new de la tranche segmentation (couche 4).

``segmentation (IMAGE → LAYOUT régions-seules) → reconnaissance PAR RÉGION (remplit
le LAYOUT)``. Le ``Module`` reste **inchangé** : il renvoie *un* artefact par type ;
c'est **l'orchestration** (ici) qui boucle sur les N régions, collecte les N
sorties (estampillées ``region_id``), **tolère les échecs partiels** (une région
qui échoue n'abat pas la page) et réassemble en respectant l'ordre de lecture.

Le recognizer reçoit une IMAGE **cadrée par région**. Deux modes :
- **``precomputed``** (pas de ``cropper``) : l'IMAGE page entière est passée avec
  ``region_id`` posé (la donnée précalculée est figée par région) ;
- **hybride réel** (``cropper`` injecté) : le bloc est **découpé** de l'image — la
  pièce qui rend « segmentation externe → OCR des blocs » réel. Le découpage PIL
  vit en couche 5 (``cropper``) ; ici on ne calcule que la **boîte relative**
  (arithmétique, unités neutralisées : ALTO ``mm10`` vs pixels).

Une région que sa source **déclare** sans texte (illustration, séparateur :
``evaluation.region_types.TEXTLESS``) n'est pas lue : elle reste, sans lignes, et
n'est pas perdue. La lire faisait relire par le reconnaisseur le texte qu'une
``Illustration`` Gallica recouvre, compté en double (D-337).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from pathlib import Path

from cinoc.domain.artifacts import (
    Artifact,
    ArtifactType,
    compute_content_hash,
    native_json_bytes,
)
from cinoc.domain.errors import AdapterStepError, EngineUnavailableError
from cinoc.domain.layout import CanonicalLayout, LayoutPage, Line, Region
from cinoc.domain.usage import ResourceUsage
from cinoc.evaluation.region_types import TEXTLESS, region_category
from cinoc.pipeline.protocols import Module, ParamValue
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import (
    RunContext,
    StepOutput,
    combine_served,
    resolve_served,
)

logger = logging.getLogger(__name__)

#: Découpeur de bloc injecté (impl PIL en couche 5) :
#: ``(image_page, boîte_relative, region_id, contexte) → artefact IMAGE du bloc``.
RegionCropper = Callable[
    [Artifact, tuple[float, float, float, float], str, RunContext], Artifact
]


def _relative_bbox(
    region: Region, page: LayoutPage
) -> tuple[float, float, float, float] | None:
    """Boîte de la région en coordonnées relatives ``[0, 1]`` (unités neutralisées)."""
    geometry = region.geometry
    width, height = page.width, page.height
    if geometry is None or not width or not height:
        return None
    if geometry.bbox is not None:
        b = geometry.bbox
        x0, y0, x1, y1 = b.x, b.y, b.x + b.width, b.y + b.height
    elif geometry.polygon:
        xs = [p[0] for p in geometry.polygon]
        ys = [p[1] for p in geometry.polygon]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    else:
        return None
    return (x0 / width, y0 / height, x1 / width, y1 / height)


def run_region_fanout(
    *,
    layout: CanonicalLayout,
    page_image: Artifact,
    recognizer: Module,
    context: RunContext,
    control: RunControl,
    params: Mapping[str, ParamValue] | None = None,
    cropper: RegionCropper | None = None,
    truncations: list[str] | None = None,
    natives: list[dict[str, object]] | None = None,
    served: list[tuple[str, ...] | None] | None = None,
    lost: list[str] | None = None,
    split: list[str] | None = None,
) -> tuple[CanonicalLayout, ResourceUsage]:
    """Remplit ``layout`` (régions seules) par reconnaissance région par région.

    Renvoie ``(CanonicalLayout rempli, usage)`` : chaque région porte sa ligne
    de texte reconnu ; ``usage`` somme les jetons remontés par le recognizer
    (un appel par région). Une région dont la reconnaissance échoue reste
    **vide** (texte non produit, avertissement journalisé) — la page n'est pas
    abattue. Avec un ``cropper``, chaque bloc est **découpé** de l'image avant
    OCR (pipeline réel). ``truncations``, si fourni, reçoit une ligne par région
    dont la reconnaissance est **coupée** (``StepOutput.truncation``) : sa sortie
    est gardée, et la coupure remonte à l'étape au lieu d'être avalée.
    ``natives``, si fourni, reçoit ``{"region_id", "response"}`` pour chaque
    région dont le reconnaisseur a publié une réponse native (``NATIVE_JSON``),
    dans l'ordre de lecture. ``served``, si fourni, reçoit les modèles servis
    déclarés par chaque reconnaissance (``StepOutput.served_models`` : un tuple,
    ou ``None`` quand un modèle distant n'a pas dit lequel l'a servi).
    ``lost``, si fourni, reçoit une ligne par région **perdue** (reconnaissance
    en échec, ou bloc sans géométrie à découper) : c'est ce que l'étape déclare
    ensuite comme sa part manquante (``StepOutput.partial``). ``split``, si fourni,
    reçoit une ligne par ligne de sous-layout **scindée** (voir ``_greffer``) : l'étape
    le déclare (``line_split``), rien n'est perdu.
    """
    if len(layout.pages) > 1:
        # Le fan-out reçoit **une** image de page : reconnaître les régions de la
        # page 2 dans l'image de la page 1 rendrait un texte juste de forme et
        # faux de fond, sans aucun signal. Refusé **avant** le premier appel.
        raise AdapterStepError(
            f"fanout : une mise en page de {len(layout.pages)} pages et une seule "
            "image de page — une image par page est requise (non géré)."
        )
    step_params = dict(params) if params is not None else {}
    coupures = truncations if truncations is not None else []
    reponses = natives if natives is not None else []
    servis = served if served is not None else []
    perdues = lost if lost is not None else []
    scindees = split if split is not None else []
    usage = ResourceUsage()
    pages: list[LayoutPage] = []
    for page in layout.pages:
        filled_page, page_usage = _fill_page(
            page, page_image, recognizer, context, control, step_params, cropper,
            coupures, reponses, servis, perdues, scindees,
        )
        pages.append(filled_page)
        usage = usage.merged_with(page_usage)
    # ``model_copy`` : le document garde ce qui n'est pas ses pages (l'unité).
    return layout.model_copy(update={"pages": tuple(pages)}), usage


def _fill_page(
    page: LayoutPage,
    page_image: Artifact,
    recognizer: Module,
    context: RunContext,
    control: RunControl,
    params: dict[str, ParamValue],
    cropper: RegionCropper | None,
    truncations: list[str],
    natives: list[dict[str, object]],
    served: list[tuple[str, ...] | None],
    lost: list[str],
    split: list[str],
) -> tuple[LayoutPage, ResourceUsage]:
    usage = ResourceUsage()
    filled: list[Region] = []
    for region in page.regions:
        filled_region, region_usage = _fill_region(
            region, page, page_image, recognizer, context, control, params, cropper,
            truncations, natives, served, lost, split,
        )
        filled.append(filled_region)
        usage = usage.merged_with(region_usage)
    return page.model_copy(update={"regions": tuple(filled)}), usage


def _region_image(
    region: Region,
    page: LayoutPage,
    page_image: Artifact,
    context: RunContext,
    cropper: RegionCropper | None,
) -> Artifact | None:
    """IMAGE passée au recognizer : crop réel si ``cropper``, sinon image entière."""
    if cropper is None:
        return page_image.model_copy(
            update={
                "id": f"{page_image.id}:{region.id}",
                "region_id": region.id,
                "produced_by_step": None,
                "provenance": None,
            }
        )
    rel = _relative_bbox(region, page)
    if rel is None:
        logger.warning(
            "[fanout] région %r sans géométrie : non découpable, ignorée", region.id
        )
        return None
    return cropper(page_image, rel, region.id, context)


#: Clé **réservée** que le fan-out pose dans les ``params`` du reconnaisseur :
#: la classe de la région en cours (``article``, ``advertisement``, …), ou une
#: chaîne vide si la segmentation n'en donne pas.
#:
#: Le contrat du ``Module`` dit que ``params`` est une copie mutable fournie par
#: le runner : la renseigner est donc son rôle, pas un détournement. Ce qui
#: serait un détournement, c'est qu'un module **écrive** dedans.
#:
#: Sans elle, un reconnaisseur applique le même réglage à un pavé d'article et à
#: une publicité. NDNP-Open-OCR, lui, bascule de ``--psm 6`` à ``--psm 3`` selon
#: la classe : c'est cette information-là qui manquait pour le reproduire.
REGION_TYPE_PARAM = "region_type"

#: Joint l'identifiant de région et celui de ligne. Un point, pas ``:`` : ALTO
#: et PAGE typent ces identifiants ``xsd:ID``, donc ``NCName``, où ``:`` est
#: interdit — tout ALTO assemblé depuis un fan-out échouait au XSD (D-273).
_LINE_ID_SEPARATOR = "."


def _fill_region(
    region: Region,
    page: LayoutPage,
    page_image: Artifact,
    recognizer: Module,
    context: RunContext,
    control: RunControl,
    params: dict[str, ParamValue],
    cropper: RegionCropper | None,
    truncations: list[str] | None = None,
    natives: list[dict[str, object]] | None = None,
    served: list[tuple[str, ...] | None] | None = None,
    lost: list[str] | None = None,
    split: list[str] | None = None,
) -> tuple[Region, ResourceUsage | None]:
    """Remplit une région de ses lignes — **en descendant** dans ses enfants.

    Un bloc composé (ALTO ``ComposedBlock``) porte ses lignes dans ses enfants, pas
    à son niveau. L'océriser lui-même accrochait le texte au parent, que la
    projection ne relit pas : elle lit ``leaf_regions()``. Le texte était donc
    produit puis **jeté sans un avertissement**.

    Le défaut a survécu parce que le corpus d'essai ne contenait aucun bloc
    composé ; la presse réelle en est pleine. C'est la même incohérence que celle
    documentée par ``LayoutPage.leaf_regions`` — des modules qui ne font pas le
    même parcours — à l'autre bout de la chaîne.
    """
    control.raise_if_cancelled()
    if region.regions:
        enfants: list[Region] = []
        usage = ResourceUsage()
        for enfant in region.regions:
            rempli, usage_enfant = _fill_region(
                enfant, page, page_image, recognizer, context, control, params,
                cropper, truncations, natives, served, lost, split,
            )
            enfants.append(rempli)
            usage = usage.merged_with(usage_enfant)
        return region.model_copy(update={"regions": tuple(enfants)}), usage

    if not region.lines and region_category(region.region_type) in TEXTLESS:
        return region, None
    region_image = _region_image(region, page, page_image, context, cropper)
    if region_image is None:
        if lost is not None:
            lost.append(f"région {region.id!r} : sans géométrie, non découpable")
        return region, None
    try:
        par_region = dict(params)
        par_region[REGION_TYPE_PARAM] = region.region_type or ""
        output = recognizer.execute(
            {ArtifactType.IMAGE: region_image}, par_region, context, control
        )
        lignes = _lignes_reconnues(output.artifacts, region, split)
        native = _read_native(output.artifacts, region)
    except EngineUnavailableError:
        raise
    except AdapterStepError as exc:
        logger.warning(
            "[fanout] région %r non reconnue (ignorée) : %s", region.id, exc
        )
        if lost is not None:
            lost.append(f"région {region.id!r} : {exc}")
        # Ignorée, mais ce qu'elle a fait facturer reste compté (P5f 7).
        return region, exc.billed
    if output.truncation is not None and truncations is not None:
        truncations.append(f"région {region.id!r} : {output.truncation}")
    if native is not None and natives is not None:
        natives.append({"region_id": region.id, "response": native})
    if served is not None:
        served.append(resolve_served(output.served_models, output.usage))
    return region.model_copy(update={"lines": lignes}), output.usage


def _read_native(
    outputs: Mapping[ArtifactType, Artifact], region: Region
) -> object | None:
    """La réponse native d'**une** région, lue tout de suite.

    Un reconnaisseur nomme ses fichiers par page, pas par région : la région
    suivante écrasera ce sidecar. Il se lit donc ici, comme le texte, sinon
    seule la réponse de la dernière région survivrait.
    """
    artifact = outputs.get(ArtifactType.NATIVE_JSON)
    if artifact is None or artifact.uri is None:
        return None
    try:
        response: object = json.loads(Path(artifact.uri).read_bytes())
    except (OSError, ValueError) as exc:
        raise AdapterStepError(
            f"fanout : réponse native illisible pour la région {region.id!r} : {exc}"
        ) from exc
    return response


def _lignes_reconnues(
    outputs: Mapping[ArtifactType, Artifact],
    region: Region,
    split: list[str] | None = None,
) -> tuple[Line, ...]:
    """Les lignes que le reconnaisseur a rendues — **plusieurs si il sait**.

    Un reconnaisseur qui déclare ``LAYOUT`` en sortie sait découper son bloc en
    lignes : on les greffe telles quelles. Celui qui ne déclare que ``RAW_TEXT``
    n'a qu'un texte à donner : **une ligne par ligne de ce texte** (les lignes
    blanches sautées, comme la projection les sautait), sans géométrie.

    **Second défaut, du même ordre (D-311).** Ce texte-là, une seule ligne
    l'emportait, sauts de ligne compris : Tesseract et un VLM rendent un bloc
    *avec* ses ``\\n``. Le texte projeté était juste, mais la correction
    structurée — dont le contrat est la ligne — refusait toute correction
    d'une « ligne » qui en contenait plusieurs, trois tentatives puis repli :
    sur une chaîne segmentation → Tesseract → ``saknussemm``, rien ne pouvait
    être corrigé, et l'appel au modèle était payé trois fois pour rien. Rien lu
    → aucune ligne, comme un sous-layout vide.

    **Le défaut que cette distinction ferme.** Le fan-off ne lisait que le texte
    plat, donc fabriquait *toujours* une ligne par région — non par choix, mais
    parce que le type ne permettait rien d'autre. Un ALTO de trois blocs sortait
    avec trois lignes pour une page qui en compte vingt : structurellement faux,
    illisible par un outil de relecture, et invisible à toute métrique de texte
    (le contenu, lui, était juste). C'est ce que NDNP évite en océrisant chaque
    région **en ALTO** plutôt qu'en chaîne.
    """
    layout = outputs.get(ArtifactType.LAYOUT)
    if layout is not None and layout.uri is not None:
        return _greffer(layout, region, split)
    lignes = [ligne for ligne in _read_text(outputs).splitlines() if ligne.strip()]
    return tuple(
        Line(id=f"{region.id}{_LINE_ID_SEPARATOR}l{rang}", text=ligne)
        for rang, ligne in enumerate(lignes, start=1)
    )


def _greffer(
    layout_artifact: Artifact, region: Region, split: list[str] | None = None
) -> tuple[Line, ...]:
    """Lignes d'un sous-layout de bloc → lignes de la région, **en repères page**.

    Deux traductions, et les oublier rendrait l'ALTO faux de deux façons :

    * **les coordonnées** sont relatives à la découpe, pas à la page. Sans le
      décalage, toutes les lignes de tous les blocs se superposeraient en haut à
      gauche ;
    * **les identifiants** viennent du moteur (``line_0``, ``line_1``…) et sont
      donc les mêmes d'un bloc à l'autre. Sans préfixe, deux lignes de blocs
      différents porteraient la même identité — et l'identité de ligne est
      précisément ce que la chaîne structurée existe pour préserver.

    **Une ligne qui en contient plusieurs** (``str.splitlines``) est **scindée** en
    une ligne par partie non blanche — ids ``<id de ligne>.<k>``, ``k`` ≥ 1, **sans
    géométrie ni mots** (la géométrie par ligne est inconnue) —, comme la branche
    ``RAW_TEXT`` (D-311) : la vue texte est inchangée, la ligne reste une ligne
    pour les consommateurs dont le contrat est la ligne, et rien n'est caché
    (``split`` reçoit un motif, l'étape porte l'issue informative ``line_split``).
    """
    try:
        sous = CanonicalLayout.model_validate_json(
            Path(layout_artifact.uri or "").read_bytes()
        )
    except (OSError, ValueError) as exc:
        raise AdapterStepError(
            f"fanout : sous-layout illisible pour la région {region.id!r} : {exc}"
        ) from exc
    origine = region.geometry.bbox if region.geometry else None
    dx = origine.x if origine else 0
    dy = origine.y if origine else 0
    out: list[Line] = []
    for page in sous.pages:
        for bloc in page.leaf_regions():
            for ligne in bloc.lines:
                decalee = _decalee(ligne, region.id, len(out), dx, dy)
                parties = ligne.text.splitlines()
                if ligne.text and parties != [ligne.text]:
                    out.extend(_scindee(decalee, parties))
                    if split is not None:
                        split.append(f"région {region.id!r} : ligne {decalee.id!r}")
                else:
                    out.append(decalee)
    if not out:
        # Le moteur a rendu une mise en page vide : une région sans ligne est un
        # fait (bloc illisible), pas une erreur. La rendre vide le dit ; inventer
        # une ligne vide ferait croire à une lecture.
        return ()
    return tuple(out)


def _scindee(ligne: Line, parties: list[str]) -> list[Line]:
    """Une ligne par partie non blanche de ``parties``, ``<id>.<k>`` (``k`` de 1)."""
    return [
        Line(id=f"{ligne.id}{_LINE_ID_SEPARATOR}{k}", text=texte)
        for k, texte in enumerate((p for p in parties if p.strip()), start=1)
    ]


def _decalee(ligne: Line, region_id: str, rang: int, dx: int, dy: int) -> Line:
    geometrie = ligne.geometry
    if geometrie is not None and geometrie.bbox is not None:
        boite = geometrie.bbox
        decalee = boite.model_copy(update={"x": boite.x + dx, "y": boite.y + dy})
        geometrie = geometrie.model_copy(update={"bbox": decalee})
    identifiant = f"{region_id}{_LINE_ID_SEPARATOR}{ligne.id or f'l{rang + 1}'}"
    return ligne.model_copy(update={"id": identifiant, "geometry": geometrie})


def _read_text(outputs: Mapping[ArtifactType, Artifact]) -> str:
    artifact = outputs.get(ArtifactType.RAW_TEXT)
    if artifact is None or artifact.uri is None:
        raise AdapterStepError("fanout : reconnaissance sans RAW_TEXT exploitable.")
    try:
        return Path(artifact.uri).read_text(encoding="utf-8")
    except OSError as exc:
        raise AdapterStepError(f"fanout : texte de région illisible : {exc}") from exc


def execute_region_fanout(
    *,
    layout_artifact: Artifact,
    page_image: Artifact,
    recognizer: Module,
    context: RunContext,
    control: RunControl,
    params: Mapping[str, ParamValue] | None = None,
    cropper: RegionCropper | None = None,
) -> StepOutput:
    """Étage *reconnaissance par région* prêt pour l'exécuteur déclaratif.

    Charge le ``LAYOUT`` (régions seules) depuis son artefact, remplit par
    fan-out, **persiste** le ``LAYOUT`` rempli (JSON) dans le workspace et
    renvoie le ``StepOutput`` attendu par ``PipelineExecutor`` (qui estampille
    ensuite la provenance) — ``usage`` somme les jetons des N reconnaissances.

    Un reconnaisseur distant fait **un appel par région** : le sidecar
    ``NATIVE_JSON`` de l'étape les réunit tous, ``{"regions": [{"region_id",
    "response"}]}`` dans l'ordre de lecture (une région en échec n'y figure pas).
    Aucun sidecar si aucune région n'en a publié.
    """
    if layout_artifact.uri is None:
        raise AdapterStepError("fanout : artefact LAYOUT d'entrée sans URI.")
    try:
        layout = CanonicalLayout.model_validate_json(
            Path(layout_artifact.uri).read_bytes()
        )
    except (OSError, ValueError) as exc:
        raise AdapterStepError(f"fanout : LAYOUT d'entrée illisible : {exc}") from exc
    coupures: list[str] = []
    reponses: list[dict[str, object]] = []
    servis: list[tuple[str, ...] | None] = []
    perdues: list[str] = []
    scindees: list[str] = []
    filled, usage = run_region_fanout(
        layout=layout,
        page_image=page_image,
        recognizer=recognizer,
        context=context,
        control=control,
        params=params,
        cropper=cropper,
        truncations=coupures,
        natives=reponses,
        served=servis,
        lost=perdues,
        split=scindees,
    )
    payload = filled.model_dump_json().encode("utf-8")
    out_dir = (
        Path(context.workspace_uri)
        if context.workspace_uri
        else Path(layout_artifact.uri).parent
    )
    stem = context.document_id.replace("/", "_")
    out_path = out_dir / f"{stem}.filled.layout.json"
    out_path.write_bytes(payload)
    artifacts = {
        ArtifactType.LAYOUT: Artifact(
            id=f"{context.document_id}:fanout:layout",
            document_id=context.document_id,
            type=ArtifactType.LAYOUT,
            uri=str(out_path),
            content_hash=compute_content_hash(payload),
        )
    }
    if reponses:
        natif = native_json_bytes({"regions": reponses})
        natif_path = out_dir / f"{stem}.fanout.native.json"
        natif_path.write_bytes(natif)
        artifacts[ArtifactType.NATIVE_JSON] = Artifact(
            id=f"{context.document_id}:fanout:native_json",
            document_id=context.document_id,
            type=ArtifactType.NATIVE_JSON,
            uri=str(natif_path),
            content_hash=compute_content_hash(natif),
        )
    return StepOutput(
        artifacts=artifacts,
        usage=usage,
        truncation="; ".join(coupures) or None,
        served_models=combine_served(servis),
        # La part manquante est **déclarée** : une page dont des régions ont été
        # perdues n'est pas une page complète (§ 2.1 f).
        partial=_lost_summary(perdues),
        line_split=bool(scindees),
    )


#: Régions nommées au plus dans le motif d'une étape partielle.
_LOST_SHOWN = 3


def _lost_summary(lost: list[str]) -> str | None:
    """« 2 région(s) perdue(s) : … » — ``None`` si aucune ne l'est."""
    if not lost:
        return None
    shown = " ; ".join(lost[:_LOST_SHOWN])
    more = f" (+{len(lost) - _LOST_SHOWN})" if len(lost) > _LOST_SHOWN else ""
    return f"{len(lost)} région(s) perdue(s) — {shown}{more}"


__all__ = [
    "REGION_TYPE_PARAM",
    "RegionCropper",
    "execute_region_fanout",
    "run_region_fanout",
]
