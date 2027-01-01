"""Build a local dashboard with inline Plotly figures and no external resources."""

import re
from html import escape
from pathlib import Path
from textwrap import wrap

import pandas as pd
import plotly.graph_objects as go
from jinja2 import Environment, select_autoescape
from plotly.offline import get_plotlyjs

from app.analysis.analyzer import AnalysisResult
from app.web.app_shell import asset, favicon, navigation, totals_toggle

REPORT_VERSION = "39"

# Match currency-marked amounts in statement text, including Indian digit grouping.
_CURRENCY = r"(?:[₹$€£]|(?<![a-z])(?:INR|Rs\.?|USD|EUR|GBP)(?![a-z]))"
_NUMBER = r"(?:[+−-]\s*)?(?:\d+(?:,\d+)*(?:\.\d+)?|\.\d+)"
_AMOUNT = re.compile(
    rf"({_CURRENCY}\s*\(?{_NUMBER}\)?|(?<!\d){_NUMBER}\s*{_CURRENCY}(?!\s*[\d(+−-]))",
    re.I,
)
COLORS = [
    "#007c71",
    "#4268c1",
    "#d67634",
    "#8654a2",
    "#b94863",
    "#529bb7",
    "#b79631",
    "#647483",
]
INCOME, EXPENSE, SAVINGS = "#008570", "#d76237", "#284e9b"


def _figure(*traces, height: int = 268, **layout) -> dict:
    axis = dict(
        fixedrange=True, automargin=True, zerolinecolor="#90a8b3", gridcolor="#e1eaed"
    )
    fig = go.Figure(data=list(traces))
    fig.update_layout(
        template="none",
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        font=dict(
            family="Segoe UI, Helvetica Neue, sans-serif", size=13, color="#385666"
        ),
        hoverlabel=dict(bgcolor="#123849", font_color="white", namelength=-1),
        height=height,
        margin=dict(l=8, r=14, t=12, b=12),
        showlegend=False,
        xaxis={**axis, "showgrid": False, "nticks": 6},
        yaxis={**axis, "tickprefix": "₹", "tickformat": "~s", "nticks": 6},
        **layout,
    )
    return fig.to_plotly_json()


def _charts(result: AnalysisResult, slices: list[dict]) -> dict:
    months = [m.month_label for m in result.monthly]
    monthly = _figure(
        go.Bar(
            name="Income",
            x=months,
            y=[m.income for m in result.monthly],
            marker_color=INCOME,
            hovertemplate="Income ₹%{y:,.2f}<extra></extra>",
        ),
        go.Bar(
            name="Net expenses",
            x=months,
            y=[m.expenses for m in result.monthly],
            marker_color=EXPENSE,
            hovertemplate="Net expenses ₹%{y:,.2f}<extra></extra>",
        ),
        go.Scatter(
            name="Savings",
            x=months,
            y=[m.net for m in result.monthly],
            mode="lines+markers",
            line=dict(color=SAVINGS, width=3),
            marker_size=8,
            hovertemplate="Savings ₹%{y:,.2f}<extra></extra>",
        ),
        height=292,
        barmode="group",
        hoverdistance=6,
        bargap=0.64 if len(months) == 1 else 0.3,
        bargroupgap=0.1,
        barcornerradius=3,
        hovermode="closest",
    )
    monthly["layout"]["xaxis"].update(type="category", tickangle=0)
    charts = {"monthly": monthly}
    if slices:
        charts["share"] = _figure(
            go.Pie(
                labels=[escape(s["label"]) for s in slices],
                values=[s["value"] for s in slices],
                hole=0.69,
                sort=False,
                direction="clockwise",
                textinfo="none",
                marker=dict(colors=COLORS, line=dict(color="white", width=2)),
                hovertemplate="%{label}<br>₹%{value:,.2f} (%{percent})<extra></extra>",
            ),
            height=184,
            annotations=[dict(text="Purchases", showarrow=False, font_size=13)],
        )
    if result.daily_expenses:
        days = list(result.daily_expenses)
        charts["daily"] = _figure(
            go.Scatter(
                x=days,
                y=list(result.daily_expenses.values()),
                mode="lines+markers" if len(days) <= 60 else "lines",
                marker_size=7,
                fill="tozeroy",
                fillcolor="rgba(38,86,174,.10)",
                line=dict(color=SAVINGS, width=2),
                hovertemplate="%{x|%d %b %Y}<br>₹%{y:,.2f}<extra></extra>",
            ),
            height=min(440, max(268, 40 * len(result.by_category))),
            hovermode="x",
        )
        charts["daily"]["layout"]["xaxis"].update(type="date", tickformat="%d %b<br>%Y")
        if len(days) == 1:
            charts["daily"]["layout"]["xaxis"].update(tickvals=days, tickmode="array")

        cats = result.by_category[:12]
        labels = [escape(c.category) for c in cats]

        def axis_label(label: str) -> str:
            parts = wrap(label, width=16)
            if len(parts) > 2:
                parts = [parts[0], parts[1][:15] + "…"]
            return "<br>".join(escape(part) for part in parts)

        net = _figure(
            go.Bar(
                x=[c.total for c in cats],
                y=list(range(len(cats))),
                orientation="h",
                marker_color=[EXPENSE if c.total >= 0 else INCOME for c in cats],
                customdata=labels,
                hovertemplate="%{customdata}<br>₹%{x:,.2f}<extra></extra>",
            ),
            height=max(205, 44 * len(cats) + 52),
            bargap=0.46,
            barcornerradius=4,
        )
        net["layout"]["xaxis"].update(
            tickprefix="₹", tickformat="~s", showgrid=True, rangemode="tozero"
        )
        net["layout"]["yaxis"] = dict(
            tickmode="array",
            tickvals=list(range(len(cats))),
            autorange="reversed",
            ticktext=[axis_label(c.category) for c in cats],
            ticklabelstandoff=8,
            fixedrange=True,
            automargin=True,
            showgrid=False,
            zeroline=False,
        )
        charts["net"] = net
    return charts


