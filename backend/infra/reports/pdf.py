from collections.abc import Sequence
from html import escape
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from backend.services.author_ranking import REPORT_AUTHOR_LIMIT, RankedAuthor


def render_report_pdf(
    *,
    authors: Sequence[RankedAuthor],
    total_catches: int,
    most_common_species: str | None,
    font_path: str | Path,
) -> bytes:
    font_name = "ReportSans"
    pdfmetrics.registerFont(TTFont(font_name, str(font_path)))
    body = ParagraphStyle("ReportBody", fontName=font_name, fontSize=10, leading=14)
    title = ParagraphStyle("ReportTitle", parent=body, fontSize=20, leading=26)
    section = ParagraphStyle("ReportSection", parent=body, fontSize=13, leading=18)

    def paragraph(text: str, style: ParagraphStyle = body) -> Paragraph:
        return Paragraph(escape(text), style)

    report_title = "Izveštaj o ribolovu"
    species = (
        most_common_species if most_common_species is not None else "Nema podataka"
    )
    content: list[Flowable] = [
        paragraph(report_title, title),
        Spacer(1, 16),
        paragraph(f"Ukupan broj evidentiranih ulova: {total_catches}"),
        paragraph(f"Najčešća vrsta ribe: {species}"),
        Spacer(1, 16),
        paragraph("Najbolje ocenjeni autori", section),
        Spacer(1, 6),
    ]
    if authors:
        rows = [
            [
                paragraph(label)
                for label in ("Rang", "Autor", "Prosečna ocena", "Ocenjene lokacije")
            ]
        ]
        for position, author in enumerate(authors[:REPORT_AUTHOR_LIMIT], start=1):
            name = f"{author['first_name']} {author['last_name']}"
            score = f"{author['average_rating']:.2f}".replace(".", ",")
            rows.append(
                [
                    paragraph(str(position)),
                    paragraph(name),
                    paragraph(score),
                    paragraph(str(author["rated_location_count"])),
                ]
            )
        table = Table(rows, colWidths=(36, 202, 95, 105), repeatRows=1, hAlign="LEFT")
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#edf2f4")),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.HexColor("#c8d3d8")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        content.append(table)
    else:
        content.append(paragraph("Nema ocenjenih autora."))

    with BytesIO() as output:
        SimpleDocTemplate(output, pagesize=A4, title=report_title).build(content)
        return output.getvalue()
