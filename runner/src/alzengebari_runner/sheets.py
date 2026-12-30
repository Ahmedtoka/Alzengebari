"""Excel files as text Claude can read and compare: one CSV file for each sheet."""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import date, datetime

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
