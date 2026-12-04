"""Modos do processamento: comprimir, apenas dividir e comprimir (leve) e dividir."""

import pymupdf
import pytest

from pdf_app.log import configurar_log
from pdf_app.processador import processar


@pytest.fixture(autouse=True)
def _log(tmp_path):
    configurar_log(tmp_path / "log.txt", console=False)
    yield
    configurar_log(None, console=False)


def _imagens(pdf):
    with pymupdf.open(pdf) as d:
        return [d.extract_image(x[0])["image"] for p in d for x in p.get_images()]


def test_apenas_dividir_nao_comprime(pdf_escaneado):
    pdf = pdf_escaneado(4)
    tamanho = pdf.stat().st_size
    limite_mb = tamanho / 1_000_000 / 2.5  # precisa de 3 partes, sem compressão
    r = processar(pdf, limite_mb=limite_mb, modo="dividir")
    assert r.divisao is not None and r.compressao.saida is None and r.compressao.nivel is None
    assert len(r.arquivos) >= 3
    assert all(a.stat().st_size <= limite_mb * 1_000_000 for a in r.arquivos)
    assert not (pdf.parent / "processo_comprimido.pdf").exists()
    # as imagens são exatamente as do original: nenhuma perda de qualidade
    assert sum((_imagens(a) for a in r.arquivos), []) == _imagens(pdf)
    with pymupdf.open(r.arquivos[0]) as d:
        assert d.page_count >= 1


def test_apenas_dividir_arquivo_que_ja_cabe(pdf_escaneado):
    pdf = pdf_escaneado(1)
    r = processar(pdf, limite_mb=50, modo="dividir")
    assert r.divisao is None and r.arquivos == [pdf]


def test_apenas_dividir_respeita_a_margem(pdf_escaneado, monkeypatch):
    import pdf_app.processador as proc

    pdf = pdf_escaneado(3)
    tamanho = pdf.stat().st_size
    # sem margem: cabe inteiro; com margem: precisa dividir
    monkeypatch.setattr(proc, "LIMITE_PADRAO_MB", tamanho / 1_000_000 + 0.01)
    monkeypatch.setattr(proc, "LIMITE_COM_MARGEM_MB", tamanho / 1_000_000 * 0.95)
    assert processar(pdf, usar_margem=False, modo="dividir").divisao is None
    r = processar(pdf, usar_margem=True, modo="dividir")
    assert r.divisao is not None
    assert all(a.stat().st_size <= tamanho * 0.95 for a in r.arquivos)


def test_comprimir_e_dividir_usa_so_compressao_leve(pdf_escaneado):
    pdf = pdf_escaneado(4)
    # limite tão baixo que só os níveis fortes caberiam: o modo leve divide em vez disso
    limite_mb = pdf.stat().st_size / 1_000_000 / 6
    r = processar(pdf, limite_mb=limite_mb, modo="comprimir_dividir")
    assert [n for n, _ in r.compressao.tentativas] == ["sem perda", "leve"]
    assert r.divisao is not None and len(r.arquivos) >= 2
    assert all(a.stat().st_size <= limite_mb * 1_000_000 for a in r.arquivos)
    assert not (pdf.parent / "processo_comprimido.pdf").exists()  # intermediário apagado


def test_modo_desconhecido(pdf_escaneado):
    with pytest.raises(ValueError):
        processar(pdf_escaneado(1), modo="outro")


def test_comprimir_e_dividir_ate_o_nivel_escolhido(pdf_escaneado):
    pdf = pdf_escaneado(4)
    limite_mb = pdf.stat().st_size / 1_000_000 / 40  # nem o máximo basta: divide no fim
    r = processar(pdf, limite_mb=limite_mb, modo="comprimir_dividir", nivel_maximo="forte")
    assert [n for n, _ in r.compressao.tentativas] == ["sem perda", "leve", "médio", "forte"]
    assert r.divisao is not None
    assert all(a.stat().st_size <= limite_mb * 1_000_000 for a in r.arquivos)


def test_nivel_desconhecido(pdf_escaneado):
    with pytest.raises(ValueError):
        processar(pdf_escaneado(1), modo="comprimir_dividir", nivel_maximo="extremo")
