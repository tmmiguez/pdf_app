"""Log de execução: grava em arquivo e mostra na tela (console ou janela)."""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path

LOGGER_NAME = "pdf_app"
_FORMATO = "%(asctime)s  %(levelname)-7s  %(message)s"
_DATA = "%Y-%m-%d %H:%M:%S"


def get_logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NAME)


def configurar_log(arquivo_log: Path | None = None, console: bool = True) -> logging.Logger:
    """Configura o log do app.

    arquivo_log: se informado, o log também é gravado nesse arquivo (modo append),
    para que você possa conferir depois o que foi feito em cada execução.
    """
    logger = get_logger()
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for h in list(logger.handlers):
        logger.removeHandler(h)
        h.close()

    formatter = logging.Formatter(_FORMATO, _DATA)
    if console:
        sh = logging.StreamHandler()
        sh.setFormatter(formatter)
        logger.addHandler(sh)
    if arquivo_log is not None:
        arquivo_log.parent.mkdir(parents=True, exist_ok=True)
        # Até ~1 MB por arquivo, guardando os 2 anteriores, para o log não crescer sem limite.
        fh = logging.handlers.RotatingFileHandler(arquivo_log, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        fh.setFormatter(formatter)
        logger.addHandler(fh)
    return logger


def formatar_tamanho(n_bytes: int) -> str:
    """Formata bytes em MB (1 MB = 1.000.000 bytes, como os tribunais costumam contar)."""
    return f"{n_bytes / 1_000_000:.2f} MB"
