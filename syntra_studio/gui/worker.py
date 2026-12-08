"""Executa operações de hardware fora da thread da interface.

Uma fila única (um worker): aplicar, redimensionar zonas e procurar
dispositivos nunca rodam ao mesmo tempo, e a ordem dos pedidos é mantida.
Os resultados voltam para a thread da interface por um sinal do Qt.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)


class HardwareWorker(QObject):
    _done = Signal(object, object, object)  # callback, resultado, exceção

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="prisma-hw")
        self._done.connect(self._deliver)
        self.pending = 0

    def submit(self, fn: Callable[[], Any], on_done: Callable[[Any, BaseException | None], None] | None = None) -> None:
        self.pending += 1

        def run() -> None:
            try:
                result, exc = fn(), None
            except BaseException as e:  # o erro volta para a interface
                log.warning("operação de hardware falhou: %s", e)
                result, exc = None, e
            self._done.emit(on_done, result, exc)

        self._pool.submit(run)

    def run_now(self, fn: Callable[[], Any], timeout: float) -> None:
        """Entra na fila e espera terminar (o Windows só dá um instante antes de suspender)."""
        try:
            self._pool.submit(fn).result(timeout)
        except Exception as exc:
            log.warning("operação de hardware não terminou a tempo: %s", exc)

    def _deliver(self, callback, result, exc) -> None:
        self.pending -= 1
        if callback:
            callback(result, exc)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=True, cancel_futures=True)
