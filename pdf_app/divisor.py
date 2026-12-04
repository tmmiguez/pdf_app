"""Divisão de um PDF em partes de tamanho equilibrado, cada uma abaixo do limite.

Estratégia:
  1. Mede o "peso" aproximado de cada página (tamanho dela salva sozinha).
  2. Começa com o menor número de partes possível: ceil(tamanho total / limite).
  3. Distribui páginas consecutivas entre as partes de modo que a maior parte
     fique o menor possível (partes equilibradas, ordem das páginas preservada).
  4. Salva e confere o tamanho real de cada parte. Se alguma passar do limite,
     tenta de novo com uma parte a mais.

Com `manter_documentos` (processos do SEI), as unidades da divisão são os documentos
do processo em vez das páginas, para que cada documento fique inteiro numa parte.
Um documento maior que o limite é dividido entre partes, página a página. Se não
for possível (ou o PDF não for do SEI), a divisão segue página a página, como sempre.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from ._mupdf import pymupdf  # carregado no primeiro uso

from .log import formatar_tamanho, get_logger
from .nomes import MODELO_PADRAO, ModeloInvalido, renderizar, validar
from .sei import DocumentoSei, detectar_documentos

MB = 1_000_000
MARGEM = 0.97  # mira um pouco abaixo do limite, porque o peso por página é estimado


@dataclass
class ResultadoDivisao:
    partes: list[Path]
    tamanhos: list[int]
    paginas: list[tuple[int, int]]  # (primeira, última), numeradas a partir de 1


class PaginaGrandeDemais(Exception):
    pass


def _salvar(doc: pymupdf.Document, destino: Path) -> int:
    doc.save(destino, garbage=4, deflate=True, clean=True, use_objstms=True)
    return destino.stat().st_size


def _peso_das_paginas(doc: pymupdf.Document) -> list[int]:
    pesos = []
    for i in range(doc.page_count):
        with pymupdf.open() as unica:
            unica.insert_pdf(doc, from_page=i, to_page=i)
            pesos.append(len(unica.tobytes(garbage=4, deflate=True, use_objstms=True)))
    return pesos


def _agrupar(pesos: list[int], capacidade: int) -> list[tuple[int, int]]:
    """Agrupa páginas consecutivas sem ultrapassar `capacidade` (índices a partir de 0)."""
    grupos, inicio, soma = [], 0, 0
    for i, p in enumerate(pesos):
        if soma and soma + p > capacidade:
            grupos.append((inicio, i - 1))
            inicio, soma = i, 0
        soma += p
    grupos.append((inicio, len(pesos) - 1))
    return grupos


def _dividir_equilibrado(pesos: list[int], n: int) -> list[tuple[int, int]]:
    """Menor capacidade que permite agrupar em até `n` partes (busca binária)."""
    lo, hi = max(pesos), sum(pesos)
    while lo < hi:
        meio = (lo + hi) // 2
        if len(_agrupar(pesos, meio)) <= n:
            hi = meio
        else:
            lo = meio + 1
    return _agrupar(pesos, lo)


def _unidades_por_documento(
    documentos: list[DocumentoSei], pesos: list[int], capacidade: float
) -> list[tuple[int, int]]:
    """Faixas de páginas (índices a partir de 0) que não devem ser separadas: cada documento
    inteiro, ou página a página quando o documento sozinho passa da `capacidade`."""
    unidades = []
    for d in documentos:
        if sum(pesos[d.inicio : d.fim + 1]) > capacidade:
            unidades.extend((i, i) for i in range(d.inicio, d.fim + 1))
        else:
            unidades.append((d.inicio, d.fim))
    return unidades


def _dividir_unidades(pesos: list[int], unidades: list[tuple[int, int]], n: int) -> list[tuple[int, int]]:
    """Como `_dividir_equilibrado`, mas sem separar as páginas de uma mesma unidade."""
    pesos_unidades = [sum(pesos[a : b + 1]) for a, b in unidades]
    return [(unidades[a][0], unidades[b][1]) for a, b in _dividir_equilibrado(pesos_unidades, n)]


def nome_parte(
    origem: Path,
    i: int,
    total: int,
    pasta_saida: Path | None = None,
    modelo: str = MODELO_PADRAO,
    paginas: tuple[int, int] = (0, 0),
) -> Path:
    pasta = pasta_saida or origem.parent
    return pasta / renderizar(modelo, origem.stem, i, total, paginas[0], paginas[1])


def dividir(
    arquivo: Path | str,
    limite_mb: float,
    nome_base: Path | None = None,
    pasta_saida: Path | None = None,
    modelo_nome: str = MODELO_PADRAO,
    fixar_anotacoes: bool = True,
    manter_documentos: bool = False,
) -> ResultadoDivisao:
    """Divide `arquivo` em partes de até `limite_mb`.

    nome_base: arquivo cujo nome será usado nas partes (ex.: o PDF original do usuário,
    quando `arquivo` é a versão comprimida).
    manter_documentos: em processos do SEI, tenta manter cada documento inteiro numa parte.
    É só uma preferência: se não der, divide página a página.
    """
    log = get_logger()
    modelo_nome = validar(modelo_nome)
    arquivo = Path(arquivo)
    nome_base = Path(nome_base) if nome_base else arquivo
    limite = int(limite_mb * MB)
    tamanho = arquivo.stat().st_size

    with pymupdf.open(arquivo) as doc:
        total_paginas = doc.page_count
        log.info("Dividindo %s (%s, %d páginas)...", arquivo.name, formatar_tamanho(tamanho), total_paginas)
        log.info("Medindo o tamanho de cada página...")
        pesos = _peso_das_paginas(doc)

        maior = max(range(total_paginas), key=lambda i: pesos[i])
        if pesos[maior] > limite:
            msg = (
                f"A página {maior + 1} sozinha tem cerca de {formatar_tamanho(pesos[maior])}, "
                f"acima do limite de {formatar_tamanho(limite)}. Não é possível dividir."
            )
            log.error(msg)
            raise PaginaGrandeDemais(msg)

        # Os pesos somados superestimam (fontes e recursos compartilhados contam várias vezes),
        # então convertemos para a escala do arquivo real.
        escala = tamanho / sum(pesos)
        pedidas = max(2, math.ceil(tamanho / (limite * MARGEM)))

        unidades = None
        if manter_documentos:
            unidades = _unidades_sei(doc, pesos, limite * MARGEM / escala)

        tentados: set[tuple[tuple[int, int], ...]] = set()
        while True:
            if unidades is not None and pedidas > len(unidades):
                log.info(
                    "Não foi possível manter os documentos do SEI inteiros. Dividindo página a página."
                )
                unidades = None
                pedidas = max(2, math.ceil(tamanho / (limite * MARGEM)))
            if unidades is None and pedidas > total_paginas:
                break
            if unidades is not None:
                grupos = _dividir_unidades(pesos, unidades, pedidas)
            else:
                grupos = _dividir_equilibrado(pesos, pedidas)
            if tuple(grupos) in tentados:  # mesma divisão de antes: já se sabe que não cabe
                pedidas += 1
                continue
            tentados.add(tuple(grupos))
            n = len(grupos)
            estimados = [sum(pesos[a : b + 1]) * escala for a, b in grupos]
            log.info(
                "Tentando %d partes: %s",
                n,
                ", ".join(f"págs. {a + 1}-{b + 1} (~{formatar_tamanho(int(e))})" for (a, b), e in zip(grupos, estimados)),
            )

            partes, tamanhos = [], []
            for i, (a, b) in enumerate(grupos, start=1):
                destino = nome_parte(nome_base, i, n, pasta_saida, modelo_nome, (a + 1, b + 1))
                if destino.resolve() in {arquivo.resolve(), nome_base.resolve()} or destino in partes:
                    for p in partes:
                        p.unlink(missing_ok=True)
                    raise ModeloInvalido(
                        f"O modelo de nome gera '{destino.name}' repetido ou igual ao arquivo original."
                    )
                with pymupdf.open() as parte:
                    parte.insert_pdf(doc, from_page=a, to_page=b)
                    if fixar_anotacoes:
                        parte.bake(annots=True, widgets=True)  # assinaturas visíveis em cada parte
                    tamanhos.append(_salvar(parte, destino))
                partes.append(destino)

            if max(tamanhos) <= limite:
                for p, t, (a, b) in zip(partes, tamanhos, grupos):
                    log.info("  %s: páginas %d a %d, %s", p.name, a + 1, b + 1, formatar_tamanho(t))
                return ResultadoDivisao(partes, tamanhos, [(a + 1, b + 1) for a, b in grupos])

            log.info(
                "  A maior parte ficou com %s, acima do limite. Tentando com uma parte a mais.",
                formatar_tamanho(max(tamanhos)),
            )
            for p in partes:
                p.unlink(missing_ok=True)
            pedidas += 1

    msg = "Não foi possível dividir o arquivo em partes abaixo do limite."
    log.error(msg)
    raise PaginaGrandeDemais(msg)


def _unidades_sei(doc: pymupdf.Document, pesos: list[int], capacidade: float) -> list[tuple[int, int]] | None:
    """Unidades da divisão por documento do SEI, ou None (com o motivo no log) se não der."""
    log = get_logger()
    try:
        documentos = detectar_documentos(doc)
    except Exception as e:  # noqa: BLE001 - a detecção nunca deve impedir a divisão
        log.info("Não foi possível ler os rodapés do SEI (%s). Dividindo página a página.", e)
        return None
    if not documentos:
        log.info("Não foram encontrados documentos do SEI no rodapé das páginas. Dividindo página a página.")
        return None
    log.info("Processo do SEI com %d documentos. Tentando manter cada documento inteiro numa parte.",
             len(documentos))
    unidades = _unidades_por_documento(documentos, pesos, capacidade)
    for d in documentos:
        if (d.inicio, d.fim) not in unidades:
            log.info(
                "  O documento %s (%s, págs. %d-%d) sozinho passa do limite e será dividido entre partes.",
                d.numero, d.nome or "sem nome", d.inicio + 1, d.fim + 1,
            )
    return unidades
