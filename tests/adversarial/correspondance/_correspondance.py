"""Outillage de la tranche 4 (K5, appariement unique, régions et empans).

Un seul endroit où l'on renomme quand l'implémentation choisit un autre nom que
celui que le contrat laisse libre. Rien ici ne calcule ce que les tests
vérifient avec la fonction de Cinoc : les **oracles** (énumération exhaustive de
tous les couplages, ``Fraction``, ``scipy``) sont écrits ici, indépendamment de
``cinoc.evaluation``.

**Ce que le contrat fixe** (``CONTRATS.md`` § 2.4, M4, M5, M7, M8) et que les
tests lisent par son nom :

- les métriques ``region_cer``, ``region_detection``, ``reading_order_tau``,
  ``line_identity_cer``, ``line_identity_coverage``, ``ner_f1``,
  ``ner_f1_exact`` (résolues dans le registre de métriques, jamais par un import
  de module) ;
- les statistiques ``ErrorCounts(errors, reference_length)``,
  ``MatchCounts(tp, fp, fn)``, ``Proportion(count, total)`` ;
- ``OrderGroup(ordered, members)`` et ``LayoutPage.reading_order :
  tuple[str | OrderGroup, ...]`` (``domain``) ;
- ``preserves_region_ids`` (attribut déclaré par un ``Module``, couche 4) ;
- ``formats.layout_text`` (la projection unique), l'étiquette ``order_by_id``,
  le motif ``regions_inherited``, le signalement ``ref_overlap`` ;
- l'admissibilité ``2·|∩| ≥ |∪|`` (O2, inclusive), θ_m = 0,5 ;
- l'objectif lexicographique (nb de paires admissibles, Σ IoU, Σ distance
  d'édition, ordre géométrique canonique).

**Ce qu'il ne fixe pas**, centralisé ici (« forme attendue », renommable en un
seul endroit sans toucher aux attendus) :

- où vit la fonction d'appariement : les tests passent par les métriques, qui
  sont l'API publique, jamais par la fonction elle-même ;
- le canal par lequel l'évaluation apprend qu'une filiation est vérifiée : les
  tests de filiation montent un vrai run (``alto_source`` puis une brique
  déclarée ``preserves_region_ids``), seule façon de ne rien supposer ;
- où le ``RunResult`` publie le motif ``regions_inherited``, ``ref_overlap`` et
  l'étiquette ``order_by_id`` : ``publie`` cherche la chaîne dans la sérialisation
  du résultat ou de l'observation (par la structure, pas par un nom de champ) ;
- le nom et la signature de la projection unique : ``projection_unique`` prend
  ``cinoc.formats.layout_text`` (module, ou fonction du même nom) ;
- la forme que prend le groupe d'ordre à la racine d'un PAGE (``(OrderGroup,)``
  ou la suite à plat) : les tests comparent la **relation d'ordre** qu'il
  représente (``paires_ordonnees``), jamais le tuple.
"""

from __future__ import annotations

import importlib
import inspect
import json
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
)
from cinoc.domain.pipeline import INITIAL_STEP_ID, PipelineSpec, PipelineStep
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.metric import DocumentMetric, Observation
from cinoc.evaluation.registry import MetricRegistry, register_default_metrics
from cinoc.evaluation.result import MetricScore, RunResult
from tests.adversarial._contrat import ContratNonImplemente
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.etape._etape import Brique, lancer

#: ``(x0, y0, x1, y1)`` en pixels entiers, dans le repère de **sa** page.
Boite = tuple[int, int, int, int]
#: La même, en repère commun (``Fraction`` : relatif à la page).
BoiteRelative = tuple[Fraction, Fraction, Fraction, Fraction]


# --------------------------------------------------------------------------
# Construire des mises en page
# --------------------------------------------------------------------------


def region(
    identifiant: str,
    boite: Boite | None,
    texte: str | None = None,
    *,
    ligne: str | None = None,
) -> Region:
    """Une région à une ligne (``texte``) ; ``ligne`` : identifiant de la ligne
    (défaut ``<id>.l1``), qui porte la géométrie de la région."""
    geometrie = (
        None
        if boite is None
        else Geometry(
            bbox=BBox(
                x=boite[0],
                y=boite[1],
                width=boite[2] - boite[0],
                height=boite[3] - boite[1],
            )
        )
    )
    lignes = (
        ()
        if texte is None
        else (Line(id=ligne or f"{identifiant}.l1", text=texte, geometry=geometrie),)
    )
    return Region(id=identifiant, geometry=geometrie, lines=lignes)


