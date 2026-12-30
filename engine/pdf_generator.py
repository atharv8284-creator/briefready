"""Executive-grade server-side PDF generator for BriefReady using ReportLab."""

from __future__ import annotations

import io
import re
from typing import Any, Dict, List
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.graphics.shapes import Drawing, Rect, Polygon, PolyLine


# BriefReady Brand Palette
PRIMARY_DARK = colors.HexColor("#102F34")
PRIMARY_EMERALD = colors.HexColor("#006C60")
MINT_ACCENT = colors.HexColor("#B4F0CE")
BG_SUBTLE = colors.HexColor("#F4F7F6")
BORDER_LIGHT = colors.HexColor("#D6E0DC")
TEXT_PRIMARY = colors.HexColor("#172B2D")
TEXT_SECONDARY = colors.HexColor("#5B6B7A")

STATUS_COLORS = {
    "approved": (colors.HexColor("#ECFDF3"), colors.HexColor("#15803D")),
    "conflict": (colors.HexColor("#F5F3FF"), colors.HexColor("#7C3AED")),
    "draft": (colors.HexColor("#FFFBEB"), colors.HexColor("#B45309")),
}


def _safe_text(value: Any) -> str:
    """Escape XML special characters and preserve line breaks for ReportLab Paragraphs."""
    txt = str(value or "")
    return escape(txt).replace("\n", "<br/>")


def _logo_drawing(size: float = 28) -> Drawing:
    """Crisp vector BriefReady mark drawn directly in ReportLab."""
    d = Drawing(size, size)
    d.add(Rect(0, 0, size, size, rx=6, ry=6, fillColor=PRIMARY_DARK, strokeColor=None))
    pad = size * 0.27
    doc = Polygon(
        [
            pad, pad,
            size - pad, pad,
            size - pad, size - pad - 3,
            size - pad - 3, size - pad,
            pad, size - pad,
        ],
        fillColor=PRIMARY_EMERALD,
        strokeColor=None,
    )
    d.add(doc)
    chk = PolyLine(
        [size * 0.36, size * 0.48, size * 0.46, size * 0.38, size * 0.65, size * 0.58],
        strokeColor=MINT_ACCENT,
        strokeWidth=2.0,
        strokeLineCap=1,
        strokeLineJoin=1,
    )
    d.add(chk)
    return d


