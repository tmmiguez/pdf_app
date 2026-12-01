"""Fluxo completo: comprime e, se não couber no limite, divide em partes."""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from .compressor import LIMITE_COM_MARGEM_MB, LIMITE_PADRAO_MB, ResultadoCompressao, comprimir
from .divisor import ResultadoDivisao, dividir
from .log import formatar_tamanho, get_logger
from .nomes import MODELO_PADRAO, validar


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
) -> ResultadoFinal:
    """usar_margem: com margem, os arquivos gerados ficam com até 9.500.000 bytes;
    sem margem, até 10.000.000 bytes. Alguns sistemas dos tribunais contam o tamanho
    de forma diferente, por isso a margem vem ligada por padrão.

    limite_mb: substitui os valores acima (usado nos testes e na linha de comando).
    """
    log = get_logger()
    origem = Path(origem)
    modelo_nome = validar(modelo_nome)  # falha cedo, antes de comprimir
    alvo_mb = limite_mb if limite_mb is not None else tamanho_maximo_mb(usar_margem)
    inicio = time.perf_counter()
    log.info("=" * 70)
    log.info("Início do processamento")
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

    rc = comprimir(origem, alvo_mb, pasta_saida, fixar_anotacoes=fixar_anotacoes)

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
                    fixar_anotacoes=fixar_anotacoes)
        if rc.saida:
            rc.saida.unlink(missing_ok=True)  # o arquivo comprimido intermediário não é mais necessário
        arquivos = rd.partes

    log.info("Concluído em %.1f s. Arquivos prontos:", time.perf_counter() - inicio)
    for a in arquivos:
        log.info("  %s (%s)", a, formatar_tamanho(a.stat().st_size))
    return ResultadoFinal(rc, rd, arquivos)
