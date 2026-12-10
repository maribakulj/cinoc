"""Détection runtime de **disponibilité des moteurs** (couche 6).

Alimente l'onglet « Moteurs » : pour chaque kind du socle, dit s'il est
**utilisable ici et maintenant** et *pourquoi pas* le cas échéant. Les sondes
sont **bon marché et sans effet de bord** — on ne lance aucun moteur, on ne
touche pas le réseau : présence d'un binaire (``shutil.which``), d'un SDK
(``importlib.util.find_spec``, **sans importer**), d'une clé d'API (env). Un
moteur cloud est dispo dès que **SDK + clé** sont là (« clé posée → ça marche »),
sans masquage par mode public — la sécurité d'un Space exposé tient à sa visibilité.

Sondes **injectables** → la détection est déterministe en test, indépendante de
l'environnement de CI (où tesseract peut être présent ou non).
"""

from __future__ import annotations

import importlib.util
import os
import shutil
from collections.abc import Callable, Mapping

from pydantic import BaseModel, ConfigDict

BinaryProbe = Callable[[str], str | None]
ModuleProbe = Callable[[str], bool]
EnvProbe = Callable[[str], str | None]


class EngineStatus(BaseModel):
    """État d'un moteur du socle pour l'onglet « Moteurs »."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: str
    label: str
    available: bool
    detail: str


#: Fournit l'état courant des moteurs (capturé par ``create_app`` avec le mode).
#: Source unique du contrat ; les routeurs (couche 8) l'importent — pas de copie.
StatusProvider = Callable[[], tuple[EngineStatus, ...]]

#: **Socle first-party gratuit** exécutable sur une instance **publique** (Space).
#: Seuls ces kinds tournent en mode public : ils sont **gratuits, sans clé et
#: locaux** (aucun secret exposé, aucun appel cloud facturé). Tout le reste —
#: moteurs cloud (clé), HTR lourds, et a fortiori les **plugins tiers** — reste
#: *gated* (``403``, fail-closed) : un kind ajouté plus tard est refusé par défaut
#: tant qu'il n'est pas explicitement inscrit ici. ``precomputed`` est le moteur de
#: **démonstration** (jamais un concurrent OCR câblé) ; ``tesseract`` est le seul
#: moteur réel offert au visiteur du Space public.
PUBLIC_ENGINE_KINDS: frozenset[str] = frozenset({"precomputed", "tesseract"})

#: Briques exécutables en mode public : les moteurs ci-dessus, plus les briques
#: **locales** du socle qui n'appellent rien et n'exigent aucune clé — segmenter
#: sur la machine, projeter, assembler un ALTO, remettre en ordre, voter,
#: extraire les entités (spaCy), rejouer. Le composeur les laissait passer sans
#: les nommer (il ne confrontait au socle public que le moteur et le LLM) ; une
#: recette nomme chaque brique, la règle doit donc les dire (D-298). Hors de la
#: liste, et refusés : tout moteur cloud, la correction (elle suppose un serveur
#: LLM), et ``remote_segmenter``, qui posterait la page à l'adresse du client.
PUBLIC_BRICK_KINDS: frozenset[str] = PUBLIC_ENGINE_KINDS | frozenset(
    {
        "tesseract_layout", "doclayout_yolo", "pp_doclayout",
        "precomputed_layout", "precomputed_region",
        "layout_to_text", "alto_assembler", "page_assembler", "reading_order",
        "preprocess", "vote", "ner",
    }
)

#: Briques que le **lanceur web ne doit jamais exécuter**, mode public ou non.
#:
#: Distinct de ``PUBLIC_ENGINE_KINDS``, et la distinction est le cœur de la
#: règle : celui-là borne ce qu'une instance *exposée* offre, celui-ci borne ce
#: qu'une spec *déposée* peut faire — sur n'importe quelle instance.
#:
#: ``cli_layout`` exécute une commande lue dans la spec ; ``ocrd`` exécute le
#: processeur qu'elle nomme. C'est leur raison d'être — brancher eynollah,
#: kraken ou OCR-D sans écrire de code — et c'est un vecteur d'exécution de
#: code : accepter une telle spec par HTTP reviendrait à offrir un shell.
#:
#: Le nom d'un processeur OCR-D est contraint (``ocrd-…``), mais une contrainte
#: de nom **n'est pas** une frontière de confiance ; celle-ci est ici.
#: « Instance privée » veut dire « les gens que je connais », pas « les gens à
#: qui je confie un shell ».
CLI_ONLY_KINDS: frozenset[str] = frozenset({"cli_layout", "ocrd"})


def _module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):  # parent absent / nom dégénéré
        return False


#: Moteur OCR → sa sonde (binaire, SDK, clé : propre à chacun). **Pas** un
#: catalogue : l'ordre et la liste des moteurs se lisent sur le socle
#: (``socle_ocr_engines``, D-301), et les clés de cette table lui sont
#: confrontées (``tests/guardrails/test_declared_capabilities.py``).
OCR_PROBES: Mapping[
    str, Callable[[BinaryProbe, ModuleProbe, EnvProbe], EngineStatus]
] = {
    "tesseract": lambda binary, _module, _env: _tesseract_status(binary),
    "kraken": lambda _binary, module, _env: _kraken_status(module),
    "pero": lambda _binary, module, _env: _pero_status(module),
    "calamari": lambda _binary, module, _env: _calamari_status(module),
    "mistral_ocr": lambda _binary, module, env: _mistral_ocr_status(module, env),
    "google_vision": lambda _binary, _module, env: _google_vision_status(env),
    "azure_di": lambda _binary, _module, env: _azure_di_status(env),
}


def engine_statuses(
    *,
    has_binary: BinaryProbe = shutil.which,
    has_module: ModuleProbe = _module_present,
    get_env: EnvProbe = os.environ.get,
) -> tuple[EngineStatus, ...]:
    """État de chaque moteur du socle (ordre stable), selon les sondes fournies.

    Un moteur cloud (OpenAI/Anthropic/Mistral) est disponible **dès que son SDK et
    sa clé sont présents** — indépendamment du mode public (« clé posée → ça
    marche »). La protection d'un Space exposé relève de sa **visibilité** (privé)
    et de la présence/absence de la clé, pas d'un masquage côté appli.
    """
    from cinoc.app.modules.registry import socle_ocr_engines  # noqa: PLC0415

    return (
        EngineStatus(
            kind="precomputed",
            label="Pré-calculé",
            available=True,
            detail="intégré (aucune dépendance)",
        ),
        *(
            OCR_PROBES[kind](has_binary, has_module, get_env)
            for kind in socle_ocr_engines()
        ),
        _openai_status(has_module, get_env),
        _anthropic_status(has_module, get_env),
        _mistral_status(has_module, get_env),
        _ollama_status(),
    )


def _tesseract_status(has_binary: BinaryProbe) -> EngineStatus:
    # Cinoc lance le binaire lui-même (D-300) : rien d'autre à installer.
    if has_binary("tesseract") is None:
        detail, ok = "binaire « tesseract » introuvable", False
    else:
        detail, ok = "prêt (binaire tesseract)", True
    return EngineStatus(
        kind="tesseract", label="Tesseract", available=ok, detail=detail
    )


def _kraken_status(has_module: ModuleProbe) -> EngineStatus:
    if not has_module("kraken"):
        detail, ok = "SDK kraken non installé (extra [kraken])", False
    else:
        detail, ok = "prêt (SDK ; fournir un modèle .mlmodel au lancement)", True
    return EngineStatus(
        kind="kraken", label="Kraken (HTR)", available=ok, detail=detail
    )


def _pero_status(has_module: ModuleProbe) -> EngineStatus:
    if not has_module("pero_ocr"):
        detail, ok = "lib pero_ocr non installée (extra [pero])", False
    else:
        detail, ok = "prêt (lib ; fournir un modèle PERO au lancement)", True
    return EngineStatus(kind="pero", label="PERO", available=ok, detail=detail)


def _calamari_status(has_module: ModuleProbe) -> EngineStatus:
    if not has_module("calamari_ocr"):
        detail, ok = "lib calamari_ocr non installée (extra [calamari])", False
    else:
        detail, ok = "prêt (lib ; fournir un checkpoint au lancement)", True
    return EngineStatus(kind="calamari", label="Calamari", available=ok, detail=detail)


def _mistral_ocr_status(has_module: ModuleProbe, get_env: EnvProbe) -> EngineStatus:
    if not has_module("mistralai"):
        detail, ok = "SDK mistralai non installé (extra [mistral])", False
    elif not get_env("MISTRAL_API_KEY"):
        detail, ok = "clé MISTRAL_API_KEY absente", False
    else:
        detail, ok = "prêt (SDK + clé)", True
    return EngineStatus(
        kind="mistral_ocr", label="Mistral OCR", available=ok, detail=detail
    )


def _google_vision_status(get_env: EnvProbe) -> EngineStatus:
    if not get_env("GOOGLE_VISION_API_KEY"):
        detail, ok = "clé GOOGLE_VISION_API_KEY absente", False
    else:
        detail, ok = "prêt (REST + clé)", True
    return EngineStatus(
        kind="google_vision", label="Google Vision", available=ok, detail=detail
    )


def _azure_di_status(get_env: EnvProbe) -> EngineStatus:
    if not get_env("AZURE_DOC_INTEL_ENDPOINT"):
        detail, ok = "endpoint AZURE_DOC_INTEL_ENDPOINT absent", False
    elif not get_env("AZURE_DOC_INTEL_KEY"):
        detail, ok = "clé AZURE_DOC_INTEL_KEY absente", False
    else:
        detail, ok = "prêt (REST + endpoint + clé)", True
    return EngineStatus(
        kind="azure_di",
        label="Azure Document Intelligence",
        available=ok,
        detail=detail,
    )


def _openai_status(
    has_module: ModuleProbe,
    get_env: EnvProbe,
    key_env: str | None = "OPENAI_API_KEY",
) -> EngineStatus:
    """``key_env`` : la variable de clé de l'instance (``None`` : un serveur
    auto-hébergé qui n'en demande pas)."""
    if not has_module("openai"):
        detail, ok = "SDK openai non installé (extra [openai])", False
    elif key_env is None:
        detail, ok = "prêt (SDK ; serveur sans clé — base_url)", True
    elif not get_env(key_env):
        detail, ok = f"clé {key_env} absente", False
    else:
        detail, ok = "prêt (SDK + clé)", True
    return EngineStatus(kind="openai", label="OpenAI", available=ok, detail=detail)


