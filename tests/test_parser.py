"""
Tests for app/statements/parser.py

Covers:
  - Standard debit/credit/balance column detection
  - Metadata rows before the header
  - Date format variations
  - Amount parsing (negatives, brackets, currency symbols)
  - Duplicate removal on merge
  - Error cases: empty file, missing columns
"""

import csv
from datetime import datetime
from pathlib import Path
from typing import cast

import pytest
from conftest import METADATA_ROWS_CSV, SPLIT_CREDIT_DEBIT_CSV, STANDARD_CSV, write_csv

from app.analysis.analyzer import analyze
from app.categorization.categorizer import categorize_dataframe
from app.statements.parser import merge_statements, parse_csv

FIXTURE_DIR = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    "fixture_name, expected, expected_warnings",
    [
        (
            "sbi_metadata_split.csv",
            [
                ("2024-01-01", "NEFT salary credit", 50000.0, "credit"),
                ("2024-01-02", "UPI/merchant purchase", -450.0, "debit"),
                ("2024-01-05", "NEFT refund", 1200.0, "credit"),
            ],
            [
                "Skipped 3 metadata row(s) before header.",
                "1 running balance change(s) do not match imported amounts. Check missing transactions, balance values and direction.",
                "CSV row 7: missing or invalid date; excluded from totals.",
                "CSV row 8: missing amount; excluded from totals.",
            ],
        ),
        (
            "axis_reversed_columns.csv",
            [
                ("2024-04-01", "NEFT salary", 60000.0, "credit"),
                ("2024-04-02", "UPI/merchant purchase", -1250.0, "debit"),
                ("2024-04-03", "IMPS transfer received", 5000.0, "credit"),
                ("2024-04-04", "ATM cash withdrawal", -2000.0, "debit"),
            ],
            [],
        ),
        (
            "debit_credit_aliases.csv",
            [
                ("2024-05-10", "UPI grocery purchase", -2450.0, "debit"),
                ("2024-05-11", "Salary credit", 100000.0, "credit"),
                ("2024-05-12", "Card payment", -3200.0, "debit"),
            ],
            [],
        ),
    ],
)
def test_anonymized_bank_fixtures(fixture_name, expected, expected_warnings):
    result = parse_csv(str(FIXTURE_DIR / fixture_name))

    actual = [
        (
            cast(datetime, row.date).strftime("%Y-%m-%d"),
            row.description,
            row.amount,
            row.type,
        )
        for row in result.df.itertuples(index=False)
    ]
    assert actual == expected
    assert result.row_count == len(expected)
    assert result.warnings == expected_warnings


def test_ambiguous_slash_date_uses_day_first_convention(tmp_path):
    path = write_csv(
        tmp_path,
        "ambiguous.csv",
        "Date,PARTICULARS,Debit,Credit\n01/02/2024,UPI purchase,100,",
    )

    result = parse_csv(str(path))

    assert result.df.iloc[0]["date"].strftime("%Y-%m-%d") == "2024-02-01"


def test_all_invalid_dates_returns_warning_and_empty_transactions(tmp_path):
    path = write_csv(
        tmp_path,
        "invalid-date.csv",
        "Date,PARTICULARS,Debit,Credit\nnot-a-date,UPI purchase,100,",
    )

    result = parse_csv(str(path))

    assert result.df.empty
    assert result.warnings == [
        "CSV row 2: missing or invalid date; excluded from totals.",
    ]


# ── Column detection ──────────────────────────────────────────────────────────


