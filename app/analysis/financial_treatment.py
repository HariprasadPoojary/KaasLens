"""Deterministic transfer suggestions and financial treatment of signed transactions."""

import re

import pandas as pd

from app.categorization.categorizer import categorize_dataframe
from app.const import INCOME_CATEGORIES


def ordinary_treatment(amount: float) -> str:
    return "income" if amount > 0 else "purchase" if amount < 0 else "neutral"


def default_treatment(amount: float, description: str) -> str:
    if amount > 0 and re.search(
        r"\b(?:refund(?:ed|s)?|reversals?|reversed)\b", description, re.I
    ):
        return "refund"
    return ordinary_treatment(amount)


def valid_treatments(amount: float) -> tuple[str, ...]:
    if amount > 0:
        return ("income", "transfer", "refund")
    if amount < 0:
        return ("purchase", "transfer")
    return ("neutral",)


def reference_for_transfer(row: pd.Series) -> str:
    reference = str(row.get("reference") or "").strip().casefold()
    if len(reference) >= 6 and any(char.isdigit() for char in reference):
        return reference
    # UPI and IMPS narrations often carry a numeric transaction reference.
    match = re.search(
        r"\b(?:upi|imps)[ /:-]+(?:[a-z]{2,3}[ /:-]+)?(\d{10,18})\b",
        str(row["description"]),
        re.I,
    )
    return match[1] if match else ""


def transfer_groups(frame: pd.DataFrame) -> list[tuple[list[int], bool]]:
    """Only explicitly assigned, distinct owned accounts can qualify.

    A unique reference/amount pair posted within three days is strong evidence.
    Same-day amount matches without that evidence require a human decision.
    """
    if frame.empty or "account_id" not in frame:
        return []
    known = frame[(frame["account_id"] != "") & (frame["amount"] != 0)].copy()
    if known.empty:
        return []
    known["transfer_reference"] = known.apply(reference_for_transfer, axis=1)
    known["absolute_paise"] = known["amount"].map(lambda value: abs(round(value * 100)))
    groups: list[tuple[list[int], bool]] = []
    matched: set[int] = set()
    referenced = known[known["transfer_reference"] != ""]
    reference_keys = ["transfer_reference", "absolute_paise"]
    referenced = referenced[referenced.duplicated(subset=reference_keys, keep=False)]
    for _, group in referenced.groupby(reference_keys, sort=False):
        group = group.sort_values("date")
        # References can be reused after unrelated posting periods. Nearby
        # repeats are ambiguous and require a decision rather than pairing greedily.
        clusters = group["date"].diff().dt.days.gt(3).cumsum()
        for _, cluster in group.groupby(clusters):
            if (
                cluster["account_id"].nunique() < 2
                or not cluster["amount"].min() < 0 < cluster["amount"].max()
            ):
                continue
            indices = cluster.index.tolist()
            groups.append((indices, len(cluster) == 2))
            matched.update(indices)
    remaining = known.drop(index=list(matched))
    amount_keys = ["date", "absolute_paise"]
    remaining = remaining[remaining.duplicated(subset=amount_keys, keep=False)]
    for _, group in remaining.groupby(amount_keys, sort=False):
        if (
            group["account_id"].nunique() < 2
            or not group["amount"].min() < 0 < group["amount"].max()
        ):
            continue
        # Even if some rows share the same account, present the entire group
        # so the user can resolve repeated equal amounts explicitly.
        groups.append((group.index.tolist(), False))
    return groups


def ensure_treatments(frame: pd.DataFrame) -> pd.DataFrame:
    """Support existing saved reports and direct upload callers."""
    frame = frame.copy()
    if "account_id" not in frame:
        frame["account_id"] = ""
    if "account" not in frame:
        frame["account"] = "Unassigned"
    if "treatment" not in frame:
        frame["treatment"] = [
            default_treatment(amount, description)
            for amount, description in zip(frame["amount"], frame["description"])
        ]
    if "refund_category" not in frame:
        frame["refund_category"] = ""
    missing = frame["treatment"].eq("refund") & frame["refund_category"].eq("")
    if missing.any():
        refunds = frame.loc[missing].copy()
        # A merchant rule scoped to debit can still identify a refund's expense category.
        refunds["type"] = "debit"
        refunds["amount"] = -refunds["amount"]
        matched = categorize_dataframe(refunds, refund_fallback=True)["category"]
        existing = refunds["category"]
        fallback = INCOME_CATEGORIES | {"Other"}
        matched = existing.where(
            ~existing.isin(fallback | {"UPI & Transfers"}), matched
        )
        frame.loc[missing, "refund_category"] = matched.mask(
            matched.isin(fallback), "Unallocated refunds"
        )
    return frame
