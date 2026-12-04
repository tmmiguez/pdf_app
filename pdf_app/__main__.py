"""Uso pela linha de comando (útil para testes):

    python -m pdf_app arquivo.pdf [--modo dividir] [--sem-margem] [--limite MB]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .log import configurar_log
from .processador import MODOS, processar


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pdf_app", description="Comprime PDFs para o limite dos tribunais.")
    p.add_argument("arquivo", type=Path)
    p.add_argument(
        "--sem-margem", action="store_true",
        help="mira 10.000.000 bytes em vez de 9.500.000 (padrão: com margem)",
    )
    p.add_argument(
        "--nao-fixar", action="store_true",
        help="não desenha assinaturas e carimbos na página (padrão: desenha, como imprimir em PDF)",
    )
    p.add_argument(
        "--modo", choices=list(MODOS), default="comprimir",
        help="comprimir (divide só se precisar), dividir (sem comprimir) ou comprimir_dividir (compressão até --nivel-maximo + divisão)",
    )
    p.add_argument(
        "--nivel-maximo", default="leve", choices=["leve", "médio", "forte", "máximo"],
        help="no modo comprimir_dividir: nível mais forte de compressão antes de dividir (padrão: leve)",
    )
    p.add_argument(
        "--nao-manter-documentos", action="store_true",
        help="ao dividir um processo do SEI, não tenta manter cada documento inteiro numa parte",
    )
    p.add_argument("--limite", type=float, default=None, help="outro tamanho máximo, em MB (opcional)")
    args = p.parse_args(argv)

    from .trabalho import _arquivo_log

    log = configurar_log(_arquivo_log())
    try:
        processar(
            args.arquivo,
            usar_margem=not args.sem_margem,
            limite_mb=args.limite,
            fixar_anotacoes=not args.nao_fixar,
            modo=args.modo,
            nivel_maximo=args.nivel_maximo,
            manter_documentos=not args.nao_manter_documentos,
        )
    except Exception as e:  # noqa: BLE001
        log.error("Falha: %s", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
