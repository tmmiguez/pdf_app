import pytest

from pdf_app.log import configurar_log
from pdf_app.nomes import PRESETS, ModeloInvalido, exemplo, renderizar, validar
from pdf_app.processador import processar


@pytest.mark.parametrize("modelo", list(PRESETS.values()))
def test_presets_sao_validos(modelo):
    assert exemplo(modelo).endswith(".pdf")


def test_renderizar_campos():
    assert renderizar("{nome} - Parte {parte} de {total}", "Autos", 2, 3, 51, 100) == "Autos - Parte 2 de 3.pdf"
    assert renderizar("{nome}_{parte:02d}", "Autos", 2, 3, 51, 100) == "Autos_02.pdf"
    assert renderizar("{nome} - págs. {inicio}-{fim}", "Autos", 2, 3, 51, 100) == "Autos - págs. 51-100.pdf"
    assert renderizar("{nome}_p{parte}.pdf", "A", 1, 2, 1, 1) == "A_p1.pdf"  # .pdf no modelo é ignorado


@pytest.mark.parametrize(
    "modelo, trecho",
    [
        ("", "vazio"),
        ("{nome}", "{parte}"),
        ("{nome}_{pagina}", "desconhecido"),
        ("{nome}_{parte", "desbalanceadas"),
        ("{nome}/{parte}", "caracteres"),
        ("{nome}_{parte:xyz}", "Formato"),
    ],
)
def test_modelos_invalidos(modelo, trecho):
    with pytest.raises(ModeloInvalido, match=trecho.replace("{", r"\{").replace("}", r"\}")):
        validar(modelo)


def test_divisao_usa_o_modelo_escolhido(pdf_escaneado):
    configurar_log(None, console=False)
    pdf = pdf_escaneado(6)
    r = processar(pdf, limite_mb=0.3, modelo_nome="{nome} - Parte {parte} de {total}")
    total = len(r.arquivos)
    assert [a.name for a in r.arquivos] == [f"processo - Parte {i} de {total}.pdf" for i in range(1, total + 1)]


def test_modelo_invalido_falha_antes_de_comprimir(pdf_escaneado):
    pdf = pdf_escaneado(1)
    with pytest.raises(ModeloInvalido):
        processar(pdf, limite_mb=0.01, modelo_nome="{nome}")
    assert not (pdf.parent / "processo_comprimido.pdf").exists()
