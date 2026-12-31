"""
Rules store — persistent categorization rules backed by data/rules.json.

Priority: data/rules.json (user customized) → const.py (defaults)

Any time the user edits rules via the UI, they're saved here.
The categorizer always reads from here, so changes take effect immediately
on the next analysis run without restarting the server.
"""

import json
import re

from app.categorization.rule_patterns import pattern_to_regex
from app.const import CATEGORY_RULES, DATA_ROOT

DATA_DIR = DATA_ROOT / "data"
RULES_FILE = DATA_DIR / "rules.json"


def get_rules_as_dicts() -> list[dict]:
    """Keep the original rule order and optional source when editing in Settings."""
    if RULES_FILE.exists():
        try:
            return validated_rules(json.loads(RULES_FILE.read_text(encoding="utf-8")))
        except ValueError, OSError:
            print("[rules_store] Failed to load rules.json, using defaults.")
    return [{"category": c, "patterns": p, "txn_type": t} for c, p, t in CATEGORY_RULES]


def get_rules(*, refund_fallback: bool = False) -> list[tuple[str, list[str], str]]:
    """Debit-only merchant corrections must never be inferred for credit refunds."""
    return [
        (rule["category"], rule["patterns"], rule["txn_type"])
        for rule in get_rules_as_dicts()
        if not (
            refund_fallback
            and rule.get("source") == "merchant"
            and rule["txn_type"] == "debit"
        )
    ]


def get_category_names() -> list[str]:
    """Return sorted list of unique category names."""
    return sorted({c for c, _, _ in get_rules()})


def validated_rules(rules: object) -> list[dict]:
    """Normalize a draft without writing it so previews use the same validation as saves."""
    if not isinstance(rules, list):
        raise ValueError("Rules must be a list.")

    normalized: list[dict[str, str | list[str]]] = []
    for index, rule in enumerate(rules, start=1):
        if not isinstance(rule, dict):
            raise ValueError(f"Rule {index} must be an object.")
        category = rule.get("category")
        if not isinstance(category, str) or not category.strip():
            raise ValueError(f"Rule {index} must have a non-empty category.")
        patterns = rule.get("patterns", [])
        if not isinstance(patterns, list) or any(
            not isinstance(p, str) for p in patterns
        ):
            raise ValueError(
                f"Patterns for rule '{category}' must be a list of strings."
            )
        for pattern in patterns:
            try:
                pattern_to_regex(pattern)
            except (re.error, ValueError, TypeError) as error:
                raise ValueError(
                    f"Rule '{category}' has invalid pattern '{pattern}': {error}"
                ) from None
        txn_type = rule.get("txn_type", "both")
        if txn_type not in ("credit", "debit", "both"):
            txn_type = "both"
        normalized.append(
            {"category": category.strip(), "patterns": patterns, "txn_type": txn_type}
        )

        if rule.get("source") == "merchant":
            normalized[-1]["source"] = "merchant"

    return normalized


def save_rules(rules: list[dict]) -> None:
    normalized = validated_rules(rules)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temp = RULES_FILE.with_suffix(".tmp")
    temp.write_text(
        json.dumps(normalized, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    temp.replace(RULES_FILE)


def reset_to_defaults() -> None:
    """Delete rules.json, reverting to const.py defaults."""
    if RULES_FILE.exists():
        RULES_FILE.unlink()
