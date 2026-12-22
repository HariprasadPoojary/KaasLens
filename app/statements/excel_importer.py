"""Read native Excel statements using generic, locally detected transaction layouts."""

from pathlib import Path
from io import BytesIO, StringIO
import warnings
from zipfile import ZipFile

import openpyxl
import xlrd

from app.const import MAX_FILE_SIZE_BYTES
from app.statements.parser import ParseResult, parse_csv, parse_csv_content
from app.statements.pdf_importer import parse_pdf_content
from app.statements.statement_rows import SourceRow, normalize_rows, records_frame

SUPPORTED_EXTENSIONS = {".csv", ".xlsx", ".xls", ".pdf"}
OLE_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
ZIP_SIGNATURE = b"PK\x03\x04"
MAX_WORKBOOK_BYTES = 100 * 1024 * 1024  # expanded ZIP content
MAX_SHEETS = 50
MAX_ROWS = 100_000
MAX_COLUMNS = 128
MAX_CELLS = 2_000_000


class WorkbookError(ValueError):
    """An actionable workbook error safe to return to the upload UI."""


def _read_workbook(path: Path | BytesIO, extension: str | None = None):
    """Yield rows one sheet at a time, keeping physical row and column positions."""
    if (extension or (path.suffix.lower() if isinstance(path, Path) else "")) == ".xlsx":
        with ZipFile(path) as archive:
            entries = archive.infolist()
            if (
                len(entries) > 2000
                or sum(info.file_size for info in entries) > MAX_WORKBOOK_BYTES
            ):
                raise WorkbookError("Workbook exceeds the expanded Excel size limit.")
            if (
                "xl/workbook.xml" not in archive.namelist()
                or "xl/vbaProject.bin" in archive.namelist()
            ):
                raise WorkbookError("Choose a standard .xlsx workbook without macros.")
        book = openpyxl.load_workbook(
            path, read_only=True, data_only=True, keep_links=False
        )
        try:
            if len(book.worksheets) > MAX_SHEETS:
                raise WorkbookError("Workbook has too many sheets.")
            for xlsx_sheet in book.worksheets:
                if (xlsx_sheet.max_row or 0) > MAX_ROWS or (
                    xlsx_sheet.max_column or 0
                ) > MAX_COLUMNS:
                    raise WorkbookError(
                        "Workbook sheet exceeds the row or column limit."
                    )
                # Ignore unreliable stored dimensions, but keep an iteration bound.
                xlsx_sheet.reset_dimensions()
                yield (
                    xlsx_sheet.title,
                    (list(row) for row in xlsx_sheet.iter_rows(values_only=True)),
                )
        finally:
            book.close()
    else:
        book = xlrd.open_workbook(
            str(path) if isinstance(path, Path) else None,
            file_contents=path.getvalue() if isinstance(path, BytesIO) else None,
            on_demand=True, ragged_rows=True,
            logfile=StringIO(),
        )
        try:
            if book.nsheets > MAX_SHEETS:
                raise WorkbookError("Workbook has too many sheets.")
            for index in range(book.nsheets):
                xls_sheet: xlrd.sheet.Sheet = book.sheet_by_index(index)
                if xls_sheet.nrows > MAX_ROWS or xls_sheet.ncols > MAX_COLUMNS:
                    raise WorkbookError(
                        "Workbook sheet exceeds the row or column limit."
                    )

                def rows():
                    for row_index in range(xls_sheet.nrows):
                        yield [
                            (
                                xlrd.xldate_as_datetime(
                                    float(cell.value), book.datemode
                                )
                                if cell.ctype == xlrd.XL_CELL_DATE
                                else (
                                    None
                                    if cell.ctype
                                    in {
                                        xlrd.XL_CELL_EMPTY,
                                        xlrd.XL_CELL_BLANK,
                                        xlrd.XL_CELL_ERROR,
                                    }
                                    else cell.value
                                )
                            )
                            for cell in xls_sheet.row(row_index)
                        ]

                yield xls_sheet.name, rows()
                book.unload_sheet(index)
        finally:
            book.release_resources()


def read_excel_rows(path: Path | BytesIO, extension: str | None = None):
    cells = 0
    try:
        with warnings.catch_warnings():
            # Reader diagnostics can contain worksheet names or cell contents.
            warnings.filterwarnings("ignore", module=r"openpyxl(\.|$)")
            for name, row_iter in _read_workbook(path, extension):
                rows = []
                for index, row in enumerate(row_iter, 1):
                    cells += len(row)
                    if index > MAX_ROWS or len(row) > MAX_COLUMNS or cells > MAX_CELLS:
                        raise WorkbookError("Workbook exceeds the Excel cell or row limit.")
                    rows.append(SourceRow(index, row))
                yield name, rows
    except WorkbookError:
        raise
    except Exception:
        raise ValueError(
            "Cannot open workbook. It may be damaged, encrypted or unsupported."
        ) from None


