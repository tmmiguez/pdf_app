"""Divisão mantendo inteiros os documentos de um processo do SEI (PDFs sintéticos)."""

import pymupdf
import pytest

from conftest import _pagina_escaneada
from pdf_app.divisor import _dividir_unidades, _unidades_por_documento, dividir
from pdf_app.log import configurar_log
from pdf_app.processador import processar
from pdf_app.sei import DocumentoSei, agrupar, detectar_documentos, ler_rodape

PROCESSO = "12345.678901/2026-00"


@pytest.fixture(autouse=True)
def _log():
    configurar_log(None, console=False)


def criar_processo_sei(destino, documentos, rodape=True):
    """documentos: lista de (nome, número, páginas). Páginas escaneadas (pesadas) com o
    rodapé do SEI em texto, como nos processos exportados."""
    doc = pymupdf.open()
    pg = 0
    for nome, numero, paginas in documentos:
        for _ in range(paginas):
            pg += 1
            page = doc.new_page(width=595, height=842)
            page.insert_image(pymupdf.Rect(0, 0, 595, 800), stream=_pagina_escaneada(pg, 1240, 1754))
            if rodape:
                ident = f"({numero})" if numero else ""
                page.insert_text((30, 830), f"{nome} {ident}         SEI {PROCESSO} / pg. {pg}", fontsize=8)
    doc.save(destino)
    return destino


def _docs_por_parte(partes):
    """Para cada parte, o conjunto de números de documento que aparecem nela."""
    saida = []
    for p in partes:
        with pymupdf.open(p) as d:
            saida.append([ler_rodape(pg.get_text())[0] for pg in d])
    return saida


def test_le_rodape_com_e_sem_parenteses():
    assert ler_rodape("texto\nPetição Inicial (7176197)         SEI 23079.256833/2026-62 / pg. 3\n") == (
        "7176197", "Petição Inicial")
    assert ler_rodape("Folha de Informação 7188249         SEI 23079.256833/2026-62 / pg. 69") == (
        "7188249", "Folha de Informação")
    assert ler_rodape("Ofício 3364 (7176202)  SEI 23079.256833/2026-62 / pg. 68") == ("7176202", "Ofício 3364")
    assert ler_rodape("um texto qualquer sem rodapé") is None


def test_agrupa_paginas_seguidas_e_paginas_sem_rodape():
    r = [("1000001", "A"), ("1000001", "A"), None, ("1000002", "B"), ("1000003", "C")]
    docs = agrupar(r)
    assert [(d.numero, d.inicio, d.fim) for d in docs] == [("1000001", 0, 2), ("1000002", 3, 3), ("1000003", 4, 4)]


def test_sem_rodape_suficiente_nao_detecta():
    assert agrupar([None, None, ("1000001", "A"), None]) is None
    assert agrupar([("1000001", "A")] * 5) is None  # um documento só: nada a manter junto


def test_unidades_quebram_documento_maior_que_o_limite():
    docs = [DocumentoSei("1", "A", 0, 1), DocumentoSei("2", "B", 2, 5)]
    pesos = [1, 1, 5, 5, 5, 5]
    assert _unidades_por_documento(docs, pesos, capacidade=10) == [(0, 1), (2, 2), (3, 3), (4, 4), (5, 5)]


def test_divisao_por_unidades_nao_separa_documentos():
    pesos = [1] * 10
    unidades = [(0, 2), (3, 7), (8, 9)]  # 3, 5 e 2 páginas
    grupos = _dividir_unidades(pesos, unidades, 2)
    assert grupos == [(0, 2), (3, 9)] or grupos == [(0, 7), (8, 9)]


def test_mantem_documentos_inteiros(tmp_path):
    # Página a página, a divisão em 2 partes cortaria o documento do meio (pág. 3 a 6).
    pdf = criar_processo_sei(tmp_path / "sei.pdf", [("Ofício", 1000001, 3), ("Petição", 1000002, 4),
                                                    ("Anexo", 1000003, 1)])
    limite_mb = pdf.stat().st_size / 1_000_000 * 0.8
    (tmp_path / "normal").mkdir()
    (tmp_path / "sei").mkdir()
    normal = dividir(pdf, limite_mb, pasta_saida=tmp_path / "normal")
    assert any(len(set(d)) > 1 and "1000002" in d for d in _docs_por_parte(normal.partes))

    r = dividir(pdf, limite_mb, pasta_saida=tmp_path / "sei", manter_documentos=True)
    por_parte = _docs_por_parte(r.partes)
    vistos = [n for parte in por_parte for n in dict.fromkeys(parte)]
    assert len(vistos) == len(set(vistos)), f"documento repartido: {por_parte}"
    assert sum(len(p) for p in por_parte) == 8
    assert all(t <= limite_mb * 1_000_000 for t in r.tamanhos)


def test_documento_maior_que_o_limite_e_dividido_sem_erro(tmp_path):
    pdf = criar_processo_sei(tmp_path / "sei.pdf", [("Curto", 1000001, 1), ("Anexo enorme", 1000002, 6),
                                                    ("Despacho", 1000003, 1)])
    limite_mb = pdf.stat().st_size / 1_000_000 / 3
    r = dividir(pdf, limite_mb, manter_documentos=True)
    assert all(t <= limite_mb * 1_000_000 for t in r.tamanhos)
    assert sum(b - a + 1 for a, b in r.paginas) == 8


def test_pdf_sem_rodape_sei_divide_normalmente(tmp_path):
    pdf = criar_processo_sei(tmp_path / "comum.pdf", [("X", 1, 6)], rodape=False)
    with pymupdf.open(pdf) as d:
        assert detectar_documentos(d) is None
    limite_mb = pdf.stat().st_size / 1_000_000 / 2.5
    r = dividir(pdf, limite_mb, manter_documentos=True)
    assert len(r.partes) >= 3
    assert all(t <= limite_mb * 1_000_000 for t in r.tamanhos)


@pytest.mark.parametrize("modo", ["comprimir", "dividir", "comprimir_dividir"])
def test_opcao_chega_a_divisao_em_todos_os_modos(tmp_path, modo, monkeypatch):
    import pdf_app.processador as proc

    pedidos = []

    class Parou(Exception):
        pass

    def espiao(*a, **k):
        pedidos.append(k.get("manter_documentos"))
        raise Parou

    monkeypatch.setattr(proc, "dividir", espiao)
    pdf = criar_processo_sei(tmp_path / "sei.pdf", [("A", 1000001, 2), ("B", 1000002, 2)])
    with pytest.raises(Parou):
        processar(pdf, limite_mb=0.01, modo=modo, manter_documentos=True)
    assert pedidos == [True]
