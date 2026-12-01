"""Ponto de entrada do executável (PyInstaller)."""

import multiprocessing

if __name__ == "__main__":
    # Precisa vir antes de qualquer outra coisa no .exe: o processo de trabalho
    # reabre este mesmo executável.
    multiprocessing.freeze_support()
    from pdf_app.janela import main

    main()
