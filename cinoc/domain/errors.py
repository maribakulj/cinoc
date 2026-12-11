"""Exceptions du domaine.

Hiérarchie centrée sur ``CinocError`` : un caller peut attraper toute
erreur métier Cinoc avec un seul ``except``.

Règle : ne jamais attraper ``CinocError`` dans le code métier sans la
re-lever — c'est le rôle de la couche transport (``app`` puis
``interfaces``) de mapper ces erreurs vers HTTP 4xx / sortie CLI.

Hiérarchie volontairement plate : on ajoute une sous-classe quand un
caller a besoin de discriminer.
"""

from __future__ import annotations

from enum import Enum

from cinoc.domain.usage import ResourceUsage


class CinocError(Exception):
    """Racine de la hiérarchie d'erreurs métier de Cinoc."""


class ArtifactValidationError(CinocError):
    """Un artefact ne respecte pas les invariants de son type."""


class ProjectionError(CinocError):
    """Un projecteur ne peut pas convertir l'artefact source.

    Le caller doit propager cette erreur dans le rapport de projection
    plutôt que de l'absorber silencieusement.
    """


class ArtifactIntegrityError(CinocError):
    """Un artefact déclare une empreinte qui n'est pas celle de ses octets.

    Un module écrit ses fichiers en **octets** (ou sans traduction de fin de ligne) :
    l'empreinte qu'il déclare est celle des octets du fichier, sur toutes les
    plateformes. Le cache refuse (``commit``) un artefact dont ce n'est pas le cas.
    """


class CorpusSpecError(CinocError):
    """Le ``CorpusSpec`` est mal formé (id dupliqués, GT incohérente…)."""


class Undeclared(Enum):
    """Valeur de ce qu'une erreur n'a **pas déclaré** (≠ ``None``, qui est une
    déclaration : « inconnu »)."""

    UNDECLARED = "undeclared"


UNDECLARED = Undeclared.UNDECLARED


class AdapterStepError(CinocError):
    """Racine commune des erreurs d'adapter (OCR / LLM / VLM).

    Permet à un caller (typiquement l'executor) d'attraper « toute
    erreur d'adapter » sans connaître la sous-classe spécifique.

    ``billed`` : ce que l'étape a **fait facturer** avant d'échouer — la page
    soumise à Azure dont la sonde s'est perdue, les jetons d'une réponse
    refusée, une tentative coupée après envoi. L'unité est en échec (rien à
    noter), mais sa consommation facturable est comptée à l'économie. ``None``
    = rien de facturable connu.

    ``served_models`` : les modèles qui ont **servi** l'étape avant l'échec, tels
    que le module les connaît — ``()`` pour un moteur local, ``None`` pour
    « inconnu » (un appel distant a eu lieu sans que l'on sache lequel). Sans
    déclaration (``UNDECLARED``), l'exécuteur tranche : ``None`` si l'étape a fait
    facturer, ``()`` sinon.
    """

    def __init__(
        self,
        *args: object,
        billed: ResourceUsage | None = None,
        served_models: tuple[str, ...] | None | Undeclared = UNDECLARED,
    ) -> None:
        super().__init__(*args)
        self.billed = billed
        self.served_models = served_models


class EngineUnavailableError(AdapterStepError):
    """Le moteur ne peut tourner pour **aucune** unité : binaire ou bibliothèque
    absents. Un fan-out (par région, par ligne) la laisse remonter dès la première
    unité au lieu de la perdre unité par unité : l'échec est celui de l'étape, pas
    d'une région (QC segmentation Q11, D-333 — sur une VM sans Tesseract, chaque
    ligne de chaque page était découpée puis perdue)."""


class DeadlineExceeded(AdapterStepError):
    """Un adapter a détecté l'expiration de la ``Deadline`` reçue.

    Levée par un adapter qui respecte coopérativement la deadline
    propagée. Distincte des autres ``AdapterStepError`` pour permettre au
    runner de distinguer un timeout coopératif d'un échec fonctionnel.

    Un adapter doit lever ``DeadlineExceeded`` quand :

    - sa boucle interne détecte ``context.deadline.is_expired()`` avant
      d'avoir fini ;
    - son SDK lève un ``TimeoutError`` parce qu'on lui a passé le délai
      restant (``request_timeout(context.deadline)``) qui s'est déclenché
      (l'adapter wrap et re-lève en ``DeadlineExceeded``) ;
    - le **délai propre de l'étape** (réglage ``timeout`` : Tesseract, outil
      externe, moteur distant) est dépassé — c'est la deadline de l'étape,
      la plus proche de celle du run et de ce réglage. Un délai dépassé ne dit
      rien du moteur (sous contention, une page de 2 s en dépasse 120 : pilote
      D-281, D3) : motif ``cancelled``, « arrêtée (délai) », pas ``engine``.

    Un adapter ne doit PAS lever ``DeadlineExceeded`` pour une expiration
    côté serveur (504) → ``AdapterStepError`` standard (retentée par
    ``call_resilient`` tant que le délai le permet).
    """


class CallBudgetExceeded(AdapterStepError):
    """Le plafond d'appels facturés du run est atteint : l'appel n'est pas parti
    (D-417). Comme un délai dépassé, cela ne dit rien du moteur : l'étape est
    arrêtée (motif ``cancelled``), les autres unités continuent."""


class RunCancelledError(CinocError):
    """Levée quand une cancellation coopérative a été signalée.

    Distincte de ``DeadlineExceeded`` : la cancellation est un signal
    explicite du caller (utilisateur, deadline globale du run), pas une
    expiration de la deadline du document en cours.

    ``billed`` : ce que l'étape **interrompue** a fait facturer avant de
    s'arrêter (comme ``AdapterStepError.billed``) — son record ``failed``, de
    motif ``step_cancelled``, le garde. ``None`` = rien de facturable connu.
    """

    def __init__(self, *args: object, billed: ResourceUsage | None = None) -> None:
        super().__init__(*args)
        self.billed = billed


class FormatError(CinocError):
    """Racine des erreurs de lecture/écriture d'un format documentaire.

    Permet à un caller (chargeur de corpus, projecteur) d'attraper « toute
    erreur de format » sans connaître le format précis. Les sous-classes
    spécifiques (``AltoParseError``, ``PageParseError``) vivent dans leur
    module de format (couche 2).
    """


__all__ = [
    "CinocError",
    "ArtifactValidationError",
    "ArtifactIntegrityError",
    "ProjectionError",
    "CorpusSpecError",
    "AdapterStepError",
    "UNDECLARED",
    "Undeclared",
    "CallBudgetExceeded",
    "DeadlineExceeded",
    "RunCancelledError",
    "FormatError",
]
