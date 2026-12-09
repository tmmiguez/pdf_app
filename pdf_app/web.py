"""Interface principal: janela com HTML/CSS (pywebview + WebView2 no Windows).

O HTML fica em pdf_app/ui/. O JavaScript chama os métodos de `Api` via
`window.pywebview.api.*`; o Python avisa a página com `app.evento({...})`.
"""

from __future__ import annotations

import base64
import itertools
import json
import multiprocessing
import os
import queue
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

from . import _mupdf
from ._mupdf import pymupdf  # carregado no primeiro uso

from . import __version__, config
from .compressor import NIVEIS
from .nomes import PRESETS, ModeloInvalido, exemplo, validar
from .processador import MODOS
from .trabalho import executar

PASTA_UI = Path(__file__).with_name("ui")
TAMANHOS_TEXTO = (100, 115, 130)
NIVEIS_DE_CORTE = tuple(n.nome for n in NIVEIS if n.dpi is not None)  # escolhas do modo comprimir_dividir


@dataclass
class Item:
    id: str
    caminho: Path
    tamanho: int
    paginas: int
    situacao: str = "fila"  # fila | processando | concluido | erro
    resultado: dict = field(default_factory=dict)

    def publico(self) -> dict:
        return {
            "id": self.id,
            "nome": self.caminho.name,
            "caminho": str(self.caminho),
            "pasta": str(self.caminho.parent),
            "tamanho": self.tamanho,
            "paginas": self.paginas,
            "situacao": self.situacao,
            "resultado": self.resultado,
        }


def _info_pdf(caminho: Path) -> tuple[int, int]:
    """(tamanho em bytes, páginas). Páginas = 0 se não abrir (o erro aparece ao processar)."""
    tamanho = caminho.stat().st_size
    try:
        with pymupdf.open(caminho) as d:
            return tamanho, d.page_count
    except Exception:  # noqa: BLE001
        return tamanho, 0


def coletar_pdfs(caminhos: list[str]) -> tuple[list[Path], int]:
    """PDFs avulsos e PDFs de dentro de pastas (sem subpastas). Devolve (pdfs, ignorados)."""
    pdfs, ignorados = [], 0
    for c in caminhos:
        p = Path(str(c).strip().strip('"'))
        if p.is_dir():
            pdfs.extend(sorted(x for x in p.iterdir() if x.is_file() and x.suffix.lower() == ".pdf"))
        elif p.is_file() and p.suffix.lower() == ".pdf":
            pdfs.append(p)
        else:
            ignorados += 1
    return pdfs, ignorados


def _abrir_no_sistema(alvo: Path) -> None:
    if sys.platform == "win32":
        os.startfile(alvo)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(alvo)])
    else:
        subprocess.Popen(["xdg-open", str(alvo)])


