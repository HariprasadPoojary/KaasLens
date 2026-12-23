"""
Analyzer — computes all aggregates needed for the report.

Input:  categorized dataframe (output of categorizer.categorize_dataframe)
Output: AnalysisResult dataclass with all stats pre-computed

Nothing here renders anything — pure data transformation.
"""

from dataclasses import dataclass, field

import pandas as pd

from app.analysis.financial_treatment import ensure_treatments


@dataclass
class MonthlySummary:
    month: str  # "2024-01"
    month_label: str  # "Jan 2024"
    income: float
    expenses: float
    net: float
    gross_expenses: float = 0.0
    refunds: float = 0.0
    cash_in: float = 0.0
    cash_out: float = 0.0
    net_cash_flow: float = 0.0
    savings_rate: float | None = None


@dataclass
class CategorySummary:
    category: str
    total: float  # signed net expense
    count: int
    pct_of_expenses: float  # share of gross expenses
    gross_expenses: float = 0.0
    refunds: float = 0.0


@dataclass
class TopMerchant:
    description: str
    total: float  # always positive
    count: int
    category: str


@dataclass
class AccountCashFlow:
    account: str
    cash_in: float
    cash_out: float
    net: float


@dataclass
class AnalysisResult:
    # Period
    date_from: str
    date_to: str
    total_months: int

    # Top-level
    total_income: float
    total_expenses: float
    net_savings: float
    savings_rate: float | None  # % of positive income saved

    # Breakdowns
    monthly: list[MonthlySummary]
    by_category: list[CategorySummary]
    top_merchants: list[TopMerchant]

    # Daily spending series (for trend chart)
    daily_expenses: dict  # {"2024-01-05": 45.99, ...}

    # UPI/Transfer breakdown (debit only — useful for Indian banks)
    upi_debits: list[TopMerchant] = field(default_factory=list)

    # Raw categorized df (kept for the transaction table in report)
    transactions: pd.DataFrame = field(default_factory=pd.DataFrame)

    # Warnings passed through from parser
    warnings: list[str] = field(default_factory=list)
    import_review: dict = field(default_factory=dict)
    gross_expenses: float = 0.0
    refunds: float = 0.0
    cash_in: float = 0.0
    cash_out: float = 0.0
    net_cash_flow: float = 0.0
    accounts: list[AccountCashFlow] = field(default_factory=list)
    account_groups: dict = field(default_factory=dict)


def _fmt_month(period: pd.Period) -> str:
    return period.strftime("%b %Y")


