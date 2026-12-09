"""PDF inspection certificate and CSV report generator for SKR Tek Test Jig.

Reference DUT: OLIMEX ESP32-POE, Apache-2.0 — SKR Tek
"""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from test_runner.backend import TestStepResult


ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = Path(__file__).resolve().parent / "reports"
ATTRIBUTION_LINE = "Reference DUT: OLIMEX ESP32-POE, Apache-2.0 — SKR Tek"


def export_csv(
    results: list[TestStepResult],
    serial_number: str,
    operator: str,
    backend_label: str,
    overall_pass: bool,
    out_dir: Path = REPORTS_DIR,
    stamp: str | None = None,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = stamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_sn = "".join(c if c.isalnum() or c in "-_" else "_" for c in (serial_number or "UNKNOWN"))
    csv_path = out_dir / f"{safe_sn}_{ts}.csv"

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["SKR Tek ESP32-POE Test Report", ATTRIBUTION_LINE])
        writer.writerow(["Serial Number", serial_number, "Operator", operator, "Backend", backend_label])
        writer.writerow(["Timestamp", ts, "Overall Result", "PASS" if overall_pass else "FAIL"])
        writer.writerow([])
        writer.writerow(["Net", "Pad/Ref", "Test", "Measured", "Min", "Max", "Status", "Time"])
        for r in results:
            writer.writerow([r.net_name, r.pad_ref, r.test_name, r.measured, r.min_limit, r.max_limit, r.status, r.timestamp])
    return csv_path


def generate_pdf_report(
    results: list[TestStepResult],
    serial_number: str,
    operator: str,
    backend_label: str,
    overall_pass: bool,
    out_dir: Path = REPORTS_DIR,
    stamp: str | None = None,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    ts = stamp or now.strftime("%Y%m%d_%H%M%S")
    safe_sn = "".join(c if c.isalnum() or c in "-_" else "_" for c in (serial_number or "UNKNOWN"))
    pdf_path = out_dir / f"{safe_sn}_{ts}.pdf"

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"SKR Tek Inspection Certificate - {serial_number}",
    )
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph("<b>SKR Tek — Production Test Inspection Certificate</b>", styles["Title"]))
    elements.append(Spacer(1, 4 * mm))

    status_text = "PASS" if overall_pass else "FAIL"
    status_color = colors.HexColor("#1b7f3b") if overall_pass else colors.HexColor("#b42318")

    meta_data = [
        ["DUT Serial Number:", serial_number or "N/A", "Overall Status:", status_text],
        ["Operator:", operator or "N/A", "Backend Mode:", backend_label],
        ["Timestamp:", now.strftime("%Y-%m-%d %H:%M:%S"), "Test Nets:", "8 (OLIMEX ESP32-POE)"],
    ]
    meta_table = Table(meta_data, colWidths=[36 * mm, 54 * mm, 32 * mm, 56 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("TEXTCOLOR", (3, 0), (3, 0), status_color),
                ("FONTNAME", (3, 0), (3, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d0d7de")),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f6f8fa")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(meta_table)
    elements.append(Spacer(1, 6 * mm))

    table_rows = [["Net", "Pad/Ref", "Test Step", "Measured", "Min", "Max", "Status"]]
    for r in results:
        table_rows.append(
            [r.net_name, r.pad_ref, r.test_name, r.measured, r.min_limit, r.max_limit, r.status]
        )

    meas_table = Table(
        table_rows,
        colWidths=[18 * mm, 20 * mm, 58 * mm, 28 * mm, 16 * mm, 16 * mm, 22 * mm],
        repeatRows=1,
    )
    table_style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("PADDING", (0, 0), (-1, -1), 4),
        ("ALIGN", (3, 1), (6, -1), "CENTER"),
    ]
    for row_idx, r in enumerate(results, start=1):
        if r.status == "PASS":
            table_style.append(("TEXTCOLOR", (6, row_idx), (6, row_idx), colors.HexColor("#1b7f3b")))
            table_style.append(("FONTNAME", (6, row_idx), (6, row_idx), "Helvetica-Bold"))
        elif r.status == "FAIL":
            table_style.append(("TEXTCOLOR", (6, row_idx), (6, row_idx), colors.HexColor("#b42318")))
            table_style.append(("FONTNAME", (6, row_idx), (6, row_idx), "Helvetica-Bold"))

    meas_table.setStyle(TableStyle(table_style))
    elements.append(meas_table)
    elements.append(Spacer(1, 8 * mm))
    elements.append(Paragraph(f"<i>{ATTRIBUTION_LINE}</i>", styles["Normal"]))

    doc.build(elements)
    return pdf_path
