"""Read selectable-text PDFs with recognizable, spatially aligned ledger columns."""

import json
import logging
import re
import subprocess
import sys
from bisect import bisect_left, bisect_right
from dataclasses import asdict
from io import BytesIO

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfminer.pdftypes import resolve1
from pdfplumber.utils.clustering import cluster_objects
from pdfplumber.utils.exceptions import PdfminerException

from app.const import MAX_FILE_SIZE_BYTES, PROJECT_DIR
from app.statements.parser import ParseResult
from app.statements.statement_rows import (
    CLOSING_LABELS,
    OPENING_LABELS,
    SUMMARY,
    SourceRow,
    ambiguous_mapping,
    columns,
    header,
    is_header,
    money,
    normalize_rows,
    records_frame,
    statement_date,
)

MAX_PAGES = 200
MAX_CHARACTERS = 500_000
MAX_LINES = 50_000
MAX_COLUMNS = 128
MAX_EXTRACTION_SECONDS = 25

# Reader diagnostics can contain extracted text, metadata and PDF objects.
logging.getLogger("pdfminer").setLevel(logging.CRITICAL + 1)
logging.getLogger("pdfplumber").setLevel(logging.CRITICAL + 1)

PAGE_NOTE = re.compile(
    r"(?:page\s+\d+(?:\s+(?:of|/)\s*\d+)?|"
    r"(?:account |bank )?statement(?: of account)?|"
    r"(?:this is a |computer generated |system generated )"
    r"(?:computer.generated |system.generated )?(?:statement|document).*|"
    r"(?:generated on|printed on)\b.*)",
    re.I,
)


class PDFReadError(ValueError):
    """An actionable PDF error safe to display to the user."""


class PDFPasswordRequired(PDFReadError):
    """The PDF requires a password or the submitted password is incorrect."""


def _segments(words: list[dict]) -> list[list[dict]]:
    groups: list[list[dict]] = []
    for word in words:
        if not groups or word["x0"] - groups[-1][-1]["x1"] > 8:
            groups.append([])
        groups[-1].append(word)
    return groups


def _text(words: list[dict]) -> str:
    return " ".join(word["text"] for word in words)


def _values(words: list[dict], boundaries: list[float]) -> list[str]:
    cells: list[list[dict]] = [[] for _ in range(len(boundaries) + 1)]
    for word in words:
        index = bisect_right(boundaries, (word["x0"] + word["x1"]) / 2)
        cells[index].append(word)
    return [_text(cell) for cell in cells]


def _compatible(first: list[str], second: list[str]) -> bool:
    # Manual mappings are positional. Accept aliases but never reuse an
    # assignment across reordered, missing or competing columns.
    return (
        len(first) == len(second)
        and columns(first) == columns(second)
        and not ambiguous_mapping(SourceRow(0, second), columns(second))
    )


def _split_heading(groups: list[list[dict]], following: list[dict]) -> list[str] | None:
    """Join a second heading line only when each fragment extends one alias."""
    if not 0 < following[0]["top"] - groups[0][0]["top"] <= 18:
        return None
    names = [_text(group) for group in groups]
    used: set[int] = set()
    for part in _segments(sorted(following, key=lambda word: word["x0"])):
        matches = [
            i
            for i, group in enumerate(groups)
            if group[0]["x0"] <= part[-1]["x1"] + 2
            and part[0]["x0"] <= group[-1]["x1"] + 2
        ]
        if len(matches) != 1 or matches[0] in used:
            return None
        index = matches[0]
        names[index] += " " + _text(part)
        used.add(index)
    found = columns(names)
    if not is_header(found) or any(not columns([names[i]]) for i in used):
        return None
    if ambiguous_mapping(SourceRow(0, names), found):
        raise PDFReadError(
            "Ambiguous split PDF headings. Choose a CSV or Excel export."
        )
    return names


def _grid_geometry(cells: list) -> tuple[float, ...]:
    """Use the actual vertical borders of a fully divided table row."""
    if not cells or any(cell is None for cell in cells):
        return ()
    return tuple(cell[0] for cell in cells) + (cells[-1][2],)


def _same_grid(first: tuple[float, ...], second: tuple[float, ...]) -> bool:
    return bool(
        first
        and len(first) == len(second)
        and all(abs(left - right) <= 3 for left, right in zip(first, second))
    )


# In this ruled SBI export only Balance is selectable in the header. The
# other headings are vector outlines. Require the bank, border proportions,
# two date columns and an independent count/amount summary before accepting.
_SBI_FIELDS = [
    "Value Date",
    "Post Date",
    "Details",
    "Cheque No",
    "Debit",
    "Credit",
    "Balance",
]


