import os
import sys
from pathlib import Path

# Keep application resources and local data anchored to the project root.
APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent
TEMPLATES_DIR = APP_DIR / "templates"


def data_root() -> Path:
    """Resolve the profile independently of the bundled templates."""
    if profile := os.getenv("KAASLENS_DATA_DIR"):
        return Path(profile).expanduser().resolve()
    if not getattr(sys, "frozen", False) and os.getenv("KAASLENS_DESKTOP") != "1":
        return PROJECT_DIR
    if sys.platform == "win32":
        base = Path(os.environ["LOCALAPPDATA"])
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.getenv("XDG_DATA_HOME", ""))
        if not base.is_absolute():
            base = Path.home() / ".local" / "share"
    return base / "KaasLens"


DATA_ROOT = data_root()

# Column aliases shared by CSV and workbook readers (case-insensitive).
DATE_ALIASES = [
    "Tran Date",
    "Transaction Date",
    "Txn Date",
    "Transaction Dt",
    "Posting Date",
    "Post Date",
    "Date",
    "Value Date",
    "Value Dt",
]
DESCRIPTION_ALIASES = [
    "PARTICULARS",
    "Details",
    "Description",
    "Narration",
    "Transaction Particulars",
    "Transaction Remarks",
    "Remarks",
    "Transaction Description",
    "Transaction Description / Particulars",
    "Name",
]
DEBIT_ALIASES = [
    "Debit",
    "Withdrawal",
    "Withdrawals",
    "Withdrawal Amount",
    "Withdrawal Amt",
    "Debit Amount",
    "Withdrawn Amount",
    "Dr Amount",
    "DR",
]
CREDIT_ALIASES = [
    "Credit",
    "Deposit",
    "Deposits",
    "Deposit Amount",
    "Deposit Amt",
    "Credit Amount",
    "Amount Deposited",
    "Cr Amount",
    "CR",
]
BALANCE_ALIASES = [
    "Balance",
    "BAL",
    "Closing Balance",
    "Running Balance",
    "Ledger Balance",
]
AMOUNT_ALIASES = ["Amount", "Transaction Amount", "Txn Amount"]
DIRECTION_ALIASES = [
    "Type",
    "Transaction Type",
    "Debit/Credit",
    "Dr/Cr",
    "Cr/Dr",
    "Direction",
    "D/C",
]
REFERENCE_ALIASES = [
    "Transaction ID",
    "Transaction Reference",
    "Transaction Ref",
    "Reference Number",
    "Reference No",
    "Ref No/Cheque No",
    "Ref No",
    "UTR",
    "CHQNO",
]
ACCOUNT_ALIASES = ["Account Number", "Account No", "Account", "A/C No"]
BANK_ALIASES = ["Bank", "Bank Name"]

# Upload limits for the web interface, measured in bytes unless noted otherwise.
MAX_UPLOAD_FILES = 10
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024
MAX_REQUEST_SIZE_BYTES = 50 * 1024 * 1024

# Expire local session pickles and generated reports after this many days.
ARTIFACT_RETENTION_DAYS = 180
PRIVATE_IDLE_SECONDS = 15 * 60
MAX_PRIVATE_SESSIONS = 4

# ── Category rules: (category, [patterns], transaction_type) ──────────────────
#
# Pattern syntax:
#   plain text        → case-insensitive substring match  (default, recommended)
#   case:Text         → case-sensitive substring match
#   re:\bword\b       → raw regex, case-insensitive
#   re:case:[A-Z]+    → raw regex, case-sensitive
#
# Order matters — first match wins.
# transaction_type: "credit", "debit", or "both"
#
INCOME_CATEGORIES = frozenset({"Income", "Other Income", "Salary"})

CATEGORY_RULES: list[tuple[str, list[str], str]] = [
    # Explicit payroll descriptions take priority over generic payment rails.
    ("Salary", [r"re:(?<![a-z])salary(?![a-z])"], "credit"),
    (
        "Income",
        [
            r"ACH-CR",
            r"IMPS/P2A",
            r"MBB-TD/",
            r"NEFT",
            r"UPI/CR",
            r"SB:",
        ],
        "credit",
    ),
    # Housing
    (
        "Housing",
        [
            r"rent",
        ],
        "debit",
    ),
    # Groceries
    (
        "Groceries",
        [
            r"Zepto",
            r"DMart",
            r"Instamart",
            r"BigBasket",
            r"market",
        ],
        "debit",
    ),
    # Dining & Restaurants
    (
        "Dining",
        [
            r"restaurant",
            r"cafe",
            r"Zomato",
            r"Dominos",
            r"Swiggy",
        ],
        "debit",
    ),
    # Transport
    (
        "Transport",
        [
            r"uber",
            r"Redbus",
            r"Ola",
            r"Cab",
        ],
        "debit",
    ),
    # Utilities
    (
        "Utilities",
        [
            r"electric",
            r"gas bill",
            r"water bill",
            r"internet",
            r"broadband",
            r"phone",
            r"mobile",
        ],
        "debit",
    ),
    # Subscriptions & Entertainment
    (
        "Subscriptions & Entertainment",
        [
            r"netflix",
            r"DISTRICT",
            r"bookmyshow",
        ],
        "debit",
    ),
    # Shopping
    (
        "Shopping",
        [
            r"amazon",
            r"CreditCard Payment",
        ],
        "debit",
    ),
    # ATM & Cash
    (
        "Cash & ATM",
        [
            r"ATMCard",
        ],
        "debit",
    ),
    # Income already handles UPI/CR and NEFT credits.
    ("UPI & Transfers", [r"UPI/CR", r"NEFT/"], "debit"),
    ("UPI & Transfers", [r"RAZORPAY/", r"UPILITE"], "both"),
    # Investments
    (
        "Investments",
        [
            r"Mutual Funds",
            r"Groww",
            r"PPF",
            r"RD/",
            r"ACH-DR-Groww",
            r"LIC OF INDIA",
            r"WEALTHYIN CUSTOMER",
            r"gold",
        ],
        "debit",
    ),
    # EMI
    (
        "EMI",
        [
            r"_EMI_",
        ],
        "debit",
    ),
]
