"""Quotation as a PDF the customer can be sent or given (Phase 8).

Built with ReportLab from the stored quotation only: the prices, terms and lines
are exactly what was quoted, never re-priced. Drafts and quotations that are not
approved yet are marked as such on the page, so an unapproved price is never
handed over as an offer.
"""

from __future__ import annotations

import io
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import Quotation, QuotationStatus

OFFER_STATUSES = {QuotationStatus.APPROVED, QuotationStatus.ACCEPTED, QuotationStatus.CONVERTED}


def _money(value: Decimal) -> str:
    return f"{value:,.2f}"


def _qty(value: Decimal) -> str:
    text = f"{value.normalize():f}"
    return text


def quotation_pdf(quotation: Quotation, *, organization_name: str, branch_name: str) -> bytes:
    styles = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=styles["Normal"], fontSize=8, leading=10)
    normal = ParagraphStyle("body", parent=styles["Normal"], fontSize=9, leading=12)
    title = ParagraphStyle("title", parent=styles["Title"], fontSize=16, alignment=0)

    def p(text: str, style: ParagraphStyle = normal) -> Paragraph:
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm,
        bottomMargin=16 * mm, title=f"Quotation {quotation.number}",
        author=organization_name,
    )  # fmt: skip
    story: list = []
    story.append(p(organization_name, ParagraphStyle("org", parent=normal, fontSize=11)))
    story.append(p(branch_name, small))
    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph(f"Quotation {escape(quotation.number)}", title))
    if quotation.status not in OFFER_STATUSES:
        story.append(p(
            f"{quotation.get_status_display().upper()}: not a valid offer until approved.",
            ParagraphStyle("warn", parent=normal, textColor=colors.red),
        ))  # fmt: skip
    story.append(Spacer(1, 3 * mm))

    customer = quotation.customer
    left = [f"<b>{escape(customer.name)}</b> ({escape(customer.code)})"]
    if quotation.contact is not None:
        left.append(f"Attn: {escape(quotation.contact.name)}")
    if quotation.address is not None:
        left.append(escape(quotation.address.as_text()))
    if customer.commercial_registration:
        left.append(f"CR {escape(customer.commercial_registration)}")
    right = [
        f"Date: {quotation.created_at.date().isoformat()}",
        f"Valid until: {quotation.valid_until.isoformat()}",
        f"Payment terms: {quotation.payment_terms_days} days",
    ]
    if quotation.project_name:
        right.append(f"Project: {escape(quotation.project_name)}")
    if quotation.customer_reference:
        right.append(f"Your reference: {escape(quotation.customer_reference)}")
    header = Table(
        [[Paragraph("<br/>".join(left), normal), Paragraph("<br/>".join(right), normal)]],
        colWidths=[95 * mm, 83 * mm],
    )
    header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [header, Spacer(1, 6 * mm)]

    rows: list[list] = [["#", "Item", "Quantity", f"Unit price ({quotation.currency})",
                         "Discount", "Total"]]  # fmt: skip
    for line in quotation.lines.all():
        discount = ""
        if line.resolved_unit_price and line.unit_price < line.resolved_unit_price:
            pct = (1 - line.unit_price / line.resolved_unit_price) * 100
            discount = f"{pct.quantize(Decimal('0.01')).normalize():f} %"
        rows.append([
            str(line.line_no),
            Paragraph(f"{escape(line.description)}<br/><font size=7>{escape(line.variant.sku)}"
                      "</font>", small),
            f"{_qty(line.quantity)} {line.unit.code}",
            _money(line.unit_price),
            discount,
            _money(line.line_total),
        ])  # fmt: skip
    table = Table(rows, colWidths=[8 * mm, 72 * mm, 24 * mm, 28 * mm, 20 * mm, 26 * mm],
                  repeatRows=1)  # fmt: skip
    table.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.lightgrey),
    ]))  # fmt: skip
    story += [table, Spacer(1, 4 * mm)]

    totals = Table(
        [
            ["List amount", _money(quotation.subtotal)],
            ["Discount", _money(quotation.discount_total)],
            [f"Total ({quotation.currency})", _money(quotation.total)],
        ],
        colWidths=[40 * mm, 30 * mm],
        hAlign="RIGHT",
    )
    totals.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("FONTNAME", (0, 2), (-1, 2), "Helvetica-Bold"),
        ("LINEABOVE", (0, 2), (-1, 2), 0.5, colors.black),
    ]))  # fmt: skip
    story += [totals, Spacer(1, 6 * mm)]
    if quotation.terms:
        story += [p("Terms and conditions", styles["Heading4"]), p(quotation.terms)]
    story.append(Spacer(1, 4 * mm))
    story.append(p("Prices are in Qatari riyals and hold until the date above. Stock is "
                   "reserved only when the order is confirmed.", small))  # fmt: skip
    doc.build(story)
    return buffer.getvalue()
