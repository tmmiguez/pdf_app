from pdf_app import config


def test_salva_e_carrega(tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_APP_CONFIG", str(tmp_path / "sub" / "config.json"))
    assert config.carregar() == config.Opcoes()  # sem arquivo: padrão
    config.salvar(config.Opcoes(usar_margem=False, modelo_nome="{nome}_{parte}", ultima_pasta="C:/x"))
    o = config.carregar()
    assert o.usar_margem is False
    assert o.modelo_nome == "{nome}_{parte}"
    assert o.ultima_pasta == "C:/x"


def test_arquivo_corrompido_usa_padrao(tmp_path, monkeypatch):
    arq = tmp_path / "config.json"
    monkeypatch.setenv("PDF_APP_CONFIG", str(arq))
    arq.write_text("{ isso não é json", encoding="utf-8")
    assert config.carregar() == config.Opcoes()
    arq.write_text('{"usar_margem": "sim", "modelo_nome": 5}', encoding="utf-8")
    assert config.carregar() == config.Opcoes()  # tipos errados viram o padrão
