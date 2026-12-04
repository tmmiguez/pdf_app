import sys

from pdf_app import desbloquear


def test_fora_do_exe_nao_faz_nada(tmp_path):
    assert desbloquear.pasta_do_programa() is None
    assert desbloquear.desbloquear() == 0


def test_nunca_da_erro(tmp_path, monkeypatch):
    (tmp_path / "a.dll").write_bytes(b"x")
    monkeypatch.setattr(sys, "platform", "win32")
    # Fora do Windows não há fluxos NTFS: nenhuma marca removida, e nenhum erro.
    n = desbloquear.desbloquear(tmp_path)
    assert n >= 0
