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

**Ce que § 2.4 d fixe en plus** (30/11, précisions de la tranche 4) :
``regions_inherited`` (valeur d'``Applicability``, niveau chaîne),
``region_ref_overlap`` / ``region_merge_rate`` / ``region_split_rate`` (famille
``proportion``), ``MetricScore.qualifiers`` (``order_by_id``), le séparateur
``\\n``, ``cinoc.formats.layout_text.layout_text(layout) -> str``, l'issue
``line_split``, la condition 1 sur les octets de la VT.

**Ce qu'il ne fixe toujours pas**, centralisé ici (renommable en un seul
endroit) :

- où vit la fonction d'appariement : les tests passent par les métriques, qui
  sont l'API publique ;
- le canal de la filiation côté évaluation : les tests montent un vrai run
  (``alto_source`` puis une brique déclarée ``preserves_region_ids``) ;
- ``publie`` : cherche une chaîne dans la sérialisation d'un résultat ;
- la forme du tuple à la racine d'un PAGE à groupes : les tests comparent la
  **relation d'ordre** (``paires_ordonnees``) ou, pour les trois formes que § 2.4 d
  fixe, le tuple exact.
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations, permutations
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

#: Les cinq boîtes voisines des tests denses (beaucoup d'ex æquo).
BASE_BOITES = [
    (0, 0, 10, 10),
    (0, 0, 10, 11),
    (0, 0, 11, 10),
    (0, 1, 10, 11),
    (1, 0, 11, 10),
]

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
    #: rang de la région dans la linéarisation N7 de son côté (dernier composant de
    #: la clé du critère 4, § 2.4 d) : invariant par permutation des déclarations.
    rang: int = 0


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
    nombre de paires admissibles, Σ IoU, − Σ distance d'édition. Un texte absent
    vaut ``""`` (§ 2.4 d, quatrième complément) : une région sans ligne n'a pas
    « distance 0 » avec tout le monde."""
    somme_iou = sum((iou(refs[i].boite, hyps[j].boite) for i, j in paires), Fraction(0))
    distance = sum(
        levenshtein(refs[i].texte or "", hyps[j].texte or "") for i, j in paires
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
    ordre: Sequence[str] | None = None,
) -> list[Item]:
    """Les items d'une page, avec leur **rang N7** : les régions que ``ordre``
    nomme d'abord, dans cet ordre ; puis les autres par (y0, x0, id). Jamais
    l'ordre de déclaration (§ 2.4 b et d). Les boîtes de ces tests sont toutes
    localisées."""
    regions = list(regions)
    nommees = list(ordre) if ordre is not None else []
    libres = sorted(
        (i for i, _, _ in regions if i not in nommees),
        key=lambda i: (
            next(b[1] for j, b, _ in regions if j == i),
            next(b[0] for j, b, _ in regions if j == i),
            i,
        ),
    )
    rang = {nom: k for k, nom in enumerate([*nommees, *libres])}
    return [Item(relative(b, largeur, hauteur), t, rang[i]) for i, b, t in regions]


def _cle_canonique(
    item: Item,
) -> tuple[Fraction, Fraction, Fraction, Fraction, str, int]:
    """clé(r) = (y0, x0, y1, x1, texte, rang N7) d'une région d'une page (§ 2.4 d,
    critère 4 et son complément) ; texte absent = ``""``. ``Item.boite`` est
    ``(x0, y0, x1, y1)``."""
    x0, y0, x1, y1 = item.boite
    return (y0, x0, y1, x1, item.texte or "", item.rang)


def optimum_canonique(
    refs: Sequence[Item],
    hyps: Sequence[Item],
    compatible: Callable[[int, int], bool] | None = None,
) -> tuple[tuple[int, int], ...]:
    """L'appariement **unique** (à régions de même clé près, interchangeables) de
    § 2.4 a et d : parmi les optima des critères 1 à 3, celui dont le vecteur
    indicateur, sur les paires admissibles rangées par (clé(g), clé(d))
    croissantes, est lexicographiquement maximal — la première paire possible est
    prise. Aucun indice de déclaration n'y intervient."""
    admis = sorted(
        (
            (i, j)
            for i, r in enumerate(refs)
            for j, h in enumerate(hyps)
            if admissible(r.boite, h.boite) and (compatible is None or compatible(i, j))
        ),
        key=lambda p: (_cle_canonique(refs[p[0]]), _cle_canonique(hyps[p[1]])),
    )
    meilleurs = optima(refs, hyps, compatible)
    return max(
        meilleurs, key=lambda m: tuple(1 if paire in set(m) else 0 for paire in admis)
    )


