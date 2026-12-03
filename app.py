"""Ponto de entrada do executável (PyInstaller)."""

import multiprocessing

if __name__ == "__main__":
    # Precisa vir antes de qualquer outra coisa no .exe: o processo de trabalho
    # reabre este mesmo executável.
    multiprocessing.freeze_support()
    try:
        from pdf_app.web import main  # interface nova (WebView2, já incluso no Windows 10/11)
    except Exception:  # noqa: BLE001
        main = None
    if main is not None:
        try:
            main()
        except Exception:  # noqa: BLE001
            main = None  # WebView2 indisponível: cai para a janela clássica
    if main is None:
        from pdf_app.janela import main as main_classica

        main_classica()
