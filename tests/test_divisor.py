import pymupdf
import pytest

from pdf_app.divisor import PaginaGrandeDemais, _dividir_equilibrado, dividir
from pdf_app.log import configurar_log
from pdf_app.processador import processar


@pytest.fixture(autouse=True)
def _log():
    configurar_log(None, console=False)


def test_particao_equilibrada_minimiza_a_maior_parte():
    pesos = [5, 1, 1, 1, 1, 1, 5, 1, 1, 1, 1, 1]
    grupos = _dividir_equilibrado(pesos, 2)
    somas = [sum(pesos[a : b + 1]) for a, b in grupos]
    assert len(grupos) == 2
    assert max(somas) == 10  # 20 dividido igualmente
    # cobre todas as páginas, em ordem, sem sobreposição
    assert grupos[0][0] == 0 and grupos[-1][1] == len(pesos) - 1
    assert all(grupos[i][1] + 1 == grupos[i + 1][0] for i in range(len(grupos) - 1))


def test_divide_em_partes_equilibradas_abaixo_do_limite(pdf_escaneado):
    pdf = pdf_escaneado(8)
    tamanho = pdf.stat().st_size
    limite_mb = tamanho / 1_000_000 / 2.5  # exige pelo menos 3 partes
    r = dividir(pdf, limite_mb)
    assert len(r.partes) == 3
    assert all(t <= limite_mb * 1_000_000 for t in r.tamanhos)
    assert [p.name for p in r.partes] == [f"processo_parte{i}de3.pdf" for i in (1, 2, 3)]
    # todas as páginas presentes, em ordem
    paginas = 0
    for p, (a, b) in zip(r.partes, r.paginas):
        with pymupdf.open(p) as d:
            assert d.page_count == b - a + 1
            paginas += d.page_count
    assert paginas == 8
    # equilibrio: nenhuma parte com mais que o dobro da menor
    assert max(r.tamanhos) < 2 * min(r.tamanhos)


def test_pagina_maior_que_o_limite_gera_erro(pdf_escaneado):
    pdf = pdf_escaneado(2)
    with pytest.raises(PaginaGrandeDemais, match="página"):
        dividir(pdf, limite_mb=0.01)


def test_fluxo_completo_comprime_e_divide(pdf_escaneado):
    pdf = pdf_escaneado(6)
    r = processar(pdf, limite_mb=0.3)
    assert r.divisao is not None
    assert len(r.arquivos) >= 2
    assert all(a.stat().st_size <= 300_000 for a in r.arquivos)
    # o arquivo comprimido intermediário é removido; só ficam as partes
    assert not (pdf.parent / "processo_comprimido.pdf").exists()
    assert pdf.exists()  # o original nunca é alterado


def test_fluxo_completo_so_comprime_quando_basta(pdf_escaneado):
    pdf = pdf_escaneado(3)
    r = processar(pdf, limite_mb=pdf.stat().st_size / 1_000_000 / 2)
    assert r.divisao is None
    assert r.arquivos == [pdf.parent / "processo_comprimido.pdf"]


def test_margem_de_seguranca_mira_abaixo_do_limite(pdf_escaneado):
    pdf = pdf_escaneado(6)
    r = processar(pdf, limite_mb=0.4, margem_pct=25)  # alvo: 0,3 MB
    assert all(a.stat().st_size <= 300_000 for a in r.arquivos)


def test_margem_padrao_e_10_por_cento(pdf_escaneado):
    pdf = pdf_escaneado(6)
    r = processar(pdf, limite_mb=0.4)
    assert all(a.stat().st_size <= 360_000 for a in r.arquivos)


def test_margem_invalida(pdf_escaneado):
    with pytest.raises(ValueError, match="margem"):
        processar(pdf_escaneado(1), limite_mb=10, margem_pct=100)
