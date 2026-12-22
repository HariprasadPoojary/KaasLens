"""Parse bank CSV statements into the common signed transaction schema."""

import csv
from io import StringIO
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from app.statements.statement_rows import (
    SourceRow,
    blank,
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
    footer: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.df["source_file"] = self.source_file
        if self.review_required:
            self.df.attrs["review_required"] = True


def _decode_csv(content: bytes) -> str:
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
                index = detected.get("date", 0)
                has_date = index < len(cells) and statement_date(cells[index]) is not None
                description_index = detected.get("description", len(cells))
                has_description = description_index < len(cells) and not blank(cells[description_index])
                has_amount = any(
                    detected[field] < len(cells) and not blank(cells[detected[field]])
                    for field in ("amount", "debit", "credit") if field in detected
                )
                if has_date or (has_description and has_amount):
                    if line_index > start - 1 and len(cells) > 1:
                        recovery = line_index
                        break
                    possible = True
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


def read_csv_rows(
    content: bytes, allow_mapping: bool = False, max_rows: int | None = None
) -> list[SourceRow]:
    content_text = _decode_csv(content)
    if not content_text.strip():
        raise ValueError("CSV file is empty.")
    if max_rows is not None:
        line_breaks = content_text.count("\n") + content_text.count("\r") - content_text.count("\r\n")
        if line_breaks + (not content_text.endswith(("\n", "\r"))) > max_rows:
            raise ValueError("Statement exceeds the in-memory review row limit.")
    lines = StringIO(content_text, newline="").readlines()
    try:
        delimiter, detected, header_index = _dialect(lines)
    except ValueError:
        if not allow_mapping:
            raise
        # A manual mapping can recover a layout with unrecognized headers.
        delimiter = max((",", ";", "\t", "|"), key=lambda token: sum(
            line.count(token) for line in lines[:100]
        ))
        detected, header_index = {}, 0
    return _read_rows(lines, delimiter, detected, header_index)


def parse_csv(filepath: str) -> ParseResult:
    """Detect a CSV layout once and normalize every candidate in statement order."""
    path = Path(filepath)
    return parse_csv_content(path.name, path.read_bytes())


def parse_csv_content(filename: str, content: bytes, max_rows: int | None = None) -> ParseResult:
    normalized = normalize_rows(read_csv_rows(content, max_rows=max_rows))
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
        filename,
        len(df),
        (df["date"].min().date(), df["date"].max().date()),
        normalized.warnings,
        detected_columns,
        candidate_count=normalized.candidate_count,
        issues=normalized.issues,
        review_required=normalized.review_required,
        reconciliation=normalized.reconciliation,
        footer=normalized.footer,
    )


def merge_statements(results: list[ParseResult]) -> pd.DataFrame:
    """Merge statements, dropping only copies supported by account/reference evidence."""
    if not results:
        raise ValueError("No parse results to merge.")
    frames = []
    for index, result in enumerate(results):
        frame = result.df.copy()
        for column in ("reference", "account_key", "balance"):
            if column not in frame:
                frame[column] = None
        frame["import_source"] = str(index) + ":" + frame.get("source_sheet", pd.Series("", index=frame.index)).fillna("").astype(str)
        frames.append(frame)
    combined = pd.concat(frames, ignore_index=True)
    copies, uncertain = find_overlaps(combined)
    combined = combined.drop(index=list(copies))
    if uncertain:
        combined.attrs["overlap_review_required"] = True
    if any(result.review_required for result in results):
        combined.attrs["review_required"] = True
    return combined.sort_values("date", kind="stable").reset_index(drop=True)


def find_overlaps(df: pd.DataFrame) -> tuple[set[int], list[list[int]]]:
    """Find reliable cross-source copies and groups requiring a human decision."""
    if df.empty:
        return set(), []
    copies: set[int] = set()
    strong = df[df["account_key"].fillna("").ne("") & df["reference"].fillna("").ne("")]
    strong_keys = ["account_key", "reference", "date", "amount"]
    strong = strong[strong.duplicated(subset=strong_keys, keep=False)]
    for _, group in strong.groupby(strong_keys, sort=False):
        if len(group) > 1 and group["import_source"].is_unique and group["balance"].nunique() <= 1:
            copies.update(int(index) for index in group.index[1:])
    remaining = df.drop(index=list(copies))
    uncertain: list[list[int]] = []
    remaining = remaining.assign(overlap_description=remaining["description"].str.casefold())
    weak_keys = ["date", "amount", "overlap_description"]
    weak = remaining[remaining.duplicated(subset=weak_keys, keep=False)]
    for _, group in weak.groupby(weak_keys, sort=False):
        if group["import_source"].nunique() < 2:
            continue
        # Distinct known accounts or distinct transaction references establish
        # distinct movements. Missing evidence leaves the group for review.
        accounts = group["account_key"].fillna("")
        refs = group["reference"].fillna("")
        if accounts.ne("").all() and accounts.is_unique:
            continue
        if refs.ne("").all() and refs.is_unique:
            continue
        uncertain.append([int(index) for index in group.index])
    # References may agree even when the description changed between exports.
    ref_keys = ["reference", "date", "amount"]
    referenced = remaining[remaining["reference"].fillna("").ne("")]
    referenced = referenced[referenced.duplicated(subset=ref_keys, keep=False)]
    for _, group in referenced.groupby(ref_keys, sort=False):
        if group["import_source"].nunique() < 2:
            continue
        accounts = group["account_key"].fillna("")
        if accounts.ne("").all() and accounts.is_unique:
            continue
        indices = tuple(int(index) for index in group.index)
        connected = [item for item in uncertain if set(indices) & set(item)]
        if connected:
            joined = set(indices)
            for item in connected:
                joined.update(item)
                uncertain.remove(item)
            uncertain.append(sorted(joined))
        else:
            uncertain.append(list(indices))
    return copies, uncertain
