"""Read native Excel statements using generic, locally detected transaction layouts."""

import re
from datetime import date, datetime
from math import isfinite
from pathlib import Path
from zipfile import ZipFile

import openpyxl
import pandas as pd
import xlrd

from app import const
from app.parser import ParseResult, _parse_amount, parse_csv

SUPPORTED_EXTENSIONS = {".csv", ".xlsx", ".xls"}
OLE_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
ZIP_SIGNATURE = b"PK\x03\x04"
MAX_WORKBOOK_BYTES = 100 * 1024 * 1024  # expanded ZIP content
MAX_SHEETS = 50
MAX_ROWS = 100_000
MAX_COLUMNS = 128
MAX_CELLS = 2_000_000


class WorkbookError(ValueError):
    """An actionable workbook error safe to return to the upload UI."""


HEADERS = {
    "date": const.EXCEL_DATE_ALIASES,
    "description": const.EXCEL_DESCRIPTION_ALIASES,
    "debit": const.EXCEL_DEBIT_ALIASES,
    "credit": const.EXCEL_CREDIT_ALIASES,
    "balance": const.EXCEL_BALANCE_ALIASES,
    "amount": const.AMOUNT_ALIASES,
    "direction": const.DIRECTION_ALIASES,
}
SUMMARY = re.compile(
    r"^(?:(?:opening|closing|previous|beginning|ending) balance|"
    r"balance (?:brought|carried) forward|(?:grand |sub )?total(?:s)?|"
    r"statement summary|transaction summary|brought forward|carried forward)\s*[:.]?$",
    re.I,
)


def _header(value: object) -> str:
    text = str(value or "").strip().casefold()
    text = re.sub(r"\(\s*(?:inr|rs\.?|₹|dr|cr)\s*\)", "", text)
    return re.sub(r"\s+", " ", text).strip(" .:")


def _columns(row: list) -> dict[str, int]:
    names = [_header(value) for value in row]
    found = {}
    for field, aliases in HEADERS.items():
        for alias in aliases:
            if _header(alias) in names:
                found[field] = names.index(_header(alias))
                break
    return found


def _is_header(columns: dict[str, int]) -> bool:
    return (
        "date" in columns
        and "description" in columns
        and bool(columns.keys() & {"debit", "credit", "amount"})
    )


def _money(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        value = re.sub(r"^\s*(?:INR|Rs\.?)\s*", "", value, flags=re.I)
        marker = re.search(r"\s*\(?(Dr|Cr)\)?\s*$", value, re.I)
        if marker:
            amount = _parse_amount(value[: marker.start()])
            if amount is not None and isfinite(amount):
                return round(abs(amount) * (-1 if marker[1].lower() == "dr" else 1), 2)
            return None
    amount = _parse_amount(value)
    return round(amount, 2) if amount is not None and isfinite(amount) else None


def _date(value: object) -> pd.Timestamp | None:
    if isinstance(value, (date, datetime)):
        return pd.Timestamp(value).normalize()
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    # Explicit year-first or Indian day-first dates avoid interpreting incomplete
    # strings (such as headings containing only a year) as transactions.
    for fmt in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d.%m.%Y",
        "%d-%b-%Y",
        "%d %b %Y",
        "%d %B %Y",
        "%d-%b-%y",
        "%d/%m/%y",
        "%d-%m-%y",
    ):
        try:
            return pd.Timestamp(datetime.strptime(value, fmt))
        except ValueError:
            continue
    return None


def _blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and value.strip() in {"", "-", "—"})