def page(
    regions: Sequence[Region],
    largeur: int = 100,
    hauteur: int = 100,
    ordre: tuple[Any, ...] | None = None,
) -> LayoutPage:
    return LayoutPage(
        width=largeur,
        height=hauteur,
        regions=tuple(regions),
        reading_order=tuple(r.id for r in regions) if ordre is None else ordre,
    )


def mise_en_page(*pages: LayoutPage) -> CanonicalLayout:
    return CanonicalLayout(pages=pages)


def une_page(
    regions: Iterable[tuple[str, Boite, str | None]],
    largeur: int = 100,
    hauteur: int = 100,
    ordre: tuple[Any, ...] | None = None,
) -> CanonicalLayout:
    """Une mise en page à une page : ``(id, boîte, texte)`` par région."""
    return mise_en_page(
        page([region(i, b, t) for i, b, t in regions], largeur, hauteur, ordre)
    )


# --------------------------------------------------------------------------
# Lire une métrique par son nom (registre public)
# --------------------------------------------------------------------------

_REGISTRE: MetricRegistry | None = None


def metrique(nom: str) -> DocumentMetric:
    """La métrique ``nom`` du registre par défaut (jamais un import de module :
    l'implémentation de la tranche peut déplacer le code, pas le nom)."""
    global _REGISTRE
    if _REGISTRE is None:
        _REGISTRE = MetricRegistry()
        register_default_metrics(_REGISTRE)
    trouvee = _REGISTRE.document_metric(nom)
    if trouvee is None:
        raise ContratNonImplemente(
            f"métrique {nom!r} absente du registre (CONTRATS.md § 2.4)"
        )
    return trouvee


def observer(
    nom: str, ref: object, hyp: object, *, partiel: bool = False
) -> Observation | None:
    """``Observation`` de la métrique, ou ``None`` : « non applicable »."""
    return metrique(nom).fn(
        DocContext(document_id="d", reference=ref, hypothesis=hyp, partial=partiel)
    )


def detection(ref: CanonicalLayout, hyp: CanonicalLayout) -> tuple[int, int, int]:
    """``(tp, fp, fn)`` de ``region_detection``."""
    obs = observer("region_detection", ref, hyp)
    assert obs is not None, "region_detection non applicable"
    return obs.stat.tp, obs.stat.fp, obs.stat.fn  # type: ignore[union-attr]


def erreurs_region_cer(ref: CanonicalLayout, hyp: CanonicalLayout) -> tuple[int, int]:
    """``(errors, reference_length)`` de ``region_cer``."""
    obs = observer("region_cer", ref, hyp)
    assert obs is not None, "region_cer non applicable"
    return obs.stat.errors, obs.stat.reference_length  # type: ignore[union-attr]


def tau(ref: CanonicalLayout, hyp: CanonicalLayout) -> tuple[int, int] | None:
    """``(discordantes, paires ordonnées par la référence)`` de
    ``reading_order_tau``, ou ``None`` si la métrique ne s'applique pas."""
    obs = observer("reading_order_tau", ref, hyp)
    if obs is None:
        return None
    return obs.stat.count, obs.stat.total  # type: ignore[union-attr]


# --------------------------------------------------------------------------
# Oracle indépendant : l'énumération exhaustive de tous les couplages
# --------------------------------------------------------------------------


def levenshtein(a: str, b: str) -> int:
    """Distance d'édition de référence, écrite à la main."""
    precedent = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        courant = [i]
        for j, cb in enumerate(b, 1):
            courant.append(
                min(precedent[j] + 1, courant[j - 1] + 1, precedent[j - 1] + (ca != cb))
            )
        precedent = courant
    return precedent[-1]


def relative(boite: Boite, largeur: int, hauteur: int) -> BoiteRelative:
    """Repère commun exact : les coordonnées divisées par les dimensions de la
    page, en ``Fraction`` (jamais en flottant)."""
    x0, y0, x1, y1 = boite
    return (
        Fraction(x0, largeur),
        Fraction(y0, hauteur),
        Fraction(x1, largeur),
        Fraction(y1, hauteur),
    )