def render_report(
    result: AnalysisResult,
    session_id: str | None = None,
    private: bool = False,
) -> str:
    """Render a self-contained report without writing to disk."""
    rows = result.transactions.copy()
    rows["date_iso"] = pd.to_datetime(rows["date"], format="%d %b %Y").dt.strftime(
        "%Y-%m-%d"
    )
    uncategorized = int(rows["category"].isin(["Other", "Other Income"]).sum())
    purchases = sorted(
        (c for c in result.by_category if c.gross_expenses > 0),
        key=lambda c: -c.gross_expenses,
    )
    slices = [
        dict(label=c.category, value=c.gross_expenses, categories=[c.category])
        for c in purchases[:7]
    ]
    if len(purchases) > 7:
        rest = purchases[7:]
        slices.append(
            dict(
                label="Remaining categories",
                categories=[c.category for c in rest],
                value=sum(round(c.gross_expenses * 100) for c in rest) / 100,
            )
        )

    env = Environment(autoescape=select_autoescape(["html"]))
    # Split before escaping so Jinja treats every part as plain text.
    env.filters["amount_parts"] = _AMOUNT.split
    template = env.from_string(asset("report.html"))
    peak = max(
        result.daily_expenses, key=lambda day: result.daily_expenses[day], default=None
    )
    return template.render(
        peak=peak,
        peak_label=pd.Timestamp(peak).strftime("%d %b %Y") if peak else "",
        result=result,
        report_version=REPORT_VERSION,
        plotly_js=get_plotlyjs(),
        styles=asset("css/base.css")
        + asset("css/report.css")
        + asset("css/period_view.css"),
        script="\n".join(
            asset(f"js/{name}.js")
            for name in ("periods", "period_dashboard", "period_view", "report")
        ),
        editor=asset("js/rule_actions.js") + asset("js/editor.js")
        if session_id
        else "",
        totals_toggle=totals_toggle("report"),
        navigation=navigation("/report"),
        favicon=favicon(),
        table_transactions=rows,
        table_categories=sorted(rows["category"].dropna().unique()),
        charts=_charts(result, slices),
        slices=slices,
        colors=COLORS,
        review_url=f"/review/{session_id}" if session_id and uncategorized else None,
        uncategorized_count=uncategorized,
        session_id=session_id,
        private=private,
    )


def generate_report(
    result: AnalysisResult,
    output_path: str,
    session_id: str | None = None,
) -> str:
    """Render and save a standard report, including standalone CLI reports."""
    Path(output_path).write_text(render_report(result, session_id), encoding="utf-8")
    return output_path
