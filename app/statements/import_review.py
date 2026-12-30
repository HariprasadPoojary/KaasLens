"""Bounded in-memory import reviews. Original source rows remain immutable."""

from dataclasses import dataclass, field
from datetime import date
from io import BytesIO
import json
from pathlib import Path
import re
import time
import uuid

import pandas as pd

from app.analysis.accounts import account_label
from app.analysis.financial_treatment import default_treatment, transfer_groups
from app.const import MAX_REQUEST_SIZE_BYTES
from app.statements.excel_importer import OLE_SIGNATURE, ZIP_SIGNATURE, read_excel_rows
from app.statements.parser import find_overlaps, read_csv_rows
from app.statements.pdf_importer import PDFPasswordRequired, read_pdf_rows
from app.statements.statement_rows import (
    HEADERS,
    NormalizedRows,
    SourceRow,
    ambiguous_mapping,
    columns,
    is_header,
    money,
    normalize_rows,
    records_frame,
    source_value,
    statement_date,
)

PREVIEW_IDLE_SECONDS = 15 * 60
MAX_PREVIEWS = 4
MAX_DRAFT_BYTES = 128 * 1024
MAX_DRAFT_GROUPS = 512
MAX_SOURCE_ROWS = 100_000
MAX_SOURCE_CELLS = 500_000
MAX_SOURCE_CHARS = 20_000_000
MAX_EDIT_CHARS = 1_000_000


class DraftLimitError(ValueError):
    """The visible and temporarily hidden edits exceed the preview budget."""


