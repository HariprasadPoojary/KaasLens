import os
import sys
import webbrowser

sys.path.insert(0, "app")

from app.analysis.analyzer import analyze
from app.categorization.categorizer import categorize_dataframe
from app.statements.parser import parse_csv
from app.web.report_builder import generate_report

# Run from the repository root with the invented example statement.
AXIS_CSV_PATH = "tests/fixtures/axis_reversed_columns.csv"
OUTPUT = "reports/synthetic-example.html"

# Run the pipeline
result = parse_csv(AXIS_CSV_PATH)
if result.review_required:
    raise SystemExit("Statement requires review before analysis. Open the web app to resolve it.")
print(
    f"✅ Parsed {result.row_count} transactions ({result.date_range[0]} → {result.date_range[1]})"
)

df = categorize_dataframe(result.df)
print(f"✅ Categorized — uncategorized: {len(df[df['category'].isin(['Other', 'Other Income'])])}")

analysis = analyze(df, result.warnings)
print(
    f"✅ Analyzed — income: ₹{analysis.total_income:,.0f}, expenses: ₹{analysis.total_expenses:,.0f}"
)

os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
generate_report(analysis, OUTPUT)
print(f"✅ Report saved → {OUTPUT}")

# Open it automatically
webbrowser.open(f"file://{os.path.abspath(OUTPUT)}")
