"""Uso pela linha de comando (útil para testes):

    python -m pdf_app arquivo.pdf [--limite 10]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .compressor import LIMITE_PADRAO_MB
from .log import configurar_log
from .processador import processar


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pdf_app", description="Comprime PDFs para o limite dos tribunais.")
    p.add_argument("arquivo", type=Path)
    p.add_argument("--limite", type=float, default=LIMITE_PADRAO_MB, help="limite em MB (padrão: 10)")
    args = p.parse_args(argv)

    log = configurar_log(args.arquivo.parent / "pdf_app_log.txt")
    try:
        processar(args.arquivo, args.limite)
    except Exception as e:  # noqa: BLE001
        log.error("Falha: %s", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