class Api:
    """Métodos chamados pelo JavaScript. Também usados diretamente nos testes."""

    def __init__(self, enviar=None):
        self._enviar = enviar or (lambda evento: None)
        # Privado (com "_") de propósito: o pywebview percorre todos os atributos públicos
        # da Api para montar `window.pywebview.api`. Com a janela pública, ele percorria a
        # janela inteira (inclusive o formulário do Windows por baixo dela) e esperava até
        # 15 s em cada medida de tamanho/posição: a interface ficava travada ao abrir.
        self._janela = None
        self.itens: dict[str, Item] = {}
        self._ordem: list[str] = []
        self._ids = itertools.count(1)
        self._trava = threading.RLock()
        self.opcoes = config.carregar()
        self.rodando = False
        self._mp = multiprocessing.get_context("spawn")
        self._processo = None
        self._docs: dict[str, pymupdf.Document] = {}  # documentos abertos para a prévia
        self._trava_docs = threading.Lock()

    # ------------------------------------------------------------ estado
    def estado_inicial(self) -> dict:
        return {
            "versao": __version__,
            "opcoes": self._opcoes_publicas(),
            "presets": PRESETS,
            "niveis": [
                {"nome": n.nome, "dpi": n.dpi, "qualidade": n.qualidade} for n in NIVEIS
            ],
            "modos": MODOS,
            "itens": self.listar(),
        }

    def _opcoes_publicas(self) -> dict:
        o = self.opcoes
        return {
            "modo": o.modo if o.modo in MODOS else "comprimir",
            "nivel_maximo": o.nivel_maximo if o.nivel_maximo in NIVEIS_DE_CORTE else "leve",
            "usar_margem": o.usar_margem,
            "fixar_anotacoes": o.fixar_anotacoes,
            "manter_documentos": o.manter_documentos,
            "modelo_nome": o.modelo_nome,
            "usar_pasta_destino": o.usar_pasta_destino,
            "pasta_destino": o.pasta_destino,
            "tema": o.tema,
            "tamanho_texto": o.tamanho_texto,
        }

    def listar(self) -> list[dict]:
        with self._trava:
            return [self.itens[i].publico() for i in self._ordem]

    # ------------------------------------------------------------ opções
    def salvar_opcoes(self, novas: dict) -> dict:
        o = self.opcoes
        for chave in ("usar_margem", "fixar_anotacoes", "manter_documentos", "usar_pasta_destino"):
            if chave in novas:
                setattr(o, chave, bool(novas[chave]))
        if "pasta_destino" in novas:
            o.pasta_destino = str(novas["pasta_destino"] or "")
        if novas.get("modo") in MODOS:
            o.modo = novas["modo"]
        if novas.get("nivel_maximo") in NIVEIS_DE_CORTE:
            o.nivel_maximo = novas["nivel_maximo"]
        if novas.get("tema") in ("claro", "escuro", "sistema"):
            o.tema = novas["tema"]
        if novas.get("tamanho_texto") in TAMANHOS_TEXTO:
            o.tamanho_texto = int(novas["tamanho_texto"])
        if "modelo_nome" in novas:
            try:
                o.modelo_nome = validar(str(novas["modelo_nome"]))
            except ModeloInvalido:
                pass  # só guarda modelos válidos; a tela mostra o erro
        config.salvar(o)
        return self._opcoes_publicas()

    def previa_nome(self, modelo: str) -> dict:
        try:
            return {"ok": True, "exemplo": exemplo(modelo)}
        except ModeloInvalido as e:
            return {"ok": False, "erro": str(e)}

    # ------------------------------------------------------------ fila
    def adicionar(self, caminhos: list[str]) -> dict:
        pdfs, ignorados = coletar_pdfs(list(caminhos or []))
        novos = 0
        with self._trava:
            na_fila = {
                self.itens[i].caminho.resolve() for i in self._ordem
                if self.itens[i].situacao in ("fila", "processando")
            }
            for p in pdfs:
                if p.resolve() in na_fila:
                    continue
                tamanho, paginas = _info_pdf(p)
                item = Item(f"i{next(self._ids)}", p, tamanho, paginas)
                self.itens[item.id] = item
                self._ordem.append(item.id)
                na_fila.add(p.resolve())
                novos += 1
            if pdfs:
                self.opcoes.ultima_pasta = str(pdfs[-1].parent)
                config.salvar(self.opcoes)
        self._enviar({"tipo": "itens", "itens": self.listar()})
        return {"novos": novos, "ignorados": ignorados}

    def remover(self, item_id: str) -> None:
        with self._trava:
            item = self.itens.get(item_id)
            if item and item.situacao != "processando":
                del self.itens[item_id]
                self._ordem.remove(item_id)
        self._enviar({"tipo": "itens", "itens": self.listar()})

    def fechar_previa(self) -> None:
        """Chamado quando o visor fecha: libera os arquivos abertos."""
        self._fechar_docs()

    def limpar_concluidos(self) -> None:
        with self._trava:
            for i in list(self._ordem):
                if self.itens[i].situacao in ("concluido", "erro"):
                    del self.itens[i]
                    self._ordem.remove(i)
        self._enviar({"tipo": "itens", "itens": self.listar()})

    # ------------------------------------------------------------ diálogos
    def escolher_arquivos(self) -> dict:
        if self._janela is None:
            return {"novos": 0, "ignorados": 0}
        import webview

        caminhos = self._janela.create_file_dialog(
            webview.FileDialog.OPEN,
            directory=self.opcoes.ultima_pasta or "",
            allow_multiple=True,
            file_types=("Arquivos PDF (*.pdf;*.PDF)",),
        )
        return self.adicionar(list(caminhos or []))

    def escolher_pasta_destino(self) -> dict:
        if self._janela is not None:
            import webview

            pasta = self._janela.create_file_dialog(
                webview.FileDialog.FOLDER, directory=self.opcoes.pasta_destino or self.opcoes.ultima_pasta or ""
            )
            if pasta:
                escolhida = pasta[0] if isinstance(pasta, (list, tuple)) else pasta
                return self.salvar_opcoes({"pasta_destino": escolhida, "usar_pasta_destino": True})
        return self._opcoes_publicas()

    def abrir_pasta(self, caminho: str) -> None:
        alvo = Path(caminho)
        if alvo.is_file():
            alvo = alvo.parent
        if alvo.is_dir():
            _abrir_no_sistema(alvo)

    def abrir_arquivo(self, caminho: str) -> None:
        if self._caminho_conhecido(caminho):
            _abrir_no_sistema(Path(caminho))

    # ------------------------------------------------------------ processamento
    def iniciar(self) -> dict:
        try:
            validar(self.opcoes.modelo_nome)
        except ModeloInvalido as e:
            return {"ok": False, "erro": str(e)}
        if self.opcoes.usar_pasta_destino:
            if not self.opcoes.pasta_destino:
                return {"ok": False, "erro": "Escolha a pasta onde salvar os arquivos prontos."}
            try:
                Path(self.opcoes.pasta_destino).mkdir(parents=True, exist_ok=True)
            except OSError as e:
                return {"ok": False, "erro": f"Não foi possível usar a pasta de destino: {e}"}
        self._fechar_docs()  # no Windows, um arquivo aberto não pode ser sobrescrito
        with self._trava:
            if self.rodando:
                return {"ok": True}
            if not any(self.itens[i].situacao == "fila" for i in self._ordem):
                return {"ok": False, "erro": "Adicione PDFs antes de começar."}
            self.rodando = True
        threading.Thread(target=self._rodar_fila, daemon=True).start()
        return {"ok": True}

    def _proximo(self) -> Item | None:
        with self._trava:
            for i in self._ordem:
                if self.itens[i].situacao == "fila":
                    return self.itens[i]
        return None

    def _rodar_fila(self) -> None:
        feitos = erros = 0
        try:
            while (item := self._proximo()) is not None:
                self._fechar_docs_de(item)
                item.situacao = "processando"
                self._enviar({"tipo": "item", "item": item.publico()})
                fim = self._processar_um(item)
                with self._trava:
                    if fim.get("ok"):
                        item.situacao = "concluido"
                    else:
                        item.situacao = "erro"
                        erros += 1
                    item.resultado = fim
                    feitos += 1
                self._enviar({"tipo": "item", "item": item.publico()})
        finally:
            self.rodando = False
            self._enviar({"tipo": "fila_concluida", "feitos": feitos, "erros": erros})

    def _fechar_docs_de(self, item: Item) -> None:
        alvos = {str(item.caminho.resolve())} | {
            str(Path(a["caminho"]).resolve()) for a in item.resultado.get("arquivos", [])
        }
        with self._trava_docs:
            for chave in [c for c in self._docs if c in alvos]:
                self._docs.pop(chave).close()

    def _processar_um(self, item: Item) -> dict:
        fila = self._mp.Queue()
        opcoes = {
            "modo": self.opcoes.modo if self.opcoes.modo in MODOS else "comprimir",
            "nivel_maximo": self.opcoes.nivel_maximo if self.opcoes.nivel_maximo in NIVEIS_DE_CORTE else "leve",
            "usar_margem": self.opcoes.usar_margem,
            "fixar_anotacoes": self.opcoes.fixar_anotacoes,
            "manter_documentos": self.opcoes.manter_documentos,
            "modelo_nome": self.opcoes.modelo_nome,
            "pasta_destino": self.opcoes.pasta_destino if self.opcoes.usar_pasta_destino else None,
        }
        proc = self._mp.Process(target=executar, args=(item.id, item.caminho, opcoes, fila), daemon=True)
        self._processo = proc
        proc.start()
        try:
            while True:
                try:
                    evento = fila.get(timeout=0.2)
                except queue.Empty:
                    if not proc.is_alive():
                        proc.join(0.2)
                        try:
                            evento = fila.get(timeout=0.5)
                        except queue.Empty:
                            return {"ok": False, "erro": f"processamento interrompido (código {proc.exitcode})"}
                    else:
                        continue
                if evento["tipo"] == "fim":
                    return evento
                self._enviar(evento)
        finally:
            proc.join(1)
            self._processo = None

    def encerrar(self) -> None:
        self._fechar_docs()
        p = self._processo
        if p is not None and p.is_alive():
            p.terminate()

    # ------------------------------------------------------------ prévia
    def _caminho_conhecido(self, caminho: str) -> bool:
        alvo = Path(caminho).resolve()
        with self._trava:
            for item in self.itens.values():
                if item.caminho.resolve() == alvo:
                    return True
                for a in item.resultado.get("arquivos", []):
                    if Path(a["caminho"]).resolve() == alvo:
                        return True
        return False

    def _doc(self, caminho: str) -> pymupdf.Document:
        """Mantém até 4 documentos abertos (abrir um PDF grande a cada página é lento)."""
        chave = str(Path(caminho).resolve())
        d = self._docs.pop(chave, None)
        if d is None:
            d = pymupdf.open(chave)
        self._docs[chave] = d  # reinsere no fim: o mais recente
        while len(self._docs) > 4:
            antigo = next(iter(self._docs))
            self._docs.pop(antigo).close()
        return d

    def _fechar_docs(self) -> None:
        with self._trava_docs:
            for d in self._docs.values():
                d.close()
            self._docs.clear()

    def dimensoes(self, caminho: str) -> dict:
        """Largura e altura (em pontos) de cada página, para o visor montar a rolagem contínua."""
        if not self._caminho_conhecido(caminho):
            return {"ok": False, "erro": "Arquivo desconhecido."}
        try:
            with self._trava_docs:
                d = self._doc(caminho)
                return {"ok": True, "paginas": [[p.rect.width, p.rect.height] for p in d]}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "erro": str(e)}

    def renderizar(self, caminho: str, pagina: int, escala: float) -> dict:
        """Uma página como imagem PNG (data URL). Só para arquivos da fila e seus resultados."""
        if not self._caminho_conhecido(caminho):
            return {"ok": False, "erro": "Arquivo desconhecido."}
        escala = max(0.25, min(float(escala), 6.0))
        try:
            with self._trava_docs:  # PyMuPDF não deve renderizar o mesmo documento em paralelo
                d = self._doc(caminho)
                total = d.page_count
                n = max(0, min(int(pagina), total - 1))
                page = d[n]
                pix = page.get_pixmap(matrix=pymupdf.Matrix(escala, escala), alpha=False)
                dados = base64.b64encode(pix.tobytes("png")).decode("ascii")
                return {
                    "ok": True,
                    "img": "data:image/png;base64," + dados,
                    "pagina": n,
                    "total": total,
                    "largura": page.rect.width,
                    "altura": page.rect.height,
                }
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "erro": str(e)}