def instance_status(
    status: EngineStatus,
    settings: Mapping[str, object],
    *,
    has_module: ModuleProbe = _module_present,
    get_env: EnvProbe = os.environ.get,
) -> EngineStatus:
    """La disponibilité d'une **instance** (un moteur et ses réglages).

    Un moteur se règle par instance : une instance ``openai`` à un ``base_url``
    auto-hébergé n'exige pas ``OPENAI_API_KEY`` (D-293), et la refuser parce
    que la clé d'OpenAI manque, c'était juger l'instance sur le moteur. Seul
    ``openai`` a une cible par instance ; pour tout autre moteur, et pour une
    instance que le moteur déclare déjà prête, l'état du moteur vaut.
    Réglages invalides (``base_url`` illisible) → ``AdapterStepError``.
    """
    if status.available or status.kind != "openai":
        return status
    from cinoc.adapters.llm.openai import instance_key_env  # noqa: PLC0415

    key_env = instance_key_env(settings.get("base_url"), settings.get("api_key_env"))
    return _openai_status(has_module, get_env, key_env)


def _anthropic_status(has_module: ModuleProbe, get_env: EnvProbe) -> EngineStatus:
    if not has_module("anthropic"):
        detail, ok = "SDK anthropic non installé (extra [anthropic])", False
    elif not get_env("ANTHROPIC_API_KEY"):
        detail, ok = "clé ANTHROPIC_API_KEY absente", False
    else:
        detail, ok = "prêt (SDK + clé)", True
    return EngineStatus(
        kind="anthropic", label="Anthropic", available=ok, detail=detail
    )


