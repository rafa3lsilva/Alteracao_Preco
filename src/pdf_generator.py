from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from src.models import ItemPreco
from src.timezone import data_hora_rodape_br


class CheckboxFlowable(Flowable):
    """Quadrado vetorial limpo para marcação à caneta na prancheta de gôndola."""

    def __init__(self, size: float = 3.6 * mm):
        super().__init__()
        self.size = size
        self.width = size
        self.height = size

    def draw(self):
        self.canv.saveState()
        self.canv.setStrokeColor(colors.HexColor("#475569"))
        self.canv.setFillColor(colors.white)
        self.canv.setLineWidth(0.75)
        self.canv.rect(0, 0, self.size, self.size, stroke=1, fill=1)
        self.canv.restoreState()


class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict] = []
        self._gerado_em = data_hora_rodape_br()

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count: int):
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748B"))

        self.setStrokeColor(colors.HexColor("#CBD5E1"))
        self.setLineWidth(0.5)
        self.line(12 * mm, 11 * mm, 198 * mm, 11 * mm)

        self.drawString(
            12 * mm,
            7 * mm,
            f"Relatório de Alteração de Preços • Gerado em {self._gerado_em}",
        )
        self.drawRightString(198 * mm, 7 * mm, f"Página {self._pageNumber} de {page_count}")
        self.restoreState()


