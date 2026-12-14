"""Membrete de Informes-1.docx para las exportaciones judiciales."""
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import landscape, letter
from reportlab.platypus import Paragraph, SimpleDocTemplate


MEMBRETE = str(Path(__file__).with_name("membrete.png"))


def parrafo(valor, estilo):
    return Paragraph(escape(str(valor)), estilo)


def _fondo(canvas, doc):
    ancho, alto = doc.pagesize
    if ancho < alto:
        canvas.drawImage(MEMBRETE, 0, 0, ancho, alto)
        return

    # Conservar las proporciones del escudo y el texto. Llevar la franja
    # naranja del primer 3 % de la imagen al borde izquierdo de la hoja.
    base = alto * letter[0] / letter[1]
    margen = (ancho - base) / 2
    franja = base * 0.03
    for x, inicio, ancho_visible in [(0, 0, franja), (margen, margen + franja, base - franja)]:
        canvas.saveState()
        recorte = canvas.beginPath()
        recorte.rect(inicio, 0, ancho_visible, alto)
        canvas.clipPath(recorte, stroke=0)
        canvas.drawImage(MEMBRETE, x, 0, base, alto)
        canvas.restoreState()


def documento(destino, horizontal=False):
    tamano = landscape(letter) if horizontal else letter
    lateral = 36 if horizontal else 64
    doc = SimpleDocTemplate(
        destino, pagesize=tamano, leftMargin=lateral, rightMargin=lateral,
        topMargin=tamano[1] * 0.13, bottomMargin=tamano[1] * 0.11,
    )
    doc.onFirstPage = doc.onLaterPages = _fondo
    return doc
