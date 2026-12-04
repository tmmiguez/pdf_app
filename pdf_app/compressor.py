"""Motor de compressão.

Estratégia:
  1. Se o arquivo já está abaixo do limite, não faz nada.
  2. Otimização sem perda (remove objetos duplicados/sem uso, recompacta streams).
  3. Níveis progressivos com perda: reduz a resolução (DPI) e a qualidade JPEG das
     imagens. Cada nível parte do arquivo ORIGINAL (para não acumular perdas) e o
     processo para no primeiro nível que fica abaixo do limite.
  4. Se nenhum nível bastar, devolve o resultado do nível mais forte, sinalizando
     que é preciso dividir o arquivo (passo seguinte do app).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from ._mupdf import pymupdf  # carregado no primeiro uso

from .log import formatar_tamanho, get_logger

MB = 1_000_000
LIMITE_PADRAO_MB = 10.0
LIMITE_COM_MARGEM_MB = 9.5  # 9.500.000 bytes: margem de segurança, porque alguns sistemas contam o tamanho maior


@dataclass(frozen=True)
class Nivel:
    nome: str
    dpi: int | None  # None = sem perda (não mexe nas imagens)
    qualidade: int | None = None


NIVEIS: tuple[Nivel, ...] = (
    Nivel("sem perda", None),
    Nivel("leve", 200, 80),
    Nivel("médio", 150, 70),
    Nivel("forte", 120, 60),
    Nivel("máximo", 100, 50),
)
# Não descemos abaixo de 100 DPI para manter o texto legível. Se nem assim
# couber no limite, o caminho é dividir o arquivo em partes.

# Modo "Comprimir e dividir": comprime só até o nível escolhido (padrão: leve), para
# preservar a qualidade; o que ainda não couber é dividido em partes.
NIVEL_MAXIMO_PADRAO = "leve"


def niveis_ate(nome: str) -> tuple[Nivel, ...]:
    """Níveis do mais leve até `nome` (inclusive)."""
    nomes = [n.nome for n in NIVEIS]
    if nome not in nomes:
        raise ValueError(f"Nível desconhecido: {nome}")
    return NIVEIS[: nomes.index(nome) + 1]


def _opcoes(nivel: Nivel) -> pymupdf.mupdf.PdfImageRewriterOptions:
    """Opções do MuPDF para reamostrar imagens com interpolação bicúbica.

    O modo padrão do PyMuPDF (média) só reduz por fatores inteiros (ex.: 300 -> 150 DPI),
    o que deixava os níveis intermediários sem efeito. Com bicúbica qualquer DPI funciona.
    """
    m = pymupdf.mupdf
    o = m.PdfImageRewriterOptions()
    limiar = nivel.dpi + 10  # só reduz imagens acima deste DPI
    for tipo in ("color_lossless", "color_lossy", "gray_lossless", "gray_lossy"):
        setattr(o, f"{tipo}_image_recompress_method", m.FZ_RECOMPRESS_JPEG)
        setattr(o, f"{tipo}_image_recompress_quality", str(nivel.qualidade))
        setattr(o, f"{tipo}_image_subsample_method", m.FZ_SUBSAMPLE_BICUBIC)
        setattr(o, f"{tipo}_image_subsample_to", nivel.dpi)
        setattr(o, f"{tipo}_image_subsample_threshold", limiar)
    # Imagens preto e branco (comuns em escaneamentos): compressão FAX, sem perda de nitidez.
    o.bitonal_image_recompress_method = m.FZ_RECOMPRESS_FAX
    o.bitonal_image_subsample_method = m.FZ_SUBSAMPLE_AVERAGE
    o.bitonal_image_subsample_to = nivel.dpi
    o.bitonal_image_subsample_threshold = limiar
    return o


@dataclass
class ResultadoCompressao:
    origem: Path
    tamanho_original: int
    saida: Path | None
    tamanho_final: int
    nivel: str | None
    abaixo_do_limite: bool
    tentativas: list[tuple[str, int]] = field(default_factory=list)

    @property
    def reducao_percentual(self) -> float:
        if not self.tamanho_original:
            return 0.0
        return 100.0 * (1 - self.tamanho_final / self.tamanho_original)


def _salvar(doc: pymupdf.Document, destino: Path) -> int:
    doc.save(
        destino,
        garbage=4,  # remove objetos sem uso e duplicados
        deflate=True,
        deflate_images=True,
        deflate_fonts=True,
        clean=True,
        use_objstms=True,  # agrupa objetos em streams compactados
    )
    return destino.stat().st_size


def contar_anotacoes(doc: pymupdf.Document) -> tuple[int, int]:
    """(assinaturas/campos de formulário, outras anotações) no documento."""
    campos = anotacoes = 0
    for page in doc:
        campos += sum(1 for _ in page.widgets())
        anotacoes += sum(1 for _ in page.annots())
    return campos, anotacoes


def fixar_na_pagina(doc: pymupdf.Document) -> None:
    """Desenha assinaturas, carimbos e outras anotações no conteúdo da página.

    É o mesmo efeito de "Imprimir > Salvar como PDF" do Chrome: o que aparece na tela
    vira parte da página e continua visível em qualquer leitor, mesmo depois que a
    assinatura digital deixa de ser válida (qualquer alteração no arquivo a invalida).
    """
    doc.bake(annots=True, widgets=True)


def _aplicar_nivel(origem: Path, destino: Path, nivel: Nivel, fixar_anotacoes: bool = True) -> int:
    with pymupdf.open(origem) as doc:
        if doc.needs_pass:
            raise ValueError("O PDF está protegido por senha.")
        if fixar_anotacoes:
            fixar_na_pagina(doc)
        if nivel.dpi is not None:
            doc.rewrite_images(options=_opcoes(nivel))
        return _salvar(doc, destino)


def caminho_saida(origem: Path, pasta_saida: Path | None = None) -> Path:
    pasta = pasta_saida or origem.parent
    return pasta / f"{origem.stem}_comprimido.pdf"


def comprimir(
    origem: Path | str,
    limite_mb: float = LIMITE_PADRAO_MB,
    pasta_saida: Path | None = None,
    fixar_anotacoes: bool = True,
    niveis: tuple[Nivel, ...] = NIVEIS,
) -> ResultadoCompressao:
    """Comprime `origem` até ficar abaixo de `limite_mb`, se possível.

    fixar_anotacoes: desenha assinaturas e anotações na página (ver fixar_na_pagina).
    niveis: níveis a tentar, do mais leve ao mais forte (padrão: todos).
    """
    log = get_logger()
    origem = Path(origem)
    limite = int(limite_mb * MB)
    tamanho_original = origem.stat().st_size

    log.info("Arquivo: %s", origem)
    log.info("Tamanho original: %s (máximo desejado: %s)", formatar_tamanho(tamanho_original), formatar_tamanho(limite))

    try:
        doc = pymupdf.open(origem)
    except Exception:  # noqa: BLE001
        raise ValueError("Não foi possível abrir o PDF. O arquivo pode estar corrompido ou não ser um PDF.") from None
    with doc:
        if doc.needs_pass:
            log.error("O PDF está protegido por senha. Remova a senha e tente de novo.")
            raise ValueError("O PDF está protegido por senha.")
        log.info("Páginas: %d", doc.page_count)
        campos, anotacoes = contar_anotacoes(doc)
        if campos or anotacoes:
            log.info(
                "Assinaturas/campos: %d; outras anotações (carimbos, comentários): %d. %s",
                campos,
                anotacoes,
                "Serão fixados na página para continuarem visíveis."
                if fixar_anotacoes
                else "Não serão fixados (opção desligada); podem não aparecer em alguns leitores.",
            )

    if tamanho_original <= limite:
        log.info("O arquivo já está abaixo do limite. Nada a fazer.")
        return ResultadoCompressao(origem, tamanho_original, None, tamanho_original, None, True)

    destino = caminho_saida(origem, pasta_saida)
    temporario = destino.with_name(destino.stem + ".tmp.pdf")
    tentativas: list[tuple[str, int]] = []
    melhor: tuple[str, int] | None = None

    try:
        for i, nivel in enumerate(niveis, start=1):
            descricao = (
                f"nível {i}/{len(niveis)} ({nivel.nome})"
                if nivel.dpi is None
                else f"nível {i}/{len(niveis)} ({nivel.nome}: {nivel.dpi} DPI, qualidade {nivel.qualidade})"
            )
            log.info("Tentando %s...", descricao)
            t0 = time.perf_counter()
            tamanho = _aplicar_nivel(origem, temporario, nivel, fixar_anotacoes)
            tentativas.append((nivel.nome, tamanho))
            log.info(
                "  -> %s em %.1f s (%.0f%% menor que o original)",
                formatar_tamanho(tamanho),
                time.perf_counter() - t0,
                100.0 * (1 - tamanho / tamanho_original),
            )

            if melhor is None or tamanho < melhor[1]:
                temporario.replace(destino)
                melhor = (nivel.nome, tamanho)

            if tamanho <= limite:
                log.info("Abaixo do limite com o nível '%s'. Salvo em: %s", nivel.nome, destino)
                return ResultadoCompressao(origem, tamanho_original, destino, tamanho, nivel.nome, True, tentativas)
    finally:
        temporario.unlink(missing_ok=True)

    assert melhor is not None
    if melhor[1] >= tamanho_original:
        destino.unlink(missing_ok=True)
        log.warning("Nenhum nível conseguiu reduzir o arquivo. Será preciso dividir o original.")
        return ResultadoCompressao(origem, tamanho_original, None, tamanho_original, None, False, tentativas)

    log.warning(
        "Nem o nível mais forte tentado ficou abaixo do limite. Melhor resultado: %s (nível '%s'). "
        "Será preciso dividir o arquivo.",
        formatar_tamanho(melhor[1]),
        melhor[0],
    )
    return ResultadoCompressao(origem, tamanho_original, destino, melhor[1], melhor[0], False, tentativas)
