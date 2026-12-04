"""Fluxo completo, conforme o modo escolhido:

    comprimir          comprime (todos os níveis) e, se ainda não couber, divide em partes
    dividir            só divide em partes, sem mexer nas imagens
    comprimir_dividir  comprime só até o nível escolhido (padrão: leve) e divide o que
                       não couber, preservando a qualidade
"""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from ._mupdf import pymupdf  # carregado no primeiro uso
from .compressor import (
    LIMITE_COM_MARGEM_MB,
    LIMITE_PADRAO_MB,
    NIVEIS,
    NIVEL_MAXIMO_PADRAO,
    ResultadoCompressao,
    comprimir,
    niveis_ate,
)
from .divisor import ResultadoDivisao, dividir
from .log import formatar_tamanho, get_logger
from .nomes import MODELO_PADRAO, validar

MODOS: dict[str, str] = {
    "comprimir": "Comprimir (divide só se precisar)",
    "dividir": "Apenas dividir",
    "comprimir_dividir": "Comprimir e dividir",
}
MODO_PADRAO = "comprimir"


def _sem_compressao(origem: Path, alvo_mb: float) -> ResultadoCompressao:
    """Modo "Apenas dividir": confere o arquivo e o tamanho, sem comprimir nada."""
    log = get_logger()
    limite = int(alvo_mb * 1_000_000)
    tamanho = origem.stat().st_size
    log.info("Arquivo: %s", origem)
    log.info("Tamanho: %s (máximo por arquivo: %s)", formatar_tamanho(tamanho), formatar_tamanho(limite))
    try:
        doc = pymupdf.open(origem)
    except Exception:  # noqa: BLE001
        raise ValueError("Não foi possível abrir o PDF. O arquivo pode estar corrompido ou não ser um PDF.") from None
    with doc:
        if doc.needs_pass:
            raise ValueError("O PDF está protegido por senha.")
        log.info("Páginas: %d", doc.page_count)
    cabe = tamanho <= limite
    if cabe:
        log.info("O arquivo já está abaixo do limite. Não é preciso dividir.")
    return ResultadoCompressao(origem, tamanho, None, tamanho, None, cabe)


@dataclass
class ResultadoFinal:
    compressao: ResultadoCompressao
    divisao: ResultadoDivisao | None
    arquivos: list[Path]  # arquivos prontos para enviar ao tribunal


def tamanho_maximo_mb(usar_margem: bool) -> float:
    """Tamanho máximo dos arquivos gerados: 9.500.000 bytes com margem, 10.000.000 sem."""
    return LIMITE_COM_MARGEM_MB if usar_margem else LIMITE_PADRAO_MB


def processar(
    origem: Path | str,
    usar_margem: bool = True,
    pasta_saida: Path | None = None,
    limite_mb: float | None = None,
    modelo_nome: str = MODELO_PADRAO,
    fixar_anotacoes: bool = True,
    modo: str = MODO_PADRAO,
    nivel_maximo: str = NIVEL_MAXIMO_PADRAO,
    manter_documentos: bool = False,
) -> ResultadoFinal:
    """usar_margem: com margem, os arquivos gerados ficam com até 9.500.000 bytes;
    sem margem, até 10.000.000 bytes. Alguns sistemas dos tribunais contam o tamanho
    de forma diferente, por isso a margem vem ligada por padrão.

    limite_mb: substitui os valores acima (usado nos testes e na linha de comando).
    modo: "comprimir", "dividir" ou "comprimir_dividir" (ver MODOS).
    nivel_maximo: no modo "comprimir_dividir", o nível mais forte a tentar antes de dividir.
    manter_documentos: ao dividir um processo do SEI, tenta manter cada documento inteiro
    numa parte (preferência: se não der, divide página a página).
    """
    log = get_logger()
    if modo not in MODOS:
        raise ValueError(f"Modo desconhecido: {modo}")
    niveis = niveis_ate(nivel_maximo) if modo == "comprimir_dividir" else NIVEIS  # valida cedo
    origem = Path(origem)
    modelo_nome = validar(modelo_nome)  # falha cedo, antes de comprimir
    alvo_mb = limite_mb if limite_mb is not None else tamanho_maximo_mb(usar_margem)
    inicio = time.perf_counter()
    log.info("=" * 70)
    log.info("Início do processamento")
    if modo == "comprimir_dividir":
        log.info("Modo: %s (compressão até o nível '%s')", MODOS[modo], nivel_maximo)
    else:
        log.info("Modo: %s", MODOS[modo])
    if limite_mb is None:
        log.info(
            "Margem de segurança: %s; tamanho máximo dos arquivos gerados: %s bytes",
            "ligada" if usar_margem else "desligada",
            f"{int(alvo_mb * 1_000_000):,}".replace(",", "."),
        )
    else:
        log.info("Tamanho máximo dos arquivos gerados: %s", formatar_tamanho(int(alvo_mb * 1_000_000)))

    if pasta_saida is not None:
        pasta_saida = Path(pasta_saida)
        if pasta_saida.resolve() == origem.parent.resolve():
            pasta_saida = None
        else:
            pasta_saida.mkdir(parents=True, exist_ok=True)
    log.info("Pasta de destino: %s", pasta_saida or f"a mesma do arquivo ({origem.parent})")

    if modo == "dividir":
        rc = _sem_compressao(origem, alvo_mb)
    else:
        rc = comprimir(origem, alvo_mb, pasta_saida, fixar_anotacoes=fixar_anotacoes, niveis=niveis)

    if rc.abaixo_do_limite:
        rd = None
        if rc.saida:
            arquivos = [rc.saida]
        elif pasta_saida is not None:
            # Já cabia no limite: copia para a pasta escolhida, para todos os prontos ficarem juntos.
            copia = pasta_saida / origem.name
            shutil.copy2(origem, copia)
            log.info("Cópia do original salva na pasta de destino: %s", copia)
            arquivos = [copia]
        else:
            arquivos = [origem]
    else:
        log.info("Passando para a divisão do arquivo.")
        base = rc.saida or origem
        rd = dividir(base, alvo_mb, nome_base=origem, pasta_saida=pasta_saida, modelo_nome=modelo_nome,
                    fixar_anotacoes=fixar_anotacoes, manter_documentos=manter_documentos)
        if rc.saida:
            rc.saida.unlink(missing_ok=True)  # o arquivo comprimido intermediário não é mais necessário
        arquivos = rd.partes

    log.info("Concluído em %.1f s. Arquivos prontos:", time.perf_counter() - inicio)
    for a in arquivos:
        log.info("  %s (%s)", a, formatar_tamanho(a.stat().st_size))
    return ResultadoFinal(rc, rd, arquivos)
