import pytest

pytest.importorskip("tkinter")

from pdf_app.janela import _pdfs_de  # noqa: E402


def test_pdfs_de_aceita_arquivos_e_pastas(tmp_path):
    (tmp_path / "b.pdf").write_bytes(b"%PDF")
    (tmp_path / "a.PDF").write_bytes(b"%PDF")
    (tmp_path / "nota.txt").write_text("x")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "c.pdf").write_bytes(b"%PDF")
    pdfs, ignorados = _pdfs_de([str(tmp_path), str(tmp_path / "nota.txt"), f'"{sub / "c.pdf"}"'])
    assert [p.name for p in pdfs] == ["a.PDF", "b.pdf", "c.pdf"]  # pasta sem subpastas + arquivo avulso
    assert ignorados == 1


def test_geometria_da_interface_nova_e_ignorada():
    from pdf_app.janela import _geometria_valida

    assert _geometria_valida("web:1936x1048") == "900x720"
    assert _geometria_valida("") == "900x720"
    assert _geometria_valida("lixo") == "900x720"
    assert _geometria_valida("1000x700") == "1000x700"
    assert _geometria_valida("1000x700+10+20") == "1000x700+10+20"
    assert _geometria_valida("1000x700+-1920+0") == "1000x700+-1920+0"
