#!/usr/bin/env python3
"""Render docs/method.md as docs/method.pdf (reportlab, plain renderer)."""
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Preformatted
import html, re

ROOT = Path(__file__).resolve().parents[1]
ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=ss["Heading1"], textColor=colors.HexColor("#1f3a5f"))
H2 = ParagraphStyle("H2", parent=ss["Heading2"], textColor=colors.HexColor("#1f3a5f"))
BODY = ParagraphStyle("B", parent=ss["BodyText"], fontSize=10.5, leading=15)
CODE = ParagraphStyle("C", parent=ss["Code"], fontSize=9, leading=12)


def inline(t):
    t = html.escape(t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"`(.+?)`", r"<font face='Courier'>\1</font>", t)
    return t


def main():
    lines = (ROOT / "docs" / "method.md").read_text().splitlines()
    e, para, code = [], [], False
    def flush():
        if para:
            e.append(Paragraph(inline(" ".join(para)), BODY)); e.append(Spacer(1, 2 * mm))
            para.clear()
    for line in lines:
        if line.startswith("```"):
            flush(); code = not code; continue
        if code:
            e.append(Preformatted(line, CODE)); continue
        if line.startswith("# "):
            flush(); e.append(Paragraph(inline(line[2:]), H1))
        elif line.startswith("## "):
            flush(); e.append(Paragraph(inline(line[3:]), H2))
        elif line.startswith("|") or line.startswith("---"):
            flush(); e.append(Preformatted(line, CODE))
        elif line.strip() == "":
            flush()
        else:
            para.append(line.strip())
    flush()
    doc = SimpleDocTemplate(str(ROOT / "docs" / "method.pdf"), pagesize=A4,
                            leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm,
                            title="P45 method (SAMPLE)")
    doc.build(e); print("wrote docs/method.pdf")


if __name__ == "__main__":
    main()