def _sbi_grid(table, values: list[list[str]]) -> bool:
    if not values or values[0] != [""] * 6 + ["Balance"]:
        return False
    edges = _grid_geometry(table.rows[0].cells)
    if not edges:
        return False
    relative = tuple((x - edges[0]) * 555 / (edges[-1] - edges[0]) for x in edges)
    return _same_grid(relative, (0, 55, 110, 260, 310, 390, 470, 555))


def _summary_table(tables: list):
    matches = []
    for table in tables:
        if len(table.columns) != 6 or len(table.rows) != 3:
            continue
        title, labels, _ = table.extract()
        if not header(title[0]).startswith("statement summary"):
            continue
        if [header(re.sub(r"\(\s*\)", "", label or "")) for label in labels] == [
            "brought forward",
            "dr count",
            "cr count",
            "total debits",
            "total credits",
            "closing balance",
        ]:
            matches.append(table)
    if len(matches) != 1:
        raise PDFReadError(
            "Cannot identify one PDF ledger summary. Choose a complete CSV or Excel export."
        )
    return matches[0]


def _append_verified_summary(
    table, rows: list[SourceRow], lines: list, number: int, page_number: int
) -> None:
    """Check printed counts and sums independently before trusting outlined headings."""
    totals = table.extract()[-1]
    ledger = [row.values for row in rows if row.values != _SBI_FIELDS]
    error = (
        "Cannot verify PDF transaction dates or summary. Choose a CSV or Excel export."
    )
    if not ledger or any(
        len(row) != 7
        or statement_date(row[0]) is None
        or statement_date(row[1]) is None
        for row in ledger
    ):
        raise PDFReadError(error)
    for i in (0, 1):
        amounts = [money(row[4 + i])[0] for row in ledger]
        if (
            str(sum(value is not None for value in amounts)) != totals[1 + i]
            or sum(value or 0 for value in amounts) != money(totals[3 + i])[0]
        ):
            raise PDFReadError(error)
    if any(money(totals[i])[0] is None for i in (0, 5)):
        raise PDFReadError(error)
    # Retain both anchors for the shared running-balance reconciliation.
    labels = ["Brought forward", "", "", "", "", "Closing balance"]
    centers = _line_centers(lines)
    for line, cells in zip(table.rows[1:], [labels, totals]):
        index = bisect_left(centers, line.bbox[1])
        rows.append(
            SourceRow(
                number + index + 1,
                cells,
                location=f"PDF page {page_number}, line {index + 1}",
            )
        )


def _line_centers(lines: list) -> list[float]:
    # Match pdfplumber cell assignment even when glyphs straddle the top border.
    return [min((word["top"] + word["bottom"]) / 2 for word in line) for line in lines]


def _find_ledger_grid(
    page, headings: list[str], geometry: tuple[float, ...], tables: list, outlined: bool
):
    """Select a ruled ledger by its header or previously established borders."""
    matches = []
    for table in tables:
        values = [
            [" ".join(cell.split()) if cell else "" for cell in row]
            for row in table.extract(x_tolerance=2, y_tolerance=3)
        ]
        inferred = _sbi_grid(table, values) and (
            outlined
            or (
                not headings and "state bank of india" in page.extract_text().casefold()
            )
        )
        if inferred:
            values[0] = _SBI_FIELDS.copy()
        recognized = next(
            (index for index, row in enumerate(values) if is_header(columns(row))),
            None,
        )
        if recognized is not None:
            new_headings = values[recognized]
            new_geometry = _grid_geometry(table.rows[recognized].cells)
            if headings and (
                outlined != inferred or not _compatible(headings, new_headings)
            ):
                raise PDFReadError(
                    f"Transaction columns change on PDF page {page.page_number}. Choose another bank export."
                )
            if not new_geometry or len(new_geometry) > MAX_COLUMNS + 1:
                raise PDFReadError(
                    f"Cannot determine the transaction table borders on PDF page {page.page_number}."
                )
            matches.append((table, values, new_headings, new_geometry, inferred))
        elif (
            geometry
            and not outlined
            and any(
                _same_grid(geometry, _grid_geometry(row.cells)) for row in table.rows
            )
        ):
            matches.append((table, values, headings, geometry, False))
    if len(matches) > 1:
        raise PDFReadError(
            f"Multiple transaction tables on PDF page {page.page_number} require separate exports."
        )
    if not matches and geometry:
        raise PDFReadError(
            f"Cannot locate the continuation transaction table on PDF page {page.page_number}. Choose another bank export."
        )
    return matches[0] if matches else None


