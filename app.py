"""Ponto de entrada do executável (PyInstaller)."""

import time

_INICIO = time.perf_counter()

import multiprocessing  # noqa: E402
import sys  # noqa: E402
import traceback  # noqa: E402


def _anotar_no_log(texto: str) -> None:
    """Registra no log do app por que a interface nova não abriu (para diagnóstico)."""
    try:
        from pdf_app import config

        caminho = config.caminho_log()
        caminho.parent.mkdir(parents=True, exist_ok=True)
        with caminho.open("a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  AVISO    {texto}\n")
    except Exception:  # noqa: BLE001
        pass


def _verificar_interface(arquivo: str) -> int:
    """Uso nos testes do GitHub: confere se as DLLs da interface nova carregam, sem abrir janela."""
    try:
        import webview  # noqa: F401

        if sys.platform == "win32":
            import webview.platforms.edgechromium  # noqa: F401  (carrega as DLLs do WebView2)
        resultado, codigo = "ok\n", 0
    except Exception:  # noqa: BLE001
        resultado, codigo = traceback.format_exc(), 1
    with open(arquivo, "w", encoding="utf-8") as f:
        f.write(resultado)
    return codigo


if __name__ == "__main__":
    # Precisa vir antes de qualquer outra coisa no .exe: o processo de trabalho
    # reabre este mesmo executável.
    multiprocessing.freeze_support()

    from pdf_app.desbloquear import desbloquear

    desbloquear()  # versão portátil: tira a marca da internet que impedia a interface nova

    if len(sys.argv) == 3 and sys.argv[1] == "--verificar-interface":
        sys.exit(_verificar_interface(sys.argv[2]))

    web = None
    try:
        from pdf_app import web

        web.main(_INICIO)  # interface nova (WebView2, já incluso no Windows 10/11)
    except Exception:  # noqa: BLE001
        if web is not None and web.janela_abriu:
            raise  # a janela nova chegou a abrir: não abre a clássica por cima
        _anotar_no_log("Interface nova não abriu; usando a janela clássica.\n" + traceback.format_exc())
        from pdf_app.janela import main as main_classica

        main_classica()
