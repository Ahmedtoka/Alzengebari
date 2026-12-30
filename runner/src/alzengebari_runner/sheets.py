"""Excel files as text Claude can read and compare: one CSV file for each sheet."""

from __future__ import annotations

import csv
import io
import os
import re
import time
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

MAX_ROWS, MAX_SHEETS, MAX_UNPACKED = 50_000, 20, 300 * 1024 * 1024


def to_csv(data: bytes) -> list[tuple[str, str]]:
    """(sheet name, CSV text) for every sheet with something in it. Raises ValueError if it cannot be read whole."""
    from openpyxl import load_workbook
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise ValueError("the sheet is too large")
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)  # values, not formulas
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(f"not a readable .xlsx file ({type(e).__name__})") from e
    if len(book.worksheets) > MAX_SHEETS:
        raise ValueError(f"more than {MAX_SHEETS} sheets")
    out = []
    for ws in book.worksheets:
        text = io.StringIO()
        w = csv.writer(text, lineterminator="\n")
        n = 0
        for row in ws.iter_rows(values_only=True):
            cells = ["" if c is None else f"{c:%Y-%m-%d %H:%M}".removesuffix(" 00:00") if isinstance(c, datetime)
                     else f"{c:%Y-%m-%d}" if isinstance(c, date) else str(c) for c in row]
            while cells and not cells[-1]:
                cells.pop()
            if not cells:
                continue
            n += 1
            if n > MAX_ROWS:
                raise ValueError(f"more than {MAX_ROWS} rows in one sheet")
            w.writerow(cells)
        if n:
            out.append((ws.title, text.getvalue()))
    return out


KINDS = {".xlsx", ".xlsm", ".csv"}


def places() -> list[Path]:
    """Where people keep their spreadsheets on this computer."""
    me = Path.home()
    return [p for p in (me / "Desktop", me / "Documents", me / "Downloads", *me.glob("OneDrive*")) if p.is_dir()]


def find(words: str, more: list[Path], most: int = 25) -> list[Path]:
    """Spreadsheets whose name or folder has the words, newest first."""
    want = [w for w in words.lower().split() if w]
    out: dict[Path, float] = {}
    stop = time.time() + 15
    for top in [*places(), *more]:
        for at, dirs, names in os.walk(top):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in ("node_modules", "vendor", "appdata", "venv")]
            for n in names:
                p = Path(at, n)
                if p.suffix.lower() in KINDS and not n.startswith("~$") and all(w in str(p).lower() for w in want):
                    try:
                        out[p.resolve()] = p.stat().st_mtime
                    except OSError:
                        continue
            if time.time() > stop:
                break
    return sorted(out, key=lambda p: out[p], reverse=True)[:most]


def text_of(p: Path) -> str:
    """A spreadsheet as text, each sheet under its name."""
    if p.suffix.lower() == ".csv":
        raw = p.read_bytes()
        for code in ("utf-8-sig", "cp1256"):
            try:
                return raw.decode(code)
            except UnicodeDecodeError:
                continue
        raise ValueError("not a readable .csv file")
    return "\n\n".join(f"SHEET «{name}» ({table.count(chr(10))} rows)\n{table}" for name, table in to_csv(p.read_bytes())) or "The file is empty."


def make(p: Path, tables: list[dict[str, Any]]) -> None:
    """Writes a tidy workbook: a bold first row, sensible widths, numbers as numbers, right to left for Arabic."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    if not tables or len(tables) > MAX_SHEETS:
        raise ValueError("give between 1 and 20 sheets")
    book = Workbook()
    book.remove(book.active)
    for i, t in enumerate(tables, 1):
        rows = t.get("rows") or []
        if not rows or len(rows) > MAX_ROWS or not all(isinstance(r, list) for r in rows):
            raise ValueError("every sheet needs rows, each a list of cells")
        ws = book.create_sheet(re.sub(r"[\[\]:*?/\\]", " ", str(t.get("name") or f"Sheet {i}"))[:31])
        for r in rows:
            # Text is never taken as a formula, whoever wrote it.
            ws.append([c if isinstance(c, (int, float)) or c is None else str(c) for c in r])
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str):
                    c.data_type = "s"
                elif isinstance(c.value, float):
                    c.number_format = "#,##0.00"
                elif isinstance(c.value, int) and abs(c.value) >= 10000:
                    c.number_format = "#,##0"
        for c in ws[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E5F")
        for n, col in enumerate(ws.iter_cols(values_only=True), 1):
            ws.column_dimensions[get_column_letter(n)].width = min(50, max(10, *(len(str(v or "")) + 3 for v in col[:200])))
        ws.freeze_panes = "A2"
        ws.sheet_view.rightToLeft = bool(re.search("[\u0600-\u06ff]", " ".join(str(c) for r in rows[:5] for c in r)))
    p.parent.mkdir(parents=True, exist_ok=True)
    book.save(p)
