"""Fluxo completo: comprime e, se não couber no limite, divide em partes."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from .compressor import LIMITE_PADRAO_MB, MARGEM_PADRAO_PCT, ResultadoCompressao, comprimir
from .divisor import ResultadoDivisao, dividir
from .log import formatar_tamanho, get_logger


@dataclass
class ResultadoFinal:
    compressao: ResultadoCompressao
    divisao: ResultadoDivisao | None
    arquivos: list[Path]  # arquivos prontos para enviar ao tribunal


def processar(
    origem: Path | str,
    limite_mb: float = LIMITE_PADRAO_MB,
    pasta_saida: Path | None = None,
    margem_pct: float = MARGEM_PADRAO_PCT,
) -> ResultadoFinal:
    """margem_pct: folga de segurança abaixo do limite do tribunal. Alguns sistemas
    contam o tamanho de forma diferente (MiB, codificação do envio), então miramos
    um pouco abaixo. Ex.: limite 10 MB com margem de 10% -> alvo de 9 MB."""
    log = get_logger()
    origem = Path(origem)
    if not 0 <= margem_pct < 100:
        raise ValueError("A margem de segurança deve estar entre 0% e 99%.")
    alvo_mb = limite_mb * (1 - margem_pct / 100)
    inicio = time.perf_counter()
    log.info("=" * 70)
    log.info("Início do processamento")
    log.info(
        "Limite do tribunal: %s; margem de segurança: %g%%; tamanho máximo dos arquivos gerados: %s",
        formatar_tamanho(int(limite_mb * 1_000_000)),
        margem_pct,
        formatar_tamanho(int(alvo_mb * 1_000_000)),
    )

    rc = comprimir(origem, alvo_mb, pasta_saida)

    if rc.abaixo_do_limite:
        arquivos = [rc.saida] if rc.saida else [origem]
        rd = None
    else:
        log.info("Passando para a divisão do arquivo.")
        base = rc.saida or origem
        rd = dividir(base, alvo_mb, nome_base=origem, pasta_saida=pasta_saida)
        if rc.saida:
            rc.saida.unlink(missing_ok=True)  # o arquivo comprimido intermediário não é mais necessário
        arquivos = rd.partes

    log.info("Concluído em %.1f s. Arquivos prontos:", time.perf_counter() - inicio)
    for a in arquivos:
        log.info("  %s (%s)", a, formatar_tamanho(a.stat().st_size))
    return ResultadoFinal(rc, rd, arquivos)