def draft_bytes(drafts: dict[str, list[str]]) -> int:
    return len(
        json.dumps(drafts, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )


def parse_range(start: object, end: object) -> tuple[date | None, date | None]:
    values: list[date | None] = []
    for value, label in ((start, "Start date"), (end, "End date")):
        if value is None or value == "":
            values.append(None)
            continue
        try:
            parsed = date.fromisoformat(str(value).strip())
            if parsed.isoformat() != str(value).strip():
                raise ValueError
        except ValueError:
            raise ValueError(
                f"{label} must be a valid date in YYYY-MM-DD format."
            ) from None
        values.append(parsed)
    first, last = values
    if first and last and first > last:
        raise ValueError("Start date must be on or before end date.")
    return first, last


def guess_header(rows: list[SourceRow]) -> SourceRow | None:
    for row in rows:
        if not row.malformed and is_header(columns(row.values)):
            return row
    for row in rows:
        if (
            not row.malformed
            and len(
                columns(row.values).keys()
                & {"date", "description", "debit", "credit", "amount"}
            )
            >= 2
        ):
            return row
    # A recognizable date in the next populated row can suggest an unknown
    # header, but the user must confirm the mapping.
    populated = [
        row
        for row in rows
        if sum(bool(source_value(value).strip()) for value in row.values) >= 2
    ]
    for current, following in zip(populated, populated[1:]):
        if (
            not current.malformed
            and any(statement_date(value) is not None for value in following.values)
            and not any(statement_date(value) is not None for value in current.values)
        ):
            return current
    return None


@dataclass
class Table:
    name: str | None
    rows: list[SourceRow]
    header: SourceRow | None = None
    mapping: dict[str, int] = field(default_factory=dict)
    confirmed: bool = False
    manual_mapping: bool = False
    selected: bool = False
    edits: dict[int, dict] = field(default_factory=dict)
    parsed: NormalizedRows = field(default_factory=NormalizedRows)
    account_id: str = ""

    def __post_init__(self) -> None:
        self.header = guess_header(self.rows)
        if self.header:
            self.mapping = columns(self.header.values)
            self.confirmed = is_header(self.mapping) and not ambiguous_mapping(
                self.header, self.mapping
            )
            self.selected = True
            self.refresh()

    def refresh(self) -> None:
        if self.confirmed and self.header:
            self.parsed = normalize_rows(
                self.rows,
                self.name,
                self.mapping if self.manual_mapping else None,
                self.header.number,
                self.edits,
            )

    def set_mapping(self, number: object, mapping: object) -> None:
        row = next((row for row in self.rows if row.number == number), None)
        if (
            type(number) is not int
            or row is None
            or row.malformed
            or not isinstance(mapping, dict)
        ):
            raise ValueError("Choose a valid header row and column mapping.")
        if any(
            name not in HEADERS
            or type(index) is not int
            or not 0 <= index < len(row.values)
            for name, index in mapping.items()
        ) or len(set(mapping.values())) != len(mapping):
            raise ValueError("Each field must map to a different available column.")
        if (
            not is_header(mapping)
            or ("amount" in mapping and bool({"debit", "credit"} & mapping.keys()))
            or ("direction" in mapping and "amount" not in mapping)
        ):
            raise ValueError(
                "Map date, description and either signed amount or debit/credit columns."
            )
        self.header, self.mapping, self.confirmed = row, dict(mapping), True
        self.manual_mapping = True
        self.refresh()
        rows = {candidate["row"] for candidate in self.parsed.candidates}
        removed = set(self.edits) - rows
        if removed:
            for position in removed:
                del self.edits[position]
            self.parsed.warnings.append(
                "Some prior corrections no longer correspond to candidate rows under the selected header."
            )

    def details(self, file_index: int, table_index: int) -> dict:
        parsed = self.parsed
        status = (
            "no transaction header"
            if self.header is None
            else "mapping required"
            if not self.confirmed
            else "transactions"
            if parsed.records or parsed.candidate_count
            else "no valid transactions"
        )
        return {
            "name": self.name,
            "table": table_index,
            "account_id": self.account_id,
            "status": status,
            "selected": self.selected,
            "mapping_required": self.header is not None and not self.confirmed,
            "header_row": self.header.number if self.header else None,
            "headers": [source_value(value) for value in self.header.values]
            if self.header
            else [],
            "mapping": self.mapping,
            "header_options": [
                {
                    "row": row.number,
                    "values": [source_value(value) for value in row.values],
                    **({"location": row.display_location} if row.location else {}),
                }
                for row in self.rows[:30]
                if len(row.values) >= 2
            ],
            "detected_columns": parsed.detected_columns,
            "candidate_count": parsed.candidate_count,
            "transaction_count": len(parsed.records),
            "issues": parsed.issues,
            "warnings": parsed.warnings,
            "reconciliation": parsed.reconciliation,
            "footer": parsed.footer,
            "review_required": parsed.review_required
            or any(
                candidate["excluded"] and not candidate["skipped"]
                for candidate in parsed.candidates
            ),
            "flagged": [
                {**candidate, "id": f"{file_index}:{table_index}:{candidate['row']}"}
                for candidate in parsed.candidates
                if candidate["issues"] or candidate["corrected"] or candidate["skipped"]
            ],
        }


@dataclass
class PreviewFile:
    name: str
    tables: list[Table] = field(default_factory=list)
    error: str = ""
    removed: bool = False
    cells: int = 0
    chars: int = 0
    rows: int = 0
    locked_content: bytes | None = field(default=None, repr=False)


def read_file(
    name: str,
    content: bytes,
    selection: list[str] | None = None,
    password: str | None = None,
) -> PreviewFile:
    file = PreviewFile(name)
    extension = Path(name).suffix.lower()
    try:
        if extension == ".csv":
            if content.startswith((ZIP_SIGNATURE, OLE_SIGNATURE, b"%PDF")):
                raise ValueError("File contents do not match the .csv extension.")
            sources = [
                (
                    None,
                    read_csv_rows(
                        content, allow_mapping=True, max_rows=MAX_SOURCE_ROWS
                    ),
                )
            ]
        elif extension == ".pdf":
            if selection is not None:
                raise ValueError("PDF statements do not have selectable worksheets.")
            sources = [(None, read_pdf_rows(content, password))]
        else:
            signature = ZIP_SIGNATURE if extension == ".xlsx" else OLE_SIGNATURE
            if not content.startswith(signature):
                raise ValueError(f"File contents do not match {extension}.")
            sources = read_excel_rows(BytesIO(content), extension)
        cells = chars = row_count = 0
        for sheet, rows in sources:
            row_count += len(rows)
            cells += sum(len(row.values) for row in rows)
            chars += sum(
                len(value)
                for row in rows
                for value in row.values
                if isinstance(value, str)
            )
            if (
                row_count > MAX_SOURCE_ROWS
                or cells > MAX_SOURCE_CELLS
                or chars > MAX_SOURCE_CHARS
            ):
                raise ValueError("Statement exceeds the in-memory review size limit.")
            file.tables.append(Table(sheet, rows))
        file.cells, file.chars, file.rows = cells, chars, row_count
        if not any(table.header for table in file.tables):
            for table in file.tables:
                possible = [
                    row
                    for row in table.rows
                    if not row.malformed and len(row.values) >= 2
                ]
                if len(possible) >= 2:
                    table.header = possible[0]
                    table.mapping = columns(table.header.values)
                    table.selected = True
        if not any(table.header for table in file.tables):
            raise ValueError("No transaction header was found.")
        if selection is not None:
            if set(selection) - {table.name for table in file.tables if table.header}:
                raise ValueError(
                    "Sheet selection includes an unknown or non-transaction sheet."
                )
            for table in file.tables:
                table.selected = table.name in selection
    except PDFPasswordRequired as exc:
        file.error = str(exc)
        file.locked_content = content
    except ValueError as exc:
        file.error = f"Could not preview {name}: {exc} Check that it is a supported bank statement CSV, Excel workbook or text PDF."
        file.tables.clear()
        file.cells = file.chars = file.rows = 0
    return file


def sample_row(row: pd.Series) -> dict:
    return {
        "id": str(row["row_id"]),
        "date": row["date"].date().isoformat(),
        "description": str(row["description"]),
        "amount": float(row["amount"]),
        "type": str(row["type"]),
        "account": str(row.get("account", "Unassigned")),
        "row": int(row["source_row"]),
        "end_row": int(row["source_end_row"]),
        "source_file": str(row["source_file"]),
        "file_index": int(row["file_index"]),
        **(
            {"sheet": str(row["source_sheet"])}
            if pd.notna(row.get("source_sheet"))
            else {}
        ),
        **({"reference": str(row["reference"])} if row["reference"] else {}),
        **(
            {"location": str(row["source_location"])}
            if pd.notna(row.get("source_location"))
            else {}
        ),
    }


@dataclass
class Preview:
    files: list[PreviewFile]
    start: date | None
    end: date | None
    mode: str = "standard"
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    revision: int = 1
    touched: float = field(default_factory=time.monotonic)
    decisions: dict[str, list[str]] = field(default_factory=dict)
    accounts: list[dict[str, str]] = field(default_factory=list)
    transfer_decisions: dict[str, list[str]] = field(default_factory=dict)

    # Unapplied form fields are never input to analysis or saved sessions.
    drafts: dict[str, list[str]] = field(default_factory=dict)

    def inactive_drafts(self) -> dict[str, list[str]]:
        # Autosaves replace visible edits only. Unchecking a worksheet is reversible.
        hidden = {
            (str(i), str(j))
            for i, source in enumerate(self.files)
            for j, sheet in enumerate(source.tables)
            if not sheet.selected
        }
        result = {}
        for key, values in self.drafts.items():
            parts = key.split(":", 3)
            if (
                len(parts) >= 3
                and parts[0] in {"row", "mapping"}
                and (parts[1], parts[2]) in hidden
            ):
                result[key] = values
        return result

    def save_drafts(self, drafts: object) -> None:
        if not isinstance(drafts, dict):
            raise ValueError("Invalid pending edits.")
        for key, values in drafts.items():
            if (
                not re.fullmatch(
                    r"dates|(?:row|mapping|transfer|overlap):[0-9:|]+", key
                )
                or not isinstance(values, list)
                or not all(isinstance(value, str) for value in values)
            ):
                raise ValueError("Invalid pending edit.")
        combined = drafts | self.inactive_drafts()
        if len(combined) > MAX_DRAFT_GROUPS or draft_bytes(combined) > MAX_DRAFT_BYTES:
            raise DraftLimitError(
                "Apply or undo some pending edits before saving more."
            )
        self.drafts = combined
        self.revision += 1

    def forget_file_drafts(self, index: int) -> None:
        for key in list(self.drafts):
            if key.startswith((f"row:{index}:", f"mapping:{index}:")):
                del self.drafts[key]

    def refresh_accounts(self, accounts: list[dict[str, str]]) -> None:
        if accounts == self.accounts:
            return
        available = {account["id"] for account in accounts}
        for file in self.files:
            for table in file.tables:
                if table.account_id and table.account_id not in available:
                    table.account_id = ""
                    self.transfer_decisions.clear()
                    self.decisions.clear()
        self.accounts = accounts
        self.revision += 1

    def check_size(
        self, replacement: PreviewFile | None = None, index: int | None = None
    ) -> None:
        files = [
            file
            for position, file in enumerate(self.files)
            if position != index and not file.removed
        ]
        if replacement is not None:
            files.append(replacement)
        if (
            sum(file.cells for file in files) > MAX_SOURCE_CELLS
            or sum(file.chars for file in files) > MAX_SOURCE_CHARS
            or sum(file.rows for file in files) > MAX_SOURCE_ROWS
            or sum(len(file.locked_content or b"") for file in files)
            > MAX_REQUEST_SIZE_BYTES
        ):
            raise ValueError(
                "The combined statements exceed the in-memory review size limit. Review fewer files at a time."
            )

    def snapshot(self) -> tuple[dict, pd.DataFrame]:
        accounts = {account["id"]: account_label(account) for account in self.accounts}
        warnings: list[str] = []
        skipped_dates: set[str] = set()
        file_details = []
        frames = []
        counts = dict(
            candidates=0,
            imported=0,
            corrected=0,
            skipped=0,
            unresolved=0,
            duplicates=0,
            filtered=0,
            final=0,
        )
        skipped = []
        footers = []
        review = False
        for index, file in enumerate(self.files):
            if file.removed:
                continue
            details = []
            if file.error:
                review = True
            for table_index, table in enumerate(file.tables):
                detail = table.details(index, table_index)
                details.append(detail)
                if not table.selected:
                    continue
                if not table.confirmed:
                    review = True
                    continue
                parsed = table.parsed
                if parsed.footer:
                    location = f"File {index + 1} · {file.name}"
                    if table.name is not None:
                        location += f" / {table.name}"
                    unit = "rows" if table.name is not None else "lines"
                    footer_position = parsed.footer.get("location") or (
                        f"{unit} {parsed.footer['start_row']}–{parsed.footer['end_row']}"
                    )
                    footers.append(f"{location} · {footer_position}")
                counts["candidates"] += parsed.candidate_count
                for candidate in parsed.candidates:
                    if candidate["skipped"]:
                        counts["skipped"] += 1
                        if candidate["date"]:
                            skipped_dates.add(candidate["date"])
                        location = f"File {index + 1} · {file.name}" + (
                            f" / {table.name}" if table.name else ""
                        )
                        position = str(candidate["row"])
                        if candidate["end_row"] != candidate["row"]:
                            position += f"-{candidate['end_row']}"
                        position = (
                            f" · {candidate['location']}"
                            if candidate.get("location")
                            else f" row {position}"
                        )
                        skipped.append(
                            f"{location}{position}: {candidate['description'] or '(no description)'}"
                        )
                    elif candidate["excluded"]:
                        counts["unresolved"] += 1
                        review = True
                    elif candidate["corrected"]:
                        counts["corrected"] += 1
                    else:
                        counts["imported"] += 1
                if parsed.review_required:
                    review = True
                warnings.extend(
                    f"{file.name}: {warning}" if len(self.files) > 1 else warning
                    for warning in parsed.warnings
                )
                frame = records_frame(parsed.records, workbook=table.name is not None)
                frame["account_id"] = table.account_id
                frame["account"] = accounts.get(table.account_id, "Unassigned")
                frame["source_file"] = file.name
                frame["file_index"] = index
                frame["import_source"] = f"{index}:{table_index}"
                frame["row_id"] = frame["source_row"].map(
                    lambda number: f"{index}:{table_index}:{number}"
                )
                frames.append(frame)
            selected = [detail for detail in details if detail["selected"]]
            first = selected[0] if selected else {}
            detected = first.get("detected_columns", {})
            if file.name.lower().endswith(".csv"):
                detected = {
                    name: detected.get(name)
                    for name in (
                        "date",
                        "description",
                        "debit",
                        "credit",
                        "balance",
                        *[
                            key
                            for key in (
                                "amount",
                                "direction",
                                "reference",
                                "account",
                                "bank",
                            )
                            if key in detected
                        ],
                    )
                }
            file_details.append(
                {
                    "index": index,
                    "name": file.name,
                    "error": file.error,
                    "password_required": file.locked_content is not None,
                    "detected_columns": detected,
                    "transaction_count": sum(
                        detail["transaction_count"] for detail in selected
                    ),
                    "candidate_count": sum(
                        detail["candidate_count"] for detail in selected
                    ),
                    "issues": [
                        issue for detail in selected for issue in detail["issues"]
                    ],
                    "warnings": [
                        warning for detail in selected for warning in detail["warnings"]
                    ],
                    "review_required": bool(
                        file.error
                        or any(
                            detail["review_required"] or detail["mapping_required"]
                            for detail in selected
                        )
                    ),
                    "reconciliation": first.get("reconciliation", {})
                    if Path(file.name).suffix.lower() in {".csv", ".pdf"}
                    else {},
                    "footer": first.get("footer", {})
                    if Path(file.name).suffix.lower() in {".csv", ".pdf"}
                    else {},
                    "tables": details,
                    "sheets": details
                    if Path(file.name).suffix.lower() in {".xlsx", ".xls"}
                    else [],
                }
            )
        df = pd.concat(frames, ignore_index=True) if frames else records_frame([])
        copies, uncertain = find_overlaps(df)
        overlaps = []
        for group in uncertain:
            rows = [sample_row(df.loc[index]) for index in group]
            key = "|".join(sorted(row["id"] for row in rows))
            decision = self.decisions.get(key)
            overlaps.append({"id": key, "rows": rows, "decision": decision})
            if decision is None:
                review = True
            else:
                copies.update(
                    index for index in group if df.at[index, "row_id"] in decision
                )
        duplicate_rows = [sample_row(df.loc[index]) for index in sorted(copies)]
        counts["duplicates"] = len(copies)
        df = df.drop(index=list(copies))
        df["treatment"] = [
            default_treatment(amount, description)
            for amount, description in zip(df["amount"], df["description"])
        ]
        transfers = []
        for indices, certain in transfer_groups(df):
            rows = [sample_row(df.loc[index]) for index in indices]
            key = "|".join(sorted(row["id"] for row in rows))
            decision = self.transfer_decisions.get(key)
            if decision is None and certain:
                decision = [row["id"] for row in rows]
            if decision is None:
                review = True
            else:
                selected = df.loc[indices, "row_id"].isin(decision)
                df.loc[selected.index[selected], "treatment"] = "transfer"
            transfers.append(
                {"id": key, "rows": rows, "certain": certain, "decision": decision}
            )
        before = len(df)
        if self.start:
            df = df[df["date"] >= pd.Timestamp(self.start)]
        if self.end:
            df = df[df["date"] <= pd.Timestamp(self.end)]
        counts["filtered"] = before - len(df)
        counts["final"] = len(df)
        df.attrs["coverage"] = {
            "start": self.start.isoformat() if self.start else "",
            "end": self.end.isoformat() if self.end else "",
            "gaps": sorted(
                day
                for day in skipped_dates
                if (not self.start or day >= self.start.isoformat())
                and (not self.end or day <= self.end.isoformat())
            ),
        }
        df = df.sort_values("date", kind="stable").reset_index(drop=True)
        credit = debit = None
        if not review:
            credit = (
                sum(
                    round(amount * 100) for amount in df.loc[df["amount"] > 0, "amount"]
                )
                / 100
            )
            debit = (
                -sum(
                    round(amount * 100) for amount in df.loc[df["amount"] < 0, "amount"]
                )
                / 100
            )
        # A worksheet can be deselected or a decision group can disappear after
        # another correction. Only visible edits are actionable on this revision.
        visible_drafts = {}
        if self.drafts:
            keys = {"dates"}
            for source in file_details:
                for sheet in source["tables"]:
                    if not sheet["selected"] or sheet["header_row"] is None:
                        continue
                    keys.add(f"mapping:{source['index']}:{sheet['table']}")
                    keys.update(f"row:{row['id']}" for row in sheet["flagged"])
            keys.update(f"transfer:{group['id']}" for group in transfers)
            keys.update(f"overlap:{group['id']}" for group in overlaps)
            visible_drafts = {
                key: value for key, value in self.drafts.items() if key in keys
            }
        inactive = self.inactive_drafts()
        result = {
            "preview_id": self.id,
            "draft_limits": {
                "groups": MAX_DRAFT_GROUPS - len(inactive),
                "bytes": MAX_DRAFT_BYTES
                - (draft_bytes(inactive) - 1 if inactive else 0),
                "request": MAX_DRAFT_BYTES,
            },
            "idle_seconds": PREVIEW_IDLE_SECONDS,
            "drafts": visible_drafts,
            "mode": self.mode,
            "revision": self.revision,
            "files": file_details,
            "accounts": self.accounts,
            "counts": counts,
            "transaction_count": len(df),
            "date_from": self.start.isoformat() if self.start else "",
            "date_to": self.end.isoformat() if self.end else "",
            "date_range": [
                df["date"].min().date().isoformat(),
                df["date"].max().date().isoformat(),
            ]
            if not df.empty
            else [],
            "warnings": warnings,
            "skipped": skipped,
            "footers": footers,
            "overlaps": overlaps,
            "transfers": transfers,
            "duplicate_rows": duplicate_rows,
            "sample": [sample_row(row) for _, row in df.head(5).iterrows()],
            "review_required": review,
            "credit_total": credit,
            "debit_total": debit,
            "can_confirm": not review and not df.empty,
        }
        return result, df

    def update(self, body: dict) -> None:
        action = body.get("action")
        if action == "dates":
            self.start, self.end = parse_range(
                body.get("date_from"), body.get("date_to")
            )
        elif action == "overlap":
            data, _ = self.snapshot()
            group = next(
                (
                    group
                    for group in data["overlaps"]
                    if group["id"] == body.get("group")
                ),
                None,
            )
            remove = body.get("remove")
            if (
                not group
                or not isinstance(remove, list)
                or not all(isinstance(row, str) for row in remove)
            ):
                raise ValueError("Choose which overlapping copies to remove.")
            ids = {row["id"] for row in group["rows"]}
            if not set(remove) < ids:
                raise ValueError("Keep at least one transaction from each overlap.")
            self.decisions[group["id"]] = sorted(set(remove))
            self.transfer_decisions.clear()
        elif action == "transfer":
            data, _ = self.snapshot()
            group = next(
                (
                    group
                    for group in data["transfers"]
                    if group["id"] == body.get("group")
                ),
                None,
            )
            marked = body.get("marked")
            if (
                not group
                or not isinstance(marked, list)
                or not all(isinstance(row, str) for row in marked)
            ):
                raise ValueError("Choose the transfer entries to mark.")
            if not set(marked) <= {row["id"] for row in group["rows"]}:
                raise ValueError("Unknown transfer entry.")
            self.transfer_decisions[group["id"]] = sorted(set(marked))
        else:
            index = body.get("file")
            if (
                type(index) is not int
                or not 0 <= index < len(self.files)
                or self.files[index].removed
            ):
                raise ValueError("Unknown statement file.")
            file = self.files[index]
            if action == "remove":
                self.forget_file_drafts(index)
                file.removed = True
                file.tables.clear()
                file.cells = file.chars = file.rows = 0
                file.locked_content = None
            elif action == "unlock":
                password = body.get("password")
                if file.locked_content is None:
                    raise ValueError("This statement does not require a PDF password.")
                if not isinstance(password, str) or not password or len(password) > 256:
                    raise ValueError("Enter the PDF password (up to 256 characters).")
                replacement = read_file(
                    file.name, file.locked_content, password=password
                )
                if replacement.locked_content is not None:
                    raise ValueError(replacement.error)
                self.check_size(replacement, index)
                self.files[index] = replacement
            else:
                table_index = body.get("table")
                if type(table_index) is not int or not 0 <= table_index < len(
                    file.tables
                ):
                    raise ValueError("Unknown worksheet.")
                table = file.tables[table_index]
                if action == "select":
                    if type(body.get("selected")) is not bool or table.header is None:
                        raise ValueError("Choose a transaction worksheet.")
                    table.selected = body["selected"]
                elif action == "account":
                    identifier = body.get("account_id")
                    if not isinstance(identifier, str) or (
                        identifier
                        and not any(
                            account["id"] == identifier for account in self.accounts
                        )
                    ):
                        raise ValueError("Choose a registered account or Unassigned.")
                    table.account_id = identifier
                elif action == "mapping":
                    table.set_mapping(body.get("header_row"), body.get("mapping"))
                elif action in {"correct", "skip", "restore"}:
                    row = body.get("row")
                    if type(row) is not int or not any(
                        candidate["row"] == row for candidate in table.parsed.candidates
                    ):
                        raise ValueError("Unknown transaction row.")
                    if action == "correct":
                        description = body.get("description")
                        txn_date = body.get("date")
                        amount = body.get("amount")
                        if (
                            not isinstance(description, str)
                            or not description.strip()
                            or len(description) > 10_000
                            or not isinstance(txn_date, str)
                            or len(txn_date) > 64
                            or statement_date(txn_date) is None
                            or not isinstance(amount, str)
                            or len(amount) > 128
                        ):
                            raise ValueError(
                                "Enter a valid date, description and signed amount."
                            )
                        paise, marker = money(amount)
                        if paise is None or marker:
                            raise ValueError("Enter a valid signed amount.")
                        edit = {
                            "action": action,
                            "date": txn_date,
                            "description": description.strip(),
                            "amount": amount,
                        }
                        if "balance" in body:
                            balance = body["balance"]
                            if (
                                "balance" not in table.mapping
                                or not isinstance(balance, str)
                                or len(balance) > 128
                                or (balance.strip() and money(balance)[0] is None)
                            ):
                                raise ValueError(
                                    "Enter a valid running balance or leave it blank."
                                )
                            edit["balance"] = balance
                        used = sum(
                            sum(len(value) for value in prior.values())
                            for entry in self.files
                            for sheet in entry.tables
                            for position, prior in sheet.edits.items()
                            if sheet is not table or position != row
                        )
                        if (
                            used + sum(len(value) for value in edit.values())
                            > MAX_EDIT_CHARS
                        ):
                            raise ValueError(
                                "The preview has reached its correction size limit."
                            )
                        table.edits[row] = edit
                    elif action == "skip":
                        table.edits[row] = {"action": action}
                    else:
                        table.edits.pop(row, None)
                    table.refresh()
                else:
                    raise ValueError("Unknown review action.")
            self.decisions.clear()
            self.transfer_decisions.clear()
        if action == "dates":
            self.drafts.pop("dates", None)
        elif action in {"transfer", "overlap"}:
            self.drafts.pop(f"{action}:{body['group']}", None)
        elif action in {"correct", "skip", "restore"}:
            self.drafts.pop(f"row:{body['file']}:{body['table']}:{body['row']}", None)
        elif action == "mapping":
            self.drafts.pop(f"mapping:{body['file']}:{body['table']}", None)
        self.revision += 1


previews: dict[str, Preview] = {}


def expire_previews(now: float | None = None) -> None:
    current = time.monotonic() if now is None else now
    for identifier, preview in list(previews.items()):
        if current - preview.touched >= PREVIEW_IDLE_SECONDS:
            del previews[identifier]


def store_preview(preview: Preview) -> None:
    expire_previews()
    preview.check_size()
    if len(previews) >= MAX_PREVIEWS:
        raise ValueError(
            "Too many active previews. Cancel an existing review or wait for it to expire."
        )
    previews[preview.id] = preview


def get_preview(identifier: str) -> Preview | None:
    expire_previews()
    preview = previews.get(identifier)
    if preview:
        preview.touched = time.monotonic()
    return preview
