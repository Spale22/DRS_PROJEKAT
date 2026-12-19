import os
from pathlib import Path

import pytest

from backend.infra.reports.pdf import render_report_pdf


@pytest.fixture
def font_path():
    path = Path(os.environ.get(
        "TEST_REPORT_PDF_FONT_PATH", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ))
    assert path.is_file(), "Set TEST_REPORT_PDF_FONT_PATH to a DejaVu Sans TTF file."
    return path


def test_rendered_pdf_embeds_unicode_font_with_author_and_species_text(font_path):
    pdf = render_report_pdf(
        authors=[{
            "id": "42", "first_name": "Đorđe", "last_name": "Čavić & <sin>",
            "average_rating": 4.75, "rated_location_count": 3,
        }],
        most_common_species="Šaran", total_catches=12, font_path=font_path,
    )
    assert pdf.startswith(b"%PDF-")
    assert pdf.rstrip().endswith(b"%%EOF")
    assert b"/FontFile2" in pdf and b"/ToUnicode" in pdf


def test_report_can_render_with_no_catches_or_rated_authors(font_path):
    pdf = render_report_pdf(authors=[], most_common_species=None, total_catches=0, font_path=font_path)
    assert pdf.startswith(b"%PDF-")
    assert pdf.rstrip().endswith(b"%%EOF")