def _inter(a: BoiteRelative, b: BoiteRelative) -> Fraction:
    return max(Fraction(0), min(a[2], b[2]) - max(a[0], b[0])) * max(
        Fraction(0), min(a[3], b[3]) - max(a[1], b[1])
    )


def _aire(a: BoiteRelative) -> Fraction:
    return (a[2] - a[0]) * (a[3] - a[1])


def union(a: BoiteRelative, b: BoiteRelative) -> Fraction:
    return _aire(a) + _aire(b) - _inter(a, b)


def admissible(a: BoiteRelative, b: BoiteRelative) -> bool:
    """O2, inclusive : ``2·|∩| ≥ |∪|`` en arithmétique exacte."""
    u = union(a, b)
    return u > 0 and 2 * _inter(a, b) >= u


def iou(a: BoiteRelative, b: BoiteRelative) -> Fraction:
    return _inter(a, b) / union(a, b)


@dataclass(frozen=True)
class Item:
    """Un objet à apparier : sa boîte (repère commun) et son texte (ou ``None``)."""

    boite: BoiteRelative
    texte: str | None = None


def couplages(
    admis: Iterable[tuple[int, int]],
) -> Iterator[tuple[tuple[int, int], ...]]:
    """**Tous** les ensembles de paires admissibles sans partage d'élément."""
    paires = sorted(admis)

    def rec(
        k: int,
        ref_pris: frozenset[int],
        hyp_pris: frozenset[int],
        courant: list[tuple[int, int]],
    ) -> Iterator[tuple[tuple[int, int], ...]]:
        if k == len(paires):
            yield tuple(courant)
            return
        yield from rec(k + 1, ref_pris, hyp_pris, courant)
        i, j = paires[k]
        if i not in ref_pris and j not in hyp_pris:
            courant.append((i, j))
            yield from rec(k + 1, ref_pris | {i}, hyp_pris | {j}, courant)
            courant.pop()

    yield from rec(0, frozenset(), frozenset(), [])


def _cle(
    refs: Sequence[Item], hyps: Sequence[Item], paires: Sequence[tuple[int, int]]
) -> tuple[int, Fraction, int]:
    """La clé lexicographique de § 2.4 a (étape 2), à **maximiser** :
    nombre de paires admissibles, Σ IoU, − Σ distance d'édition (quand il y a du
    texte des deux côtés)."""
    somme_iou = sum((iou(refs[i].boite, hyps[j].boite) for i, j in paires), Fraction(0))
    distance = sum(
        levenshtein(refs[i].texte, hyps[j].texte)  # type: ignore[arg-type]
        for i, j in paires
        if refs[i].texte is not None and hyps[j].texte is not None
    )
    return len(paires), somme_iou, -distance


def tous_les_couplages(
    refs: Sequence[Item],
    hyps: Sequence[Item],
    compatible: Callable[[int, int], bool] | None = None,
) -> list[tuple[tuple[int, int, Fraction], tuple[tuple[int, int], ...]]]:
    """Chaque couplage avec sa clé (nb, Σ IoU, − Σ distance), triés du meilleur
    au moins bon."""
    admis = [
        (i, j)
        for i, r in enumerate(refs)
        for j, h in enumerate(hyps)
        if admissible(r.boite, h.boite) and (compatible is None or compatible(i, j))
    ]
    evalues = [(_cle(refs, hyps, p), p) for p in couplages(admis)]
    evalues.sort(key=lambda e: e[0], reverse=True)
    return evalues  # type: ignore[return-value]


def optima(
    refs: Sequence[Item],
    hyps: Sequence[Item],
    compatible: Callable[[int, int], bool] | None = None,
) -> list[tuple[tuple[int, int], ...]]:
    """Les couplages optimaux de l'objectif lexicographique (nb, Σ IoU,
    − Σ distance) : tous ceux qui partagent la meilleure clé. Plusieurs
    optima = ex æquo résiduels, que le quatrième critère (ordre géométrique
    canonique) départage."""
    evalues = tous_les_couplages(refs, hyps, compatible)
    meilleur = evalues[0][0]
    return [p for cle, p in evalues if cle == meilleur]