def _grid_source_rows(
    page_number: int, lines: list, number: int, grid, summary_box=None
) -> list[SourceRow]:
    """Convert complete table cells into rows, preserving physical line ranges."""
    table, values, headings, geometry, outlined = grid
    mapping = columns(headings)
    tops = _line_centers(lines)
    start = bisect_left(tops, table.bbox[1])
    stop = bisect_left(tops, table.bbox[3])
    rows: list[SourceRow] = []

    def position(index: int) -> str:
        return f"PDF page {page_number}, line {index + 1}"

    # Notes outside a ruled ledger are not part of its transaction rows.
    # Refuse to silently discard any dated or transaction-shaped text outside it.
    for index in [*range(start), *range(stop, len(lines))]:
        line = sorted(lines[index], key=lambda word: word["x0"])
        if summary_box and summary_box[1] <= tops[index] < summary_box[3]:
            continue
        segments = [_text(group) for group in _segments(line)]
        cells = _values(line, list(geometry[1:-1]))
        has_amount = any(
            money(cells[mapping[field]])[0] is not None
            for field in ("debit", "credit", "amount")
            if field in mapping
        )
        if (
            statement_date(cells[mapping["date"]]) is not None
            or (has_amount and not PAGE_NOTE.fullmatch(_text(line).strip()))
            or (statement_date(line[0]["text"]) is not None and len(line) >= 3)
        ):
            raise PDFReadError(
                f"Possible transaction outside the ruled table on {position(index)}. Choose another bank export."
            )
        if not outlined and not PAGE_NOTE.fullmatch(_text(line).strip()):
            rows.append(
                SourceRow(
                    number + index + 1,
                    segments if index < start else [_text(line)],
                    location=position(index),
                )
            )
    for table_row, row in zip(table.rows, values):
        if not any(row):
            continue
        first = bisect_left(tops, table_row.bbox[1])
        last = bisect_left(tops, table_row.bbox[3]) - 1
        if first > last:
            raise PDFReadError(
                f"Cannot locate a table row on PDF page {page_number}. Choose another bank export."
            )
        labels = (header(row[mapping["date"]]), header(row[mapping["description"]]))
        summary = statement_date(row[mapping["date"]]) is None and any(
            label in OPENING_LABELS
            or label in CLOSING_LABELS
            or SUMMARY.fullmatch(label)
            for label in labels
        )
        # Banks often merge unused cells in opening, total and closing rows.
        # The shared normalizer can reconcile their labeled amounts.
        malformed = not summary and not _same_grid(
            geometry, _grid_geometry(table_row.cells)
        )
        rows.append(
            SourceRow(
                number + first + 1,
                row,
                end=number + last + 1 if last > first else None,
                malformed=malformed,
                possible_transactions=malformed or not summary,
                location=position(first),
                end_location=position(last) if last > first else "",
            )
        )
    return sorted(rows, key=lambda row: row.number)


