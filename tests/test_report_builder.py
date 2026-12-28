"""
Tests for app/web/report_builder.py

Covers:
  - generate_report produces valid HTML file
  - Required sections present in output
  - Review banner shown only when uncategorized txns exist
  - Charts rendered (not escaped as raw text)
"""

import re
from pathlib import Path

import pandas as pd
import pytest

from app.analysis.analyzer import analyze
from app.web.report_builder import generate_report, render_report

# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
def analysis_result():
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(
                [
                    "2024-01-01",
                    "2024-01-05",
                    "2024-01-10",
                    "2024-01-15",
                    "2024-02-01",
                    "2024-02-10",
                ]
            ),
            "description": [
                "SALARY DEPOSIT",
                "Zomato Food",
                "Netflix",
                "ATM Withdrawal",
                "SALARY DEPOSIT",
                "Other Expense",
            ],
            "amount": [85000.0, -450.0, -199.0, -2000.0, 85000.0, -300.0],
            "type": ["credit", "debit", "debit", "debit", "credit", "debit"],
            "category": [
                "Income",
                "Dining",
                "Subscriptions & Entertainment",
                "Cash & ATM",
                "Income",
                "Other",
            ],
        }
    )
    return analyze(df, warnings=["Test parser warning"])


@pytest.fixture
def report_html(analysis_result, tmp_path):

    out = str(tmp_path / "report.html")
    generate_report(analysis_result, out, session_id="testsession")
    return Path(out).read_text(encoding="utf-8")


# ── Output file ───────────────────────────────────────────────────────────────


class TestReportFile:

    def test_file_created(self, analysis_result, tmp_path):

        out = str(tmp_path / "r.html")
        generate_report(analysis_result, out)
        assert Path(out).exists()

    def test_file_is_not_empty(self, report_html):
        assert len(report_html) > 1000

    def test_returns_output_path(self, analysis_result, tmp_path):

        out = str(tmp_path / "r.html")
        returned = generate_report(analysis_result, out)
        assert returned == out


# ── HTML structure ────────────────────────────────────────────────────────────


