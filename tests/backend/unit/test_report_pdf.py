from backend.bootstrap.config import DEFAULT_REPORT_FONT_PATH
from backend.infra.reports.pdf import render_report_pdf


def test_rendered_pdf_embeds_unicode_font_with_author_and_species_text():
    pdf = render_report_pdf(
        authors=[
            {
                "id": "42",
                "first_name": "Đorđe",
                "last_name": "Čavić & <sin>",
                "average_rating": 4.75,
                "rated_location_count": 3,
            }
        ],
        most_common_species="Šaran",
        total_catches=12,
        font_path=DEFAULT_REPORT_FONT_PATH,
    )
    assert pdf.startswith(b"%PDF-")
    assert pdf.rstrip().endswith(b"%%EOF")
    assert b"/FontFile2" in pdf and b"/ToUnicode" in pdf


def test_report_can_render_with_no_catches_or_rated_authors():
    pdf = render_report_pdf(
        authors=[],
        most_common_species=None,
        total_catches=0,
        font_path=DEFAULT_REPORT_FONT_PATH,
    )
    assert pdf.startswith(b"%PDF-")
    assert pdf.rstrip().endswith(b"%%EOF")