class TestColumnDetection:
    def test_standard_debit_credit_balance(self, tmp_path):
        f = write_csv(tmp_path, "stmt.csv", STANDARD_CSV)
        r = parse_csv(str(f))
        assert r.row_count > 0
        assert set(r.df.columns) >= {"date", "description", "amount", "type"}

    def test_split_debit_credit_columns(self, tmp_path):
        f = write_csv(tmp_path, "stmt.csv", SPLIT_CREDIT_DEBIT_CSV)
        r = parse_csv(str(f))
        assert r.row_count > 0

    def test_metadata_rows_skipped(self, tmp_path):
        f = write_csv(tmp_path, "stmt.csv", METADATA_ROWS_CSV)
        r = parse_csv(str(f))
        # Should still parse transactions, not metadata
        assert r.row_count >= 2
        assert "123456789" not in r.df["description"].values

    def test_missing_date_column_raises(self, tmp_path):
        bad = "PARTICULARS,Debit,Credit\nSALARY,,5000\n"
        f = write_csv(tmp_path, "bad.csv", bad)
        with pytest.raises(ValueError, match="date column"):
            parse_csv(str(f))

    def test_missing_description_column_raises(self, tmp_path):
        bad = "Date,Debit,Credit\n01/01/2024,,5000\n"
        f = write_csv(tmp_path, "bad.csv", bad)
        with pytest.raises(ValueError, match="description column"):
            parse_csv(str(f))

    def test_missing_amount_column_raises(self, tmp_path):
        bad = "Date,PARTICULARS\n01/01/2024,SALARY\n"
        f = write_csv(tmp_path, "bad.csv", bad)
        with pytest.raises(ValueError):
            parse_csv(str(f))


# ── Amount parsing ────────────────────────────────────────────────────────────


class TestAmountParsing:
    def test_credits_are_positive(self, tmp_path):
        f = write_csv(tmp_path, "s.csv", STANDARD_CSV)
        r = parse_csv(str(f))
        salary_rows = r.df[r.df["description"].str.contains("SALARY", na=False)]
        assert (salary_rows["amount"] > 0).all()

    def test_debits_are_negative(self, tmp_path):
        f = write_csv(tmp_path, "s.csv", STANDARD_CSV)
        r = parse_csv(str(f))
        debit_rows = r.df[r.df["type"] == "debit"]
        assert (debit_rows["amount"] < 0).all()

    def test_accounting_negative_brackets(self, tmp_path):
        csv = "Date,PARTICULARS,Debit,Credit,Balance\n01/01/2024,TEST DEBIT,(500.00),,1000\n"
        f = write_csv(tmp_path, "s.csv", csv)
        r = parse_csv(str(f))
        assert r.df.iloc[0]["amount"] < 0

    def test_currency_symbol_stripped(self, tmp_path):
        csv = "Date,PARTICULARS,Debit,Credit,Balance\n01/01/2024,SALARY,,₹85000,85000\n"
        f = write_csv(tmp_path, "s.csv", csv)
        r = parse_csv(str(f))
        assert r.df.iloc[0]["amount"] == pytest.approx(85000.0)

    def test_comma_in_amount_stripped(self, tmp_path):
        csv = 'Date,PARTICULARS,Debit,Credit,Balance\n01/01/2024,SALARY,,"1,00,000",100000\n'
        f = write_csv(tmp_path, "s.csv", csv)
        r = parse_csv(str(f))
        assert r.df.iloc[0]["amount"] == pytest.approx(100000.0)


# ── Date parsing ──────────────────────────────────────────────────────────────


class TestDateParsing:
    @pytest.mark.parametrize(
        "date_str,expected",
        [
            ("2024-01-15", "2024-01-15"),
            ("15/01/2024", "2024-01-15"),
            ("01/15/2024", "2024-01-15"),
            ("15-01-2024", "2024-01-15"),
        ],
    )
    def test_date_formats(self, tmp_path, date_str, expected):
        csv = f"Date,PARTICULARS,Debit,Credit,Balance\n{date_str},SALARY,,5000,5000\n"
        f = write_csv(tmp_path, "s.csv", csv)
        r = parse_csv(str(f))
        assert str(r.df.iloc[0]["date"].date()) == expected

    def test_date_range_is_correct(self, tmp_path):
        f = write_csv(tmp_path, "s.csv", STANDARD_CSV)
        r = parse_csv(str(f))
        assert r.date_range[0] <= r.date_range[1]

    def test_rows_sorted_by_date(self, tmp_path):
        f = write_csv(tmp_path, "s.csv", STANDARD_CSV)
        r = parse_csv(str(f))
        dates = r.df["date"].tolist()
        assert dates == sorted(dates)