class TestReportContent:

    def test_is_valid_html(self, report_html):
        assert report_html.strip().lower().startswith("<!doctype html>")
        assert "</html>" in report_html

    @pytest.mark.parametrize(("session_id", "private"), [("saved", False), ("temporary", True), (None, False)])
    def test_summary_totals_start_hidden(self, analysis_result, session_id, private):
        html = render_report(analysis_result, session_id=session_id, private=private)
        assert 'aria-expanded="false" aria-controls="report"' in html
        summary = html.split('<section id="financial-summary"', 1)[1].split("</section>", 1)[0]
        assert "totals-visible" not in summary
        assert summary.count('<b class="total"><span>₹') == 8
        assert '<small class="total"><span>' in summary
        assert "₹170,000.00" in summary

    def test_all_report_amounts_outside_transaction_rows_can_be_masked(self, analysis_result):
        analysis_result.warnings = ["Balance differs by ₹1,234.56. <test>"]
        html = render_report(analysis_result)
        content = html.split('<main id="report"', 1)[1].split('<script id="figures"', 1)[0]
        before, source = content.split('<template id="transaction-source">')
        records, after = source.split("</template>")
        assert 'data-money="+₹85,000.00"' in records
        assert 'class="total"' not in records
        assert 'class="total"><span>₹1,234.56</span></span>. &lt;test&gt;' in after
        assert 'class="total"><span>₹' in before.split('id="monthly-cash"')[1]
        assert 'class="total"><span>₹' in before.split("Top merchants")[1]
        assert "₹" not in re.sub(r'class="total"><span>−?₹', "", before + after)

    @pytest.mark.parametrize("session_id, private", [("saved", False), ("temp", True), (None, False)])
    def test_mask_currency_in_descriptions_and_notes(self, analysis_result, session_id, private):
        analysis_result.top_merchants[0].description = "Store INR 1,234.50 <name>"
        analysis_result.warnings = ["Reference 91 INR 613.42 <test> and Rs. 219.12", "Refund 95.50 INR"]
        analysis_result.import_review = {
            "counts": {}, "skipped": ["Merchant rs 1,23,456.78"], "footers": ["Fee ₹-312.10"],
        }
        html = render_report(analysis_result, session_id=session_id, private=private)
        assert 'Store <span class="total"><span>INR 1,234.50</span></span> &lt;name&gt;' in html
        notes = html.split("<strong>Import review</strong>", 1)[1].split('<script id="figures"', 1)[0]
        for amount in ("INR 613.42", "Rs. 219.12", "95.50 INR", "rs 1,23,456.78", "₹-312.10"):
            assert f'<span class="total"><span>{amount}</span></span>' in notes
        assert "Reference 91 " in notes and "&lt;test&gt;" in notes

    def test_masked_print_excludes_transactions_only_in_print(self, report_html):
        styles = report_html.split("<style>", 1)[1].split("</style>", 1)[0]
        selector = "#report:not(.totals-visible) #transactions"
        assert styles.count(selector) == 1
        assert re.search(r"@media print\s*\{(?:[^{}]|\{[^{}]*\})*" + re.escape(selector)
                         + r"[^{}]*\{\s*display:\s*none", styles)
        section = report_html.split('id="transactions"', 1)[1].split("</section>", 1)[0]
        assert 'id="txn-table"' in section
        assert 'id="transaction-source"' in section

    def test_contains_chart_divs(self, report_html):
        # Plotly renders into div elements — not raw JSON text
        assert "plotly-graph-div" in report_html

    def test_charts_not_escaped(self, report_html):
        # Raw HTML should NOT appear as escaped entities
        assert "&lt;div" not in report_html
        assert "&lt;script" not in report_html

    def test_plotly_is_bundled_for_offline_reports(self, report_html):
        assert 'src="https://cdn.plot.ly/' not in report_html
        assert "Plotly.newPlot" in report_html
        assert 'type="text/plain" id="plotly-source"' in report_html
        assert 'id="transaction-source"' in report_html
        assert "IntersectionObserver" in report_html

    def test_parser_warning_shown(self, report_html):
        assert "Test parser warning" in report_html

    def test_transaction_table_present(self, report_html):
        assert "txn-table" in report_html or "All Transactions" in report_html

    def test_transaction_exploration_controls_present(self, report_html):
        assert 'id="txn-date-from"' in report_html
        assert 'id="txn-date-to"' in report_html
        assert 'id="txn-direction"' in report_html
        assert 'data-sort="amount"' in report_html
        assert "clearTableFilters" in report_html
        assert "No transactions match these filters" in report_html

    def test_filter_data_uses_iso_dates_and_every_transaction_category(
        self, analysis_result, tmp_path
    ):
        analysis_result.transactions.loc[len(analysis_result.transactions)] = [
            "11 Feb 2024",
            "REFUND",
            50.0,
            "credit",
            "Other Income",
            "Unassigned",
            "income",
        ]
        out = str(tmp_path / "r.html")
        generate_report(analysis_result, out)
        html = Path(out).read_text(encoding="utf-8")

        assert 'data-date="2024-02-11"' in html
        assert '<option value="Other Income">Other Income</option>' in html

    def test_paged_report_keeps_every_source_index(self, analysis_result, tmp_path):
        rows = analysis_result.transactions.iloc[[0] * 53].reset_index(drop=True)
        rows.index += 100
        analysis_result.transactions = rows
        out = tmp_path / "paged.html"
        generate_report(analysis_result, str(out), session_id="example")
        html = out.read_text(encoding="utf-8")
        assert html.count('class="pager tools"') == 2
        assert 'aria-controls="more-filters"' in html
        for index in rows.index:
            assert html.count(f'data-idx="{index}"') == 1

    def test_category_summary_present(self, report_html):
        assert "<h2>Category summary</h2>" in report_html

    def test_report_dates_include_may_and_september(self, analysis_result, tmp_path):
        analysis_result.transactions.loc[0, "date"] = "31 May 2024"
        analysis_result.transactions.loc[1, "date"] = "30 Sep 2024"
        out = tmp_path / "mixed-months.html"
        generate_report(analysis_result, str(out))
        html = out.read_text(encoding="utf-8")
        assert 'data-date="2024-05-31"' in html
        assert 'data-date="2024-09-30"' in html


# ── Review banner ─────────────────────────────────────────────────────────────


class TestReviewBanner:

    def test_review_banner_shown_when_uncategorized(self, analysis_result, tmp_path):
        # analysis_result has "Other" category transactions
        out = str(tmp_path / "r.html")
        generate_report(analysis_result, out, session_id="abc123")
        html = Path(out).read_text(encoding="utf-8")
        assert "/review/abc123" in html

    def test_review_banner_hidden_when_all_categorized(self, tmp_path):
        df = pd.DataFrame(
            {
                "date": pd.to_datetime(["2024-01-01", "2024-01-05"]),
                "description": ["SALARY", "RENT"],
                "amount": [50000.0, -15000.0],
                "type": ["credit", "debit"],
                "category": ["Income", "Housing"],
            }
        )
        result = analyze(df)
        out = str(tmp_path / "r.html")
        generate_report(result, out, session_id="xyz")
        html = Path(out).read_text(encoding="utf-8")
        assert "/review/xyz" not in html

    def test_no_review_banner_without_session_id(self, analysis_result, tmp_path):
        out = str(tmp_path / "r.html")
        generate_report(analysis_result, out, session_id=None)
        html = Path(out).read_text(encoding="utf-8")
        assert "/review/" not in html
