"""Testes da ponte entre a interface web e o Python (sem abrir janela)."""

import os
import threading
from pathlib import Path

import pytest

from conftest import adicionar_assinatura_visivel
from pdf_app.web import Api, coletar_pdfs


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_APP_CONFIG", str(tmp_path / "cfg" / "config.json"))
    eventos = []
    a = Api(eventos.append)
    a.eventos = eventos
    yield a
    a.encerrar()


def test_estado_inicial_traz_opcoes_presets_e_niveis(api):
    e = api.estado_inicial()
    assert e["opcoes"]["usar_margem"] is True
    assert e["opcoes"]["fixar_anotacoes"] is True
    assert e["opcoes"]["manter_documentos"] is True
    assert e["opcoes"]["tema"] == "sistema"
    assert len(e["niveis"]) == 5 and e["niveis"][0]["dpi"] is None
    assert e["presets"]


def test_adicionar_traz_paginas_e_tamanho_e_ignora_duplicados(api, pdf_escaneado, tmp_path):
    pdf = pdf_escaneado(2)
    (tmp_path / "nota.txt").write_text("x")
    r = api.adicionar([str(pdf), str(pdf), str(tmp_path / "nota.txt")])
    assert r == {"novos": 1, "ignorados": 1}
    [item] = api.listar()
    assert item["paginas"] == 2 and item["tamanho"] == pdf.stat().st_size
    assert api.eventos[-1]["tipo"] == "itens"


def test_salvar_opcoes_persiste_e_recusa_modelo_invalido(api):
    o = api.salvar_opcoes({"usar_margem": False, "tema": "escuro", "modelo_nome": "{nome}_{parte}"})
    assert o["usar_margem"] is False and o["tema"] == "escuro" and o["modelo_nome"] == "{nome}_{parte}"
    o = api.salvar_opcoes({"modelo_nome": "{nome}", "tema": "roxo"})
    assert o["modelo_nome"] == "{nome}_{parte}" and o["tema"] == "escuro"
    assert Api().opcoes.tema == "escuro"  # relido do disco


def test_previa_nome(api):
    assert api.previa_nome("{nome} - Parte {parte}")["exemplo"] == "processo - Parte 1.pdf"
    assert not api.previa_nome("{nome}")["ok"]


def test_renderizar_so_arquivos_conhecidos(api, pdf_escaneado, tmp_path):
    pdf = pdf_escaneado(1)
    assert not api.renderizar(str(pdf), 0, 1)["ok"]  # ainda não está na fila
    api.adicionar([str(pdf)])
    r = api.renderizar(str(pdf), 5, 0.5)  # página fora do intervalo vira a última
    assert r["ok"] and r["total"] == 1 and r["pagina"] == 0 and r["img"].startswith("data:image/png;base64,")


def test_fila_completa_com_divisao_e_assinatura(api, pdf_escaneado):
    """Roda a fila de verdade (processo separado) e confere os eventos e o resultado."""
    grande = adicionar_assinatura_visivel(pdf_escaneado(3, "autos.pdf"))
    api.adicionar([str(grande)])
    fim = threading.Event()
    enviar_original = api._enviar

    def enviar(e):
        enviar_original(e)
        if e["tipo"] == "fila_concluida":
            fim.set()

    api._enviar = enviar
    # limite artificialmente baixo para forçar a divisão: 0,25 MB
    import pdf_app.processador as proc

    original = proc.tamanho_maximo_mb
    proc.tamanho_maximo_mb = lambda usar_margem: 0.25
    try:
        assert api.iniciar() == {"ok": True}
        assert fim.wait(180)
    finally:
        proc.tamanho_maximo_mb = original
    tipos = [e["tipo"] for e in api.eventos]
    assert "log" in tipos and "item" in tipos
    [item] = api.listar()
    assert item["situacao"] == "concluido", item["resultado"]
    # o log não vai para a pasta do PDF, e sim para a pasta de configurações do app
    assert not list(grande.parent.glob("*.txt"))
    assert "autos.pdf" in (Path(os.environ["PDF_APP_CONFIG"]).with_name("log.txt")).read_text(encoding="utf-8")