def erreurs_possibles(
    refs: Sequence[Item], hyps: Sequence[Item], paires: Sequence[tuple[int, int]]
) -> int:
    """M4 : éditions sur les paires + texte d'hypothèse non apparié + texte de
    référence non apparié."""
    pris_r = {i for i, _ in paires}
    pris_h = {j for _, j in paires}
    return (
        sum(levenshtein(refs[i].texte or "", hyps[j].texte or "") for i, j in paires)
        + sum(len(r.texte or "") for i, r in enumerate(refs) if i not in pris_r)
        + sum(len(h.texte or "") for j, h in enumerate(hyps) if j not in pris_h)
    )


def items(
    regions: Iterable[tuple[str, Boite, str | None]],
    largeur: int = 100,
    hauteur: int = 100,
) -> list[Item]:
    return [Item(relative(b, largeur, hauteur), t) for _, b, t in regions]


def attendu_page(
    ref: Sequence[tuple[str, Boite, str | None]],
    hyp: Sequence[tuple[str, Boite, str | None]],
    largeur: int = 100,
    hauteur: int = 100,
) -> tuple[tuple[int, int, int], set[int], int]:
    """Ce que l'énumération exhaustive impose pour **une** page.

    Renvoie ``((tp, fp, fn), {valeurs possibles de errors}, reference_length)`` :
    ``tp`` est le même pour tous les optima ; ``errors`` peut différer entre
    optima ex æquo, que l'ordre géométrique canonique départage — on exige
    seulement que la valeur publiée soit l'une d'elles.
    """
    refs = items(ref, largeur, hauteur)
    hyps = items(hyp, largeur, hauteur)
    meilleurs = optima(refs, hyps)
    n = len(meilleurs[0])
    return (
        (n, len(hyps) - n, len(refs) - n),
        {erreurs_possibles(refs, hyps, p) for p in meilleurs},
        sum(len(r.texte or "") for r in refs),
    )


# --------------------------------------------------------------------------
# Ordre partiel : la relation que représente un ``reading_order``
# --------------------------------------------------------------------------


def feuilles(element: Any) -> list[str]:
    """Les identifiants de région d'un élément d'ordre (id, ou groupe)."""
    if isinstance(element, str):
        return [element]
    return [f for m in element.members for f in feuilles(m)]


def paires_ordonnees(ordre: Sequence[Any]) -> set[tuple[str, str]]:
    """``{(a, b)}`` : les paires que la référence **ordonne** (a avant b).

    Lecture de ``tuple[str | OrderGroup, ...]`` (§ 2.4 b) : la suite racine est
    ordonnée ; un groupe ordonné ordonne ses membres entre eux ; un groupe non
    ordonné n'ordonne aucun de ses membres entre eux (mais ordonne chacun
    d'eux par rapport à ce qui est avant ou après le groupe).
    """

    def rel(elements: Sequence[Any], ordonne: bool) -> set[tuple[str, str]]:
        sortie: set[tuple[str, str]] = set()
        for e in elements:
            if not isinstance(e, str):
                sortie |= rel(e.members, e.ordered)
        if ordonne:
            for i, a in enumerate(elements):
                for b in elements[i + 1 :]:
                    sortie |= {(x, y) for x in feuilles(a) for y in feuilles(b)}
        return sortie

    return rel(ordre, True)


def exiger_order_group() -> type:
    """``OrderGroup`` (``domain``, § 2.4 b), ou ``ContratNonImplemente``."""
    import cinoc.domain.layout as domaine

    if not hasattr(domaine, "OrderGroup"):
        raise ContratNonImplemente(
            "cinoc.domain.layout.OrderGroup absent (CONTRATS.md § 2.4 b : "
            "`OrderGroup(ordered, members)` en domain)"
        )
    return domaine.OrderGroup  # type: ignore[no-any-return]


# --------------------------------------------------------------------------
# Projection unique (formats.layout_text)
# --------------------------------------------------------------------------