def _read_pages(document) -> list[SourceRow]:
    page_tree = resolve1(document.doc.catalog.get("Pages"))
    expected_pages = (
        resolve1(page_tree.get("Count")) if isinstance(page_tree, dict) else None
    )
    if not isinstance(expected_pages, int) or not 1 <= expected_pages <= MAX_PAGES:
        raise PDFReadError(f"PDF must contain between 1 and {MAX_PAGES} pages.")
    if len(document.pages) != expected_pages:
        raise PDFReadError(
            "PDF page count is inconsistent. Choose an undamaged statement."
        )
    rows: list[SourceRow] = []
    headings: list[str] = []
    mapping: dict[str, int] = {}
    boundaries: list[float] = []
    grid_geometry: tuple[float, ...] = ()
    number = character_count = 0
    previous: SourceRow | None = None
    date_anchor: float | None = None
    outlined = False
    header_width = 0.0
    previous_top = 0.0
    previous_page = 0
    for page in document.pages:
        page_number = page.page_number
        try:
            character_count += len(page.chars)
            if character_count > MAX_CHARACTERS:
                raise PDFReadError("PDF exceeds the selectable-text size limit.")
            words = page.extract_words(x_tolerance=2, y_tolerance=3)
            # A scan may have a small selectable overlay, e.g. a page number.
            if not words or any(
                image["width"] * image["height"] > page.width * page.height * 0.45
                for image in page.images
            ):
                raise PDFReadError(
                    f"PDF page {page_number} may be scanned or have no usable text layer. "
                    "Choose a selectable-text PDF, CSV or Excel export from your bank."
                )
            lines = cluster_objects(words, "top", 3)
            if number + len(lines) > MAX_LINES:
                raise PDFReadError("PDF exceeds the physical line limit.")
            tables = page.find_tables()
            grid = _find_ledger_grid(page, headings, grid_geometry, tables, outlined)
            if grid is not None:
                _, _, new_headings, grid_geometry, outlined = grid
                if outlined and not headings:
                    rows.clear()  # Discard cover metadata, including personal details.
                headings = new_headings
                summary = (
                    _summary_table(tables)
                    if outlined and page_number == expected_pages
                    else None
                )
                rows.extend(
                    _grid_source_rows(
                        page_number,
                        lines,
                        number,
                        grid,
                        summary.bbox if summary else None,
                    )
                )
                if summary:
                    _append_verified_summary(summary, rows, lines, number, page_number)
                mapping = columns(headings)
                number += len(lines)
                previous = None
                continue
            skip = 0
            page_header = False
            for line_number, line in enumerate(lines, 1):
                number += 1
                if skip == line_number:
                    continue
                line = sorted(line, key=lambda word: word["x0"])
                top = line[0]["top"]
                groups = _segments(line)
                segments = [_text(group) for group in groups]
                if len(segments) > MAX_COLUMNS:
                    raise PDFReadError("PDF exceeds the column limit.")
                location = f"PDF page {page_number}, line {line_number}"
                if line_number < len(lines) and len(groups) >= 3:
                    combined = _split_heading(groups, lines[line_number])
                    if combined:
                        segments = combined
                        skip = line_number + 1
                detected = columns(segments)
                if is_header(detected):
                    page_header = True
                    header_width = page.width
                    date_anchor = None
                    if headings and not _compatible(headings, segments):
                        raise PDFReadError(
                            f"Transaction columns change on PDF page {page_number}. "
                            "Choose a CSV or Excel export or separate the layouts."
                        )
                    headings, mapping = segments, detected
                    boundaries = [
                        (left[-1]["x1"] + right[0]["x0"]) / 2
                        for left, right in zip(groups, groups[1:])
                    ]
                    rows.append(SourceRow(number, segments, location=location))
                    continue
                if PAGE_NOTE.fullmatch(_text(line).strip()):
                    continue
                if not headings:
                    if (
                        any(statement_date(part) is not None for part in segments)
                        or statement_date(line[0]["text"]) is not None
                    ) and len(line) >= 3:
                        raise PDFReadError(
                            f"Possible transaction before a recognized header on PDF page {page_number}. "
                            "Choose a CSV or Excel export."
                        )
                    rows.append(SourceRow(number, segments, location=location))
                    continue
                if not page_header and abs(page.width - header_width) > 3:
                    raise PDFReadError(
                        f"Incompatible continuation on PDF page {page_number}. Choose another export."
                    )
                values = _values(line, boundaries)
                posted = statement_date(values[mapping["date"]])
                if (
                    not page_header
                    and posted is None
                    and any(statement_date(part) is not None for part in segments)
                ):
                    raise PDFReadError(
                        f"Misaligned continuation on PDF page {page_number}. Choose another export."
                    )
                if posted is not None:
                    date_left = next(
                        word["x0"]
                        for word in line
                        if bisect_right(boundaries, (word["x0"] + word["x1"]) / 2)
                        == mapping["date"]
                    )
                    if not page_header and (
                        date_anchor is None or abs(date_left - date_anchor) > 6
                    ):
                        raise PDFReadError(
                            f"Misaligned continuation on PDF page {page_number}. Choose another export."
                        )
                    date_anchor = date_left
                labels = {header(part) for part in segments + values}
                if labels & (OPENING_LABELS | CLOSING_LABELS) or any(
                    SUMMARY.fullmatch(label) for label in labels
                ):
                    # Keep recognized balance/summary rows for shared reconciliation.
                    rows.append(SourceRow(number, values, location=location))
                    previous = None
                    continue
                populated = {i for i, value in enumerate(values) if value}
                description_index = mapping["description"]
                if (
                    populated == {description_index}
                    and previous is not None
                    and money(values[description_index])[0] is None
                    and statement_date(values[description_index]) is None
                    and (page_number != previous_page or top - previous_top <= 22)
                ):
                    previous.values[description_index] += (
                        " " + values[description_index]
                    )
                    previous.end = number
                    previous.end_location = location
                    previous_top, previous_page = top, page_number
                    continue
                # Retain even single-cell or undated ledger lines for explicit review.
                # A recognized dated row can be normalized without structural guesses.
                malformed = not values[mapping["date"]]
                row = SourceRow(
                    number,
                    values,
                    malformed=malformed,
                    possible_transactions=malformed,
                    location=location,
                )
                rows.append(row)
                previous = (
                    row if statement_date(values[mapping["date"]]) is not None else None
                )
                previous_top, previous_page = top, page_number
        finally:
            page.close()
    if not headings:
        raise PDFReadError(
            "No recognizable transaction table was found in the PDF. "
            "Choose a selectable-text bank statement, CSV or Excel export."
        )
    return rows


