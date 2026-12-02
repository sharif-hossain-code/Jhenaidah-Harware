"""Report downloads: CSV, XLSX and PDF of exactly the rows the report endpoint returns.

All three need ``reports.export`` (checked by the view) and are audited. Text that a
spreadsheet would read as a formula is prefixed with an apostrophe.
"""

from __future__ import annotations

import io
from decimal import Decimal, InvalidOperation
from typing import Any
from xml.sax.saxutils import escape

from django.utils import timezone

FORMULA_START = ("=", "+", "-", "@")


def _number(text: str) -> Decimal | None:
    try:
        return Decimal(text)
    except (InvalidOperation, TypeError):
        return None


def _safe(value: Any) -> str:
    text = "" if value is None else str(value)
    if text[:1] in FORMULA_START and _number(text) is None:
        return "'" + text
    return text


def table(report: dict[str, Any]) -> tuple[list[str], list[list[str]], list[str]]:
    keys = [c["key"] for c in report["columns"]]
    header = [c["label"] for c in report["columns"]]
    body = [[_safe(row.get(k)) for k in keys] for row in report["rows"]]
    totals = report.get("totals") or {}
    footer = ["Total" if i == 0 else _safe(totals.get(k, "")) for i, k in enumerate(keys)]
    return header, body, footer


def to_xlsx(report: dict[str, Any]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    header, body, footer = table(report)
    wb = Workbook()
    ws = wb.active
    ws.title = report["key"][:31]
    ws.append([report["title"]])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([f"{report['date_from']} to {report['date_to']}"])
    ws.append([])
    ws.append(header)
    for cell in ws[4]:
        cell.font = Font(bold=True)
    for row in [*body, footer]:
        # Numbers stay numbers so they can be summed; everything else is text.
        ws.append([n if (n := _number(v)) is not None and v != "" else v for v in row])
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
    for col in ws.columns:
        width = max(len(str(c.value or "")) for c in col[3:]) if ws.max_row > 3 else 10
        ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 10), 50)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def to_pdf(report: dict[str, Any], *, organization_name: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    header, body, footer = table(report)
    styles = getSampleStyleSheet()
    cell = ParagraphStyle("cell", parent=styles["Normal"], fontSize=7, leading=9)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=10 * mm,
                            rightMargin=10 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
                            title=report["title"], author=organization_name)  # fmt: skip
    generated = timezone.localtime().strftime("%d/%m/%Y %H:%M")
    story: list = [
        Paragraph(escape(organization_name), styles["Normal"]),
        Paragraph(escape(report["title"]), styles["Title"]),
        Paragraph(
            escape(f"{report['date_from']} to {report['date_to']} · generated {generated}"),
            styles["Normal"],
        ),  # fmt: skip
        Spacer(1, 4 * mm),
    ]
    data = [[Paragraph(f"<b>{escape(h)}</b>", cell) for h in header]]
    data += [[Paragraph(escape(v), cell) for v in row] for row in body]
    data.append([Paragraph(f"<b>{escape(v)}</b>", cell) for v in footer])
    grid = Table(data, repeatRows=1)
    grid.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF7")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F4F4F4")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))  # fmt: skip
    story.append(grid if body else Paragraph("No rows for this period.", styles["Normal"]))
    doc.build(story)
    return buffer.getvalue()
