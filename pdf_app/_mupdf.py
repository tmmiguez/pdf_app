"""PyMuPDF carregado só no primeiro uso.

Carregar o PyMuPDF (DLLs grandes) leva de meio segundo a alguns segundos na primeira
abertura do dia, enquanto o antivírus confere os arquivos. Importá-lo no topo dos módulos
atrasava a janela inteira. Com este atalho, `from ._mupdf import pymupdf` não carrega nada;
o carregamento acontece no primeiro uso (ou antes, em segundo plano, por `carregar()`).
"""

from __future__ import annotations

import importlib
import threading

_trava = threading.Lock()
_modulo = None


def carregar():
    """Carrega o PyMuPDF (se ainda não estiver carregado) e devolve o módulo."""
    global _modulo
    if _modulo is None:
        with _trava:
            if _modulo is None:
                _modulo = importlib.import_module("pymupdf")
    return _modulo


class _Preguicoso:
    def __getattr__(self, nome: str):
        return getattr(carregar(), nome)

    def __repr__(self) -> str:
        return "<pymupdf (carregado no primeiro uso)>"


pymupdf = _Preguicoso()