def _read_workbook(path: Path):
    """Yield rows one sheet at a time, keeping physical row and column positions."""
    if path.suffix.lower() == ".xlsx":
        with ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > 2000 or sum(info.file_size for info in entries) > MAX_WORKBOOK_BYTES:
                raise WorkbookError("Workbook exceeds the expanded Excel size limit.")
            if (
                "xl/workbook.xml" not in archive.namelist()
                or "xl/vbaProject.bin" in archive.namelist()
            ):
                raise WorkbookError("Choose a standard .xlsx workbook without macros.")
        book = openpyxl.load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            if len(book.worksheets) > MAX_SHEETS:
                raise WorkbookError("Workbook has too many sheets.")
            for xlsx_sheet in book.worksheets:
                if (xlsx_sheet.max_row or 0) > MAX_ROWS or (
                    xlsx_sheet.max_column or 0
                ) > MAX_COLUMNS:
                    raise WorkbookError("Workbook sheet exceeds the row or column limit.")
                # Ignore unreliable stored dimensions, but keep an iteration bound.
                xlsx_sheet.reset_dimensions()
                yield xlsx_sheet.title, (
                    list(row) for row in xlsx_sheet.iter_rows(values_only=True)
                )
        finally:
            book.close()
    else:
        book = xlrd.open_workbook(str(path), on_demand=True, ragged_rows=True)
        try:
            if book.nsheets > MAX_SHEETS:
                raise WorkbookError("Workbook has too many sheets.")
            for index in range(book.nsheets):
                xls_sheet: xlrd.sheet.Sheet = book.sheet_by_index(index)
                if xls_sheet.nrows > MAX_ROWS or xls_sheet.ncols > MAX_COLUMNS:
                    raise WorkbookError("Workbook sheet exceeds the row or column limit.")

                def rows():
                    for row_index in range(xls_sheet.nrows):
                        yield [
                            (
                                xlrd.xldate_as_datetime(float(cell.value), book.datemode)
                                if cell.ctype == xlrd.XL_CELL_DATE
                                else (
                                    None
                                    if cell.ctype
                                    in {xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR}
                                    else cell.value
                                )
                            )
                            for cell in xls_sheet.row(row_index)
                        ]

                yield xls_sheet.name, rows()
                book.unload_sheet(index)
        finally:
            book.release_resources()


def _balance_matches(records: list[dict], reverse: bool, sign: int) -> tuple[int, int]:
    """Compare posted movements in the original statement order, to the paise."""
    ordered = records[::-1] if reverse else records
    matches = checked = 0
    for previous, current in zip(ordered, ordered[1:]):
        if previous["balance"] is None or current["balance"] is None:
            continue
        checked += 1
        if round(current["balance"] - previous["balance"] - sign * current["amount"], 2) == 0:
            matches += 1
    return matches, checked


def _parse_sheet(rows: list[list], name: str) -> tuple[list[dict], dict, list[str]]:
    status: dict = {
        "name": name,
        "status": "no transaction header",
        "transaction_count": 0,
        "detected_columns": {},
        "selected": False,
    }
    warnings: list[str] = []
    records: list[dict] = []
    columns: dict[str, int] = {}
    after_summary_header = False
    for row_number, row in enumerate(rows, 1):
        if not columns:
            candidate = _columns(row)
            if _is_header(candidate):
                columns = candidate
                status["header_row"] = row_number
                status["detected_columns"] = {
                    field: str(row[index]) for field, index in columns.items()
                }
                status["status"] = "no valid transactions"
            continue
        if not any(not _blank(value) for value in row) or _is_header(_columns(row)):
            continue

        def value(field: str):
            index = columns.get(field, len(row))
            return row[index] if index < len(row) else None

        description = " ".join(str(value("description") or "").split())
        raw_date = value("date")
        txn_date = _date(raw_date)
        # A statement's aggregate debit/credit counts are followed by a totals row.
        labels = {_header(cell) for cell in row}
        if {"dr count", "cr count"} <= labels or {"debit count", "credit count"} <= labels:
            after_summary_header = True
            continue
        if after_summary_header:
            after_summary_header = False
            if txn_date is None:
                continue
        if SUMMARY.fullmatch(description) or SUMMARY.fullmatch(str(raw_date or "").strip()):
            continue
        amount_fields = [field for field in ("debit", "credit", "amount") if field in columns]
        if (
            txn_date is None
            and not description
            and all(_blank(value(field)) for field in amount_fields)
        ):
            continue  # single-cell headings and explanatory notes
        if _blank(raw_date) and all(_blank(value(field)) for field in amount_fields):
            continue  # sheet notes rather than transaction candidates
        amounts = {field: _money(value(field)) for field in amount_fields}
        issue = None
        if txn_date is None or not description:
            issue = "missing or uncertain date or description"
        elif any(amounts[field] is None and not _blank(value(field)) for field in amount_fields):
            issue = "invalid amount"
        elif "debit" in columns or "credit" in columns:
            debit, credit = abs(amounts.get("debit") or 0), abs(amounts.get("credit") or 0)
            amount = credit - debit
            if (debit and credit) or not amount:
                issue = "missing amount or conflicting debit and credit amounts"
        else:
            amount = amounts.get("amount") or 0
            if "direction" in columns:
                direction = _header(value("direction"))
                if direction in {"debit", "dr", "d", "withdrawal"}:
                    amount = -abs(amount)
                elif direction in {"credit", "cr", "c", "deposit"}:
                    if amount < 0:
                        issue = "conflicting amount sign and credit indicator"
                    amount = abs(amount)
                else:
                    issue = "unknown debit or credit indicator"
            if not amount:
                issue = "missing or zero transaction amount"
        if issue:
            warnings.append(f"Sheet {name}, row {row_number}: {issue}; excluded from totals.")
            continue
        records.append(
            {
                "date": txn_date,
                "description": description,
                "amount": amount,
                "balance": _money(value("balance")),
                "source_sheet": name,
                "source_row": row_number,
            }
        )

    if records:
        dates = [record["date"] for record in records]
        reverse = dates[0] > dates[-1]
        standard = _balance_matches(records, reverse, 1)
        opposite = _balance_matches(records, reverse, -1)
        if (
            "debit" in columns
            and "credit" in columns
            and opposite[0] > standard[0]
            and opposite[0] == opposite[1]
        ):
            for record in records:
                record["amount"] *= -1
            warnings.append(
                f"Sheet {name}: debit and credit columns reversed to match running balances."
            )
            standard = opposite
        if standard[1] > standard[0]:
            warnings.append(
                f"Sheet {name}: {standard[1] - standard[0]} running balance changes do not match imported amounts; check date order and debit/credit direction."
            )
        for record in records:
            record["type"] = "credit" if record["amount"] > 0 else "debit"
        status.update(status="transactions", transaction_count=len(records), selected=True)
    return records, status, warnings