def _mistral_status(has_module: ModuleProbe, get_env: EnvProbe) -> EngineStatus:
    if not has_module("mistralai"):
        detail, ok = "SDK mistralai non installé (extra [mistral])", False
    elif not get_env("MISTRAL_API_KEY"):
        detail, ok = "clé MISTRAL_API_KEY absente", False
    else:
        detail, ok = "prêt (SDK + clé)", True
    return EngineStatus(kind="mistral", label="Mistral", available=ok, detail=detail)


def _ollama_status() -> EngineStatus:
    detail, ok = "serveur local attendu (non sondé)", True
    return EngineStatus(kind="ollama", label="Ollama", available=ok, detail=detail)


def ner_status(*, has_module: ModuleProbe = _module_present) -> EngineStatus:
    """Disponibilité de l'**étape NER** (extra ``[ner]``, spaCy).

    Catégorie **distincte** des moteurs de transcription : la NER est une brique
    de post-traitement (``texte → ENTITIES``), pas un moteur — elle n'apparaît
    pas dans le ``<select>`` moteur. **Jamais masquée en mode public** : spaCy est
    une lib **locale** first-party (pas de clé, pas d'appel cloud), comme
    ``tesseract``. Le modèle spaCy lui-même est résolu à l'exécution (un modèle
    absent → erreur d'étape claire, fail-closed)."""
    if has_module("spacy"):
        detail, ok = "prêt (spaCy installé)", True
    else:
        detail, ok = "spaCy non installé (extra [ner])", False
    return EngineStatus(kind="ner", label="NER (spaCy)", available=ok, detail=detail)