def parse_excel(filepath: str, selected_sheets: list[str] | None = None) -> ParseResult:
    path = Path(filepath)
    return _parse_excel_source(path.name, path, selected_sheets)


def _parse_excel_source(
    filename: str, source: Path | BytesIO, selected_sheets: list[str] | None = None
) -> ParseResult:
    records: list[dict] = []
    sheets: list[dict] = []
    warnings: list[str] = []
    issues: list[dict] = []
    candidate_count = 0
    review_required = False
    try:
        for name, rows in read_excel_rows(source, Path(filename).suffix.lower()):
            parsed = normalize_rows(rows, name)
            has_transactions = bool(parsed.candidate_count) or parsed.review_required
            status = {
                "name": name,
                "status": "transactions"
                if has_transactions
                else "no transaction header"
                if parsed.header_row is None
                else "no valid transactions",
                "transaction_count": len(parsed.records),
                "candidate_count": parsed.candidate_count,
                "detected_columns": parsed.detected_columns,
                "header_row": parsed.header_row,
                "selected": has_transactions
                and (selected_sheets is None or name in selected_sheets),
                "warnings": parsed.warnings,
                "issues": parsed.issues,
                "review_required": parsed.review_required,
                "reconciliation": parsed.reconciliation,
                "footer": parsed.footer,
            }
            sheets.append(status)
            if status["selected"]:
                records.extend(parsed.records)
                warnings.extend(parsed.warnings)
                issues.extend(parsed.issues)
                candidate_count += parsed.candidate_count
                review_required |= parsed.review_required
    except WorkbookError:
        raise
    except Exception:
        raise ValueError(
            "Cannot open workbook. It may be damaged, encrypted or unsupported."
        ) from None
    if selected_sheets is not None and set(selected_sheets) - {
        sheet["name"] for sheet in sheets if sheet["status"] == "transactions"
    }:
        raise ValueError(
            "Sheet selection includes an unknown or non-transaction sheet."
        )
    if not any(sheet["status"] == "transactions" for sheet in sheets):
        if not any(sheet["header_row"] is not None for sheet in sheets):
            raise ValueError(
                "No transaction header was found. Check the workbook headers."
            )
        for sheet in sheets:
            warnings.extend(sheet["warnings"])
            issues.extend(sheet["issues"])
            candidate_count += sheet["candidate_count"]
    df = records_frame(records, workbook=True)
    detected: dict[str, str | None] = next(
        (sheet["detected_columns"] for sheet in sheets if sheet["selected"]), {}
    )
    return ParseResult(
        df,
        filename,
        len(df),
        (df["date"].min().date(), df["date"].max().date()),
        warnings,
        detected,
        sheets,
        candidate_count=candidate_count,
        issues=issues,
        review_required=review_required,
    )


def parse_statement(
    filepath: str, selected_sheets: list[str] | None = None
) -> ParseResult:
    """Validate file signatures before dispatching to the local statement reader."""
    path = Path(filepath)
    with path.open("rb") as source:
        extension = _validate_signature(path.name, source.read(8))
    if extension == ".csv":
        return parse_csv(filepath)
    if extension == ".pdf":
        if path.stat().st_size > MAX_FILE_SIZE_BYTES:
            raise ValueError("PDF exceeds the file size limit.")
        if selected_sheets is not None:
            raise ValueError("PDF statements do not have selectable worksheets.")
        return parse_pdf_content(path.name, path.read_bytes())
    return parse_excel(filepath, selected_sheets)


def parse_statement_content(
    name: str, content: bytes, selected_sheets: list[str] | None = None,
    max_csv_rows: int | None = None,
) -> ParseResult:
    extension = _validate_signature(name, content[:8])
    if extension == ".csv":
        return parse_csv_content(name, content, max_csv_rows)
    if extension == ".pdf":
        if selected_sheets is not None:
            raise ValueError("PDF statements do not have selectable worksheets.")
        return parse_pdf_content(name, content)
    return _parse_excel_source(name, BytesIO(content), selected_sheets)


def _validate_signature(name: str, signature: bytes) -> str:
    extension = Path(name).suffix.lower()
    if extension == ".csv":
        if signature.startswith((ZIP_SIGNATURE, OLE_SIGNATURE, b"%PDF")):
            raise ValueError("File contents do not match the .csv extension.")
        return extension
    expected = {".xlsx": ZIP_SIGNATURE, ".xls": OLE_SIGNATURE, ".pdf": b"%PDF-"}.get(extension)
    if expected is None:
        raise ValueError("Choose a CSV, XLSX, XLS or PDF statement.")
    if not signature.startswith(expected):
        raise ValueError(
            f"File contents do not match {extension}; choose the original statement."
        )
    return extension
