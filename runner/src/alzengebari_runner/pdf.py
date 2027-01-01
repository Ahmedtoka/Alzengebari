"""Plain text as a PDF to read or pass on: headings, bullets and paragraphs, in Arabic or English. Needs no browser, so it works on the server."""

from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from claude_agent_sdk import tool
from fpdf import FPDF

from . import files

logging.getLogger("fontTools").setLevel(logging.WARNING)  # it writes hundreds of lines for each file

HERE = Path(__file__).parent
SEA, INK, QUIET, BRASS = (11, 79, 74), (24, 43, 41), (76, 101, 98), (199, 151, 62)
MOST = 200_000  # characters
_ARABIC = re.compile(r"[\u0600-\u06ff]")
_NUMBER = re.compile(r"(?<![\w.,/:-])[-+]?\d[\d.,/:-]*\d%?|(?<![\w.,/:-])[-+]?\d%?")  # in Arabic, a minus or a date would turn around without a mark
_BULLET = re.compile(r"^\s*(?:[-*•]|(\d{1,3})[.)])\s+")


def _rtl(line: str) -> bool:
    return bool(_ARABIC.search(line))


class _Page(FPDF):
    def footer(self) -> None:
        self.set_y(-14)
        self.set_font("Alexandria", size=8)
        self.set_text_color(*QUIET)
        self.cell(0, 6, str(self.page_no()), align="C")


def make(path: Path, title: str, text: str) -> None:
    if not text.strip():
        raise ValueError("there is no text to put in it")
    if len(text) > MOST:
        raise ValueError("the text is too long for one PDF")
    doc = _Page(format="A4")
    doc.set_title(title)
    for style, name in (("", "Alexandria-Regular.ttf"), ("B", "Alexandria-Bold.ttf")):
        doc.add_font("Alexandria", style, HERE / name)
    doc.set_margins(18, 18, 18)
    doc.set_auto_page_break(True, 20)
    doc.add_page()

    def put(line: str, size: float, height: float, bold: bool = False, color: tuple[int, int, int] = INK, mark: str = "", rtl: bool = False) -> None:
        right = rtl or _rtl(line)
        line = _NUMBER.sub("\u200e\\g<0>\u200e", line) if right else line
        doc.set_text_shaping(True, direction="rtl" if right else "ltr")
        doc.set_font("Alexandria", "B" if bold else "", size)
        doc.set_text_color(*color)
        width, indent = doc.epw, 0.0
        if mark:
            indent = 9 if mark != "•" else 6
            if doc.will_page_break(height):
                doc.add_page()
            y = doc.get_y()
            doc.set_xy(doc.w - doc.r_margin - indent if right else doc.l_margin, y)
            doc.set_text_color(*BRASS)
            doc.cell(indent, height, mark, align="R" if right else "L")
            doc.set_text_color(*color)
            doc.set_xy(doc.l_margin + (0 if right else indent), y)
        doc.multi_cell(width - indent, height, line, align="R" if right else "L", new_x="LMARGIN", new_y="NEXT")

    put(title, 19, 10, True, SEA)
    put(f"{datetime.now():%Y-%m-%d}", 8.5, 6, color=QUIET, rtl=_rtl(title))
    doc.ln(4)
    for raw in text.replace("\r", "").split("\n"):
        line = raw.strip().replace("**", "").replace("`", "")
        if not line:
            doc.ln(2)
        elif line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            doc.ln(3)
            put(line.lstrip("# "), 14 if level < 3 else 11.5, 8, True, SEA)
        elif m := _BULLET.match(line):
            put(line[m.end():], 10.5, 6.6, mark=f"{m[1]}." if m[1] else "•")
            doc.ln(0.8)
        else:
            put(line, 10.5, 6.6)
            doc.ln(0.8)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.output(str(path))


def make_pdf_tool(folder: Any) -> Any:
    import asyncio

    @tool("make_pdf", "Write a text as a PDF. Returns its path for send_file. text: plain text; a line starting with ## is a heading and with - a bullet. "
          "For a recorded meeting's summary, take the text from its file in the Meetings folder.", {"file_name": str, "title": str, "text": str})
    async def make_pdf(a: dict[str, Any]) -> dict[str, Any]:
        stem = files.safe_name(str(a["file_name"]).removesuffix(".pdf") + ".pdf").removesuffix(".pdf")
        p, n = folder() / "Reports" / f"{stem}.pdf", 1
        while p.exists():
            n += 1
            p = p.with_name(f"{stem} ({n}).pdf")
        try:
            await asyncio.to_thread(make, p, str(a["title"]).strip() or stem, str(a["text"]))
        except Exception as e:
            return {"content": [{"type": "text", "text": f"Not written: {str(e)[:200]}"}], "is_error": True}
        return {"content": [{"type": "text", "text": f"Written: {p}"}]}
    return make_pdf