def correction_status(*, has_module: ModuleProbe = _module_present) -> EngineStatus:
    """Disponibilité de la **post-correction structurée** (extra ``[saknussemm]``).

    Catégorie distincte des moteurs, comme la NER : c'est une brique de
    post-traitement (``LAYOUT → LAYOUT``), pas un moteur de transcription. Le
    détail dit comment l'installer — ``saknussemm`` est sur PyPI, épinglé par
    l'extra : le message disait le contraire et envoyait chercher un dépôt
    (D-307).

    Le **producteur** de corrections, lui, est choisi au run : ``rules``
    (déterministe, hors ligne) ou ``ollama`` (serveur local). Cette sonde ne
    répond que de la bibliothèque ; un serveur ollama injoignable est un échec
    d'étape nommé, à l'exécution.
    """
    if has_module("saknussemm"):
        detail, ok = "prêt (saknussemm installé)", True
    else:
        detail, ok = (
            "saknussemm non installé (extra [saknussemm], depuis PyPI : "
            "pip install \"cinoc[saknussemm]\")",
            False,
        )
    return EngineStatus(
        # **La capacité, pas le fournisseur.** Le libellé disait déjà la bonne
        # chose ; l'identifiant, lui, nommait qui la rend. Un banc dont
        # l'interface porte le nom d'une bibliothèque promet mal : c'est la
        # *fonction* qui est stable, pas celui qui l'implémente aujourd'hui.
        # Le détail continue de nommer la lib — c'est une information
        # d'installation, et elle reste utile telle quelle.
        kind="structured_correction",
        label="Post-correction structurée",
        available=ok,
        detail=detail,
    )


def preprocess_status(*, has_module: ModuleProbe = _module_present) -> EngineStatus:
    """Disponibilité du **prétraitement d'image** (extra ``[images]``, Pillow).

    Brique de pré-traitement, comme la NER et la post-correction sont des briques
    de post-traitement : ni l'une ni l'autre n'est un moteur de transcription.
    Les mathématiques sont en numpy pur — c'est le **décodage** de l'image qui
    demande Pillow, et rien d'autre.
    """
    if has_module("PIL"):
        detail, ok = "prêt (Pillow installé)", True
    else:
        detail, ok = "Pillow non installé (extra [images])", False
    return EngineStatus(
        kind="preprocess",
        label="Prétraitement d'image",
        available=ok,
        detail=detail,
    )



