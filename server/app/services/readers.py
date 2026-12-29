"""Reads documents of several kinds, and cuts them into short passages that know their place.

Word and Excel files are zip archives with XML inside. No file is trusted: every size is limited
while reading, and nothing is ever unpacked to the disk.
"""

import csv
import io
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from app.core.errors import LumiError
from app.repositories.index import Passage, Table
from app.services.files import decode

LONGEST_PASSAGE = 900
"""In characters. The model that compares meanings reads about 1000 at a time."""
GOOD_PASSAGE = 400
MOST_FILE_BYTES = 50_000_000
MOST_PART_BYTES = 100_000_000
MOST_PAGES = 3000
MOST_ROWS = 100_000

KINDS = {
    ".txt": "text",
    ".md": "text",
    ".csv": "table",
    ".xlsx": "table",
    ".docx": "word",
    ".pdf": "pdf",
}
NOT_YET = {".doc", ".xls", ".ppt", ".pptx", ".odt", ".ods", ".rtf"}
"""Real documents that Lumi cannot read. They are listed, so that the user knows."""

WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
LINK = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


class UnreadableError(LumiError):
    """There is nothing in the file that Lumi can use. The message is short, for a list."""


@dataclass
class Content:
    """What is in a document."""

    passages: list[Passage]
    tables: list[Table] = field(default_factory=list)
    remark: str = ""
    """What the user should know, such as a page that is only a picture."""


def read_document(content: bytes, name: str) -> Content:
    """Read a document. This is the heavy work, and it may run in another process."""
    suffix = PureWindowsPath(name.lower()).suffix
    try:
        if suffix == ".pdf":
            found = _pdf(content)
        elif suffix == ".docx":
            found = Content([*cut(enumerate(word_lines(content), 1), "paragraph")])
        elif suffix == ".xlsx":
            found = _tables(read_excel(content))
        elif suffix == ".csv":
            found = _tables([("", _csv_rows(decode(content)[0]))])
        else:
            lines = decode(content)[0].replace("\r\n", "\n").split("\n")
            found = Content([*cut(enumerate(lines, 1), "line")])
    except LumiError as error:
        if isinstance(error, UnreadableError):
            raise
        raise UnreadableError("this is not a text file, although its name says so") from None
    except BadZipFile, ElementTree.ParseError, KeyError, ValueError, OSError, IndexError:
        raise UnreadableError("file is damaged") from None
    except NotImplementedError, RuntimeError:
        raise UnreadableError("packed or protected in a way that Lumi cannot read") from None
    if not found.passages:
        raise UnreadableError("there is no text in it")
    return found


def cut(lines: Iterable[tuple[int, str]], unit: str) -> Iterator[Passage]:
    """Cut a text into passages, if possible between paragraphs, and always between sentences."""
    heading = ""
    part: list[str] = []
    first = last = size = 0

    def finish() -> Iterator[Passage]:
        nonlocal size
        text = "\n".join(part).strip()
        part.clear()
        size = 0
        if text:
            place = f"{unit} {first}" if first == last else f"{unit}s {first}–{last}"
            yield Passage(text, place, heading)

    for number, line in lines:
        title = re.match(r"#{1,6}\s+(.+)", line)
        if title:
            yield from finish()
            heading = title[1].strip(" #")[:200]
        elif not line.strip() and size >= GOOD_PASSAGE:
            yield from finish()
            continue
        for piece in _pieces(line.rstrip()):
            if size + len(piece) > LONGEST_PASSAGE:
                yield from finish()
            if not size:
                first = number
            part.append(piece)
            size += len(piece) + 1
            if piece:
                last = number
    yield from finish()


def _pieces(line: str) -> list[str]:
    """Cut a very long line after its sentences, or in the middle if it has none."""
    if len(line) <= LONGEST_PASSAGE:
        return [line]
    pieces = [""]
    for sentence in re.split(r"(?<=[.!?।。])\s+", line):
        for start in range(0, len(sentence), LONGEST_PASSAGE):
            chunk = sentence[start : start + LONGEST_PASSAGE]
            if len(pieces[-1]) + len(chunk) + 1 > LONGEST_PASSAGE:
                pieces.append(chunk)
            else:
                pieces[-1] = f"{pieces[-1]} {chunk}".strip()
    return [piece for piece in pieces if piece]


