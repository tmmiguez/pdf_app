"""Lembra as últimas opções usadas (arquivo JSON na pasta do usuário)."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .nomes import MODELO_PADRAO


@dataclass
class Opcoes:
    modo: str = "comprimir"  # comprimir | dividir | comprimir_dividir
    nivel_maximo: str = "leve"  # modo comprimir_dividir: leve | médio | forte | máximo
    usar_margem: bool = True
    fixar_anotacoes: bool = True  # assinaturas e carimbos desenhados na página
    manter_documentos: bool = True  # ao dividir processos do SEI, cada documento numa parte só
    modelo_nome: str = MODELO_PADRAO
    ultima_pasta: str = ""
    usar_pasta_destino: bool = False  # False: salva na pasta de cada PDF
    pasta_destino: str = ""
    geometria: str = ""
    tema: str = "sistema"  # claro | escuro | sistema
    tamanho_texto: int = 100  # 100 | 115 | 130 (%)


def caminho_config() -> Path:
    if os.environ.get("PDF_APP_CONFIG"):
        return Path(os.environ["PDF_APP_CONFIG"])
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return base / "CompressorPDF" / "config.json"
    return Path.home() / ".config" / "compressor_pdf" / "config.json"


def caminho_log() -> Path:
    """Log de execução: fica junto das configurações do app, nunca na pasta dos PDFs."""
    return caminho_config().with_name("log.txt")


def carregar() -> Opcoes:
    """Lê as opções salvas. Se o arquivo não existir ou estiver corrompido, usa o padrão."""
    try:
        dados = json.loads(caminho_config().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Opcoes()
    if not isinstance(dados, dict):
        return Opcoes()
    padrao = Opcoes()
    valores = {}
    for f in fields(Opcoes):
        v = dados.get(f.name, getattr(padrao, f.name))
        valores[f.name] = v if isinstance(v, type(getattr(padrao, f.name))) else getattr(padrao, f.name)
    return Opcoes(**valores)


def salvar(opcoes: Opcoes) -> None:
    """Grava as opções. Falhas de gravação são ignoradas: não devem travar o app."""
    try:
        caminho = caminho_config()
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(json.dumps(asdict(opcoes), ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