def _slugify(title: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", (title or "project").lower()).strip("-")
    return slug[:48] or "project"


def generate_brief_pdf(state: Dict[str, Any]) -> tuple[bytes, str]:
    """
    Generate a polished, print-ready A4 PDF for the given BriefReady state.

    Returns (pdf_bytes, suggested_filename).
    """
    brief = state.get("brief") or {}
    meta = state.get("analysis_meta") or {}
    checklist = state.get("checklist") or []
    assumptions = [
        a for a in (state.get("assumptions") or [])
        if a.get("status") == "assumption" and not a.get("not_applicable")
    ]

    title = brief.get("title") or "BriefReady Project Brief"
    version = brief.get("version") or state.get("version") or 1
    generated_at = brief.get("generated_at") or ""
    readiness = brief.get("readiness_score", 0)
    doc_status = brief.get("document_status") or "Draft — pending clarification"
    doc_status_key = brief.get("document_status_key") or "draft"

    buffer = io.BytesIO()
    page_w, page_h = A4

    def draw_footer(canvas, doc):
        canvas.saveState()
        y = 11 * mm
        canvas.setStrokeColor(BORDER_LIGHT)
        canvas.setLineWidth(0.5)
        canvas.line(16 * mm, y + 4 * mm, page_w - 16 * mm, y + 4 * mm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(TEXT_SECONDARY)
        canvas.drawString(16 * mm, y, "BriefReady — From vague requests to clear agreements.  |  Team AI avengers")
        canvas.drawRightString(page_w - 16 * mm, y, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=19 * mm,
        title=f"{title} (v{version})",
        author="BriefReady by Team AI avengers",
    )

    styles = getSampleStyleSheet()
    s_brand = ParagraphStyle("Brand", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=14, textColor=PRIMARY_DARK, leading=16)
    s_tag = ParagraphStyle("Tag", parent=styles["Normal"], fontName="Helvetica", fontSize=8, textColor=TEXT_SECONDARY, leading=10)
    s_title = ParagraphStyle("DocTitle", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=18, textColor=PRIMARY_DARK, leading=22, spaceAfter=4)
    s_sub = ParagraphStyle("Sub", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, textColor=TEXT_SECONDARY, leading=12, spaceAfter=10)
    s_sec_title = ParagraphStyle("SecTitle", parent=styles["Heading3"], fontName="Helvetica-Bold", fontSize=10, textColor=PRIMARY_DARK, leading=13, spaceAfter=3)
    s_body = ParagraphStyle("Body", parent=styles["Normal"], fontName="Helvetica", fontSize=9, textColor=TEXT_PRIMARY, leading=13)
    s_tbc = ParagraphStyle("Tbc", parent=s_body, fontName="Helvetica-Oblique", textColor=TEXT_SECONDARY)
    s_small = ParagraphStyle("Small", parent=styles["Normal"], fontName="Helvetica", fontSize=8, textColor=TEXT_SECONDARY, leading=11)
    s_quote = ParagraphStyle("Quote", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, textColor=TEXT_PRIMARY, leading=12.5)
    s_status = ParagraphStyle(
        "Status",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        textColor=STATUS_COLORS.get(doc_status_key, STATUS_COLORS["draft"])[1],
        alignment=2,
    )

    story: List[Any] = []

    # Top Brand Header
    badge_bg, badge_fg = STATUS_COLORS.get(doc_status_key, STATUS_COLORS["draft"])
    header_left = Table(
        [[_logo_drawing(28), Paragraph("BriefReady<br/><font size='7.5' color='#5B6B7A'>From vague requests to clear agreements.</font>", s_brand)]],
        colWidths=[12 * mm, 88 * mm],
    )
    header_left.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))

    status_pill = Table(
        [[Paragraph(escape(doc_status), s_status)]],
        colWidths=[70 * mm],
    )
    status_pill.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), badge_bg),
        ("BOX", (0, 0), (-1, -1), 0.75, badge_fg),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))

    top_bar = Table([[header_left, status_pill]], colWidths=[106 * mm, 72 * mm])
    top_bar.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(top_bar)
    story.append(Spacer(1, 3 * mm))
    story.append(HRFlowable(width="100%", thickness=1.8, color=PRIMARY_DARK, spaceAfter=5 * mm))

    # Title & Summary Metadata Strip
    story.append(Paragraph(_safe_text(title), s_title))
    story.append(
        Paragraph(
            "Every confirmed item in this document traces back to the original client message or recorded clarification. "
            "Sections marked <i>To be confirmed</i> have not been invented or assumed.",
            s_sub,
        )
    )

    engine_label = (
        f"Gemini Hybrid AI ({meta.get('model')})"
        if meta.get("engine_mode") == "gemini_hybrid" and not meta.get("fallback_active")
        else "Python Rule-Based Fallback"
    )
    meta_rows = [[
        Paragraph(f"<b>Version</b><br/>v{version}", s_small),
        Paragraph(f"<b>Generated</b><br/>{_safe_text(generated_at)}", s_small),
        Paragraph(f"<b>Readiness Score</b><br/>{readiness} / 100", s_small),
        Paragraph(f"<b>Analysis Engine</b><br/>{_safe_text(engine_label)}", s_small),
    ]]
    meta_table = Table(meta_rows, colWidths=[24 * mm, 48 * mm, 34 * mm, 72 * mm])
    meta_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BG_SUBTLE),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER_LIGHT),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_LIGHT),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(meta_table)
    story.append(Spacer(1, 5 * mm))

    # Critical conflict alert banner if unresolved conflicts remain
    active_conflicts = [c for c in (state.get("conflicts") or []) if not c.get("resolved")]
    if active_conflicts:
        conf_box = Table(
            [[Paragraph(
                f"<b>Critical Conflict Alert:</b> {len(active_conflicts)} unresolved conflict(s) remain. "
                "Do not sign off on this brief until both conflicting statements are clarified with the client.",
                ParagraphStyle("ConfAlert", parent=s_body, textColor=colors.HexColor("#5B21B6")),
            )]],
            colWidths=[178 * mm],
        )
        conf_box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F5F3FF")),
            ("BOX", (0, 0), (-1, -1), 0.9, colors.HexColor("#7C3AED")),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(conf_box)
        story.append(Spacer(1, 4 * mm))

    # All 18 Brief Sections in Clean Cards
    for sec in brief.get("sections", []):
        num = str(sec.get("number", "")).zfill(2)
        sec_title = f"<font color='#006C60'><b>{num}</b></font>&nbsp;&nbsp;{_safe_text(sec.get('title', ''))}"
        body_style = s_tbc if sec.get("is_tbc") else s_body
        content_para = Paragraph(_safe_text(sec.get("content", "To be confirmed")), body_style)

        card = Table(
            [[Paragraph(sec_title, s_sec_title)], [content_para]],
            colWidths=[178 * mm],
        )
        card.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), BG_SUBTLE),
            ("BACKGROUND", (0, 1), (-1, 1), colors.white),
            ("BOX", (0, 0), (-1, -1), 0.55, BORDER_LIGHT),
            ("LINEBELOW", (0, 0), (-1, 0), 0.4, BORDER_LIGHT),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(KeepTogether([card, Spacer(1, 2.8 * mm)]))

    # Confirmed-Only Checklist Summary Table
    if checklist:
        chk_rows = [[
            Paragraph("<font color='#FFFFFF'><b>Done</b></font>", s_small),
            Paragraph("<font color='#FFFFFF'><b>Confirmed Deliverable</b></font>", s_small),
            Paragraph("<font color='#FFFFFF'><b>Category</b></font>", s_small),
        ]]
        for item in checklist:
            mark = "Yes" if item.get("checked") else "[ ]"
            chk_rows.append([
                Paragraph(mark, s_body),
                Paragraph(_safe_text(item.get("task", "")), s_body),
                Paragraph(_safe_text(item.get("category", "")), s_small),
            ])
        chk_table = Table(chk_rows, colWidths=[16 * mm, 126 * mm, 36 * mm])
        chk_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), PRIMARY_DARK),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("BOX", (0, 0), (-1, -1), 0.55, BORDER_LIGHT),
            ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER_LIGHT),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ]))
        story.append(KeepTogether([
            Spacer(1, 2 * mm),
            Paragraph("Confirmed-Only Project Checklist", s_sec_title),
            chk_table,
            Spacer(1, 4 * mm),
        ]))

    # Unsupported Assumptions to Verify (if any)
    if assumptions:
        asm_lines = "<br/>".join(
            f"• <b>{_safe_text(a.get('requirement', ''))}</b>: {_safe_text(a.get('explanation', ''))}"
            for a in assumptions
        )
        asm_box = Table(
            [
                [Paragraph("Assumptions Flagged for Verification", s_sec_title)],
                [Paragraph(asm_lines, s_body)],
            ],
            colWidths=[178 * mm],
        )
        asm_box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EFF6FF")),
            ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#93C5FD")),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(KeepTogether([asm_box, Spacer(1, 4 * mm)]))

    # Appendix: Preserved Original Client Message
    orig_msg = state.get("original_message") or ""
    if orig_msg:
        app_box = Table(
            [
                [Paragraph("Appendix — Preserved Original Client Request", s_sec_title)],
                [Paragraph(_safe_text(orig_msg), s_quote)],
            ],
            colWidths=[178 * mm],
        )
        app_box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), BG_SUBTLE),
            ("BOX", (0, 0), (-1, -1), 0.6, BORDER_LIGHT),
            ("LINEBEFORE", (0, 0), (0, -1), 3, PRIMARY_EMERALD),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(KeepTogether([app_box]))

    doc.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    filename = f"BriefReady-{_slugify(title)}-v{version}.pdf"
    return pdf_bytes, filename
