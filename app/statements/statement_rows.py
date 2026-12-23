"""Shared statement row normalization for delimited text and Excel workbooks."""

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from hashlib import sha256

import pandas as pd

from app import const

HEADERS = {
    "date": const.DATE_ALIASES,
    "description": const.DESCRIPTION_ALIASES,
    "debit": const.DEBIT_ALIASES,
    "credit": const.CREDIT_ALIASES,
    "balance": const.BALANCE_ALIASES,
    "amount": const.AMOUNT_ALIASES,
    "direction": const.DIRECTION_ALIASES,
    "reference": const.REFERENCE_ALIASES,
    "account": const.ACCOUNT_ALIASES,
    "bank": const.BANK_ALIASES,
}
OPENING_LABELS = {
    "opening balance",
    "beginning balance",
    "previous balance",
    "balance brought forward",
    "brought forward",
}
CLOSING_LABELS = {
    "closing balance",
    "ending balance",
    "balance carried forward",
    "carried forward",
}
SUMMARY = re.compile(
    r"(?:(?:(?:grand |sub |statement |transaction )?totals?)|"
    r"total (?:debits?|credits?|withdrawals?|deposits?|transactions?)(?: amount)?|"
    r"statement summary|transaction summary)"
)
DEBIT_MARKERS = {"debit", "dr", "d", "withdrawal"}
CREDIT_MARKERS = {"credit", "cr", "c", "deposit"}
MONEY = re.compile(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d+)?|[+-]?\.\d+")


@dataclass
class SourceRow:
    number: int
    values: list
    end: int | None = None
    malformed: bool = False
    # A broken quoted record may contain additional candidate lines.
    possible_transactions: bool = False
    location: str = ""
    end_location: str = ""

    @property
    def display_location(self) -> str:
        return f"{self.location} – {self.end_location}" if self.end_location else self.location

    @property
    def position(self) -> str:
        return (
            f"{self.number}-{self.end}"
            if self.end and self.end != self.number
            else str(self.number)
        )


@dataclass
class NormalizedRows:
    records: list[dict] = field(default_factory=list)
    detected_columns: dict[str, str | None] = field(default_factory=dict)
    header_row: int | None = None
    candidate_count: int = 0
    issues: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    review_required: bool = False
    reconciliation: dict = field(default_factory=dict)
    footer: dict = field(default_factory=dict)
    candidates: list[dict] = field(default_factory=list)


@dataclass
class Candidate:
    source: SourceRow
    date: pd.Timestamp | None
    description: str
    amount: int | None
    balance: int | None
    issues: list[str]
    direction_uncertain: bool = False
    invalid_balance: bool = False
    raw_date: object = None
    reference: str = ""
    account_key: str = ""
    corrected: bool = False
    skipped: bool = False
    date_ambiguous: bool = False


def header(value: object) -> str:
    text = str(value if value is not None else "").strip().casefold()
    text = re.sub(r"\(\s*(?:inr|rs\.?|₹|dr|cr)\s*\)", "", text)
    return re.sub(r"\s+", " ", text).strip(" .:")


def columns(row: list) -> dict[str, int]:
    names = [header(value) for value in row]
    found = {}
    for name, aliases in HEADERS.items():
        for alias in aliases:
            if header(alias) in names:
                found[name] = names.index(header(alias))
                break
    return found


def is_header(found: dict[str, int]) -> bool:
    return {"date", "description"} <= found.keys() and bool(
        found.keys() & {"debit", "credit", "amount"}
    )


def ambiguous_mapping(row: SourceRow, detected: dict[str, int]) -> bool:
    """Distinguish competing aliases from the usual transaction/value date pair."""
    names = [header(value) for value in row.values]
    if "date" in detected and names.count(names[detected["date"]]) > 1:
        return True
    for name in ("description", "debit", "credit", "amount", "direction", "balance"):
        aliases = {header(alias) for alias in HEADERS[name]}
        if sum(value in aliases for value in names) > 1:
            return True
    return "amount" in detected and bool({"debit", "credit"} & detected.keys())


def blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and value.strip() in {"", "-", "—"})


def money(value: object) -> tuple[int | None, str | None]:
    """Return integer paise and an optional explicit Dr/Cr marker."""
    if blank(value) or isinstance(value, bool):
        return None, None
    text = str(value).strip()
    # Strip a currency token at an amount boundary (also inside parentheses).
    text = re.sub(r"^([(+\-]?\s*)(?:₹|\$|INR\b|Rs\.?)\s*", r"\1", text, flags=re.I).strip()
    marker_match = re.search(r"\s*\(?(Dr|Cr)\)?\s*$", text, re.I)
    marker = marker_match[1].casefold() if marker_match else None
    if marker_match:
        text = text[: marker_match.start()].strip()
    text = re.sub(r"\s*(?:₹|\$|\bINR|\bRs\.?)(\)?)$", r"\1", text, flags=re.I).strip()
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1].strip()
    text = re.sub(r"(?<=\d)\s+(?=\d)", ",", text)
    text = re.sub(r"^([+-])\s+", r"\1", text)
    if not MONEY.fullmatch(text) or (negative and text.startswith(("-", "+"))):
        return None, marker
    try:
        amount = Decimal(text.replace(",", ""))
        if negative:
            amount = -amount
        # A negative credit marker conflicts with the numeric sign.
        if marker == "cr" and amount < 0:
            return None, marker
        if marker == "dr":
            amount = -abs(amount)
        cents = int((amount * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        # Preserve paise even when converted to the existing float dataframe schema.
        if abs(cents) > 10**14:
            return None, marker
        return cents, marker
    except InvalidOperation:
        return None, marker


def _date_text(value: str) -> str:
    text = value.strip()
    # A date-time export still represents the bank's local transaction date.
    # Strip a time component only when it is a recognized clock time.
    match = re.fullmatch(r"(.+?)[ T](\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)", text)
    if match:
        try:
            time.fromisoformat(match[2])
        except ValueError:
            return text
        return match[1]
    return text


def _date_convention(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"(\d{1,2})([/.-])(\d{1,2})\2(\d{2}|\d{4})", _date_text(value))
    if match:
        first, second = int(match[1]), int(match[3])
        if 13 <= first <= 31 and 1 <= second <= 12:
            return "day-first"
        if 1 <= first <= 12 and 13 <= second <= 31 and match[2] != ".":
            return "month-first"
    return None


def statement_date(value: object, month_first: bool = False) -> pd.Timestamp | None:
    if isinstance(value, (date, datetime)):
        return pd.Timestamp(value).normalize()
    if not isinstance(value, str) or not value.strip():
        return None
    text = _date_text(value)
    # Indian day-first is the default; an unambiguous month-first date in an
    # otherwise consistent statement can establish its alternate convention.
    day_formats = (
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d.%m.%Y",
        "%d/%m/%y",
        "%d-%m-%y",
        "%d.%m.%y",
    )
    month_formats = ("%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", "%m-%d-%y")
    numeric_formats = (
        (*month_formats, *day_formats) if month_first else (*day_formats, *month_formats)
    )
    for fmt in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y%m%d",
        *numeric_formats,
        "%d-%b-%Y",
        "%d %b %Y",
        "%d %B %Y",
        "%d-%B-%Y",
        "%d-%b-%y",
    ):
        if fmt == "%Y%m%d" and not re.fullmatch(r"\d{8}", text):
            continue
        try:
            return pd.Timestamp(datetime.strptime(text, fmt))
        except ValueError:
            continue
    return None


def _value(row: list, found: dict[str, int], name: str):
    index = found.get(name, len(row))
    return row[index] if index < len(row) else None


def _anchor(values: list, found: dict[str, int], label_index: int) -> int | None:
    amount, _ = money(_value(values, found, "balance"))
    if amount is not None:
        return amount
    for cell in reversed(values[label_index + 1 :]):
        amount, _ = money(cell)
        if amount is not None:
            return amount
    return None


def _candidate(row: SourceRow, found: dict[str, int], width: int) -> Candidate:
    raw_date = _value(row.values, found, "date")
    txn_date = statement_date(raw_date)
    description = " ".join(str(_value(row.values, found, "description") or "").split())
    balance, _ = money(_value(row.values, found, "balance"))
    issues = []
    if row.malformed or (
        len(row.values) > width and any(not blank(cell) for cell in row.values[width:])
    ):
        issues.append("malformed record")
    if txn_date is None:
        issues.append("missing or invalid date")
    if not description:
        issues.append("missing description")
    amount = None
    uncertain = row.malformed and row.possible_transactions
    split = "debit" in found or "credit" in found
    fields = [name for name in ("debit", "credit") if name in found] if split else ["amount"]
    amounts = {name: money(_value(row.values, found, name)) for name in fields}
    invalid = any(
        amounts[name][0] is None and not blank(_value(row.values, found, name)) for name in fields
    )
    if invalid:
        issues.append("invalid amount")
        # An explicit marker conflicting with a signed number needs correction.
        uncertain |= any(marker is not None and value is None for value, marker in amounts.values())
    elif split:
        debit = abs(amounts.get("debit", (None, None))[0] or 0)
        credit = abs(amounts.get("credit", (None, None))[0] or 0)
        if debit and credit:
            issues.append("conflicting debit and credit amounts")
            uncertain = True
        elif any(
            marker and marker != {"debit": "dr", "credit": "cr"}[name]
            for name, (value, marker) in amounts.items()
            if value
        ):
            issues.append("conflicting amount marker and column direction")
            uncertain = True
        elif not debit and not credit and all(value is None for value, _ in amounts.values()):
            issues.append("missing amount")
        elif (amounts.get("credit", (None, None))[0] or 0) < 0:
            issues.append("negative amount in the credit column")
            uncertain = True
        else:
            amount = credit - debit
    else:
        amount, marker = amounts["amount"]
        if amount is None:
            issues.append("missing amount")
        elif "direction" in found:
            direction = header(_value(row.values, found, "direction"))
            if direction in DEBIT_MARKERS:
                if marker == "cr":
                    issues.append("conflicting amount marker and debit indicator")
                    uncertain = True
                amount = -abs(amount)
            elif direction in CREDIT_MARKERS:
                if amount < 0:
                    issues.append("conflicting amount sign and credit indicator")
                    uncertain = True
                amount = abs(amount)
            else:
                issues.append("unknown debit or credit indicator")
                uncertain = True
    return Candidate(
        row,
        txn_date,
        description,
        amount,
        balance,
        issues,
        uncertain,
        raw_date=raw_date,
        reference=transaction_reference(_value(row.values, found, "reference")),
        account_key=account_key(
            _value(row.values, found, "bank"), _value(row.values, found, "account")
        ),
    )


def account_key(bank: object, account: object) -> str:
    """Require an explicit institution and full, unmasked account number."""
    name = header(bank)
    if isinstance(account, float) and account.is_integer() and 0 < account < 10**15:
        account = int(account)
    number = re.sub(r"[ -]", "", str(account or ""))
    if not name or not re.fullmatch(r"\d{8,30}", number):
        return ""
    return sha256(f"{name}|{number}".encode()).hexdigest()


def transaction_reference(value: object) -> str:
    reference = str(value or "").strip().casefold()
    return (
        reference
        if re.search(r"[1-9a-z]", reference)
        and reference not in {"na", "n/a", "none", "null", "not available"}
        else ""
    )


def source_value(value: object) -> str:
    return "" if value is None else str(value)


def _balance_evidence(
    candidates: list[Candidate], opening: int | None
) -> list[tuple[int, Candidate]]:
    evidence = []
    previous = opening
    for candidate in candidates:
        if (
            previous is not None
            and candidate.balance is not None
            and candidate.amount is not None
            and not candidate.issues
        ):
            evidence.append((candidate.balance - previous, candidate))
        previous = candidate.balance
    return evidence


def _resolve_indicators(
    candidates: list[Candidate],
    opening: int | None,
    result: NormalizedRows,
    prefix: str,
) -> None:
    """Use an exact balance delta to resolve a missing/unknown direction marker."""
    previous = opening
    for candidate in candidates:
        if (
            candidate.issues == ["unknown debit or credit indicator"]
            and previous is not None
            and candidate.balance is not None
            and candidate.amount is not None
            and candidate.amount != 0
        ):
            delta = candidate.balance - previous
            if abs(delta) == abs(candidate.amount) and (candidate.amount > 0 or delta < 0):
                candidate.amount = delta
                candidate.issues.clear()
                candidate.direction_uncertain = False
                result.warnings.append(
                    f"{candidate.source.display_location or f'{prefix}Row {candidate.source.position}'}: debit or credit direction inferred from running balance."
                )
        previous = candidate.balance


def _compare(
    candidates: list[Candidate],
    opening: int | None,
    closing: int | None,
    split: bool,
    result: NormalizedRows,
    prefix: str,
    allow_reverse: bool = True,
) -> None:
    if not candidates:
        return
    dates = [candidate.date for candidate in candidates if candidate.date is not None]
    ascending = dates == sorted(dates)
    descending = dates == sorted(dates, reverse=True)
    ordered = candidates[::-1] if descending and not ascending else candidates
    evidence = _balance_evidence(ordered, opening)
    # When dates tie, balances can establish the order without reordering the
    # source rows by date. Prefer the documented header direction if it fits.
    if dates and dates[0] == dates[-1] and len(candidates) > 1:
        reverse_evidence = _balance_evidence(ordered[::-1], opening)
        if sum(delta == candidate.amount for delta, candidate in reverse_evidence) > sum(
            delta == candidate.amount for delta, candidate in evidence
        ):
            ordered = ordered[::-1]
            evidence = reverse_evidence
    if not ascending and not descending:
        result.warnings.append(
            f"{prefix}Transaction dates are not in chronological statement order. Balances were checked in source order."
        )
    if not split:
        _resolve_indicators(ordered, opening, result, prefix)
        evidence = _balance_evidence(ordered, opening)
    standard = sum(delta == candidate.amount for delta, candidate in evidence)
    reversed_candidates = [
        candidate
        for delta, candidate in evidence
        if candidate.amount and delta == -candidate.amount
    ]
    reversal_evidence = [
        (delta, candidate.amount)
        for delta, candidate in evidence
        if not candidate.corrected and candidate.amount is not None and candidate.amount != 0
    ]
    if (
        allow_reverse
        and split
        and reversal_evidence
        and all(delta == -amount for delta, amount in reversal_evidence)
    ):
        for candidate in candidates:
            if candidate.amount is not None and not candidate.corrected:
                candidate.amount *= -1
        result.warnings.append(
            f"{prefix}debit and credit columns reversed to match running balances."
        )
        standard = sum(delta == candidate.amount for delta, candidate in evidence)
    elif reversed_candidates:
        # A contradictory balance transition can arise from an incorrect sign or
        # a damaged balance. Do not silently choose one interpretation.
        for candidate in reversed_candidates:
            if candidate.corrected:
                continue
            candidate.issues.append("unresolved debit or credit direction from running balances")
            candidate.direction_uncertain = True
            result.review_required = True
    if len(evidence) > standard:
        result.warnings.append(
            f"{prefix}{len(evidence) - standard} running balance change(s) do not match imported amounts. Check missing transactions, balance values and direction."
        )

    first, last = ordered[0], ordered[-1]
    explicit_opening = opening is not None
    explicit_closing = closing is not None
    if (
        opening is None
        and first.balance is not None
        and first.amount is not None
        and not first.issues
    ):
        opening = first.balance - first.amount
    if closing is None:
        closing = last.balance
    movement = sum(candidate.amount or 0 for candidate in ordered if not candidate.issues)
    difference = (
        closing - opening - movement if opening is not None and closing is not None else None
    )
    incomplete = any(candidate.issues or candidate.invalid_balance for candidate in candidates)
    if any(candidate.direction_uncertain for candidate in candidates):
        result.review_required = True
    if result.review_required:
        status = "review required"
    elif difference is None:
        status = "unavailable"
    elif difference or len(evidence) > standard:
        status = "discrepancy"
    elif incomplete:
        status = "incomplete"
    elif not evidence and not (explicit_opening and explicit_closing):
        status = "unverified"
    else:
        status = "reconciled"
    result.reconciliation = {
        "status": status,
        "opening_balance": opening / 100 if opening is not None else None,
        "opening_source": (
            "reported" if explicit_opening else "inferred" if opening is not None else None
        ),
        "closing_balance": closing / 100 if closing is not None else None,
        "closing_source": (
            "reported" if explicit_closing else "last transaction" if closing is not None else None
        ),
        "movement": movement / 100 if not result.review_required else None,
        "difference": (
            difference / 100 if difference is not None and not result.review_required else None
        ),
        "checked_transitions": len(evidence),
        "matching_transitions": standard,
    }
    if difference and not result.review_required:
        result.warnings.append(
            f"{prefix}opening balance plus imported movements differs from closing balance by ₹{abs(difference) / 100:,.2f} (closing is {'higher' if difference > 0 else 'lower'}). Reconciliation covers the full statement before date filters."
        )
    if (
        explicit_closing
        and closing is not None
        and last.balance is not None
        and last.balance != closing
    ):
        result.reconciliation["status"] = (
            "review required" if result.review_required else "discrepancy"
        )
        result.warnings.append(
            f"{prefix}reported closing balance differs from the last transaction balance by ₹{abs(last.balance - closing) / 100:,.2f}."
        )


def normalize_rows(
    rows: list[SourceRow],
    sheet: str | None = None,
    mapping: dict[str, int] | None = None,
    header_row: int | None = None,
    edits: dict[int, dict] | None = None,
) -> NormalizedRows:
    result = NormalizedRows()
    found: dict[str, int] = {}
    width = 0
    candidates: list[Candidate] = []
    footer_rows: list[SourceRow] = []
    opening = closing = None
    summary_columns: dict[str, int] = {}
    after_count_header = False
    prefix = f"Sheet {sheet}: " if sheet is not None else ""
    metadata: dict[str, object] = {}
    mapped_header: list = []
    for row in rows:
        values = row.values
        detected = columns(values)
        if not found and len(values) >= 2:
            for field_name in ("bank", "account"):
                if header(values[0]) in {header(alias) for alias in HEADERS[field_name]}:
                    metadata[field_name] = values[1]
        if mapping is not None:
            if row.number == header_row:
                detected = mapping
                mapped_header = values
            elif found and (values == mapped_header or is_header(detected)):
                # A repeated header must retain the user's column assignments.
                detected = mapping
            else:
                detected = {}
        if not row.malformed and is_header(detected):
            if not found:
                result.header_row = row.number
                result.detected_columns = {
                    name: str(values[index]).strip() for name, index in detected.items()
                }
                if mapping is None and ambiguous_mapping(row, detected):
                    result.review_required = True
                    result.warnings.append(
                        f"{prefix}Competing column assignments require confirmation."
                    )
            found, width = detected, len(values)
            after_count_header = False
            if candidates:
                footer_rows.append(row)
            continue
        labels = [header(value) for value in values]
        anchors = {
            name: index
            for index, label in enumerate(labels)
            for name, aliases in (
                ("opening", OPENING_LABELS),
                ("closing", CLOSING_LABELS),
            )
            if label in aliases
        }
        if not row.malformed and len(anchors) == 2:
            summary_columns = anchors
            if candidates:
                footer_rows.append(row)
            continue
        if summary_columns and not row.malformed and any(not blank(value) for value in values):
            if statement_date(_value(values, found, "date")) is None:
                start, _ = money(_value(values, summary_columns, "opening"))
                end, _ = money(_value(values, summary_columns, "closing"))
                if start is not None or end is not None:
                    opening = start if start is not None else opening
                    closing = end if end is not None else closing
                    summary_columns = {}
                    if candidates:
                        footer_rows.append(row)
                    continue
            summary_columns = {}
        if anchors and not row.malformed:
            name, index = next(iter(anchors.items()))
            # Summary labels occupy the date/description column or appear before a header.
            if not found or index in {found.get("date"), found.get("description")}:
                amount = _anchor(values, found, index)
                if name == "opening" and amount is not None:
                    opening = amount
                if name == "closing" and amount is not None:
                    closing = amount
                if candidates:
                    footer_rows.append(row)
                continue
        if not found or (not row.malformed and not any(not blank(value) for value in values)):
            continue
        raw_date = _value(values, found, "date")
        description = _value(values, found, "description")
        if after_count_header and not row.malformed:
            after_count_header = False
            if statement_date(raw_date) is None:
                if candidates:
                    footer_rows.append(row)
                continue
        if (
            not row.malformed
            and statement_date(raw_date) is None
            and any(SUMMARY.fullmatch(label) for label in (header(raw_date), header(description)))
        ):
            if candidates:
                footer_rows.append(row)
            continue
        if not row.malformed and (
            {"dr count", "cr count"} <= set(labels)
            or {"debit count", "credit count"} <= set(labels)
        ):
            after_count_header = True
            if candidates:
                footer_rows.append(row)
            continue
        populated = [index for index, value in enumerate(values) if not blank(value)]
        if (
            len(populated) == 1
            and statement_date(raw_date) is None
            and not row.possible_transactions
        ):
            position = populated[0]
            transaction_fields = {
                found[name] for name in ("debit", "credit", "amount") if name in found
            }
            is_candidate = (
                position in transaction_fields
                or (
                    sheet is None
                    and len(values) > 1
                    and position in {found.get("date"), found.get("description")}
                )
                or (sheet is not None and position != 0 and position == found.get("description"))
            )
            if not is_candidate:
                if row.malformed:
                    result.warnings.append(
                        f"Malformed quoted CSV note beginning at line {row.number}; "
                        f"reader consumed lines {row.position}. No transaction candidates found in that record."
                    )
                # Single-field explanatory notes and headings are not transactions.
                if candidates:
                    footer_rows.append(row)
                continue
        candidate = _candidate(row, found, width)
        candidate.account_key = candidate.account_key or account_key(
            _value(values, found, "bank") or metadata.get("bank"),
            _value(values, found, "account") or metadata.get("account"),
        )
        candidate.invalid_balance = (
            not blank(_value(values, found, "balance")) and candidate.balance is None
        )
        candidates.append(candidate)
        footer_rows.clear()
    if footer_rows:
        first_location = footer_rows[0].location
        last_location = footer_rows[-1].end_location or footer_rows[-1].location
        result.footer = {
            "start_row": footer_rows[0].number,
            "end_row": footer_rows[-1].end or footer_rows[-1].number,
            **(
                {
                    "location": (
                        f"{first_location} – {last_location}"
                        if first_location != last_location
                        else first_location
                    )
                }
                if first_location
                else {}
            ),
        }
    result.candidate_count = len(candidates)
    conventions = {
        _date_convention(candidate.raw_date)
        for candidate in candidates
        if candidate.date is not None
    } - {None}
    if conventions == {"month-first"}:
        for candidate in candidates:
            candidate.date = statement_date(candidate.raw_date, month_first=True)
        result.warnings.append(
            f"{prefix}Numeric dates interpreted month-first based on unambiguous statement dates."
        )
    elif len(conventions) > 1:
        result.warnings.append(
            f"{prefix}Both day-first and month-first dates occur in the statement. Ambiguous numeric dates interpreted day-first; verify the dates."
        )
        for candidate in candidates:
            if isinstance(candidate.raw_date, str):
                match = re.fullmatch(
                    r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})", _date_text(candidate.raw_date)
                )
                if match and candidate.date is not None:
                    first, second = int(match[1]), int(match[2])
                    candidate.date_ambiguous = (
                        1 <= first <= 12 and 1 <= second <= 12 and first != second
                    )
    for candidate in candidates:
        edit = (edits or {}).get(candidate.source.number)
        if not edit:
            continue
        if edit["action"] == "skip":
            candidate.skipped = True
            candidate.issues = ["explicitly skipped"]
        else:
            candidate.corrected = True
            candidate.date = statement_date(edit["date"])
            candidate.description = edit["description"]
            candidate.amount, _ = money(edit["amount"])
            candidate.issues.clear()
            candidate.date_ambiguous = False
            if "balance" in edit:
                candidate.balance, _ = money(edit["balance"])
                candidate.invalid_balance = False
        candidate.direction_uncertain = False
    if result.header_row is not None and sheet is None and result.header_row > 1:
        result.warnings.insert(0, f"Skipped {result.header_row - 1} metadata row(s) before header.")
    _compare(
        candidates,
        opening,
        closing,
        "debit" in found and "credit" in found,
        result,
        prefix,
        allow_reverse=mapping is None,
    )
    for candidate in candidates:
        row = candidate.source
        notices = [
            *(["invalid running balance"] if candidate.invalid_balance else []),
            *(["ambiguous numeric date (day-first assumed)"] if candidate.date_ambiguous else []),
        ]
        result.candidates.append(
            {
                "row": row.number,
                "end_row": row.end or row.number,
                **({"location": row.display_location} if row.location else {}),
                "date": candidate.date.date().isoformat() if candidate.date is not None else "",
                "description": candidate.description,
                "amount": candidate.amount / 100 if candidate.amount is not None else None,
                "balance": candidate.balance / 100 if candidate.balance is not None else None,
                "raw": (
                    [source_value(value) for value in row.values]
                    if candidate.issues or notices or candidate.corrected
                    else []
                ),
                "corrected": candidate.corrected,
                "skipped": candidate.skipped,
                "excluded": bool(candidate.issues),
                "issues": [*candidate.issues, *notices],
            }
        )
        if candidate.issues or notices:
            excluded = bool(candidate.issues)
            issues = [*candidate.issues, *notices]
            location = row.display_location or (
                f"Sheet {sheet}, row {row.position}"
                if sheet is not None
                else f"CSV row {row.position}"
            )
            result.issues.append(
                {
                    "row": row.number,
                    "end_row": row.end or row.number,
                    "issues": issues,
                    "requires_review": candidate.direction_uncertain,
                    "excluded": excluded,
                    **({"location": row.display_location} if row.location else {}),
                    **({"sheet": sheet} if sheet is not None else {}),
                }
            )
            result.warnings.append(
                f"{location}: {', '.join(issues)}; {'excluded from totals' if excluded else 'transaction retained'}."
            )
            result.review_required |= candidate.direction_uncertain
            if excluded:
                continue
        assert candidate.amount is not None
        result.records.append(
            {
                "date": candidate.date,
                "description": candidate.description,
                "amount": candidate.amount / 100,
                "type": (
                    "credit"
                    if candidate.amount > 0
                    else "debit" if candidate.amount < 0 else "neutral"
                ),
                "balance": candidate.balance / 100 if candidate.balance is not None else None,
                "source_row": row.number,
                "source_end_row": row.end or row.number,
                **({"source_location": row.display_location} if row.location else {}),
                "reference": candidate.reference,
                "account_key": candidate.account_key,
                **({"source_sheet": sheet} if sheet is not None else {}),
            }
        )
    return result


def records_frame(records: list[dict], workbook: bool = False) -> pd.DataFrame:
    cols = [
        "date",
        "description",
        "amount",
        "type",
        "balance",
        "source_row",
        "source_end_row",
        "reference",
        "account_key",
    ]
    if workbook:
        cols.append("source_sheet")
    if any("source_location" in record for record in records):
        cols.append("source_location")
    df = pd.DataFrame(records, columns=cols)
    df["date"] = pd.to_datetime(df["date"])
    df["amount"] = df["amount"].astype(float)
    return df.sort_values("date", kind="stable").reset_index(drop=True)
