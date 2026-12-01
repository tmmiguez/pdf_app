import io
import random
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFilter


def _pagina_escaneada(seed: int, largura=2480, altura=3508) -> bytes:
    """Imita uma página A4 escaneada a 300 DPI: fundo com ruído e 'linhas de texto'."""
    rnd = random.Random(seed)
    img = Image.effect_noise((largura, altura), 40).point(lambda v: 200 + v // 5)
    d = ImageDraw.Draw(img)
    y = 250
    while y < altura - 250:
        x = 200
        while x < largura - 300:
            w = rnd.randint(40, 180)
            d.rectangle([x, y, x + w, y + 28], fill=rnd.randint(10, 60))
            x += w + rnd.randint(15, 40)
        y += 70
    img = img.filter(ImageFilter.GaussianBlur(0.8)).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=95, dpi=(300, 300))
    return buf.getvalue()


def criar_pdf_escaneado(destino: Path, paginas: int) -> Path:
    doc = pymupdf.open()
    for i in range(paginas):
        page = doc.new_page(width=595, height=842)  # A4 em pontos
        page.insert_image(page.rect, stream=_pagina_escaneada(i))  # imagens distintas
    doc.save(destino)  # sem compressão extra, para ficar "pesado"
    return destino


@pytest.fixture
def pdf_escaneado(tmp_path):
    def _criar(paginas: int, nome="processo.pdf") -> Path:
        return criar_pdf_escaneado(tmp_path / nome, paginas)

    return _criar