def projection_unique() -> Callable[[CanonicalLayout], str]:
    """``cinoc.formats.layout_text`` (§ 2.4 « Autres » : l'unique projection).

    Le contrat nomme ``formats.layout_text`` sans dire si c'est un module ou
    une fonction : on accepte les deux, et dans un module la fonction du même
    nom, sinon sa seule fonction publique (par la structure).
    """
    try:
        objet: Any = importlib.import_module("cinoc.formats.layout_text")
    except ModuleNotFoundError:
        formats = importlib.import_module("cinoc.formats")
        objet = getattr(formats, "layout_text", None)
        if objet is None:
            raise ContratNonImplemente(
                "cinoc.formats.layout_text absent (CONTRATS.md § 2.4 « Autres » : "
                "`formats.layout_text` est l'unique projection)"
            ) from None
    if inspect.ismodule(objet):
        candidate = getattr(objet, "layout_text", None)
        if not callable(candidate):
            publiques = [
                f
                for nom, f in vars(objet).items()
                if inspect.isfunction(f)
                and not nom.startswith("_")
                and f.__module__ == objet.__name__
            ]
            if len(publiques) != 1:
                raise ContratNonImplemente(
                    "cinoc.formats.layout_text : fonction de projection introuvable "
                    f"(publiques : {[f.__name__ for f in publiques]})"
                )
            candidate = publiques[0]
        objet = candidate
    obligatoires = [
        p
        for p in inspect.signature(objet).parameters.values()
        if p.default is inspect.Parameter.empty
        and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
    ]

    def appeler(layout: CanonicalLayout) -> str:
        texte = objet(layout) if len(obligatoires) <= 1 else objet(layout, {})
        assert isinstance(texte, str), (
            f"la projection rend {type(texte).__name__}, pas un texte"
        )
        return texte

    return appeler


# --------------------------------------------------------------------------
# Un vrai run : ALTO de vérité terrain, ``alto_source``, briques
# --------------------------------------------------------------------------


def alto(
    regions: Sequence[tuple[str, Boite, str]], largeur: int = 100, hauteur: int = 100
) -> bytes:
    """ALTO v4 : un ``TextBlock`` (identifié) et une ``TextLine`` (identifiée,
    de la boîte du bloc) par région ; le texte est écrit mot à mot, séparé par
    des ``SP``, comme le fait un ALTO réel."""
    blocs = []
    for rid, (x0, y0, x1, y1), texte in regions:
        mots = texte.split(" ")
        chaine = "<SP/>".join(f'<String CONTENT="{m}"/>' for m in mots)
        geo = f'HPOS="{x0}" VPOS="{y0}" WIDTH="{x1 - x0}" HEIGHT="{y1 - y0}"'
        blocs.append(
            f'<TextBlock ID="{rid}" {geo}><TextLine ID="{rid}.l1" {geo}>{chaine}'
            "</TextLine></TextBlock>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<alto xmlns="http://www.loc.gov/standards/alto/ns-v4#"><Layout>'
        f'<Page ID="P1" WIDTH="{largeur}" HEIGHT="{hauteur}" PHYSICAL_IMG_NR="1">'
        f'<PrintSpace HPOS="0" VPOS="0" WIDTH="{largeur}" HEIGHT="{hauteur}">'
        + "".join(blocs)
        + "</PrintSpace></Page></Layout></alto>"
    ).encode()


def mise_en_page_json(layout: CanonicalLayout) -> bytes:
    return layout.model_dump_json().encode("utf-8")


class BriqueFiliale(Brique):
    """Brique ``LAYOUT → LAYOUT`` qui **déclare** conserver les identifiants de
    région (``preserves_region_ids``, § 2.4 a, couche 4)."""

    preserves_region_ids = True


def transformation(
    f: Callable[[CanonicalLayout], CanonicalLayout],
) -> Callable[[Any], bytes]:
    """Le ``contenu`` d'une brique ``LAYOUT → LAYOUT`` : lit le layout d'entrée
    (JSON), le transforme, le réécrit."""

    def contenu(appel: Any) -> bytes:
        entree = CanonicalLayout.model_validate_json(appel.entree(T.LAYOUT))
        return mise_en_page_json(f(entree))

    return contenu


def lire_layout(octets: bytes) -> CanonicalLayout:
    return CanonicalLayout.model_validate_json(octets)


