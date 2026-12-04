"""Janela do app (Tkinter, já incluso no Python do Windows).

- Fila de PDFs: cada arquivo é processado em sequência, em um processo separado.
- Arrastar e soltar PDFs (ou pastas) na janela, via tkinterdnd2 quando disponível.
- Modelo de nome das partes com presets.
- As últimas opções ficam salvas (ver config.py).
"""

from __future__ import annotations

import itertools
import logging
import multiprocessing
import os
import re
import queue
import subprocess
import sys
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from . import __version__, config
from .log import _DATA, _FORMATO, configurar_log, formatar_tamanho, get_logger
from .nomes import PRESETS, ModeloInvalido, exemplo, validar
from .processador import MODOS, processar

try:  # arrastar e soltar (opcional: sem a biblioteca, o app funciona sem esse recurso)
    from tkinterdnd2 import DND_FILES, TkinterDnD
except Exception:  # noqa: BLE001
    TkinterDnD = None
    DND_FILES = None

PERSONALIZADO = "Personalizado"

# Situações de cada item da fila
NA_FILA = "Na fila"
PROCESSANDO = "Processando..."


class _FilaHandler(logging.Handler):
    """Envia as linhas do log para a janela (o processo de trabalho não pode mexer no Tk)."""

    def __init__(self, fila):
        super().__init__()
        self.fila = fila
        self.setFormatter(logging.Formatter(_FORMATO, _DATA))

    def emit(self, record: logging.LogRecord) -> None:
        self.fila.put(("log", record.levelno, self.format(record)))


def _executar(
    arquivo: Path, usar_margem: bool, fixar_anotacoes: bool, modelo_nome: str, pasta_destino: Path | None, fila,
    modo: str = "comprimir",
    nivel_maximo: str = "leve",
    manter_documentos: bool = True,
) -> None:
    """Processa UM arquivo, em um processo separado.

    A compressão (PyMuPDF) não libera o Python enquanto trabalha, então rodá-la numa
    thread congelava a janela. Em outro processo a janela continua respondendo e o log
    aparece em tempo real.
    """
    from .trabalho import _arquivo_log

    log = configurar_log(_arquivo_log(), console=False)
    log.addHandler(_FilaHandler(fila))
    try:
        r = processar(
            arquivo,
            usar_margem=usar_margem,
            modelo_nome=modelo_nome,
            pasta_saida=pasta_destino,
            fixar_anotacoes=fixar_anotacoes,
            modo=modo,
            nivel_maximo=nivel_maximo,
            manter_documentos=manter_documentos,
        )
        if r.divisao:
            resumo = f"Dividido em {len(r.arquivos)} partes"
        elif r.compressao.saida:
            resumo = (
                f"Pronto: {formatar_tamanho(r.compressao.tamanho_original)} -> "
                f"{formatar_tamanho(r.compressao.tamanho_final)}"
            )
        else:
            resumo = "Já estava abaixo do limite"
        fila.put(("fim", True, (resumo, str(r.arquivos[0].parent))))
    except Exception as e:  # noqa: BLE001
        get_logger().error("Falha: %s", e)
        fila.put(("fim", False, (str(e), str(arquivo.parent))))


@dataclass
class Item:
    id: str
    caminho: Path
    situacao: str = NA_FILA
    pasta_resultado: Path | None = None
    rodada: bool = False  # concluído na rodada atual da fila


def _pdfs_de(caminhos: list[str]) -> tuple[list[Path], int]:
    """Converte caminhos soltos/escolhidos em PDFs. Pastas trazem os PDFs de dentro (sem subpastas).

    Devolve (pdfs, quantidade ignorada).
    """
    pdfs, ignorados = [], 0
    for c in caminhos:
        p = Path(c.strip().strip('"'))
        if p.is_dir():
            pdfs.extend(sorted(x for x in p.iterdir() if x.is_file() and x.suffix.lower() == ".pdf"))
        elif p.is_file() and p.suffix.lower() == ".pdf":
            pdfs.append(p)
        else:
            ignorados += 1
    return pdfs, ignorados


_FORMATO_GEOMETRIA = re.compile(r"\d+x\d+([+-]-?\d+[+-]-?\d+)?")


