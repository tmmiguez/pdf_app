import pymupdf
import pytest

from conftest import adicionar_assinatura_visivel
from pdf_app.log import configurar_log
from pdf_app.processador import processar

REGIAO_ASSINATURA = pymupdf.Rect(300, 700, 560, 780)
REGIAO_CARIMBO = pymupdf.Rect(40, 40, 300, 80)


@pytest.fixture(autouse=True)
def _log():
    configurar_log(None, console=False)


def _texto_na_pagina(page, regiao):
    return " ".join(page.get_text("text", clip=regiao).split())


def test_compressao_fixa_assinatura_e_carimbo_na_pagina(pdf_escaneado):
    pdf = adicionar_assinatura_visivel(pdf_escaneado(3))
    r = processar(pdf, limite_mb=pdf.stat().st_size / 1_000_000 / 2)
    assert r.divisao is None
    with pymupdf.open(r.arquivos[0]) as doc:
        assert "FULANO DE TAL" in _texto_na_pagina(doc[-1], REGIAO_ASSINATURA)
        assert "Documento assinado eletronicamente" in _texto_na_pagina(doc[0], REGIAO_CARIMBO)
        # o texto continua lá, mas não há mais campos nem anotações: virou conteúdo da página
        assert not any(True for p in doc for _ in p.widgets())
        assert not any(True for p in doc for _ in p.annots())


def test_divisao_mantem_assinatura_na_parte_certa(pdf_escaneado):
    pdf = adicionar_assinatura_visivel(pdf_escaneado(4))
    r = processar(pdf, limite_mb=0.3)
    assert len(r.arquivos) >= 2
    with pymupdf.open(r.arquivos[-1]) as ultima, pymupdf.open(r.arquivos[0]) as primeira:
        assert "FULANO DE TAL" in _texto_na_pagina(ultima[-1], REGIAO_ASSINATURA)
        assert "Documento assinado eletronicamente" in _texto_na_pagina(primeira[0], REGIAO_CARIMBO)
        assert not any(True for _ in ultima[-1].widgets())
        assert not any(True for _ in primeira[0].annots())


def test_opcao_desligada_mantem_campos_como_estavam(pdf_escaneado):
    pdf = adicionar_assinatura_visivel(pdf_escaneado(3))
    r = processar(pdf, limite_mb=pdf.stat().st_size / 1_000_000 / 2, fixar_anotacoes=False)
    with pymupdf.open(r.arquivos[0]) as doc:
        assert sum(1 for p in doc for _ in p.widgets()) == 1
        assert sum(1 for p in doc for _ in p.annots()) == 1