# ── ParseResult metadata ──────────────────────────────────────────────────────


class TestParseResult:
    def test_row_count_matches_dataframe(self, tmp_path):
        f = write_csv(tmp_path, "s.csv", STANDARD_CSV)
        r = parse_csv(str(f))
        assert r.row_count == len(r.df)

    def test_source_file_name(self, tmp_path):
        f = write_csv(tmp_path, "mybank.csv", STANDARD_CSV)
        r = parse_csv(str(f))
        assert r.source_file == "mybank.csv"

    def test_warnings_is_list(self, tmp_path):
        f = write_csv(tmp_path, "s.csv", STANDARD_CSV)
        r = parse_csv(str(f))
        assert isinstance(r.warnings, list)


# ── Merge ─────────────────────────────────────────────────────────────────────


class TestMergeStatements:
    def test_merge_two_files(self, tmp_path):
        f1 = write_csv(tmp_path, "s1.csv", STANDARD_CSV)
        f2 = write_csv(tmp_path, "s2.csv", SPLIT_CREDIT_DEBIT_CSV)
        r1 = parse_csv(str(f1))
        r2 = parse_csv(str(f2))
        merged = merge_statements([r1, r2])
        assert len(merged) == r1.row_count + r2.row_count

    def test_ambiguous_duplicates_retained_for_review_on_merge(self, tmp_path):
        f1 = write_csv(tmp_path, "s1.csv", STANDARD_CSV)
        f2 = write_csv(tmp_path, "s2.csv", STANDARD_CSV)  # identical
        r1 = parse_csv(str(f1))
        r2 = parse_csv(str(f2))
        merged = merge_statements([r1, r2])
        assert len(merged) == r1.row_count * 2
        assert merged.attrs["overlap_review_required"]

    def test_merge_empty_raises(self):
        with pytest.raises(ValueError, match="No parse results"):
            merge_statements([])

    def test_merged_sorted_by_date(self, tmp_path):
        f1 = write_csv(tmp_path, "s1.csv", STANDARD_CSV)
        f2 = write_csv(tmp_path, "s2.csv", SPLIT_CREDIT_DEBIT_CSV)
        r1 = parse_csv(str(f1))
        r2 = parse_csv(str(f2))
        merged = merge_statements([r1, r2])
        dates = merged["date"].tolist()
        assert dates == sorted(dates)


@pytest.mark.parametrize("descending", [False, True])
@pytest.mark.parametrize("with_balances", [False, True])
def test_short_axis_fixture_preserves_directions(tmp_path, descending, with_balances):
    with (FIXTURE_DIR / "axis_reversed_columns.csv").open(
        newline="", encoding="utf-8"
    ) as source:
        header, salary, purchase, *_ = csv.reader(source)
    rows = [purchase, salary] if descending else [salary, purchase]
    if not with_balances:
        header = header[:-1]
        rows = [row[:-1] for row in rows]
    path = tmp_path / "short.csv"
    with path.open("w", newline="", encoding="utf-8") as source:
        csv.writer(source).writerows([header, *rows])
    result = parse_csv(str(path))
    assert result.df["amount"].tolist() == [60000, -1250]
    assert result.df["type"].tolist() == ["credit", "debit"]
    assert result.df["source_row"].tolist() == ([3, 2] if descending else [2, 3])
    assert result.candidate_count == result.row_count == 2
    assert result.reconciliation["status"] == (
        "reconciled" if with_balances else "unavailable"
    )
    assert not result.review_required
    analysis = analyze(categorize_dataframe(result.df, overrides={0: "Custom Salary"}))
    assert (analysis.total_income, analysis.total_expenses, analysis.net_savings) == (
        60000,
        1250,
        58750,
    )


@pytest.mark.parametrize("descending", [False, True])
def test_two_rows_can_detect_reversed_bank_labels(tmp_path, descending):
    rows = ["01/02/2024,Salary,60000,,60000", "02/02/2024,Cafe,,1250,58750"]
    if descending:
        rows.reverse()
    path = write_csv(
        tmp_path, "reversed.csv", "Date,Details,DR,CR,BAL\n" + "\n".join(rows)
    )
    result = parse_csv(str(path))
    assert result.df["amount"].tolist() == [60000, -1250]
    assert result.reconciliation["matching_transitions"] == 1
    assert result.warnings == [
        "debit and credit columns reversed to match running balances."
    ]