def third_party_statuses(
    *, enabled: bool = True, entry_points_loader: object | None = None
) -> tuple[EngineStatus, ...]:
    """Les modules **tiers** installés, et pourquoi l'un d'eux ne marche pas.

    Le catalogue ne montrait que le socle, parce qu'il est écrit à la main. Un
    module tiers correctement installé restait donc invisible — et un module
    **cassé** l'était doublement, ``discover_plugins`` se contentant de le
    journaliser. Or c'est exactement ce qu'un utilisateur doit pouvoir voir :
    « j'ai installé le paquet, pourquoi ma spec dit-elle *kind inconnu* ? »

    ``enabled=False`` (mode public) rend un tuple vide, comme la découverte :
    on ne révèle pas ce qui tourne sur un serveur exposé.
    """
    if not enabled:
        return ()
    from cinoc.app.modules.discovery import inspect_plugins  # noqa: PLC0415

    return tuple(
        EngineStatus(
            kind=report.name,
            label=report.source,
            available=report.ok,
            detail=(
                "module tiers, prêt"
                if report.ok
                else f"module tiers inutilisable : {report.reason}"
            ),
        )
        for report in inspect_plugins(entry_points_loader)  # type: ignore[arg-type]
    )

def segmenter_statuses(
    *,
    has_module: ModuleProbe = _module_present,
    has_binary: BinaryProbe = shutil.which,
) -> tuple[EngineStatus, ...]:
    """Disponibilité des **segmenteurs** de mise en page du socle.

    Catégorie **distincte** des moteurs de transcription : un segmenteur produit
    un ``LAYOUT`` (géométrie), pas du texte — il n'apparaît donc pas dans le
    ``<select>`` moteur du lanceur OCR. **Jamais masqué en mode public** : un
    segmenteur du socle tourne en **local** (PaddleX) ou **délègue** à un endpoint
    distant (``remote_segmenter``) → pas de surface filesystem cloud à masquer.

    Cinq segmenteurs maison :

    - ``tesseract_layout`` — **l'analyse de page de Tesseract lui-même**, sans
      modèle en plus. C'est le segmenteur de la chaîne NDNP de référence, celle
      que la Library of Congress fait tourner en production ; le détecteur
      neuronal n'y est qu'une option. Il sert aussi de second avis au
      rattrapage (`gap_fill`) ;

    - ``pp_doclayout`` — modèle **local** PP-DocLayout (extra ``[segment]`` +
      poids) ;
    - ``doclayout_yolo`` — modèle **local** DocLayout-YOLO (extra ``[yolo]``,
      poids tirés du Hub au premier run puis mis en cache). Le seul qui
      s'installe entièrement par pip : c'est lui qui rend la famille hybride
      exécutable sur une machine où PaddleX n'entre pas et sans endpoint ;
    - ``remote_segmenter`` — **délégué** à un endpoint object-detection HF
      (``httpx``), le modèle tourne à distance : on change de modèle en
      changeant l'``endpoint``, rien à installer ni à baker ;
    - ``granite_docling`` — Granite Docling servi à un ``endpoint`` compatible
      OpenAI (vLLM) : il découpe **et** lit la page (D-336).
    """
    if has_module("paddlex"):
        paddle_detail, paddle_ok = "prêt (PaddleX installé)", True
    else:
        paddle_detail, paddle_ok = "PaddleX non installé (extra [segment])", False
    if has_binary("tesseract") is not None:
        tess_detail = "prêt — générique, sans classe sémantique"
        tess_ok = True
    else:
        tess_detail, tess_ok = "binaire « tesseract » introuvable", False
    if has_module("doclayout_yolo"):
        # Le **domaine** est dans le détail, pas dans un commentaire : c'est
        # l'information qui manquait quand un détecteur de rapports financiers a
        # été branché sur de la presse ancienne, doublant le CER sans un mot.
        yolo_detail = "prêt — documents de bureau (DocStructBench, sans presse)"
        yolo_ok = True
    else:
        yolo_detail, yolo_ok = "DocLayout-YOLO non installé (extra [yolo])", False
    remote_detail, remote_ok = "prêt (endpoint distant à fournir)", True
    return (
        EngineStatus(
            kind="pp_doclayout",
            label="PP-DocLayout",
            available=paddle_ok,
            detail=paddle_detail,
        ),
        EngineStatus(
            kind="tesseract_layout",
            label="Mise en page Tesseract",
            available=tess_ok,
            detail=tess_detail,
        ),
        EngineStatus(
            kind="doclayout_yolo",
            label="DocLayout-YOLO",
            available=yolo_ok,
            detail=yolo_detail,
        ),
        EngineStatus(
            kind="remote_segmenter",
            label="Segmenteur distant (HF)",
            available=remote_ok,
            detail=remote_detail,
        ),
        EngineStatus(
            kind="granite_docling",
            label="Granite Docling (serveur)",
            available=True,
            detail="prêt (serveur compatible OpenAI à fournir) — découpe et lit",
        ),
    )


