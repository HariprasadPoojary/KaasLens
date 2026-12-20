"""Parse bank CSV statements into the common signed transaction schema."""

import csv
from io import StringIO
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from app.statement_rows import (
    SourceRow,
    columns,
    is_header,
    normalize_rows,
    records_frame,
    statement_date,
)


@dataclass
class ParseResult:
    df: pd.DataFrame
    source_file: str
    row_count: int
    date_range: tuple
    warnings: list[str]
    detected_columns: dict[str, str | None]
    sheets: list[dict] = field(default_factory=list)
    candidate_count: int = 0
    issues: list[dict] = field(default_factory=list)
    review_required: bool = False
    reconciliation: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.df["source_file"] = self.source_file
        if self.review_required:
            self.df.attrs["review_required"] = True


def _decode_csv(path: Path) -> str:
    content = path.read_bytes()
    encodings: tuple[str, ...]
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ("utf-16",)
    else:
        encodings = ("utf-8-sig", "cp1252", "latin-1")
    for encoding in encodings:
        try:
            text = content.decode(encoding)
            if "\x00" not in text:
                return text
        except UnicodeDecodeError:
            continue
    raise ValueError(
        "Cannot decode CSV. Save the statement as UTF-8 or a supported text encoding."
    )


def _dialect(lines: list[str]) -> tuple[str, dict[str, int], int]:
    best: dict[str, int] = {}
    for index, line in enumerate(lines):
        candidates = []
        for delimiter in (",", ";", "\t", "|"):
            try:
                row = next(csv.reader([line], delimiter=delimiter, strict=True))
            except csv.Error:
                continue
            detected = columns(row)
            if len(detected) > len(best):
                best = detected
            if is_header(detected):
                candidates.append((delimiter, detected))
        if candidates:
            delimiter, detected = max(
                candidates, key=lambda candidate: len(candidate[1])
            )
            return delimiter, detected, index
    for name in ("date", "description"):
        if name not in best:
            raise ValueError(f"Could not find a {name} column in CSV.")
    raise ValueError("Could not find an amount column in CSV.")


def _read_rows(
    lines: list[str], delimiter: str, detected: dict[str, int], header_index: int
) -> list[SourceRow]:
    # Preamble lines are often free-form text. Start the actual CSV reader at
    # the detected header so an unmatched quote in metadata cannot swallow it.
    rows: list[SourceRow] = []
    for index, line in enumerate(lines[:header_index], 1):
        try:
            values = next(csv.reader([line], delimiter=delimiter, strict=True), [])
        except csv.Error:
            continue
        rows.append(SourceRow(index, values, index))
    offset = header_index
    reader = csv.reader(lines[offset:], delimiter=delimiter, strict=True)
    while True:
        start = offset + reader.line_num + 1
        try:
            values = next(reader)
        except StopIteration:
            break
        except csv.Error:
            end = offset + reader.line_num
            # A broken quote can swallow later transactions. Retain the damaged
            # record for review and resume at the next recognizable record.
            possible = False
            recovery = None
            for line_index in range(start - 1, end):
                try:
                    cells = next(
                        csv.reader([lines[line_index]], delimiter=delimiter), []
                    )
                except csv.Error:
                    possible = True
                    continue
                index = detected["date"]
                if index < len(cells) and statement_date(cells[index]) is not None:
                    possible = True
                    if line_index > start - 1 and len(cells) > 1:
                        recovery = line_index
                        break
            if recovery is not None:
                end = recovery
                offset = recovery
                reader = csv.reader(lines[offset:], delimiter=delimiter, strict=True)
            # A permissive read classifies the malformed record but never
            # imports its values as transactions.
            try:
                values = next(
                    csv.reader(lines[start - 1 : end], delimiter=delimiter), []
                )
            except csv.Error:
                values = []
            rows.append(
                SourceRow(
                    start, values, end, malformed=True, possible_transactions=possible
                )
            )
        else:
            rows.append(SourceRow(start, values, offset + reader.line_num))
    return rows


def parse_csv(filepath: str) -> ParseResult:
    """Detect a CSV layout once and normalize every candidate in statement order."""
    path = Path(filepath)
    content = _decode_csv(path)
    if not content.strip():
        raise ValueError("CSV file is empty.")
    lines = StringIO(content, newline="").readlines()
    delimiter, detected, header_index = _dialect(lines)
    normalized = normalize_rows(_read_rows(lines, delimiter, detected, header_index))
    df = records_frame(normalized.records)
    detected_columns = {
        name: normalized.detected_columns.get(name)
        for name in ("date", "description", "debit", "credit", "balance")
    }
    for name in ("amount", "direction"):
        if name in normalized.detected_columns:
            detected_columns[name] = normalized.detected_columns[name]
    return ParseResult(
        df,
        path.name,
        len(df),
        (df["date"].min().date(), df["date"].max().date()),
        normalized.warnings,
        detected_columns,
        candidate_count=normalized.candidate_count,
        issues=normalized.issues,
        review_required=normalized.review_required,
        reconciliation=normalized.reconciliation,
    )


def merge_statements(results: list[ParseResult]) -> pd.DataFrame:
    """Merge multiple parsed statements, deduplicate by (date, description, amount)."""
    if not results:
        raise ValueError("No parse results to merge.")
    combined = pd.concat([r.df for r in results], ignore_index=True)
    before = len(combined)
    combined = combined.drop_duplicates(subset=["date", "description", "amount"])
    after = len(combined)
    if before != after:
        print(f"[parser] Removed {before - after} duplicate transactions.")
    if any(result.review_required for result in results):
        combined.attrs["review_required"] = True
    return combined.sort_values("date", kind="stable").reset_index(drop=True)