# PDF


def _pdf(content: bytes) -> Content:
    pages = pdf_pages(content)
    if not any(pages):
        raise UnreadableError("scanned image, no text")
    passages = [
        Passage(passage.text, f"page {number}", passage.heading)
        for number, page in enumerate(pages, 1)
        for passage in cut(enumerate(page.split("\n"), 1), "line")
    ]
    empty = [str(number) for number, page in enumerate(pages, 1) if not page]
    more = f" and {len(empty) - 5} more" if len(empty) > 5 else ""
    remark = f"no text on page {', '.join(empty[:5])}{more}" if empty else ""
    return Content(passages, remark=remark)


def pdf_pages(content: bytes) -> list[str]:
    """Return the text of each page. A page that is only a picture has none."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):
            raise UnreadableError("protected with a password")
        if len(reader.pages) > MOST_PAGES:
            raise UnreadableError(f"more than {MOST_PAGES} pages")
        texts = [page.extract_text() for page in reader.pages]
    except LumiError:
        raise
    except PyPdfError, ArithmeticError, AttributeError, LookupError, TypeError, RecursionError:
        raise UnreadableError("file is damaged") from None
    # Words that are divided at the end of a line are put together again.
    return [re.sub(r"(\w)-\n(?=[a-z])", r"\1", text).strip() for text in texts]


# Word


def word_lines(content: bytes) -> Iterator[str]:
    """Yield the paragraphs of a Word document. Headings get a # and table rows get bars."""
    with ZipFile(io.BytesIO(content)) as archive:
        document = _xml(archive, "word/document.xml")
    for block in document.iterfind(f"{WORD}body/*"):
        if block.tag == f"{WORD}tbl":
            for row in block.iter(f"{WORD}tr"):
                cells = row.iterfind(f"{WORD}tc")
                yield " | ".join(" ".join(_words(cell).split()) for cell in cells)
        else:
            style = block.find(f"{WORD}pPr/{WORD}pStyle")
            is_title = style is not None and re.match(
                r"(?i)heading|title", style.get(f"{WORD}val", "")
            )
            text = _words(block)
            yield from [f"# {text}"] if is_title and text.strip() else text.split("\n")


def _words(element: ElementTree.Element) -> str:
    signs = {f"{WORD}tab": "\t", f"{WORD}br": "\n", f"{WORD}p": " "}
    return "".join(
        part.text or "" if part.tag == f"{WORD}t" else signs.get(part.tag, "")
        for part in element.iter()
    ).strip()


def _xml(archive: ZipFile, name: str) -> ElementTree.Element:
    """Read a part of an archive. The size that the archive names may be a lie, so it is counted."""
    with archive.open(name) as part:
        content = part.read(MOST_PART_BYTES + 1)
    if len(content) > MOST_PART_BYTES:
        raise UnreadableError("it unpacks to far more than its size shows")
    if b"<!DOCTYPE" in content or b"<!ENTITY" in content:
        raise UnreadableError("it has parts that such a document must not have")
    return ElementTree.fromstring(content)


# Tables


def read_excel(content: bytes) -> list[tuple[str, list[list[str]]]]:
    """Return the name and the rows of each sheet, as the user sees them in Excel."""
    with ZipFile(io.BytesIO(content)) as archive:
        names = set(archive.namelist())
        links = {
            link.get("Id"): str(PurePosixPath("xl") / link.get("Target", "").removeprefix("/xl/"))
            for link in _xml(archive, "xl/_rels/workbook.xml.rels")
        }
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            for item in _xml(archive, "xl/sharedStrings.xml"):
                shared.append("".join(part.text or "" for part in item.iter(f"{SHEET}t")))
        dates = _date_styles(archive) if "xl/styles.xml" in names else set()
        return [
            (
                sheet.get("name", ""),
                _sheet_rows(_xml(archive, links[sheet.get(LINK)]), shared, dates),
            )
            for sheet in _xml(archive, "xl/workbook.xml").iter(f"{SHEET}sheet")
            if links.get(sheet.get(LINK)) in names
        ]