def _extract_pdf_rows(content: bytes, password: str | None = None) -> list[SourceRow]:
    try:
        with pdfplumber.open(BytesIO(content), password=password) as document:
            return _read_pages(document)
    except PdfminerException as exc:
        if exc.args and isinstance(exc.args[0], PDFPasswordIncorrect):
            raise PDFPasswordRequired(
                "Incorrect PDF password. Try again."
                if password
                else "This PDF is locked. Enter its password."
            ) from None
        raise PDFReadError(
            "Cannot read PDF. It may be damaged or unsupported."
        ) from None
    except PDFPasswordIncorrect:
        raise PDFPasswordRequired(
            "Incorrect PDF password. Try again."
            if password
            else "This PDF is locked. Enter its password."
        ) from None
    except PDFReadError:
        raise
    except Exception:
        raise PDFReadError(
            "Cannot read PDF. It may be damaged or unsupported."
        ) from None


def read_pdf_rows(content: bytes, password: str | None = None) -> list[SourceRow]:
    """Bound extraction time even when a malformed compressed stream stalls the reader."""
    if not content.startswith(b"%PDF-"):
        raise PDFReadError("File contents do not match .pdf; choose the original PDF.")
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise PDFReadError("PDF exceeds the file size limit.")
    if not content.rstrip().endswith(b"%%EOF"):
        raise PDFReadError("Cannot read PDF. It may be damaged or incomplete.")
    if password is not None and len(password) > 256:
        raise PDFReadError("Enter a PDF password of up to 256 characters.")
    # The worker receives data over pipes. Passwords are never command arguments,
    # environment variables, temporary files, or part of its returned rows.
    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW
    try:
        result = subprocess.run(
            [sys.executable, "--pdf-worker"]
            if getattr(sys, "frozen", False)
            else [sys.executable, "-m", "app.statements.pdf_importer"],
            input=json.dumps(password).encode("ascii") + b"\n" + content,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=PROJECT_DIR,
            timeout=MAX_EXTRACTION_SECONDS,
            creationflags=creationflags,
            check=True,
        )
        response = json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        raise PDFReadError(
            "PDF extraction exceeded the time limit. Choose a smaller PDF, CSV or Excel export."
        ) from None
    except OSError, subprocess.SubprocessError, ValueError:
        raise PDFReadError(
            "Cannot read PDF. It may be damaged or unsupported."
        ) from None
    if response.get("locked"):
        raise PDFPasswordRequired(response["error"])
    if response.get("error"):
        raise PDFReadError(response["error"])
    return [SourceRow(**row) for row in response["rows"]]


def _worker() -> None:
    password = json.loads(sys.stdin.buffer.readline(8192))
    content = sys.stdin.buffer.read(MAX_FILE_SIZE_BYTES + 1)
    response: dict[str, object]
    try:
        rows = _extract_pdf_rows(content, password)
        response = {"rows": [asdict(row) for row in rows]}
    except PDFPasswordRequired as exc:
        response = {"locked": True, "error": str(exc)}
    except PDFReadError as exc:
        response = {"error": str(exc)}
    sys.stdout.write(json.dumps(response))


def parse_pdf_content(filename: str, content: bytes) -> ParseResult:
    parsed = normalize_rows(read_pdf_rows(content))
    df = records_frame(parsed.records)
    return ParseResult(
        df,
        filename,
        len(df),
        (df["date"].min().date(), df["date"].max().date()),
        parsed.warnings,
        parsed.detected_columns,
        candidate_count=parsed.candidate_count,
        issues=parsed.issues,
        review_required=parsed.review_required,
        reconciliation=parsed.reconciliation,
        footer=parsed.footer,
    )


if __name__ == "__main__":
    _worker()