@pytest.mark.parametrize("encoding", ["utf-8-sig", "cp1252", "utf-16", "latin-1"])
@pytest.mark.parametrize("delimiter", [",", ";", "\t", "|"])
def test_encoding_delimiter_and_case_insensitive_headers(tmp_path, encoding, delimiter):
    path = tmp_path / "encoded.csv"
    description = "Café" if encoding != "latin-1" else "Café\x81"
    with path.open("w", newline="", encoding=encoding) as source:
        writer = csv.writer(source, delimiter=delimiter)
        writer.writerow(["Bank statement"])
        for _ in range(18):
            writer.writerow(["Statement metadata"])
        writer.writerow(
            [
                " transaction date ",
                "NaRrAtIoN",
                "Withdrawal Amt. (INR)",
                "DEPOSIT AMOUNT",
                "Running Balance",
            ]
        )
        writer.writerow(["01/02/2024", "Salary", "", "60,000.25", "60,000.25"])
        writer.writerow(["02/02/2024", description, "1,250.15", "", "58,750.10"])
    result = parse_csv(str(path))
    assert result.df["description"].tolist() == ["Salary", description]
    assert result.df["amount"].tolist() == [60000.25, -1250.15]
    assert result.df["source_row"].tolist() == [21, 22]
    assert result.reconciliation["status"] == "reconciled"


def test_signed_amount_and_accounting_formats(tmp_path):
    path = write_csv(
        tmp_path,
        "signed.csv",
        """Value Date,Transaction Date,Description,Amount
03/02/2024,01/02/2024,Salary,"INR 1,00,000.25"
04/02/2024,02/02/2024,Purchase,"(₹1,250.15)"
05/02/2024,03/02/2024,Refund,"50.05 Cr"
06/02/2024,04/02/2024,Charge,"Rs. 20.10 (Dr)"
07/02/2024,05/02/2024,Adjustment,0.005
""",
    )
    result = parse_csv(str(path))
    assert result.df["date"].dt.strftime("%Y-%m-%d").tolist() == [
        f"2024-02-0{day}" for day in range(1, 6)
    ]
    assert result.df["amount"].tolist() == [100000.25, -1250.15, 50.05, -20.10, 0.01]
    analysis = analyze(categorize_dataframe(result.df))
    assert (analysis.cash_in, analysis.cash_out, analysis.net_cash_flow) == (
        100050.31,
        1270.25,
        98780.06,
    )
    assert (analysis.total_income, analysis.gross_expenses, analysis.refunds,
            analysis.total_expenses, analysis.net_savings) == (
        100000.26, 1270.25, 50.05, 1220.20, 98780.06,
    )


def test_repeated_headers_multiline_records_and_row_accounting(tmp_path):
    path = write_csv(
        tmp_path,
        "irregular.csv",
        """Statement,Example
Date,Description,Debit,Credit,Balance
,Opening Balance,,,100
01/02/2024,"Salary
payment",,60000,60100
Date,Description,Debit,Credit,Balance
02/02/2024,Cafe,1250,,58850
02/30/2024,,oops,,58850
03/02/2024,Missing amount,,,58850
04/02/2024,Too many fields,,500,59350,unexpected
,Description only,,,
,Closing Balance,,,59350
,Total,1250,60500,59350
Explanatory note
""",
    )
    result = parse_csv(str(path))
    assert result.candidate_count == 6
    assert result.row_count == 2
    assert [issue["row"] for issue in result.issues] == [8, 9, 10, 11]
    assert result.issues[0]["issues"] == [
        "missing or invalid date",
        "missing description",
        "invalid amount",
    ]
    assert result.issues[1]["issues"] == ["missing amount"]
    assert result.issues[2]["issues"] == ["malformed record"]
    assert result.issues[3]["issues"] == ["missing or invalid date", "missing amount"]
    assert result.df["description"].tolist() == ["Salary payment", "Cafe"]
    assert result.df["source_row"].tolist() == [4, 7]
    assert result.df["source_end_row"].tolist() == [5, 7]
    assert result.reconciliation["opening_balance"] == 100
    assert result.reconciliation["closing_balance"] == 59350
    assert result.reconciliation["difference"] == 500
    assert result.reconciliation["status"] == "discrepancy"


