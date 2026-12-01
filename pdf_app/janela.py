"""Janela do app (Tkinter, já incluso no Python do Windows)."""

from __future__ import annotations

import logging
import os
import queue
import subprocess
import sys
import multiprocessing
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from . import __version__
from .compressor import LIMITE_PADRAO_MB, MARGEM_PADRAO_PCT
from .log import _DATA, _FORMATO, configurar_log, formatar_tamanho, get_logger
from .processador import processar

NOME_LOG = "pdf_app_log.txt"


class _FilaHandler(logging.Handler):
    """Envia as linhas do log para a janela (o processo de trabalho não pode mexer no Tk)."""

    def __init__(self, fila):
        super().__init__()
        self.fila = fila
        self.setFormatter(logging.Formatter(_FORMATO, _DATA))

    def emit(self, record: logging.LogRecord) -> None:
        self.fila.put(("log", record.levelno, self.format(record)))


def _executar(arquivo: Path, limite: float, margem: float, fila) -> None:
    """Roda em um processo separado.

    A compressão (PyMuPDF) não libera o Python enquanto trabalha, então rodá-la numa
    thread congelava a janela: o log e a barra só apareciam no fim. Em outro processo
    a janela continua respondendo e o log aparece em tempo real.
    """
    log = configurar_log(arquivo.parent / NOME_LOG, console=False)
    log.addHandler(_FilaHandler(fila))
    try:
        r = processar(arquivo, limite, margem_pct=margem)
        fila.put(("fim", True, r))
    except Exception as e:  # noqa: BLE001
        get_logger().error("Falha: %s", e)
        fila.put(("fim", False, str(e)))


