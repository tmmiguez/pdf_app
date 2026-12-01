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


def adicionar_assinatura_visivel(pdf: Path) -> Path:
    """Acrescenta, como num PDF assinado de verdade, um campo de assinatura com aparência
    própria (última página) e um carimbo de texto (primeira página)."""
    doc = pymupdf.open(pdf)
    page = doc[-1]
    w = pymupdf.Widget()
    w.field_type = pymupdf.PDF_WIDGET_TYPE_SIGNATURE
    w.field_name = "Assinatura1"
    w.rect = pymupdf.Rect(300, 700, 560, 780)
    page.add_widget(w)
    wid = next(page.widgets())
    fonte = doc.get_new_xref()
    doc.update_object(fonte, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    ap = doc.get_new_xref()
    doc.update_object(
        ap,
        f"<< /Type /XObject /Subtype /Form /BBox [0 0 260 80] /Resources << /Font << /Helv {fonte} 0 R >> >> >>",
    )
    doc.update_stream(
        ap,
        b"q 0 0 0.8 RG 2 w 1 1 258 78 re S BT /Helv 12 Tf 0 0 0.6 rg 10 50 Td "
        b"(Assinado digitalmente por) Tj 0 -18 Td (FULANO DE TAL) Tj ET Q",
    )
    doc.xref_set_key(wid.xref, "AP", f"<< /N {ap} 0 R >>")
    sig = doc.get_new_xref()
    doc.update_object(sig, "<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached /Contents <00> >>")
    doc.xref_set_key(wid.xref, "V", f"{sig} 0 R")
    a = doc[0].add_freetext_annot(pymupdf.Rect(40, 40, 300, 80), "Documento assinado eletronicamente", fontsize=11)
    a.update()
    doc.saveIncr()
    return pdf