def normalization_profiles() -> tuple[str, ...]:
    """Noms des profils de normalisation, lus **dynamiquement** (jamais une
    liste statique — un profil ajouté en couche 2 apparaît ici sans câblage)."""
    from cinoc.formats.text.normalization import NORMALIZATION_PROFILES

    return tuple(sorted(NORMALIZATION_PROFILES))


def curated_prompts() -> tuple[str, ...]:
    """Noms des **prompts curés** (``cinoc.prompts``), lus **dynamiquement**.

    Comme les profils de normalisation : un prompt ``.txt`` ajouté au paquet
    apparaît ici (et au formulaire) sans câblage. Import local (zéro effet de bord)."""
    from cinoc.prompts import available_prompts

    return available_prompts()


#: Fournisseurs LLM/VLM du socle, avec les modes que **leur adapter déclare**.
#:
#: Source unique : la capacité est lue là où elle est implémentée, pas recopiée.
#: Une seconde liste tenue à la main dérive — c'est exactement ce qui est arrivé
#: à ``_VLM_ENGINES`` (D-233), qui a privé ollama de ses deux modes vision
#: pendant des semaines après que l'adapter les eut gagnés.
_LLM_ADAPTERS: tuple[tuple[str, str, str], ...] = (
    ("openai", "cinoc.adapters.llm.openai", "OpenAIAdapter"),
    ("anthropic", "cinoc.adapters.llm.anthropic", "AnthropicAdapter"),
    ("mistral", "cinoc.adapters.llm.mistral", "MistralAdapter"),
    ("ollama", "cinoc.adapters.llm.ollama", "OllamaAdapter"),
)


def llm_modes() -> dict[str, frozenset[str]]:
    """``{fournisseur: modes déclarés}`` — lu sur les classes d'adapter.

    L'import est **léger** : les adapters n'importent leur SDK qu'à
    l'exécution, jamais au chargement du module (garde-fou
    ``no_side_effect_imports``).
    """
    import importlib  # noqa: PLC0415

    modes: dict[str, frozenset[str]] = {}
    for nom, module, classe in _LLM_ADAPTERS:
        adapter = getattr(importlib.import_module(module), classe)
        modes[nom] = frozenset(adapter.SUPPORTED_MODES)
    return modes


def providers_for_mode(mode: str) -> frozenset[str]:
    """Fournisseurs déclarant supporter ``mode``."""
    return frozenset(nom for nom, m in llm_modes().items() if mode in m)


__all__ = [
    "OCR_PROBES",
    "normalization_profiles",
    "curated_prompts",
    "EngineStatus",
    "CLI_ONLY_KINDS",
    "PUBLIC_BRICK_KINDS",
    "PUBLIC_ENGINE_KINDS",
    "StatusProvider",
    "correction_status",
    "llm_modes",
    "preprocess_status",
    "providers_for_mode",
    "engine_statuses",
    "instance_status",
    "ner_status",
    "segmenter_statuses",
]