def attendu_page(
    ref: Sequence[tuple[str, Boite, str | None]],
    hyp: Sequence[tuple[str, Boite, str | None]],
    largeur: int = 100,
    hauteur: int = 100,
    ordre_ref: Sequence[str] | None = None,
    ordre_hyp: Sequence[str] | None = None,
) -> tuple[tuple[int, int, int], set[int], int]:
    """Ce que l'énumération exhaustive impose pour **une** page.

    Renvoie ``((tp, fp, fn), {errors}, reference_length)``. Resserré après la
    contre-expertise de ``dca07e9`` : ``errors`` n'est plus « l'un des optima »
    (ensemble de plusieurs valeurs) mais la valeur de **l'unique** appariement du
    critère 4 défini (``optimum_canonique``) — un singleton ; et un texte absent
    vaut ``""`` au critère 3 (``_cle``).
    """
    refs = items(ref, largeur, hauteur, ordre_ref)
    hyps = items(hyp, largeur, hauteur, ordre_hyp)
    choisi = optimum_canonique(refs, hyps)
    n = len(choisi)
    return (
        (n, len(hyps) - n, len(refs) - n),
        {erreurs_possibles(refs, hyps, choisi)},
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
    """``cinoc.formats.layout_text.layout_text(layout) -> str`` (§ 2.4 d :
    nom et signature fixés ; l'unique projection)."""
    try:
        module = importlib.import_module("cinoc.formats.layout_text")
    except ModuleNotFoundError:
        raise ContratNonImplemente(
            "cinoc.formats.layout_text absent (CONTRATS.md § 2.4 d : "
            "`layout_text(layout: CanonicalLayout) -> str`)"
        ) from None
    fonction = getattr(module, "layout_text", None)
    if not callable(fonction):
        raise ContratNonImplemente(
            "cinoc.formats.layout_text.layout_text absent (CONTRATS.md § 2.4 d)"
        )

    def appeler(layout: CanonicalLayout) -> str:
        texte = fonction(layout)
        assert isinstance(texte, str), (
            f"la projection rend {type(texte).__name__}, pas un texte"
        )
        return texte

    return appeler


def exiger_metrique(*noms: str) -> None:
    """Les métriques que § 2.4 d introduit doivent exister au registre."""
    for nom in noms:
        metrique(nom)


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
    cache: Path | None = None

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
    alto_voisin: bytes | None = None,
    cache: Path | None = None,
    mode: str | None = None,
) -> Campagne:
    """Un document ``d1`` dont la vérité terrain (LAYOUT) est l'ALTO ``verite``,
    rangé ``<stem>.xml`` près de l'image : l'endroit où ``alto_source`` le lit.
    ``alto_voisin`` : si ``nom_vt`` est un autre fichier, l'ALTO que lit
    ``alto_source`` (``<stem>.xml``) — des octets que la VT peut ne pas avoir."""
    from cinoc.domain.corpus import CorpusSpec
    from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
    from cinoc.domain.run_spec import RunSpec

    tmp_path.mkdir(parents=True, exist_ok=True)
    image = tmp_path / "d1.png"
    image.write_bytes(b"\x89PNG stub d1")
    gt = tmp_path / nom_vt
    gt.write_bytes(verite)
    if alto_voisin is not None:
        (tmp_path / "d1.xml").write_bytes(alto_voisin)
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
        resultat=lancer(spec, list(briques), cache=cache, mode=mode),
        pipeline=pipeline_.name,
        vue=vue,
        cache=cache,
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
    layout_text_level: str | None = None,
    fichiers_declares: Callable[[DocumentRef], Sequence[Path]] | None = None,
    fichiers_lus: Callable[[DocumentRef], Sequence[Path]] | None = None,
) -> Brique:
    """Une brique ``entree → LAYOUT`` (``entree`` : ``T.IMAGE`` ou ``T.LAYOUT``).

    ``declare`` : ``True`` → ``preserves_region_ids = True`` ; ``False`` → le
    même attribut à ``False`` ; ``None`` → attribut **absent** (un module écrit
    avant la déclaration). ``layout_text_level`` : le niveau texte déclaré de sa
    mise en page (``absent`` / ``present`` / ``inherited``, § 2.4 d) ; ``None`` →
    attribut absent (défaut ``present``). ``fichiers_declares``
    : le hook ``unit_inputs`` (ce que le module **sonde**) ; ``fichiers_lus`` : le
    hook ``files_read`` (ce qu'il **lit**)."""
    attributs: dict[str, Any] = {}
    if declare is not None:
        attributs["preserves_region_ids"] = declare
    if layout_text_level is not None:
        attributs["layout_text_level"] = layout_text_level
    if fichiers_lus is not None:
        attributs["files_read"] = lambda self, document: tuple(fichiers_lus(document))
    classe = type("BriqueDeclaree", (Brique,), attributs)
    return classe(  # type: ignore[no-any-return]
        name=nom,
        contenu=contenu,  # type: ignore[arg-type]
        in_type=entree if entree is not None else T.IMAGE,
        out_type=T.LAYOUT,
        fichiers_declares=fichiers_declares,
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


# --------------------------------------------------------------------------
# Relations hors bijection (§ 2.4 c et d) : l'oracle énumératif
# --------------------------------------------------------------------------

RELATIONS = (
    "region_ref_overlap",
    "region_merge_rate",
    "region_split_rate",
    "region_merge_allowable_rate",
    "region_split_allowable_rate",
)


def _empilees(a: BoiteRelative, b: BoiteRelative) -> bool:
    """Étendues horizontales communes sur la moitié au moins de la plus étroite."""
    commun = max(Fraction(0), min(a[2], b[2]) - max(a[0], b[0]))
    return 2 * commun >= min(a[2] - a[0], b[2] - b[0])


def relations_attendues(
    refs: Sequence[BoiteRelative],
    hyps: Sequence[BoiteRelative],
    ordre: Sequence[int] | None = None,
) -> dict[str, tuple[int, int]]:
    """Les métriques de relations, **par définition** (§ 2.4 d), pour **une**
    page : ``(k, n)`` de ``region_ref_overlap``, des fusions et des scissions qui
    brouillent la lecture, et des admissibles (D-402).

    - ``ref_overlap`` : k = régions de VT dont l'intersection avec une autre
      région de VT couvre la moitié au moins de la plus petite des deux
      (2·|a ∩ b| ≥ min(|a|, |b|), D-401) ; n = régions de VT.
    - fusion : parmi les régions de VT **sans** ``ref_overlap`` (l'ensemble S),
      les régions couvertes (2·|g ∩ d| ≥ |g|) par une région d'hypothèse d qui en
      couvre au moins deux. Elle est **admissible** s'il existe un ordre des
      régions couvertes où chacune suit directement la précédente dans ``ordre``
      (une suite ordonnée unique, à plat : la déclaration par défaut) et lui est
      empilée — cherché par énumération de toutes les permutations. k admissible
      = les régions que seules des fusions admissibles couvrent ; k = les autres
      régions fusionnées ; n = |S|.
    - scission : régions de S couvertes (2·|g ∩ d| ≥ |d|) par au moins deux
      régions d'hypothèse ; admissible si ces régions sont empilées deux à deux.
    """
    chevauche = {
        i
        for i, a in enumerate(refs)
        if any(
            j != i and 2 * _inter(a, b) >= min(_aire(a), _aire(b))
            for j, b in enumerate(refs)
        )
    }
    sains = [i for i in range(len(refs)) if i not in chevauche]
    suite = list(range(len(refs))) if ordre is None else list(ordre)
    suivantes = set(zip(suite, suite[1:], strict=False))

    def d_un_trait(couvertes: set[int]) -> bool:
        return any(
            all(
                (a, b) in suivantes and _empilees(refs[a], refs[b])
                for a, b in zip(rangs, rangs[1:], strict=False)
            )
            for rangs in permutations(sorted(couvertes))
        )

    fusionnees: set[int] = set()
    admissibles: set[int] = set()
    brouillees: set[int] = set()
    for d in hyps:
        couvertes = {i for i in sains if 2 * _inter(refs[i], d) >= _aire(refs[i])}
        if len(couvertes) >= 2:
            fusionnees |= couvertes
            (admissibles if d_un_trait(couvertes) else brouillees).update(couvertes)
    fusion_ok = admissibles - brouillees
    scindees: list[int] = []
    scission_ok: list[int] = []
    for i in sains:
        dedans = [d for d in hyps if 2 * _inter(refs[i], d) >= _aire(d)]
        if len(dedans) >= 2:
            scindees.append(i)
            if all(_empilees(a, b) for a, b in combinations(dedans, 2)):
                scission_ok.append(i)
    return {
        "region_ref_overlap": (len(chevauche), len(refs)),
        "region_merge_rate": (len(fusionnees - fusion_ok), len(sains)),
        "region_split_rate": (len(scindees) - len(scission_ok), len(sains)),
        "region_merge_allowable_rate": (len(fusion_ok), len(sains)),
        "region_split_allowable_rate": (len(scission_ok), len(sains)),
    }


def relations_observees(
    ref: CanonicalLayout, hyp: CanonicalLayout
) -> dict[str, tuple[int, int] | None]:
    """``(count, total)`` publiés par les métriques de relations (``None`` : non
    applicable)."""
    exiger_metrique(*RELATIONS)
    sortie: dict[str, tuple[int, int] | None] = {}
    for nom in RELATIONS:
        obs = observer(nom, ref, hyp)
        sortie[nom] = None if obs is None else (obs.stat.count, obs.stat.total)  # type: ignore[union-attr]
    return sortie


def decale_ligne(
    layout: CanonicalLayout, region_id: str, boite: Boite
) -> CanonicalLayout:
    """``layout`` dont la **première ligne** de ``region_id`` prend une autre
    géométrie (texte et identifiant inchangés)."""
    geometrie = Geometry(
        bbox=BBox(
            x=boite[0],
            y=boite[1],
            width=boite[2] - boite[0],
            height=boite[3] - boite[1],
        )
    )
    pages = []
    for p in layout.pages:
        regions = []
        for r in p.regions:
            if r.id == region_id:
                ligne = r.lines[0].model_copy(update={"geometry": geometrie})
                r = r.model_copy(update={"lines": (ligne, *r.lines[1:])})
            regions.append(r)
        pages.append(p.model_copy(update={"regions": tuple(regions)}))
    return layout.model_copy(update={"pages": tuple(pages)})


def ajoute_ligne(
    layout: CanonicalLayout, region_id: str, ligne_id: str, texte: str
) -> CanonicalLayout:
    """``layout`` avec une ligne de plus (sans géométrie) dans ``region_id``."""
    pages = []
    for p in layout.pages:
        regions = []
        for r in p.regions:
            if r.id == region_id:
                r = r.model_copy(
                    update={"lines": (*r.lines, Line(id=ligne_id, text=texte))}
                )
            regions.append(r)
        pages.append(p.model_copy(update={"regions": tuple(regions)}))
    return layout.model_copy(update={"pages": tuple(pages)})


def monter_candidat_layout_projete(
    tmp_path: Path, *, verite_texte: str, candidat: CanonicalLayout
) -> RunResult:
    """Un run dont la vérité terrain est un **texte** et le candidat une mise en
    page, projetée en texte par la vue (``layout_to_text``) : la projection de
    l'**hypothèse**, pas de la référence."""
    from cinoc.domain.corpus import CorpusSpec
    from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
    from cinoc.domain.projection import ProjectionSpec
    from cinoc.domain.run_spec import RunSpec

    tmp_path.mkdir(parents=True, exist_ok=True)
    image = tmp_path / "d1.png"
    image.write_bytes(b"\x89PNG stub d1")
    gt = tmp_path / "d1.gt.txt"
    gt.write_text(verite_texte, encoding="utf-8")
    document = DocumentRef(
        id="d1",
        image_uri=str(image),
        ground_truths=(GroundTruthRef(type=T.RAW_TEXT, uri=str(gt)),),
    )
    brique = brique_layout(
        "ce_candidat",
        lambda _appel: mise_en_page_json(candidat),
        entree=T.IMAGE,
    )
    vue = EvaluationView(
        name="texte",
        candidate_types=frozenset({T.LAYOUT}),
        projection=ProjectionSpec(
            source_type=T.LAYOUT,
            target_type=T.RAW_TEXT,
            projector_name="layout_to_text",
        ),
        normalization_profile="keep_line_breaks",
        metric_names=("cer",),
    )
    spec = RunSpec(
        run_id="ce-candidat-layout",
        corpus=CorpusSpec(name="ce", documents=(document,)),
        pipelines=(chaine_independante(brique),),
        evaluation=EvaluationSpec(views=(vue,)),
    )
    return lancer(spec, [brique])