def decale_regions(
    layout: CanonicalLayout, nouvelles: dict[str, tuple[Boite, str]]
) -> CanonicalLayout:
    """``layout`` dont les régions listées prennent une autre boîte et un autre
    texte (les autres sont inchangées)."""
    pages = []
    for p in layout.pages:
        regions = []
        for r in p.regions:
            if r.id in nouvelles:
                boite, texte = nouvelles[r.id]
                regions.append(
                    region(r.id, boite, texte, ligne=r.lines[0].id if r.lines else None)
                )
            else:
                regions.append(r)
        pages.append(p.model_copy(update={"regions": tuple(regions)}))
    return layout.model_copy(update={"pages": tuple(pages)})


@dataclass
class Campagne:
    resultat: RunResult
    pipeline: str = "p"
    document: str = "d1"
    vue: str = "structure"

    def score(self, metrique_: str) -> MetricScore:
        for entree in self.resultat.documents:
            if (entree.pipeline, entree.document_id, entree.view) == (
                self.pipeline,
                self.document,
                self.vue,
            ):
                for s in entree.scores:
                    if s.metric == metrique_:
                        return s
        raise AssertionError(f"aucune observation {metrique_!r} pour {self.document!r}")

    def comptes_region_cer(self) -> tuple[int, int]:
        s = self.score("region_cer")
        assert s.stat is not None, f"region_cer non notée : {s.model_dump_json()}"
        return s.stat.errors, s.stat.reference_length  # type: ignore[union-attr]

    def comptes_detection(self) -> tuple[int, int, int]:
        s = self.score("region_detection")
        assert s.stat is not None, f"region_detection non notée : {s.model_dump_json()}"
        return s.stat.tp, s.stat.fp, s.stat.fn  # type: ignore[union-attr]


def publie(chaine: str, *objets: object) -> bool:
    """Vrai si ``chaine`` figure dans la sérialisation d'un des ``objets`` (le
    contrat nomme le motif, pas le champ qui le porte)."""
    for o in objets:
        texte = (
            o.model_dump_json()  # type: ignore[attr-defined]
            if hasattr(o, "model_dump_json")
            else json.dumps(o, default=str)
        )
        if chaine in texte:
            return True
    return False


def monter(
    tmp_path: Path,
    *,
    verite: bytes,
    pipeline_: PipelineSpec,
    briques: Sequence[Brique],
    metriques: Sequence[str] = ("region_cer", "region_detection"),
    vue: str = "structure",
    nom_vt: str = "d1.xml",
) -> Campagne:
    """Un document ``d1`` dont la vérité terrain (LAYOUT) est l'ALTO ``verite``,
    rangé ``<stem>.xml`` près de l'image : l'endroit où ``alto_source`` le lit."""
    from cinoc.domain.corpus import CorpusSpec
    from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
    from cinoc.domain.run_spec import RunSpec

    tmp_path.mkdir(parents=True, exist_ok=True)
    image = tmp_path / "d1.png"
    image.write_bytes(b"\x89PNG stub d1")
    gt = tmp_path / nom_vt
    gt.write_bytes(verite)
    document = DocumentRef(
        id="d1",
        image_uri=str(image),
        ground_truths=(GroundTruthRef(type=T.LAYOUT, uri=str(gt)),),
    )
    spec = RunSpec(
        run_id="ce-correspondance",
        corpus=CorpusSpec(name="ce", documents=(document,)),
        pipelines=(pipeline_,),
        evaluation=EvaluationSpec(
            views=(
                EvaluationView(
                    name=vue,
                    candidate_types=frozenset({T.LAYOUT}),
                    metric_names=tuple(metriques),
                ),
            )
        ),
    )
    return Campagne(
        resultat=lancer(spec, list(briques)), pipeline=pipeline_.name, vue=vue
    )


def etape_source() -> PipelineStep:
    """``alto_source`` : lit l'ALTO voisin de l'image — la vérité terrain même."""
    return PipelineStep(
        id="source",
        kind="layout_source",
        adapter_name="alto_source",
        input_types=(T.IMAGE,),
        output_types=(T.LAYOUT,),
        inputs_from={T.IMAGE: INITIAL_STEP_ID},
    )


