"""Detecção dos documentos de um processo do SEI, pelo rodapé de cada página.

Os PDFs de processos exportados do SEI trazem, no rodapé de toda página, algo como

    Petição Inicial (7176197)         SEI 23079.256833/2026-62 / pg. 3

isto é: o nome do documento, o número dele no SEI (entre parênteses), o número do
processo e a página no processo. Páginas seguidas com o mesmo número de documento
formam um documento, que a divisão tenta manter inteiro na mesma parte.

A detecção é só uma preferência: se o PDF não tiver esse rodapé (ou só em poucas
páginas), `detectar_documentos` devolve None e a divisão segue página a página.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Nome do documento, número (entre parênteses ou não, como em "Folha de Informação 7188249"),
# "SEI <número do processo>" e "pg. <n>". Fica no fim do texto da página.
_RE_RODAPE = re.compile(
    r"(?P<nome>[^\n]*?)\s*\(?(?P<numero>\d{6,})\)?\s+SEI\s+(?P<processo>[\d./-]+)\s*/\s*pg\.?\s*(?P<pagina>\d+)",
    re.IGNORECASE,
)

# Mínimo de páginas com rodapé reconhecido para confiar na detecção.
FRACAO_MINIMA = 0.6


@dataclass
class DocumentoSei:
    numero: str
    nome: str
    inicio: int  # índice da primeira página (a partir de 0)
    fim: int  # índice da última página (inclusive)

    @property
    def paginas(self) -> int:
        return self.fim - self.inicio + 1


def ler_rodape(texto: str) -> tuple[str, str] | None:
    """(número do documento, nome) do rodapé SEI no texto de uma página, ou None."""
    achados = list(_RE_RODAPE.finditer(texto))
    if not achados:
        return None
    m = achados[-1]  # o rodapé é a última ocorrência da página
    return m.group("numero"), m.group("nome").strip()


def agrupar(rodapes: list[tuple[str, str] | None]) -> list[DocumentoSei] | None:
    """Agrupa páginas seguidas com o mesmo número de documento.

    Páginas sem rodapé reconhecido ficam com o documento anterior (ou com o seguinte,
    se estiverem no começo). Devolve None se o rodapé aparecer em poucas páginas ou se
    houver um documento só (não haveria o que manter junto)."""
    total = len(rodapes)
    reconhecidas = sum(1 for r in rodapes if r)
    if total == 0 or reconhecidas < max(2, FRACAO_MINIMA * total):
        return None

    docs: list[DocumentoSei] = []
    for i, r in enumerate(rodapes):
        if r is None:
            if docs:
                docs[-1].fim = i
            continue
        numero, nome = r
        if docs and docs[-1].numero == numero:
            docs[-1].fim = i
        elif not docs and i > 0:
            docs.append(DocumentoSei(numero, nome, 0, i))  # páginas iniciais sem rodapé
        else:
            docs.append(DocumentoSei(numero, nome, i, i))
    return docs if len(docs) >= 2 else None


def detectar_documentos(doc) -> list[DocumentoSei] | None:
    """Documentos SEI de um `pymupdf.Document`, ou None se não for um processo do SEI."""
    rodapes = []
    for pagina in doc:
        try:
            texto = pagina.get_text("text")
        except Exception:  # noqa: BLE001 - página com texto ilegível: trata como sem rodapé
            texto = ""
        rodapes.append(ler_rodape(texto))
    return agrupar(rodapes)
