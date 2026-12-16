"""
Markdown-to-PDF compilation engine using ReportLab.
Converts markdown summaries, reports, and notes into professional PDFs.
"""
from __future__ import annotations

import re
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


class NumberedCanvas(canvas.Canvas):
    """Custom canvas to compute total page count and add headers/footers dynamically."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_header_footer(num_pages)
            super().showPage()
        super().save()

    def draw_header_footer(self, page_count):
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#718096"))

        # Draw Header
        self.drawString(54, 750, "RAG Intelligence System — Analytical Report")
        self.setStrokeColor(colors.HexColor("#E2E8F0"))
        self.setLineWidth(0.5)
        self.line(54, 742, 558, 742)

        # Draw Footer
        page_text = f"Page {self._pageNumber} of {page_count}"
        self.drawRightString(558, 40, page_text)
        self.drawString(54, 40, "Confidential — Internal Use Only")
        self.line(54, 52, 558, 52)

        self.restoreState()


def md_to_xml(text: str) -> str:
    """Convert standard markdown tags to ReportLab paragraph XML tags."""
    # Escape existing HTML-like syntax to avoid parser errors
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    # Bold: **text** or __text__ -> <b>text</b>
    text = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"__(.*?)__", r"<b>\1</b>", text)
    # Italic: *text* or _text_ -> <i>text</i>
    text = re.sub(r"\*(.*?)\*", r"<i>\1</i>", text)
    text = re.sub(r"_(.*?)_", r"<i>\1</i>", text)
    # Inline code: `code` -> <font name="Courier">\1</font>
    text = re.sub(r"`(.*?)`", r'<font name="Courier" color="#1A202C">\1</font>', text)
    return text


def _paragraph(text: str, style: ParagraphStyle, prefix: str = "") -> Paragraph:
    """Build a paragraph, falling back to plain text if the markdown nests badly."""
    try:
        return Paragraph(prefix + md_to_xml(text), style)
    except ValueError:
        return Paragraph(prefix + escape(text), style)


def compile_markdown_to_pdf(markdown_text: str, output_path: Path | str, title: str = "Analytical Report") -> None:
    """Compile Markdown text to a professional PDF document."""
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=letter,
        leftMargin=54,
        rightMargin=54,
        topMargin=72,
        bottomMargin=72
    )

    styles = getSampleStyleSheet()

    # Custom Corporate Style Palette
    primary_color = colors.HexColor("#0F172A")    # Slate 900
    secondary_color = colors.HexColor("#2563EB")  # Blue 600
    text_color = colors.HexColor("#1E293B")       # Slate 800

    # Define custom styles
    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=24,
        leading=28,
        textColor=primary_color,
        spaceAfter=15
    )

    h1_style = ParagraphStyle(
        'Heading1_Custom',
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=16,
        leading=20,
        textColor=secondary_color,
        spaceBefore=14,
        spaceAfter=6,
        keepWithNext=True
    )

    h2_style = ParagraphStyle(
        'Heading2_Custom',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=12,
        leading=16,
        textColor=primary_color,
        spaceBefore=10,
        spaceAfter=4,
        keepWithNext=True
    )

    body_style = ParagraphStyle(
        'Body_Custom',
        parent=styles['BodyText'],
        fontName='Helvetica',
        fontSize=10,
        leading=14,
        textColor=text_color,
        spaceBefore=4,
        spaceAfter=4
    )

    bullet_style = ParagraphStyle(
        'Bullet_Custom',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=10,
        leading=14,
        textColor=text_color,
        leftIndent=15,
        firstLineIndent=-10,
        spaceBefore=2,
        spaceAfter=2
    )

    story = []

    # Add Document Title
    story.append(_paragraph(title, title_style))
    story.append(Spacer(1, 10))

    # Parse Markdown lines
    lines = markdown_text.strip().split("\n")
    in_list = False

    for line in lines:
        line_strip = line.strip()
        if not line_strip:
            if in_list:
                in_list = False
            continue

        # Headers
        if line_strip.startswith("# "):
            story.append(Spacer(1, 8))
            story.append(_paragraph(line_strip[2:], h1_style))
        elif line_strip.startswith("## "):
            story.append(Spacer(1, 6))
            story.append(_paragraph(line_strip[3:], h2_style))
        elif line_strip.startswith("### "):
            story.append(Spacer(1, 4))
            story.append(_paragraph(line_strip[4:], h2_style))

        # Bullet list items
        elif line_strip.startswith("* ") or line_strip.startswith("- "):
            in_list = True
            story.append(_paragraph(line_strip[2:], bullet_style, prefix="&bull; "))

        # Blockquotes (simplified style)
        elif line_strip.startswith(">"):
            content = line_strip.lstrip("> ").strip()
            quote_style = ParagraphStyle(
                'Quote_Custom',
                parent=body_style,
                fontName='Helvetica-Oblique',
                textColor=colors.HexColor("#4B5563"),
                leftIndent=20
            )
            story.append(_paragraph(content, quote_style))

        # Ordinary body text
        else:
            story.append(_paragraph(line_strip, body_style))

    # Build the document
    doc.build(story, canvasmaker=NumberedCanvas)