def test_coletar_pdfs_de_pastas(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"%PDF")
    (tmp_path / "b.txt").write_text("x")
    pdfs, ignorados = coletar_pdfs([str(tmp_path), str(tmp_path / "b.txt")])
    assert [p.name for p in pdfs] == ["a.pdf"] and ignorados == 1


def test_tamanho_do_texto(api):
    assert api.estado_inicial()["opcoes"]["tamanho_texto"] == 100
    assert api.salvar_opcoes({"tamanho_texto": 130})["tamanho_texto"] == 130
    assert api.salvar_opcoes({"tamanho_texto": 500})["tamanho_texto"] == 130  # valor fora da lista é ignorado
    assert Api().opcoes.tamanho_texto == 130


def test_dimensoes_das_paginas(api, pdf_escaneado):
    pdf = pdf_escaneado(3)
    assert not api.dimensoes(str(pdf))["ok"]  # ainda não está na fila
    api.adicionar([str(pdf)])
    r = api.dimensoes(str(pdf))
    assert r["ok"] and len(r["paginas"]) == 3 and all(w > 0 and h > 0 for w, h in r["paginas"])


def test_importar_interface_nao_carrega_pymupdf():
    """A janela abre antes de o PyMuPDF (pesado) terminar de carregar."""
    import subprocess
    import sys

    codigo = "import sys, pdf_app.web, pdf_app.trabalho; assert 'pymupdf' not in sys.modules, 'carregou'"
    subprocess.run([sys.executable, "-c", codigo], check=True)


def test_pymupdf_preguicoso_funciona(tmp_path):
    from pdf_app._mupdf import carregar, pymupdf

    with pymupdf.open() as d:
        d.new_page()
        assert d.page_count == 1
    assert carregar().Document is pymupdf.Document


def test_modo_padrao_e_persistido(api):
    e = api.estado_inicial()
    assert e["opcoes"]["modo"] == "comprimir"
    assert set(e["modos"]) == {"comprimir", "dividir", "comprimir_dividir"}
    assert api.salvar_opcoes({"modo": "dividir"})["modo"] == "dividir"
    assert api.salvar_opcoes({"modo": "xyz"})["modo"] == "dividir"  # valor inválido é ignorado
    assert Api().opcoes.modo == "dividir"


def test_nivel_maximo_persistido(api):
    assert api.estado_inicial()["opcoes"]["nivel_maximo"] == "leve"
    assert api.salvar_opcoes({"nivel_maximo": "forte"})["nivel_maximo"] == "forte"
    assert api.salvar_opcoes({"nivel_maximo": "sem perda"})["nivel_maximo"] == "forte"  # não é escolha válida
    assert Api().opcoes.nivel_maximo == "forte"


def _expostos_ao_javascript(obj, base="", funcoes=None, vistos=None):
    """Mesma varredura que o pywebview faz na Api para montar `window.pywebview.api`."""
    import inspect

    funcoes = {} if funcoes is None else funcoes
    vistos = set() if vistos is None else vistos
    if id(obj) in vistos:
        return funcoes
    vistos.add(id(obj))
    for nome in dir(obj):
        if nome.startswith("_"):
            continue
        attr = getattr(obj, nome)
        completo = f"{base}.{nome}" if base else nome
        if inspect.ismethod(attr) or inspect.isfunction(attr):
            funcoes[completo] = attr
        elif inspect.isclass(attr) or (not callable(attr) and hasattr(attr, "__module__")):
            _expostos_ao_javascript(attr, completo, funcoes, vistos)
    return funcoes


def test_janela_nao_fica_exposta_ao_javascript(api):
    # Com a janela num atributo público, o pywebview percorria a janela inteira ao abrir
    # (e esperava até 15 s em cada medida), travando o início.
    class JanelaFalsa:
        __module__ = "webview.window"

        @property
        def width(self):
            raise AssertionError("o pywebview não deve ler a janela")

        def destroy(self):
            pass

    api._janela = JanelaFalsa()
    expostos = _expostos_ao_javascript(api)
    assert all("." not in nome or nome.startswith("opcoes.") for nome in expostos)
    assert "estado_inicial" in expostos and "renderizar" in expostos
