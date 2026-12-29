from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.enums import TA_CENTER
import io
from xml.sax.saxutils import escape


# The built-in PDF fonts only cover Latin-1, so anything else prints as a black box.
_REPLACEMENTS = {
    "\u2264": "<=", "\u2265": ">=", "\u2212": "-", "\u2010": "-", "\u2011": "-", "\u2192": "->",
    "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u200b": "", "\u2610": "[ ]", "\u2611": "[x]",
    "\u2713": "[x]",
}


def _clean(value) -> str:
    """Make text safe for a ReportLab Paragraph, which parses its input as XML."""
    text = str(value if value not in (None, "") else "N/A")
    for char, plain in _REPLACEMENTS.items():
        text = text.replace(char, plain)
    text = text.encode("cp1252", "replace").decode("cp1252")
    return escape(text)


def generate_appeal_pdf(appeal_letter: str, claim: dict) -> bytes:

    buffer = io.BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=inch,
        leftMargin=inch,
        topMargin=inch,
        bottomMargin=inch
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "title",
        parent=styles["Normal"],
        fontSize=13,
        fontName="Helvetica-Bold",
        alignment=TA_CENTER,
        spaceAfter=12
    )

    header_style = ParagraphStyle(
        "header",
        parent=styles["Normal"],
        fontSize=10,
        fontName="Helvetica-Bold",
        spaceAfter=4
    )

    body_style = ParagraphStyle(
        "body",
        parent=styles["Normal"],
        fontSize=10,
        fontName="Helvetica",
        leading=14,
        spaceAfter=8
    )

    story = []

    # Title
    story.append(Paragraph("INSURANCE APPEAL LETTER", title_style))
    story.append(Spacer(1, 0.1 * inch))

    # Claim header info
    story.append(Paragraph(f"Payer: {_clean(claim.get('payer'))}", header_style))
    story.append(Paragraph(f"Patient ID: {_clean(claim.get('patient_id'))}", header_style))
    story.append(Paragraph(f"CPT Codes: {_clean(', '.join(str(c) for c in claim.get('cpt_codes') or []))}", header_style))
    story.append(Paragraph(f"Service Date: {_clean(claim.get('service_date'))}", header_style))
    story.append(Paragraph(f"Denied Amount: {_clean(claim.get('denied_amount'))}", header_style))
    story.append(Spacer(1, 0.2 * inch))

    # Appeal letter body, one paragraph per line
    for line in appeal_letter.replace("\\n", "\n").split("\n"):
        line = line.strip()
        if line:
            story.append(Paragraph(_clean(line), body_style))
        else:
            story.append(Spacer(1, 0.05 * inch))

    # Footer
    story.append(Spacer(1, 0.3 * inch))
    story.append(Paragraph("Drafted with AI. Review before submitting.", ParagraphStyle(
        "footer",
        parent=styles["Normal"],
        fontSize=8,
        fontName="Helvetica-Oblique",
        alignment=TA_CENTER
    )))

    doc.build(story)
    buffer.seek(0)
    return buffer.read()