def analyze(df: pd.DataFrame, warnings: list[str] | None = None) -> AnalysisResult:
    """
    Main entry point.

    df must have columns: date, description, amount, type, category
    """
    if df.attrs.get("review_required"):
        raise ValueError("Debit or credit direction requires review before analysis.")
    if df.attrs.get("overlap_review_required"):
        raise ValueError("Possible overlapping transactions require review before analysis.")
    if df.empty:
        raise ValueError("Cannot analyze an empty dataframe.")

    df = ensure_treatments(df)
    df["date"] = pd.to_datetime(df["date"])
    df["month"] = df["date"].dt.to_period("M")
    # All monetary aggregates use integer paise, including differences of large totals.
    df["paise"] = df["amount"].map(lambda amount: round(float(amount) * 100)).astype(object)

    warnings = warnings or []

    cash_in_paise = sum(df.loc[df["paise"] > 0, "paise"])
    cash_out_paise = -sum(df.loc[df["paise"] < 0, "paise"])
    income_df = df[df["treatment"] == "income"]
    expense_df = df[df["treatment"] == "purchase"]
    refund_df = df[df["treatment"] == "refund"]
    income_paise = sum(income_df["paise"])
    gross_paise = -sum(expense_df["paise"])
    refund_paise = sum(refund_df["paise"])
    expense_paise = gross_paise - refund_paise
    total_income = income_paise / 100
    total_expenses = expense_paise / 100
    net_savings = (income_paise - expense_paise) / 100
    savings_rate = round((income_paise - expense_paise) / income_paise * 100, 1) if income_paise > 0 else None

    account_flows: list[AccountCashFlow] = []
    account_groups = {}
    for _, group in df.groupby(["account_id", "account"], sort=False, dropna=False):
        account_groups.update(dict.fromkeys(group.index, len(account_flows)))
        incoming = sum(group.loc[group["paise"] > 0, "paise"])
        outgoing = -sum(group.loc[group["paise"] < 0, "paise"])
        account_flows.append(AccountCashFlow(str(group["account"].iloc[0]), incoming / 100,
                                            outgoing / 100, (incoming - outgoing) / 100))

    monthly = []
    for period, group in df.groupby("month", sort=True):
        income = sum(group.loc[group["treatment"] == "income", "paise"])
        gross = -sum(group.loc[group["treatment"] == "purchase", "paise"])
        refunds = sum(group.loc[group["treatment"] == "refund", "paise"])
        incoming = sum(group.loc[group["paise"] > 0, "paise"])
        outgoing = -sum(group.loc[group["paise"] < 0, "paise"])
        net_expense = gross - refunds
        savings = income - net_expense
        monthly.append(MonthlySummary(
            month=str(period), month_label=_fmt_month(period), income=income / 100,
            expenses=net_expense / 100, net=savings / 100, gross_expenses=gross / 100,
            refunds=refunds / 100, cash_in=incoming / 100, cash_out=outgoing / 100,
            net_cash_flow=(incoming - outgoing) / 100,
            savings_rate=round(savings / income * 100, 1) if income > 0 else None,
        ))

    # Refunds reduce expenses in the receipt period and their financial category.
    df.loc[df["treatment"] == "refund", "category"] = df.loc[
        df["treatment"] == "refund", "refund_category"
    ]
    financial_expenses = df[df["treatment"].isin(["purchase", "refund"])]
    by_category = []
    for category, group in financial_expenses.groupby("category"):
        gross = -sum(group.loc[group["treatment"] == "purchase", "paise"])
        refunds = sum(group.loc[group["treatment"] == "refund", "paise"])
        by_category.append(CategorySummary(
            category=category, total=(gross - refunds) / 100, count=len(group),
            pct_of_expenses=round(gross / gross_paise * 100, 1) if gross_paise else 0,
            gross_expenses=gross / 100, refunds=refunds / 100,
        ))
    by_category.sort(key=lambda category: category.total, reverse=True)

    # ── Top merchants (expenses, excluding generic transfer patterns) ─────────
    skip_categories = {"UPI & Transfers"}

    merchant_df = (
        expense_df[~expense_df["category"].isin(skip_categories)]
        .groupby(["description", "category"])
        .agg(total=("paise", lambda x: abs(x.sum())), count=("paise", "count"))
        .reset_index()
        .sort_values("total", ascending=False)
        .head(15)
    )

    top_merchants = [
        TopMerchant(
            description=row["description"],
            total=row["total"] / 100,
            count=int(row["count"]),
            category=row["category"],
        )
        for _, row in merchant_df.iterrows()
    ]

    # ── UPI debit breakdown (useful for Indian banks) ─────────────────────────
    upi_df = (
        expense_df[expense_df["category"] == "UPI & Transfers"]
        .groupby("description")
        .agg(total=("paise", lambda x: abs(x.sum())), count=("paise", "count"))
        .reset_index()
        .sort_values("total", ascending=False)
        .head(10)
    )

    upi_debits = [
        TopMerchant(
            description=row["description"],
            total=row["total"] / 100,
            count=int(row["count"]),
            category="UPI & Transfers",
        )
        for _, row in upi_df.iterrows()
    ]

    # ── Daily expense series ──────────────────────────────────────────────────
    daily = -financial_expenses.groupby(financial_expenses["date"].dt.date)["paise"].sum().sort_index()
    daily_expenses = {str(k): v / 100 for k, v in daily.items()}

    # ── Period metadata ───────────────────────────────────────────────────────
    date_from = df["date"].min().strftime("%d %b %Y")
    date_to = df["date"].max().strftime("%d %b %Y")
    total_months = len(monthly)

    # ── Prepare transactions table ────────────────────────────────────────────
    transactions = df[["date", "description", "amount", "type", "category", "account", "treatment"]].copy()
    transactions = transactions.sort_values("date", ascending=False, kind="stable")
    transactions["date"] = transactions["date"].dt.strftime("%d %b %Y")

    return AnalysisResult(
        date_from=date_from,
        date_to=date_to,
        total_months=total_months,
        total_income=round(total_income, 2),
        total_expenses=round(total_expenses, 2),
        net_savings=round(net_savings, 2),
        savings_rate=savings_rate,
        monthly=monthly,
        by_category=by_category,
        top_merchants=top_merchants,
        upi_debits=upi_debits,
        daily_expenses=daily_expenses,
        transactions=transactions,
        warnings=warnings,
        import_review=df.attrs.get("import_review", {}),
        gross_expenses=gross_paise / 100,
        refunds=refund_paise / 100,
        cash_in=cash_in_paise / 100,
        cash_out=cash_out_paise / 100,
        net_cash_flow=(cash_in_paise - cash_out_paise) / 100,
        accounts=account_flows,
        account_groups=account_groups,
    )