def gerar_pdf_bytes(
    empresa: str,
    data_ref: str,
    secoes_itens: dict[str, list[ItemPreco]],
    titulo_lote: str,
    forcar_quebra_secao: bool = False,
) -> bytes:
    """Gera o PDF de conferência de gôndola em memória e retorna bytes."""
    total_itens = sum(len(itens) for itens in secoes_itens.values())
    if total_itens == 0:
        return b""

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=10 * mm,
        bottomMargin=14 * mm,
    )

    styles = getSampleStyleSheet()

    style_header_title = ParagraphStyle(
        "HeaderTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=14,
        textColor=colors.HexColor("#0F172A"),
    )
    style_header_subtitle = ParagraphStyle(
        "HeaderSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#475569"),
    )
    style_header_right = ParagraphStyle(
        "HeaderRight",
        parent=style_header_subtitle,
        alignment=2,
    )
    style_section_title = ParagraphStyle(
        "SectionTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9.5,
        leading=12,
        textColor=colors.HexColor("#1E293B"),
    )
    style_section_count = ParagraphStyle(
        "SectionCount",
        parent=style_section_title,
        alignment=2,
        textColor=colors.HexColor("#475569"),
        fontSize=8,
    )
    style_cell_code = ParagraphStyle(
        "CellCode",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=9,
        alignment=1,
        textColor=colors.HexColor("#334155"),
    )
    style_cell_desc = ParagraphStyle(
        "CellDesc",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=9.2,
        textColor=colors.HexColor("#0F172A"),
    )
    style_cell_price = ParagraphStyle(
        "CellPrice",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=9.5,
        alignment=2,
        textColor=colors.HexColor("#0F172A"),
    )
    style_cell_emb = ParagraphStyle(
        "CellEmb",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=9,
        alignment=1,
        textColor=colors.HexColor("#475569"),
    )
    style_th = ParagraphStyle(
        "ThStyle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.8,
        leading=9.5,
        textColor=colors.white,
    )
    style_th_center = ParagraphStyle("ThStyleCenter", parent=style_th, alignment=1)
    style_th_right = ParagraphStyle("ThStyleRight", parent=style_th, alignment=2)

    story = []

    empresa_esc = escape(empresa or "SUPERMERCADO")
    data_esc = escape(data_ref or "")
    lote_esc = escape(titulo_lote or "RELATÓRIO")
    qtd_secoes = len(secoes_itens)

    header_table_data = [
        [
            Paragraph(f"<b>{empresa_esc}</b>", style_header_title),
            Paragraph(f"<b>DATA:</b> {data_esc}", style_header_right),
        ],
        [
            Paragraph(
                f"RELATÓRIO DE ALTERAÇÃO DE PREÇOS • <b>{lote_esc}</b>",
                style_header_subtitle,
            ),
            Paragraph(
                f"<b>TOTAL:</b> {total_itens} produto(s) em {qtd_secoes} seção(ões)",
                style_header_right,
            ),
        ],
    ]

    t_header = Table(header_table_data, colWidths=[116 * mm, 70 * mm])
    t_header.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    story.append(t_header)
    story.append(Spacer(1, 2.5 * mm))

    # Soma = 186 mm (A4 210 mm - 24 mm margens)
    col_widths = [11 * mm, 22 * mm, 101 * mm, 34 * mm, 18 * mm]
    secoes_lista = list(secoes_itens.items())

    for idx, (nome_secao, itens) in enumerate(secoes_lista):
        secao_esc = escape(nome_secao.upper())
        sec_banner = [
            [
                Paragraph(f"SEÇÃO: <b>{secao_esc}</b>", style_section_title),
                Paragraph(f"<b>{len(itens)}</b> item(ns)", style_section_count),
            ]
        ]
        t_sec = Table(sec_banner, colWidths=[140 * mm, 46 * mm])
        t_sec.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#E2E8F0")),
                    ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("LINELEFT", (0, 0), (0, 0), 3.5, colors.HexColor("#1E3A8A")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ]
            )
        )

        table_data: list[list] = [
            [
                Paragraph("CONF.", style_th_center),
                Paragraph("CÓD.", style_th_center),
                Paragraph("DESCRIÇÃO DO PRODUTO", style_th),
                Paragraph("PREÇO GÔNDOLA", style_th_right),
                Paragraph("EMB.", style_th_center),
            ]
        ]

        for item in itens:
            if item.em_oferta:
                if item.preco_venda > item.preco_oferta:
                    preco_html = (
                        f'<b><font color="#B45309">[OFERTA]</font> '
                        f"{escape(item.preco_vigente_fmt)}</b>"
                        f'<br/><font size="6.5" color="#64748B">'
                        f"Normal: {escape(item.preco_venda_fmt)}</font>"
                    )
                else:
                    preco_html = (
                        f'<b><font color="#B45309">[OFERTA]</font> '
                        f"{escape(item.preco_vigente_fmt)}</b>"
                    )
            else:
                preco_html = f"<b>{escape(item.preco_vigente_fmt)}</b>"

            table_data.append(
                [
                    CheckboxFlowable(),
                    Paragraph(escape(item.cod), style_cell_code),
                    Paragraph(escape(item.descricao), style_cell_desc),
                    Paragraph(preco_html, style_cell_price),
                    Paragraph(escape(item.emb or "UN"), style_cell_emb),
                ]
            )

        t_itens = Table(table_data, colWidths=col_widths, repeatRows=1)

        t_style = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (0, 1), (0, -1), "CENTER"),
            ("TOPPADDING", (0, 0), (-1, 0), 2.5),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 2.5),
            ("TOPPADDING", (0, 1), (-1, -1), 1.8),
            ("BOTTOMPADDING", (0, 1), (-1, -1), 1.8),
            ("LEFTPADDING", (0, 0), (-1, -1), 3.0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3.0),
            ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#1E3A8A")),
            ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ]

        for r_i, item in enumerate(itens, start=1):
            if item.em_oferta:
                t_style.append(("BACKGROUND", (0, r_i), (-1, r_i), colors.HexColor("#FFFBEB")))
            elif r_i % 2 == 0:
                t_style.append(("BACKGROUND", (0, r_i), (-1, r_i), colors.HexColor("#F8FAFC")))
            else:
                t_style.append(("BACKGROUND", (0, r_i), (-1, r_i), colors.white))

        t_itens.setStyle(TableStyle(t_style))

        if len(itens) <= 28:
            story.append(KeepTogether([t_sec, Spacer(1, 1.2 * mm), t_itens]))
        else:
            story.append(t_sec)
            story.append(Spacer(1, 1.2 * mm))
            story.append(t_itens)

        if forcar_quebra_secao and idx < len(secoes_lista) - 1:
            story.append(PageBreak())
        else:
            story.append(Spacer(1, 4.5 * mm))

    doc.build(story, canvasmaker=NumberedCanvas)
    return buffer.getvalue()
