"""``cancel_on_interrupt`` — un Ctrl-C annule le run, il ne le tue pas (couche 6).

Un ``SIGINT`` doit déclencher le :class:`~cinoc.pipeline.run_control.RunControl` du
run : aucune unité en vol ne démarre d'étape après le signal, l'étape en cours
finit ou est interrompue comme n'importe quelle annulation (record ``failed`` de
motif ``step_cancelled``, durable), et le run se termine par
``RunCancelledError``. Sans gestionnaire, Python lève ``KeyboardInterrupt`` dans le
fil principal seul : les fils des unités poursuivent leurs étapes aval, payées et
perdues.

Le gestionnaire est posé par **l'interface** qui possède le processus (la CLI) —
jamais par ``run()``, qui peut tourner dans un fil, sous un serveur, dans un test.
Un **second** Ctrl-C retrouve le comportement d'avant (``KeyboardInterrupt``) : on
peut toujours tuer un run dont l'annulation tarde.
"""

from __future__ import annotations

import signal
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from types import FrameType

from cinoc.pipeline.run_control import RunControl


@contextmanager
def cancel_on_interrupt() -> Iterator[RunControl]:
    """Rend un ``RunControl`` que le premier ``SIGINT`` annule.

    Hors du fil principal (où Python interdit de poser un gestionnaire), le
    contrôle est rendu sans gestionnaire : l'appelant n'a pas de Ctrl-C à
    intercepter."""
    control = RunControl()
    if threading.current_thread() is not threading.main_thread():
        yield control
        return
    previous = signal.getsignal(signal.SIGINT)

    def _on_sigint(signum: int, frame: FrameType | None) -> None:  # noqa: ARG001
        control.trigger_cancel()
        signal.signal(signal.SIGINT, previous)  # le second Ctrl-C tue

    signal.signal(signal.SIGINT, _on_sigint)
    try:
        yield control
    finally:
        signal.signal(signal.SIGINT, previous)


__all__ = ["cancel_on_interrupt"]