def test_malformed_quote_recovers_later_candidate_and_requires_review(tmp_path):
    path = write_csv(
        tmp_path,
        "broken.csv",
        'Date,Description,Amount\n2024-01-01,Salary,60000\n2024-01-02,"broken payment,100\n2024-01-03,Cafe,-1250',
    )
    result = parse_csv(str(path))
    assert result.candidate_count == 3
    assert result.row_count == 2
    assert result.issues[0]["row"] == result.issues[0]["end_row"] == 3
    assert result.review_required
    with pytest.raises(ValueError, match="requires review"):
        analyze(categorize_dataframe(result.df))


def test_malformed_preamble_and_footer_do_not_hide_transactions(tmp_path):
    path = write_csv(
        tmp_path,
        "footer.csv",
        '"Unclosed metadata\nDate,Details,DR,CR,BAL\n01/02/2024,Salary,,60000,60000\n02/02/2024,Cafe,1250,,58750\nNotes from bank\n"unclosed footer\ncontinued note',
    )
    result = parse_csv(str(path))
    assert result.candidate_count == result.row_count == 2
    assert result.df["source_row"].tolist() == [3, 4]
    assert not result.review_required
    assert result.warnings == [
        "Skipped 1 metadata row(s) before header.",
        "Malformed quoted CSV note beginning at line 6; reader consumed lines 6-7. No transaction candidates found in that record.",
    ]
    assert result.footer == {"start_row": 5, "end_row": 7}


def test_malformed_footer_does_not_swallow_transaction_with_invalid_date(tmp_path):
    path = write_csv(
        tmp_path, "footer-and-transaction.csv",
        'Date,Description,Amount\n2024-01-01,Salary,1000\n"Unclosed note\ninvalid,Cafe,-250\nBank notes',
    )
    result = parse_csv(str(path))
    assert result.row_count == 1
    assert result.candidate_count == 2
    assert result.issues[0]["row"] == 4
    assert result.issues[0]["issues"] == ["missing or invalid date"]
    assert result.footer == {"start_row": 5, "end_row": 5}


def test_amount_direction_inferred_only_with_matching_balance(tmp_path):
    path = write_csv(
        tmp_path,
        "indicator.csv",
        """Date,Details,Amount,Dr/Cr,Balance
,Opening Balance,,,0
01/02/2024,Salary,60000,CR,60000
02/02/2024,Cafe,1250,unknown,58750
,Closing Balance,,,58750
""",
    )
    result = parse_csv(str(path))
    assert result.df["amount"].tolist() == [60000, -1250]
    assert not result.review_required
    assert result.reconciliation["opening_source"] == "reported"
    assert result.reconciliation["closing_source"] == "reported"
    assert result.reconciliation["difference"] == 0
    assert result.warnings == [
        "Row 4: debit or credit direction inferred from running balance."
    ]


@pytest.mark.parametrize(
    "header,row,message",
    [
        (
            "Date,Description,Amount,Type",
            "2024-01-01,Cafe,1250,unknown",
            "unknown debit or credit indicator",
        ),
        (
            "Date,Description,Amount,Type",
            "2024-01-01,Cafe,-1250,CR",
            "conflicting amount sign and credit indicator",
        ),
        (
            "Date,Description,Debit,Credit",
            "2024-01-01,Cafe,1250,20",
            "conflicting debit and credit amounts",
        ),
        (
            "Date,Description,Debit,Credit",
            "2024-01-01,Cafe,,-1250",
            "negative amount in the credit column",
        ),
    ],
)
def test_unresolvable_direction_requires_review(tmp_path, header, row, message):
    path = write_csv(tmp_path, "unknown.csv", f"{header}\n{row}")
    result = parse_csv(str(path))
    assert result.review_required
    assert result.df.empty
    assert result.candidate_count == 1
    assert result.issues[0]["issues"] == [message]
    assert result.issues[0]["requires_review"]


