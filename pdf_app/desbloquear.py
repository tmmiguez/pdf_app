"""Tira a "marca da internet" dos arquivos do programa (versão portátil).

Quando o zip baixado da internet é extraído pelo Windows, cada arquivo de dentro herda a
marca "veio da internet" (fluxo NTFS `Zone.Identifier`). O .NET se recusa a carregar DLLs
marcadas assim, e as DLLs do WebView2 (a interface nova) são carregadas pelo .NET: a
interface nova falhava e o programa caía na janela clássica. O instalador não tem esse
problema, porque os arquivos que ele grava não recebem a marca.

Apagar a marca é o mesmo que clicar em "Desbloquear" nas propriedades do arquivo.

Basta fazer isso uma vez por versão: depois, um arquivinho de aviso na pasta do programa
evita percorrer as centenas de DLLs a cada abertura (cada uma podia ser conferida de novo
pelo antivírus, o que atrasava o início).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def pasta_do_programa() -> Path | None:
    """Pasta com os arquivos do programa empacotado; None fora do .exe."""
    if not getattr(sys, "frozen", False):
        return None
    return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))


def _aviso(pasta: Path) -> Path:
    from . import __version__

    return pasta / f".desbloqueado-{__version__}"


def desbloquear(pasta: Path | None = None) -> int:
    """Apaga a marca da internet das DLLs da pasta (e subpastas). Devolve quantas tinham.

    Só faz algo no Windows, e só na primeira abertura de cada versão. Nunca dá erro:
    o pior caso é a interface nova não abrir, como antes.
    """
    if sys.platform != "win32" or os.environ.get("PDF_APP_SEM_DESBLOQUEIO"):
        return 0
    pasta = pasta or pasta_do_programa()
    if pasta is None:
        return 0
    aviso = _aviso(pasta)
    if aviso.exists():
        return 0  # já feito nesta versão
    removidas = 0
    for raiz, _pastas, arquivos in os.walk(pasta):
        for nome in arquivos:
            if not nome.lower().endswith((".dll", ".pyd", ".exe")):
                continue
            try:
                os.remove(os.path.join(raiz, nome) + ":Zone.Identifier")
                removidas += 1
            except OSError:
                pass  # sem marca (o normal) ou sem permissão
    try:
        aviso.write_text("ok\n", encoding="ascii")
    except OSError:
        pass  # pasta sem permissão de escrita: confere de novo na próxima abertura
    return removidas