def etape_layout(identifiant: str, brique: Brique, depuis: str | None) -> PipelineStep:
    """Une étape de la brique ``brique`` ; ``depuis`` : l'étape dont elle lit le
    ``LAYOUT`` (``None`` pour une brique qui part de l'image)."""
    if brique.in_type is T.IMAGE:
        return PipelineStep(
            id=identifiant,
            kind="segmentation",
            adapter_name=brique.name,
            input_types=(T.IMAGE,),
            output_types=(T.LAYOUT,),
        )
    return PipelineStep(
        id=identifiant,
        kind="correction",
        adapter_name=brique.name,
        input_types=(T.LAYOUT,),
        output_types=(T.LAYOUT,),
        inputs_from={T.LAYOUT: depuis or "source"},
    )


def chaine_filiale(brique: Brique, nom: str = "p") -> PipelineSpec:
    """``alto_source → brique`` : la chaîne consomme la vérité terrain."""
    return PipelineSpec(
        name=nom,
        initial_inputs=(T.IMAGE,),
        steps=(etape_source(), etape_layout("brique", brique, "source")),
    )


def chaine_independante(brique: Brique, nom: str = "p") -> PipelineSpec:
    """``IMAGE → brique`` : un segmenteur qui ne lit jamais la vérité terrain."""
    return PipelineSpec(
        name=nom,
        initial_inputs=(T.IMAGE,),
        steps=(etape_layout("brique", brique, None),),
    )


def brique_layout(
    nom: str,
    contenu: Callable[[Any], bytes],
    *,
    entree: Any = None,
    declare: bool | None = None,
) -> Brique:
    """Une brique ``entree → LAYOUT`` (``entree`` : ``T.IMAGE`` ou ``T.LAYOUT``).

    ``declare`` : ``True`` → ``preserves_region_ids = True`` ; ``False`` → le
    même attribut à ``False`` ; ``None`` → attribut **absent** (un module écrit
    avant la déclaration)."""
    classe = {True: BriqueFiliale, False: _BriqueNonFiliale, None: Brique}[declare]
    return classe(  # type: ignore[no-any-return]
        name=nom,
        contenu=contenu,  # type: ignore[arg-type]
        in_type=entree if entree is not None else T.IMAGE,
        out_type=T.LAYOUT,
    )


class _BriqueNonFiliale(Brique):
    preserves_region_ids = False


def monter_projection(
    tmp_path: Path,
    *,
    verite: bytes,
    pipeline_: PipelineSpec,
    briques: Sequence[Brique],
    profils: Sequence[str | None],
    nom_vt: str = "d1.gt.json",
    adapter_kwargs: dict[str, dict[str, str | int | float | bool]] | None = None,
) -> RunResult:
    """Un run dont la vérité terrain est une mise en page (``verite``) notée au
    **texte** : une vue par profil de normalisation, qui projette la VT
    (``layout_to_text``) puis calcule le ``cer`` du candidat ``RAW_TEXT``."""
    from cinoc.domain.corpus import CorpusSpec
    from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
    from cinoc.domain.projection import ProjectionSpec
    from cinoc.domain.run_spec import RunSpec

    tmp_path.mkdir(parents=True, exist_ok=True)
    image = tmp_path / "d1.png"
    image.write_bytes(b"\x89PNG stub d1")
    gt = tmp_path / nom_vt
    gt.write_bytes(verite)
    document = DocumentRef(
        id="d1",
        image_uri=str(image),
        ground_truths=(GroundTruthRef(type=T.LAYOUT, uri=str(gt)),),
    )
    vues = tuple(
        EvaluationView(
            name=f"vue_{profil}",
            candidate_types=frozenset({T.RAW_TEXT}),
            projection=ProjectionSpec(
                source_type=T.LAYOUT,
                target_type=T.RAW_TEXT,
                projector_name="layout_to_text",
            ),
            normalization_profile=profil,
            metric_names=("cer",),
        )
        for profil in profils
    )
    spec = RunSpec(
        run_id="ce-projection",
        corpus=CorpusSpec(name="ce", documents=(document,)),
        pipelines=(pipeline_,),
        evaluation=EvaluationSpec(views=vues),
        adapter_kwargs=adapter_kwargs or {},
    )
    return lancer(spec, list(briques))