def _date_styles(archive: ZipFile) -> set[str]:
    """Excel saves a date as a number. Only the style of the cell says that it is a date."""
    styles = _xml(archive, "xl/styles.xml")
    dates = {str(number) for number in (*range(14, 23), *range(45, 48))}
    for form in styles.iter(f"{SHEET}numFmt"):
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", form.get("formatCode", ""))
        if re.search(r"[dmyhs]", code, re.IGNORECASE):
            dates.add(form.get("numFmtId", ""))
    used = styles.find(f"{SHEET}cellXfs")
    cells: Iterable[ElementTree.Element] = [] if used is None else used
    return {str(n) for n, cell in enumerate(cells) if cell.get("numFmtId") in dates}


def _sheet_rows(sheet: ElementTree.Element, shared: list[str], dates: set[str]) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in sheet.iter(f"{SHEET}row"):
        number = int(row.get("r") or len(rows) + 1)
        if number > MOST_ROWS:
            raise UnreadableError(f"more than {MOST_ROWS} rows")
        rows += [[] for _ in range(number - 1 - len(rows))]  # Rows without any cell are left out.
        cells: list[str] = []
        for cell in row.iterfind(f"{SHEET}c"):
            column = _column(cell.get("r", "")) or len(cells)
            cells += [""] * (column - len(cells))
            cells.append(_cell(cell, shared, dates))
        rows.append(cells)
    return rows


def _column(name: str) -> int:
    """Turn the name of a cell, such as AB12, into the number of its column, counted from 0."""
    number = 0
    for letter in name.rstrip("0123456789"):
        number = number * 26 + ord(letter.upper()) - 64
    if number > 16_384:
        raise ValueError("Excel has no such column")
    return max(number - 1, 0)


def _cell(cell: ElementTree.Element, shared: list[str], dates: set[str]) -> str:
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        return "".join(part.text or "" for part in cell.iter(f"{SHEET}t")).strip()
    value = (cell.findtext(f"{SHEET}v") or "").strip()
    if not value:
        return ""
    if kind == "s":
        return shared[int(value)].strip()
    if kind == "b":
        return "yes" if value == "1" else "no"
    if kind != "n":
        return value
    if cell.get("s") in dates:
        moment = datetime(1899, 12, 30) + timedelta(days=float(value))
        return f"{moment:%Y-%m-%d}" if float(value).is_integer() else f"{moment:%Y-%m-%d %H:%M}"
    # Excel saves 0.1 + 0.2 as 0.30000000000000004, and shows at most 15 digits.
    return f"{Decimal(f'{float(value):.15g}'):f}"


def _csv_rows(text: str) -> list[list[str]]:
    try:
        style: Any = csv.Sniffer().sniff(text[:10_000], delimiters=",;\t|")
    except csv.Error:
        style = csv.excel
    try:
        rows = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text), style)]
    except csv.Error:
        raise UnreadableError("file is damaged") from None
    if len(rows) > MOST_ROWS:
        raise UnreadableError(f"more than {MOST_ROWS} rows")
    return rows


def _tables(sheets: list[tuple[str, list[list[str]]]]) -> Content:
    content = Content([])
    for name, rows in sheets:
        sheet = f"sheet “{name}” · " if name else ""
        table = make_table(name, rows)
        if table is None:  # Only some words, such as a sheet with explanations.
            lines = ((n, " ".join(filter(None, row))) for n, row in enumerate(rows, 1))
            found = cut(lines, "row")
            content.passages += [Passage(p.text, f"{sheet}{p.place}", name) for p in found]
            continue
        content.tables.append(table)
        lines = (
            (n, describe_row(table, row)) for n, row in zip(table.numbers, table.rows, strict=False)
        )
        found = cut(lines, "row")
        content.passages += [Passage(p.text, f"{sheet}{p.place}", name) for p in found]
        content.remark = "; ".join(filter(None, [content.remark, *table.remarks]))[:500]
    return content


def describe_row(table: Table, row: list[str]) -> str:
    """Write a row so that it makes sense alone, such as "Month: March; Amount: 120"."""
    return "; ".join(
        f"{name}: {cell}" for name, cell in zip(table.columns, row, strict=False) if cell
    )