class App:
    def __init__(self, raiz: tk.Tk, arquivo_inicial: Path | None = None):
        self.raiz = raiz
        self._mp = multiprocessing.get_context("spawn")
        self.fila = self._mp.Queue()
        self.processo = None
        self.trabalhando = False
        self.pasta_resultado: Path | None = None

        raiz.title(f"Compressor de PDF {__version__}")
        raiz.geometry("860x560")
        raiz.minsize(640, 420)

        topo = ttk.Frame(raiz, padding=10)
        topo.pack(fill="x")

        ttk.Label(topo, text="Arquivo PDF:").grid(row=0, column=0, sticky="w")
        self.var_arquivo = tk.StringVar(value=str(arquivo_inicial or ""))
        ttk.Entry(topo, textvariable=self.var_arquivo).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(topo, text="Escolher...", command=self.escolher).grid(row=0, column=2)

        ttk.Label(topo, text="Limite (MB):").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.var_limite = tk.StringVar(value=f"{LIMITE_PADRAO_MB:g}")
        ttk.Spinbox(topo, from_=1, to=100, increment=1, width=8, textvariable=self.var_limite).grid(
            row=1, column=1, sticky="w", padx=6, pady=(8, 0)
        )
        ttk.Label(topo, text="Margem de segurança (%):").grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.var_margem = tk.StringVar(value=f"{MARGEM_PADRAO_PCT:g}")
        ttk.Spinbox(topo, from_=0, to=50, increment=5, width=8, textvariable=self.var_margem).grid(
            row=2, column=1, sticky="w", padx=6, pady=(8, 0)
        )
        topo.columnconfigure(1, weight=1)

        botoes = ttk.Frame(raiz, padding=(10, 0))
        botoes.pack(fill="x")
        self.bt_processar = ttk.Button(botoes, text="Comprimir", command=self.iniciar)
        self.bt_processar.pack(side="left")
        self.bt_pasta = ttk.Button(botoes, text="Abrir pasta do resultado", command=self.abrir_pasta, state="disabled")
        self.bt_pasta.pack(side="left", padx=6)
        # No modo "indeterminado", o tema do Windows desenha um bloco verde mesmo parado.
        # Por isso a barra só aparece enquanto um arquivo está sendo processado.
        self.progresso = ttk.Progressbar(botoes, mode="indeterminate", length=160)

        ttk.Label(raiz, text="Log de execução:", padding=(10, 8, 10, 2)).pack(anchor="w")
        self.txt = ScrolledText(raiz, height=20, state="disabled", font=("Consolas", 9), wrap="word")
        self.txt.pack(fill="both", expand=True, padx=10)
        self.txt.tag_config("aviso", foreground="#9a6700")
        self.txt.tag_config("erro", foreground="#c62828")
        self.txt.tag_config("ok", foreground="#1b7f3b")

        self.var_status = tk.StringVar(value="Escolha um PDF e clique em Comprimir.")
        ttk.Label(raiz, textvariable=self.var_status, padding=10).pack(anchor="w")

        self.raiz.after(100, self._ler_fila)
        if arquivo_inicial:
            self.raiz.after(300, self.iniciar)

    # ---- ações ----
    def escolher(self) -> None:
        caminho = filedialog.askopenfilename(title="Escolha o PDF", filetypes=[("Arquivos PDF", "*.pdf")])
        if caminho:
            self.var_arquivo.set(caminho)

    def iniciar(self) -> None:
        if self.trabalhando:
            return
        arquivo = Path(self.var_arquivo.get().strip().strip('"'))
        if not arquivo.is_file() or arquivo.suffix.lower() != ".pdf":
            messagebox.showwarning("Arquivo inválido", "Escolha um arquivo PDF existente.")
            return
        try:
            limite = float(self.var_limite.get().replace(",", "."))
            if limite <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Limite inválido", "Informe o limite em MB, por exemplo 10.")
            return
        try:
            margem = float(self.var_margem.get().replace(",", "."))
            if not 0 <= margem < 100:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Margem inválida", "Informe a margem em %, entre 0 e 99. Por exemplo 10.")
            return

        self.trabalhando = True
        self.pasta_resultado = None
        self.bt_processar.config(state="disabled")
        self.bt_pasta.config(state="disabled")
        self.progresso.pack(side="right")
        self.progresso.start(12)
        self.var_status.set("Processando...")
        self.processo = self._mp.Process(target=_executar, args=(arquivo, limite, margem, self.fila), daemon=True)
        self.processo.start()

    def abrir_pasta(self) -> None:
        if not self.pasta_resultado:
            return
        if sys.platform == "win32":
            os.startfile(self.pasta_resultado)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(self.pasta_resultado)])

    # ---- atualização da tela ----
    def _escrever(self, texto: str, tag: str | None = None) -> None:
        self.txt.config(state="normal")
        self.txt.insert("end", texto + "\n", tag)
        self.txt.see("end")
        self.txt.config(state="disabled")

    def _ler_fila(self) -> None:
        try:
            while True:
                tipo, a, b = self.fila.get_nowait()
                if tipo == "log":
                    tag = "erro" if a >= logging.ERROR else "aviso" if a >= logging.WARNING else None
                    self._escrever(b, tag)
                else:
                    self._terminar(a, b)
        except queue.Empty:
            # Se o processo de trabalho morrer sem avisar (ex.: falta de memória), destrava a tela.
            if self.trabalhando and self.processo is not None and not self.processo.is_alive():
                self.processo.join(0.1)
                if self.fila.empty():
                    self._terminar(False, f"O processamento foi interrompido (código {self.processo.exitcode}).")
        self.raiz.after(100, self._ler_fila)

    def _terminar(self, sucesso: bool, resultado) -> None:
        self.trabalhando = False
        self.progresso.stop()
        self.progresso.pack_forget()
        self.bt_processar.config(state="normal")
        if not sucesso:
            self.var_status.set(f"Falhou: {resultado}")
            messagebox.showerror("Não foi possível concluir", str(resultado))
            return
        arquivos = resultado.arquivos
        self.pasta_resultado = arquivos[0].parent
        self.bt_pasta.config(state="normal")
        if resultado.divisao:
            msg = f"Pronto: dividido em {len(arquivos)} partes, todas abaixo do limite (com a margem de segurança)."
        elif resultado.compressao.saida:
            msg = (
                f"Pronto: {formatar_tamanho(resultado.compressao.tamanho_original)} -> "
                f"{formatar_tamanho(resultado.compressao.tamanho_final)}."
            )
        else:
            msg = "O arquivo já estava abaixo do limite. Nada foi alterado."
        self.var_status.set(msg)
        self._escrever(msg, "ok")


def main() -> None:
    multiprocessing.freeze_support()  # necessário no .exe gerado pelo PyInstaller
    # Permite arrastar um PDF para cima do .exe: o caminho chega como argumento.
    inicial = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    raiz = tk.Tk()
    App(raiz, inicial)
    raiz.mainloop()


if __name__ == "__main__":
    main()