def _ligar_arrastar_e_soltar(janela, api: Api) -> None:
    """Recebe os caminhos completos dos arquivos soltos na janela (recurso do pywebview)."""
    try:
        from webview.dom import DOMEventHandler
    except Exception:  # noqa: BLE001
        return

    def ao_soltar(evento):
        arquivos = (evento.get("dataTransfer") or {}).get("files") or []
        caminhos = [f.get("pywebviewFullPath") for f in arquivos if f.get("pywebviewFullPath")]
        if caminhos:
            r = api.adicionar(caminhos)
            api._enviar({"tipo": "soltou", **r})

    def nada(_evento):
        pass

    janela.dom.document.events.dragenter += DOMEventHandler(nada, True, True)
    janela.dom.document.events.dragover += DOMEventHandler(nada, True, True, debounce=500)
    janela.dom.document.events.drop += DOMEventHandler(ao_soltar, True, True)


janela_abriu = False  # a janela nova chegou a aparecer (app.py não deve abrir a clássica)


def _anotar_abertura(inicio: float | None) -> None:
    """Escreve no log quanto a janela levou para ficar pronta (para diagnosticar lentidão)."""
    if inicio is None:
        return
    try:
        import time

        caminho = config.caminho_log()
        caminho.parent.mkdir(parents=True, exist_ok=True)
        with caminho.open("a", encoding="utf-8") as f:
            f.write(
                f"{time.strftime('%Y-%m-%d %H:%M:%S')}  INFO     "
                f"Programa aberto (versão {__version__}): janela pronta em "
                f"{time.perf_counter() - inicio:.1f} s.\n"
            )
    except Exception:  # noqa: BLE001
        pass