def make_table(name: str, rows: list[list[str]]) -> Table | None:
    """Find the row with the names of the columns. Empty rows are left out, but counted."""
    filled = [(number, row) for number, row in enumerate(rows, 1) if any(row)]
    start = next((n for n, (_, row) in enumerate(filled) if _is_head(row)), None)
    if start is None or start + 1 == len(filled):
        return None
    head = filled[start][1]
    body = filled[start + 1 :]
    width = max(len(row) for _, row in [filled[start], *body])
    table = Table(
        name, [], [row + [""] * (width - len(row)) for _, row in body], [n for n, _ in body]
    )
    for place in range(width):
        title = head[place] if place < len(head) else ""
        cells = [row[place] for row in table.rows if row[place]]
        if not title and cells:
            table.remarks.append(f"column {place + 1} has no name")
        table.columns.append(title or f"Column {place + 1}")
        if title and (wrong := _is_mislabelled(title, cells)):
            table.remarks.append(f"column “{title}” holds {wrong}")
    empty = body[-1][0] - filled[start][0] - len(body)
    if empty:
        table.remarks.append(f"{empty} empty {'row' if empty == 1 else 'rows'} left out")
    return table


def _is_head(row: list[str]) -> bool:
    cells = [cell for cell in row if cell]
    words = [cell for cell in cells if as_number(cell) is None and not as_day(cell)]
    return len(cells) >= 2 and len(words) >= len(cells) * 0.7


def _is_mislabelled(title: str, cells: list[str]) -> str:
    """Compare the name of a column with what is in it. Return what is in it, if that differs."""
    if len(cells) < 3:
        return ""
    numbers = sum(as_number(cell) is not None for cell in cells) / len(cells)
    days = sum(as_day(cell) for cell in cells) / len(cells)
    words = 1 - numbers - days
    found = {"numbers": numbers, "dates": days, "words": words}
    is_most = max(found, key=lambda kind: found[kind])
    if found[is_most] < 0.8:
        return ""
    name = title.lower()
    if re.search(r"\b(dates?|day|deadline|birthday)\b", name):
        return "" if is_most == "dates" else is_most
    if re.search(r"\b(amount|price|cost|budget|hours|quantity|sum|salary)\b", name):
        return "" if is_most == "numbers" else is_most
    if re.search(r"\b(name|person|owner|city|project|status|notes?|comment)\b", name):
        return "" if is_most == "words" else is_most
    return ""


def as_number(text: str) -> Decimal | None:
    """Read a number as people write it, such as ₹48,000 or 12.5% or (300)."""
    found = re.fullmatch(
        r"(\()?\s*([-+−])?\s*(?:[$€£₹]|Rs\.?|USD|EUR|INR|GBP)?\s*([-−])?(\d[\d.,' ]*)\s*"
        r"(?:[$€£₹%]|USD|EUR|INR|GBP)?\s*(\))?",
        text.strip(),
        re.IGNORECASE,
    )
    if not found:
        return None
    digits = re.sub(r"[' \u00a0]", "", found[4]).rstrip(".,")
    if "," in digits and digits.rfind(",") > digits.rfind(".") and "." in digits:
        digits = digits.replace(".", "").replace(",", ".")  # 1.234,50 as in German.
    elif re.fullmatch(r"\d+,\d{1,2}", digits):
        digits = digits.replace(",", ".")
    digits = digits.replace(",", "")
    try:
        number = Decimal(digits)
    except InvalidOperation:  # Such as 1.2.3, which is a version and not a number.
        return None
    is_negative = bool(found[1] and found[5]) or "−" in text or "-" in text
    return -number if is_negative else number


def as_day(text: str) -> bool:
    """Whether a cell holds a date."""
    text = text.strip()
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}([ T]\d{1,2}:\d{2}(:\d{2})?)?", text):
        return True
    if re.fullmatch(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}", text):
        return True
    months = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
    return bool(
        re.fullmatch(rf"(\d{{1,2}} )?({months})[a-z]*\.? ?\d{{0,4}}(, \d{{4}})?", text, re.I)
    )


def is_total(row: list[str]) -> bool:
    """A line with a sum must not be added up together with the lines that it sums."""
    words = next((cell for cell in row if cell), "").lower()
    return bool(re.match(r"(grand |sub-?|overall )?(total|sum)\b", words))