def _geometria_valida(texto: str) -> str:
    """Tamanho salvo pela janela clássica ("900x720+10+10"); o resto (ex.: "web:1936x1048",
    gravado pela interface nova) é ignorado e a janela abre no tamanho padrão."""
    return texto if _FORMATO_GEOMETRIA.fullmatch(texto or "") else "900x720"


class App:
    def __init__(self, raiz: tk.Tk, arquivos_iniciais: list[Path] | None = None):
        self.raiz = raiz
        self._mp = multiprocessing.get_context("spawn")
        self.fila = self._mp.Queue()
        self.processo = None
        self.item_atual: Item | None = None
        self.itens: dict[str, Item] = {}
        self._ids = itertools.count(1)
        self.rodando = False  # a fila está sendo processada
        self.opcoes = config.carregar()

        raiz.title(f"Compressor de PDF {__version__}")
        raiz.geometry(_geometria_valida(self.opcoes.geometria))
        raiz.minsize(700, 600)
        raiz.protocol("WM_DELETE_WINDOW", self.fechar)

        self.var_status = tk.StringVar()
        ttk.Label(raiz, textvariable=self.var_status, padding=(10, 4, 10, 10)).pack(side="bottom", anchor="w")

        self._montar_fila()
        self._montar_opcoes()
        self._montar_acoes()
        self._montar_log()

        self._atualizar_status_ocioso()

        self._ativar_arrastar_e_soltar()
        self.raiz.after(100, self._ler_fila)

        if arquivos_iniciais:
            self.adicionar([str(a) for a in arquivos_iniciais])
            self.raiz.after(300, self.iniciar)

    # ------------------------------------------------------------------ montagem
    def _montar_fila(self) -> None:
        quadro = ttk.LabelFrame(self.raiz, text="Fila de arquivos", padding=8)
        quadro.pack(fill="both", expand=True, padx=10, pady=(10, 4))

        self.dica = ttk.Label(
            quadro,
            text="Arraste PDFs (ou uma pasta) para esta janela, ou clique em Adicionar PDFs."
            if TkinterDnD
            else "Clique em Adicionar PDFs para montar a fila.",
            foreground="#555555",
        )
        self.dica.pack(anchor="w", pady=(0, 6))

        corpo = ttk.Frame(quadro)
        corpo.pack(fill="both", expand=True)
        self.tabela = ttk.Treeview(corpo, columns=("tamanho", "situacao"), height=7, selectmode="extended")
        self.tabela.heading("#0", text="Arquivo", anchor="w")
        self.tabela.heading("tamanho", text="Tamanho", anchor="e")
        self.tabela.heading("situacao", text="Situação", anchor="w")
        self.tabela.column("#0", width=360, stretch=True)
        self.tabela.column("tamanho", width=90, anchor="e", stretch=False)
        self.tabela.column("situacao", width=280, stretch=True)
        self.tabela.tag_configure("ok", foreground="#1b7f3b")
        self.tabela.tag_configure("erro", foreground="#c62828")
        self.tabela.tag_configure("ativo", foreground="#0b5cad")
        barra = ttk.Scrollbar(corpo, orient="vertical", command=self.tabela.yview)
        self.tabela.configure(yscrollcommand=barra.set)
        self.tabela.pack(side="left", fill="both", expand=True)
        barra.pack(side="left", fill="y")
        self.tabela.bind("<Double-1>", lambda e: self.abrir_pasta())
        self.tabela.bind("<Delete>", lambda e: self.remover())
        self.tabela.bind("<<TreeviewSelect>>", lambda e: self._atualizar_botoes())

        botoes = ttk.Frame(quadro)
        botoes.pack(fill="x", pady=(6, 0))
        ttk.Button(botoes, text="Adicionar PDFs...", command=self.escolher).pack(side="left")
        self.bt_remover = ttk.Button(botoes, text="Remover", command=self.remover)
        self.bt_remover.pack(side="left", padx=6)
        self.bt_limpar = ttk.Button(botoes, text="Limpar concluídos", command=self.limpar_concluidos)
        self.bt_limpar.pack(side="left")

    def _montar_opcoes(self) -> None:
        quadro = ttk.LabelFrame(self.raiz, text="Opções", padding=8)
        quadro.pack(fill="x", padx=10, pady=4)

        caixas = ttk.Frame(quadro)
        caixas.grid(row=0, column=0, columnspan=3, sticky="w")
        modos = ttk.Frame(caixas)
        modos.pack(anchor="w", pady=(0, 6))
        ttk.Label(modos, text="O que fazer:").pack(side="left")
        self.var_modo = tk.StringVar(value=self.opcoes.modo if self.opcoes.modo in MODOS else "comprimir")
        for valor, rotulo in MODOS.items():
            ttk.Radiobutton(
                modos, text=rotulo, value=valor, variable=self.var_modo, command=self._salvar_opcoes
            ).pack(side="left", padx=(6, 0))
        self.var_margem = tk.BooleanVar(value=self.opcoes.usar_margem)
        ttk.Checkbutton(
            caixas,
            text="Usar margem de segurança (arquivos de até 9,5 MB em vez de 10 MB)",
            variable=self.var_margem,
            command=self._salvar_opcoes,
        ).pack(anchor="w")
        self.var_fixar = tk.BooleanVar(value=self.opcoes.fixar_anotacoes)
        ttk.Checkbutton(
            caixas,
            text="Manter assinaturas e carimbos visíveis (fixa na página, como ao imprimir em PDF)",
            variable=self.var_fixar,
            command=self._salvar_opcoes,
        ).pack(anchor="w", pady=(4, 0))

        ttk.Label(quadro, text="Nome das partes, se precisar dividir:").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.var_preset = tk.StringVar()
        self.cb_preset = ttk.Combobox(
            quadro, textvariable=self.var_preset, values=[*PRESETS, PERSONALIZADO], state="readonly", width=38
        )
        self.cb_preset.grid(row=1, column=1, sticky="w", padx=6, pady=(8, 0))
        self.cb_preset.bind("<<ComboboxSelected>>", self._preset_escolhido)

        ttk.Label(quadro, text="Modelo:").grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.var_modelo = tk.StringVar(value=self.opcoes.modelo_nome)
        ttk.Entry(quadro, textvariable=self.var_modelo).grid(row=2, column=1, columnspan=2, sticky="ew", padx=6, pady=(6, 0))
        self.var_modelo.trace_add("write", lambda *_: self._modelo_editado())

        self.lb_exemplo = ttk.Label(quadro, foreground="#555555")
        self.lb_exemplo.grid(row=3, column=1, columnspan=2, sticky="w", padx=6, pady=(2, 0))
        ttk.Label(
            quadro,
            text="Campos: {nome}  {parte}  {total}  {inicio}  {fim}   (ex.: {parte:02d} para 01, 02...)",
            foreground="#777777",
        ).grid(row=4, column=1, columnspan=2, sticky="w", padx=6)
        ttk.Label(quadro, text="Salvar os arquivos prontos:").grid(row=5, column=0, sticky="nw", pady=(10, 0))
        self.var_usar_destino = tk.BooleanVar(value=self.opcoes.usar_pasta_destino)
        ttk.Radiobutton(
            quadro, text="Na mesma pasta de cada PDF", value=False,
            variable=self.var_usar_destino, command=self._destino_alterado,
        ).grid(row=5, column=1, columnspan=2, sticky="w", padx=6, pady=(10, 0))
        linha = ttk.Frame(quadro)
        linha.grid(row=6, column=1, columnspan=2, sticky="ew", padx=6, pady=(2, 0))
        ttk.Radiobutton(
            linha, text="Em outra pasta:", value=True,
            variable=self.var_usar_destino, command=self._destino_alterado,
        ).pack(side="left")
        self.var_destino = tk.StringVar(value=self.opcoes.pasta_destino)
        self.en_destino = ttk.Entry(linha, textvariable=self.var_destino)
        self.en_destino.pack(side="left", fill="x", expand=True, padx=6)
        self.bt_destino = ttk.Button(linha, text="Escolher pasta...", command=self.escolher_destino)
        self.bt_destino.pack(side="left")
        self.var_destino.trace_add("write", lambda *_: self._salvar_opcoes())

        quadro.columnconfigure(2, weight=1)
        self._modelo_editado(salvar=False)
        self._destino_alterado(salvar=False)

    def _montar_acoes(self) -> None:
        barra = ttk.Frame(self.raiz, padding=(10, 4))
        barra.pack(fill="x")
        self.bt_processar = ttk.Button(barra, text="Comprimir fila", command=self.iniciar)
        self.bt_processar.pack(side="left")
        self.bt_pasta = ttk.Button(barra, text="Abrir pasta do resultado", command=self.abrir_pasta)
        self.bt_pasta.pack(side="left", padx=6)
        # No modo "indeterminado", o tema do Windows desenha um bloco verde mesmo parado.
        # Por isso a barra só aparece enquanto um arquivo está sendo processado.
        self.progresso = ttk.Progressbar(barra, mode="indeterminate", length=160)

    def _montar_log(self) -> None:
        ttk.Label(self.raiz, text="Log de execução:", padding=(10, 4, 10, 2)).pack(anchor="w")
        self.txt = ScrolledText(self.raiz, height=9, state="disabled", font=("Consolas", 9), wrap="word")
        self.txt.pack(fill="both", expand=True, padx=10)
        self.txt.tag_config("aviso", foreground="#9a6700")
        self.txt.tag_config("erro", foreground="#c62828")
        self.txt.tag_config("ok", foreground="#1b7f3b")

    def _ativar_arrastar_e_soltar(self) -> None:
        if TkinterDnD is None or not hasattr(self.raiz, "drop_target_register"):
            return
        try:
            self.raiz.drop_target_register(DND_FILES)
            self.raiz.dnd_bind("<<Drop>>", self._soltou)
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ fila
    def adicionar(self, caminhos: list[str]) -> None:
        pdfs, ignorados = _pdfs_de(caminhos)
        ja_na_fila = {i.caminho.resolve() for i in self.itens.values() if i.situacao in (NA_FILA, PROCESSANDO)}
        novos = 0
        for p in pdfs:
            if p.resolve() in ja_na_fila:
                continue
            item = Item(f"i{next(self._ids)}", p)
            self.itens[item.id] = item
            try:
                tamanho = formatar_tamanho(p.stat().st_size)
            except OSError:
                tamanho = "?"
            self.tabela.insert("", "end", iid=item.id, text=p.name, values=(tamanho, NA_FILA))
            ja_na_fila.add(p.resolve())
            novos += 1
        if pdfs:
            self.opcoes.ultima_pasta = str(pdfs[-1].parent)
            self._salvar_opcoes()
        if ignorados:
            self._escrever(f"{ignorados} item(ns) ignorado(s): só arquivos .pdf ou pastas com PDFs.", "aviso")
        if novos and not self.rodando:
            self._atualizar_status_ocioso()
        self._atualizar_botoes()

    def escolher(self) -> None:
        caminhos = filedialog.askopenfilenames(
            title="Escolha os PDFs",
            filetypes=[("Arquivos PDF", "*.pdf")],
            initialdir=self.opcoes.ultima_pasta or None,
        )
        if caminhos:
            self.adicionar(list(caminhos))

    def _soltou(self, evento) -> str:
        self.adicionar(list(self.raiz.tk.splitlist(evento.data)))
        return getattr(evento, "action", "copy")

    def remover(self) -> None:
        for iid in self.tabela.selection():
            if self.itens[iid].situacao == PROCESSANDO:
                continue
            self.tabela.delete(iid)
            del self.itens[iid]
        self._atualizar_botoes()
        if not self.rodando:
            self._atualizar_status_ocioso()

    def limpar_concluidos(self) -> None:
        for iid, item in list(self.itens.items()):
            if item.situacao not in (NA_FILA, PROCESSANDO):
                self.tabela.delete(iid)
                del self.itens[iid]
        self._atualizar_botoes()
        if not self.rodando:
            self._atualizar_status_ocioso()

    def _pendentes(self) -> list[Item]:
        return [self.itens[iid] for iid in self.tabela.get_children() if self.itens[iid].situacao == NA_FILA]

    # ------------------------------------------------------------------ processamento
    def iniciar(self) -> None:
        if self.rodando:
            return
        if not self._pendentes():
            messagebox.showinfo("Fila vazia", "Adicione PDFs à fila antes de comprimir.")
            return
        try:
            validar(self.var_modelo.get())
        except ModeloInvalido as e:
            messagebox.showwarning("Modelo de nome inválido", str(e))
            return
        if self.var_usar_destino.get():
            destino = self._pasta_destino()
            if destino is None:
                messagebox.showwarning("Pasta de destino", "Escolha a pasta onde salvar os arquivos prontos.")
                return
            try:
                destino.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                messagebox.showwarning("Pasta de destino", f"Não foi possível usar a pasta:\n{destino}\n\n{e}")
                return
        self.rodando = True
        self.bt_processar.config(state="disabled")
        self.progresso.pack(side="right")
        self.progresso.start(12)
        self._proximo()

    def _proximo(self) -> None:
        pendentes = self._pendentes()
        if not pendentes:
            self._fila_terminada()
            return
        item = pendentes[0]
        if not item.caminho.is_file():
            self._marcar(item, "Erro: arquivo não encontrado", "erro")
            item.rodada = True
            self.raiz.after(10, self._proximo)
            return
        self.item_atual = item
        self._marcar(item, PROCESSANDO, "ativo")
        self.tabela.see(item.id)
        total = len(self._concluidos_nesta_rodada()) + len(pendentes)
        feitos = len(self._concluidos_nesta_rodada()) + 1
        self.var_status.set(f"Processando {feitos} de {total}: {item.caminho.name}")
        self.processo = self._mp.Process(
            target=_executar,
            args=(
                item.caminho,
                self.var_margem.get(),
                self.var_fixar.get(),
                self.var_modelo.get(),
                self._pasta_destino(),
                self.fila,
                self.var_modo.get(),
                self.opcoes.nivel_maximo,
                self.opcoes.manter_documentos,
            ),
            daemon=True,
        )
        self.processo.start()

    def _concluidos_nesta_rodada(self) -> list[Item]:
        return [i for i in self.itens.values() if i.rodada]

    def _item_terminou(self, sucesso: bool, dados: tuple[str, str]) -> None:
        item = self.item_atual
        self.item_atual = None
        self.processo = None
        if item is None or item.id not in self.itens:
            self.raiz.after(10, self._proximo)
            return
        texto, pasta = dados
        item.pasta_resultado = Path(pasta) if pasta else None
        item.rodada = True
        if sucesso:
            self._marcar(item, texto, "ok")
            self._escrever(f"{item.caminho.name}: {texto}", "ok")
        else:
            self._marcar(item, f"Erro: {texto}", "erro")
        self.raiz.after(10, self._proximo)

    def _fila_terminada(self) -> None:
        feitos = self._concluidos_nesta_rodada()
        erros = sum(1 for i in feitos if i.situacao.startswith("Erro"))
        for i in feitos:
            i.rodada = False
        self.rodando = False
        self.progresso.stop()
        self.progresso.pack_forget()
        self.bt_processar.config(state="normal")
        msg = f"Fila concluída: {len(feitos)} arquivo(s)"
        msg += f", {erros} com erro." if erros else ", todos sem erro."
        self.var_status.set(msg)
        self._escrever(msg, "erro" if erros else "ok")
        self._atualizar_botoes()

    def _marcar(self, item: Item, situacao: str, tag: str | None = None) -> None:
        item.situacao = situacao
        if self.tabela.exists(item.id):
            self.tabela.set(item.id, "situacao", situacao)
            self.tabela.item(item.id, tags=(tag,) if tag else ())

    # ------------------------------------------------------------------ opções
    def _preset_escolhido(self, _evento=None) -> None:
        nome = self.var_preset.get()
        if nome in PRESETS:
            self.var_modelo.set(PRESETS[nome])

    def _modelo_editado(self, salvar: bool = True) -> None:
        modelo = self.var_modelo.get()
        preset = next((n for n, m in PRESETS.items() if m == modelo.strip()), PERSONALIZADO)
        if self.var_preset.get() != preset:
            self.var_preset.set(preset)
        try:
            self.lb_exemplo.config(text=f"Exemplo: {exemplo(modelo)}", foreground="#555555")
            if salvar:
                self._salvar_opcoes()
        except ModeloInvalido as e:
            self.lb_exemplo.config(text=str(e), foreground="#c62828")

    def _pasta_destino(self) -> Path | None:
        """Pasta escolhida pelo usuário, ou None para salvar na pasta de cada PDF."""
        if not self.var_usar_destino.get():
            return None
        texto = self.var_destino.get().strip().strip('"')
        return Path(texto) if texto else None

    def escolher_destino(self) -> None:
        pasta = filedialog.askdirectory(
            title="Pasta para salvar os arquivos prontos",
            initialdir=self.var_destino.get() or self.opcoes.ultima_pasta or None,
            mustexist=False,
        )
        if pasta:
            self.var_destino.set(pasta)
            self.var_usar_destino.set(True)
            self._destino_alterado()

    def _destino_alterado(self, salvar: bool = True) -> None:
        estado = "normal" if self.var_usar_destino.get() else "disabled"
        self.en_destino.config(state=estado)
        if salvar:
            self._salvar_opcoes()

    def _salvar_opcoes(self) -> None:
        if not hasattr(self, "var_destino"):
            return  # ainda montando a janela
        self.opcoes.modo = self.var_modo.get()
        self.opcoes.usar_margem = bool(self.var_margem.get())
        self.opcoes.fixar_anotacoes = bool(self.var_fixar.get())
        self.opcoes.usar_pasta_destino = bool(self.var_usar_destino.get())
        self.opcoes.pasta_destino = self.var_destino.get().strip()
        try:
            self.opcoes.modelo_nome = validar(self.var_modelo.get())
        except ModeloInvalido:
            pass  # só guarda modelos válidos
        config.salvar(self.opcoes)

    def fechar(self) -> None:
        if self.rodando and not messagebox.askyesno(
            "Fila em andamento", "Ainda há arquivos sendo processados. Fechar mesmo assim?"
        ):
            return
        if self.processo is not None and self.processo.is_alive():
            self.processo.terminate()
        self.opcoes.geometria = self.raiz.geometry()
        self._salvar_opcoes()
        self.raiz.destroy()

    # ------------------------------------------------------------------ tela
    def abrir_pasta(self) -> None:
        sel = self.tabela.selection()
        item = self.itens.get(sel[0]) if sel else None
        if item is None:
            feitos = [i for i in self.itens.values() if i.pasta_resultado]
            item = feitos[-1] if feitos else None
        pasta = (item.pasta_resultado or item.caminho.parent) if item else None
        if pasta is None:
            return
        if sys.platform == "win32":
            os.startfile(pasta)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(pasta)])

    def _atualizar_botoes(self) -> None:
        tem_sel = bool(self.tabela.selection())
        self.bt_remover.config(state="normal" if tem_sel else "disabled")
        tem_concluidos = any(i.situacao not in (NA_FILA, PROCESSANDO) for i in self.itens.values())
        self.bt_limpar.config(state="normal" if tem_concluidos else "disabled")
        self.bt_pasta.config(state="normal" if self.itens else "disabled")

    def _atualizar_status_ocioso(self) -> None:
        n = len(self._pendentes())
        if n:
            self.var_status.set(f"{n} arquivo(s) na fila. Clique em Comprimir fila.")
        else:
            self.var_status.set("Adicione PDFs à fila para começar.")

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
                elif tipo == "fim":
                    self._item_terminou(a, b)
        except queue.Empty:
            # Se o processo de trabalho morrer sem avisar (ex.: falta de memória), segue a fila.
            p = self.processo
            if p is not None and not p.is_alive():
                p.join(0.1)
                if self.fila.empty() and self.processo is p:
                    self._item_terminou(False, (f"processamento interrompido (código {p.exitcode})", ""))
        self.raiz.after(100, self._ler_fila)


def _criar_raiz() -> tk.Tk:
    if TkinterDnD is not None:
        try:
            return TkinterDnD.Tk()
        except Exception:  # noqa: BLE001
            pass
    return tk.Tk()


def main() -> None:
    multiprocessing.freeze_support()  # necessário no .exe gerado pelo PyInstaller
    # Arrastar PDFs para cima do ícone do .exe: os caminhos chegam como argumentos.
    iniciais = [Path(a) for a in sys.argv[1:]]
    raiz = _criar_raiz()
    App(raiz, iniciais)
    raiz.mainloop()


if __name__ == "__main__":
    main()