def parse_excel(filepath: str, selected_sheets: list[str] | None = None) -> ParseResult:
    path = Path(filepath)
    records: list[dict] = []
    sheets: list[dict] = []
    warnings: list[str] = []
    cells = 0
    try:
        for name, row_iter in _read_workbook(path):
            rows: list[list] = []
            for row in row_iter:
                cells += len(row)
                if len(rows) >= MAX_ROWS or len(row) > MAX_COLUMNS or cells > MAX_CELLS:
                    raise WorkbookError("Workbook exceeds the Excel cell or row limit.")
                rows.append(row)
            sheet_records, status, sheet_warnings = _parse_sheet(rows, name)
            status["warnings"] = sheet_warnings
            if selected_sheets is not None:
                status["selected"] = name in selected_sheets and bool(sheet_records)
            sheets.append(status)
            if status["selected"]:
                records.extend(sheet_records)
                warnings.extend(sheet_warnings)
    except WorkbookError:
        raise
    except Exception:
        raise ValueError(
            "Cannot open workbook. It may be damaged, encrypted or unsupported."
        ) from None
    if selected_sheets is not None and set(selected_sheets) - {
        sheet["name"] for sheet in sheets if sheet["status"] == "transactions"
    }:
        raise ValueError("Sheet selection includes an unknown or non-transaction sheet.")
    if not any(sheet["status"] == "transactions" for sheet in sheets):
        raise ValueError(
            "No transaction sheets with valid dates and amounts were found. Check the workbook headers."
        )
    df = pd.DataFrame(
        records,
        columns=["date", "description", "amount", "type", "balance", "source_sheet", "source_row"],
    )
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date", kind="stable").reset_index(drop=True)
    detected: dict[str, str | None] = next(
        (sheet["detected_columns"] for sheet in sheets if sheet["selected"]), {}
    )
    return ParseResult(
        df,
        path.name,
        len(df),
        (df["date"].min().date(), df["date"].max().date()),
        warnings,
        detected,
        sheets,
    )


def parse_statement(filepath: str, selected_sheets: list[str] | None = None) -> ParseResult:
    """Validate file signatures before dispatching to the local statement reader."""
    path = Path(filepath)
    extension = path.suffix.lower()
    with path.open("rb") as source:
        signature = source.read(8)
    if extension == ".csv":
        if signature.startswith((ZIP_SIGNATURE, OLE_SIGNATURE, b"%PDF")):
            raise ValueError("File contents do not match the .csv extension.")
        return parse_csv(filepath)
    expected = {".xlsx": ZIP_SIGNATURE, ".xls": OLE_SIGNATURE}.get(extension)
    if expected is None:
        raise ValueError("Choose a CSV, XLSX or XLS statement.")
    if not signature.startswith(expected):
        raise ValueError(f"File contents do not match {extension}; choose the original workbook.")
    return parse_excel(filepath, selected_sheets)
