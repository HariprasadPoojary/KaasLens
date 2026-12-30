"""Validate the saved choices that reference a report's confirmed transactions."""

import re
from datetime import date

import pandas as pd

from app.analysis.financial_treatment import ensure_treatments


def current_choices(frame: pd.DataFrame, choices: dict) -> dict:
    """Remove references invalidated by review, retaining independent choices."""
    df = ensure_treatments(frame)
    salary = df[
        df["category"].eq("Salary")
        & df["type"].eq("credit")
        & df["treatment"].eq("income")
        & df["amount"].gt(0)
    ]
    eligible = {
        str(idx): stamp.strftime("%Y-%m") for idx, stamp in salary["date"].items()
    }
    months = set(eligible.values())
    mode = choices["mode"]
    if mode == "salary" and (
        not months
        or df["date"].min().strftime("%Y-%m") == df["date"].max().strftime("%Y-%m")
    ):
        mode = "calendar"
    boundaries = []
    seen = months.copy()
    if months:
        first, last = min(months), max(months)
        for day in choices["corrections"]:
            month = day[:7]
            if first < month < last and month not in seen:
                boundaries.append(day)
                seen.add(month)
    return {
        "mode": mode,
        "primary": {
            month: idx
            for month, idx in choices["primary"].items()
            if eligible.get(idx) == month
        },
        "allocations": {
            idx: move for idx, move in choices["allocations"].items() if idx in eligible
        },
        "opening": choices["opening"],
        "corrections": boundaries,
    }


def valid_choices(frame: pd.DataFrame, choices: object) -> bool:
    if not isinstance(choices, dict):
        return False
    opening = choices.get("opening")
    primary = choices.get("primary")
    allocations = choices.get("allocations")
    corrections = choices.get("corrections")
    if (
        choices.get("mode") not in ("calendar", "budget", "salary")
        or not isinstance(opening, str)
        or not isinstance(primary, dict)
        or not all(isinstance(idx, str) for idx in primary.values())
        or not isinstance(allocations, dict)
        or not all(isinstance(move, bool) for move in allocations.values())
        or not isinstance(corrections, list)
    ):
        return False
    if opening:
        if not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,2})?", opening):
            return False
        whole, _, fraction = opening.partition(".")
        if int(whole + fraction.ljust(2, "0")) > 2**53 - 1:
            return False
    try:
        if not all(
            isinstance(d, str) and date.fromisoformat(d).isoformat() == d
            for d in corrections
        ):
            return False
    except ValueError:
        return False
    return current_choices(frame, choices) == choices


def reviewed_session(data: dict, frame: pd.DataFrame) -> dict:
    """Invalidate stale tabs even if this is the first review of a legacy report."""
    state = data.get("periods", {})
    updated = {**state, "revision": state.get("revision", 0) + 1}
    if choices := state.get("choices"):
        updated["choices"] = current_choices(frame, choices)
        if choices != updated["choices"]:
            updated["stale"] = True
    return {**data, "df": frame, "periods": updated}
