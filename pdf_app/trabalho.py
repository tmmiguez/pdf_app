"""Processamento de um PDF em um processo separado, com eventos para a interface.

A compressão (PyMuPDF) não libera o Python enquanto trabalha; rodá-la na mesma
thread/processo da janela a congelaria. Aqui cada arquivo roda em outro processo e
manda eventos (log, etapa, resultado) por uma fila de multiprocessing.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from ._mupdf import pymupdf  # carregado no primeiro uso

from .compressor import NIVEIS
from .config import caminho_log
from .log import _DATA, _FORMATO, configurar_log, get_logger
from .processador import processar

_RE_NIVEL = re.compile(r"nível (\d+)/(\d+)")


class _FilaHandler(logging.Handler):
    """Envia as linhas do log e a etapa atual para a interface."""

    def __init__(self, fila, item_id: str):
        super().__init__()
        self.fila = fila
        self.item_id = item_id
        self.setFormatter(logging.Formatter(_FORMATO, _DATA))

    def emit(self, record: logging.LogRecord) -> None:
        texto = self.format(record)
        self.fila.put({"tipo": "log", "id": self.item_id, "nivel": record.levelname, "texto": texto})
        msg = record.getMessage()
        m = _RE_NIVEL.search(msg)
        if msg.startswith("Tentando nível") and m:
            atual, total = int(m.group(1)), int(m.group(2))
            nome = NIVEIS[atual - 1].nome
            self.fila.put({"tipo": "etapa", "id": self.item_id, "etapa": f"Nível {atual} de {total}: {nome}",
                           "progresso": (atual - 1) / (total + 1)})
        elif msg.startswith("Dividindo"):
            self.fila.put({"tipo": "etapa", "id": self.item_id, "etapa": "Dividindo em partes", "progresso": 0.9})


def _arquivo_log() -> Path | None:
    """O log vai para a pasta de configurações do app; se ela não puder ser criada, fica só na tela."""
    caminho = caminho_log()
    try:
        caminho.parent.mkdir(parents=True, exist_ok=True)
        return caminho
    except OSError:
        return None


def _paginas(caminho: Path) -> int:
    try:
        with pymupdf.open(caminho) as d:
            return d.page_count
    except Exception:  # noqa: BLE001
        return 0


def executar(item_id: str, arquivo: Path, opcoes: dict, fila) -> None:
    """Ponto de entrada do processo de trabalho. `opcoes`: modo, usar_margem, fixar_anotacoes,
    manter_documentos, modelo_nome, pasta_destino (str ou None)."""
    arquivo = Path(arquivo)
    pasta_destino = Path(opcoes["pasta_destino"]) if opcoes.get("pasta_destino") else None
    log = configurar_log(_arquivo_log(), console=False)
    log.addHandler(_FilaHandler(fila, item_id))
    try:
        r = processar(
            arquivo,
            usar_margem=opcoes.get("usar_margem", True),
            modelo_nome=opcoes.get("modelo_nome") or "{nome}_parte{parte}de{total}",
            pasta_saida=pasta_destino,
            fixar_anotacoes=opcoes.get("fixar_anotacoes", True),
            modo=opcoes.get("modo") or "comprimir",
            nivel_maximo=opcoes.get("nivel_maximo") or "leve",
            manter_documentos=opcoes.get("manter_documentos", True),
        )
        arquivos = [
            {"caminho": str(a), "nome": a.name, "tamanho": a.stat().st_size, "paginas": _paginas(a)}
            for a in r.arquivos
        ]
        if r.divisao:
            situacao = "dividido"
        elif r.compressao.saida:
            situacao = "comprimido"
        else:
            situacao = "intacto"
        fila.put({
            "tipo": "fim",
            "id": item_id,
            "ok": True,
            "situacao": situacao,
            "modo": opcoes.get("modo") or "comprimir",
            "nivel": r.compressao.nivel,
            "tamanho_original": r.compressao.tamanho_original,
            "tamanho_final": sum(a["tamanho"] for a in arquivos),
            "arquivos": arquivos,
            "pasta": str(r.arquivos[0].parent),
        })
    except Exception as e:  # noqa: BLE001
        get_logger().error("Falha: %s", e)
        fila.put({"tipo": "fim", "id": item_id, "ok": False, "erro": str(e), "pasta": str(arquivo.parent)})