def main(inicio: float | None = None) -> None:
    import webview

    multiprocessing.freeze_support()
    api = Api()

    def enviar(evento: dict) -> None:
        if api._janela is not None:
            try:
                api._janela.evaluate_js(f"window.app && window.app.evento({json.dumps(evento)})")
            except Exception:  # noqa: BLE001
                pass

    api._enviar = enviar
    geometria = api.opcoes.geometria if api.opcoes.geometria.startswith("web:") else ""
    largura, altura = 1180, 800
    if geometria:
        try:
            largura, altura = (int(x) for x in geometria[4:].split("x"))
        except ValueError:
            pass
    fundo = "#09090b" if api.opcoes.tema == "escuro" else "#ffffff"
    janela = webview.create_window(
        f"Compressor de PDF {__version__}",
        url=str(PASTA_UI / "index.html"),
        js_api=api,
        width=largura,
        height=altura,
        min_size=(960, 640),
        background_color=fundo,
        text_select=False,
    )
    api._janela = janela

    def ao_fechar():
        try:
            api.opcoes.geometria = f"web:{janela.width}x{janela.height}"
            config.salvar(api.opcoes)
        finally:
            api.encerrar()

    janela.events.closing += ao_fechar
    pronta = threading.Event()

    def ao_ficar_pronta():
        if pronta.is_set():
            return
        pronta.set()
        _anotar_abertura(inicio)
        # O PyMuPDF (pesado) carrega em segundo plano só depois que a interface está pronta:
        # antes, disputava o disco e o antivírus com o WebView2 bem na hora de abrir.
        threading.Thread(target=_mupdf.carregar, name="carregar-pymupdf", daemon=True).start()

    janela.events.loaded += ao_ficar_pronta
    iniciais = [a for a in sys.argv[1:] if a.lower().endswith(".pdf")]

    def ao_carregar():
        global janela_abriu
        janela_abriu = True
        _ligar_arrastar_e_soltar(janela, api)
        if iniciais:
            api.adicionar(iniciais)

    webview.start(ao_carregar, gui="edgechromium" if sys.platform == "win32" else None, private_mode=False)