def test_conflicting_balance_direction_requires_review(tmp_path):
    path = write_csv(
        tmp_path,
        "conflicting.csv",
        """Date,Description,Debit,Credit,Balance
01/02/2024,Salary,,60000,60000
02/02/2024,Cafe,1250,,58750
03/02/2024,Correction,100,,58850
""",
    )
    result = parse_csv(str(path))
    assert result.review_required
    assert result.row_count == 2
    assert result.issues[0]["row"] == 4
    assert result.reconciliation["status"] == "review required"
    assert result.reconciliation["movement"] is None


def test_explicit_balances_without_running_balance_column(tmp_path):
    path = write_csv(
        tmp_path,
        "summary.csv",
        """Opening Balance,10.00
Date,Description,Amount
01/02/2024,Salary,60000.25
02/02/2024,Cafe,-1250.15
Closing Balance,58760.10
""",
    )
    result = parse_csv(str(path))
    assert result.reconciliation["status"] == "reconciled"
    assert result.reconciliation["movement"] == 58750.10
    assert result.reconciliation["difference"] == 0


def test_single_inferred_balance_is_unverified(tmp_path):
    path = write_csv(
        tmp_path,
        "single.csv",
        "Date,Description,Amount,Balance\n2024-01-01,Salary,60000,60000",
    )
    result = parse_csv(str(path))
    assert result.reconciliation["status"] == "unverified"


def test_invalid_balance_and_incomplete_date_are_accounted_for(tmp_path):
    path = write_csv(
        tmp_path,
        "invalid-balance.csv",
        """Date,Description,Amount,Balance
2024-02-01,Salary,60000,60000
2024-02-02,Purchase,-1250,unknown
202411,Incomplete date,-50,58700
""",
    )
    result = parse_csv(str(path))
    assert result.candidate_count == 3
    assert result.row_count == 2
    assert result.issues[0]["issues"] == ["invalid running balance"]
    assert not result.issues[0]["excluded"]
    assert result.issues[1]["issues"] == ["missing or invalid date"]
    assert result.issues[1]["excluded"]
    assert not result.review_required


def test_count_summary_without_balance_anchors_is_not_a_transaction(tmp_path):
    path = write_csv(
        tmp_path,
        "totals.csv",
        """Date,Description,Debit,Credit
2024-02-01,Salary,,60000
2024-02-02,Cafe,1250,
Dr Count,Cr Count,Total Debit,Total Credit
1,1,1250,60000
,Total debit amount,1250,
""",
    )
    result = parse_csv(str(path))
    assert result.candidate_count == result.row_count == 2
    assert not result.warnings


def test_month_first_evidence_applies_consistently_to_ambiguous_dates(tmp_path):
    path = write_csv(
        tmp_path,
        "us-dates.csv",
        """Date,Description,Amount
01/02/2024 10:00:00,Salary,60000
01/15/2024 14:30,Cafe,-1250
""",
    )
    result = parse_csv(str(path))
    assert result.df["date"].dt.strftime("%Y-%m-%d").tolist() == [
        "2024-01-02",
        "2024-01-15",
    ]
    assert result.warnings == [
        "Numeric dates interpreted month-first based on unambiguous statement dates."
    ]


def test_mixed_date_conventions_warn_about_ambiguous_dates(tmp_path):
    path = write_csv(
        tmp_path,
        "mixed-dates.csv",
        """Date,Description,Amount
15/01/2024,Salary,60000
01/02/2024,Cafe,-1250
02/15/2024,Cab,-500
""",
    )
    result = parse_csv(str(path))
    assert result.df["date"].dt.strftime("%Y-%m-%d").tolist() == [
        "2024-01-15",
        "2024-02-01",
        "2024-02-15",
    ]
    assert any(
        "Ambiguous numeric dates interpreted day-first" in warning
        for warning in result.warnings
    )
