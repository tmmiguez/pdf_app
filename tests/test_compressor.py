import logging

import pymupdf
import pytest

from pdf_app.compressor import comprimir
from pdf_app.log import configurar_log


@pytest.fixture(autouse=True)
def _log(tmp_path):
    configurar_log(tmp_path / "log.txt", console=False)
    yield
    configurar_log(None, console=False)


def test_arquivo_ja_abaixo_do_limite_nao_gera_saida(pdf_escaneado):
    pdf = pdf_escaneado(1)
    r = comprimir(pdf, limite_mb=50)
    assert r.abaixo_do_limite
    assert r.saida is None
    assert not (pdf.parent / "processo_comprimido.pdf").exists()


def test_comprime_abaixo_do_limite_e_para_no_primeiro_nivel_suficiente(pdf_escaneado):
    pdf = pdf_escaneado(4)
    original = pdf.stat().st_size
    limite_mb = original / 1_000_000 / 3
    r = comprimir(pdf, limite_mb=limite_mb)
    assert r.abaixo_do_limite
    assert r.saida == pdf.parent / "processo_comprimido.pdf"
    assert r.saida.stat().st_size == r.tamanho_final <= limite_mb * 1_000_000
    # parou antes de testar todos os níveis
    assert r.nivel != "máximo"
    assert len(r.tentativas) < 5
    with pymupdf.open(r.saida) as doc:
        assert doc.page_count == 4
    assert not list(pdf.parent.glob("*.tmp.pdf"))


def test_quando_nao_cabe_devolve_o_menor_resultado_e_sinaliza(pdf_escaneado):
    pdf = pdf_escaneado(2)
    r = comprimir(pdf, limite_mb=0.01)
    assert not r.abaixo_do_limite
    assert r.nivel == "máximo"
    assert r.saida is not None and r.saida.exists()
    assert r.tamanho_final == min(t for _, t in r.tentativas)
    assert r.tamanho_final < r.tamanho_original


def test_pdf_com_senha_gera_erro_claro(tmp_path, pdf_escaneado):
    pdf = pdf_escaneado(1)
    protegido = tmp_path / "senha.pdf"
    with pymupdf.open(pdf) as doc:
        doc.save(protegido, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    with pytest.raises(ValueError, match="senha"):
        comprimir(protegido, limite_mb=0.01)


def test_log_registra_as_etapas(tmp_path, pdf_escaneado):
    pdf = pdf_escaneado(2)
    comprimir(pdf, limite_mb=0.01)
    for h in logging.getLogger("pdf_app").handlers:
        h.flush()
    texto = (tmp_path / "log.txt").read_text(encoding="utf-8")
    assert "Tamanho original" in texto
    assert "Tentando nível 1/5 (sem perda)" in texto
    assert "Será preciso dividir" in texto


def test_arquivo_que_nao_e_pdf_gera_erro_em_portugues(tmp_path):
    falso = tmp_path / "falso.pdf"
    falso.write_text("isto não é um PDF")
    with pytest.raises(ValueError, match="Não foi possível abrir o PDF"):
        comprimir(falso, limite_mb=0.000001)
