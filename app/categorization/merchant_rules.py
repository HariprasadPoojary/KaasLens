"""Narrow suggestions for remembering a category without copying a bank narration."""

import re

from app.categorization.rule_patterns import pattern_to_regex

# Only suggest recognizable businesses automatically. An unknown word might be a person.
BRANDS = (
    "Swiggy", "Zomato", "Zepto", "DMart", "Instamart", "BigBasket", "Dominos",
    "Uber", "Redbus", "Ola", "Netflix", "BookMyShow", "Amazon", "Groww", "Flipkart",
    "Blinkit", "Myntra", "Spotify", "Hotstar", "Rapido", "Meesho", "Starbucks",
)
GENERIC = set(
    "upi upilite neft imps ach ecs rtgs pos atm bank card payment payments transfer "
    "purchase debit credit refund reversal reversed salary cash online mobile internet "
    "transaction txn ref reference india merchant shop store pay paytm gpay phonepe "
    "razorpay hdfc icici sbi axis kotak account savings from via ltd private".split()
)


def merchant_word(description: str, supplied: str | None = None) -> str:
    """Use only a standalone word outside handles, emails and alphanumeric IDs."""
    words = {w.casefold() for w in re.split(r"[\s/:|,-]+", description)
             if re.fullmatch(r"[A-Za-z]{3,40}", w)}
    if supplied is None:
        return next((brand for brand in BRANDS if brand.casefold() in words), "")
    if supplied.casefold() not in words - GENERIC or not re.fullmatch(r"[A-Za-z]{3,40}", supplied):
        return ""
    return supplied


def matching_rules(rules: list[dict], description: str, direction: str) -> list[str]:
    return [
        f"{i}. {rule['category']}" for i, rule in enumerate(rules, 1)
        if rule["txn_type"] in ("both", direction)
        and any(pattern_to_regex(pattern).search(description) for pattern in rule["patterns"])
    ]


def rule_conflicts(rules: list[dict]) -> list[str]:
    """Find example literals captured by an earlier rule, plus identical regexes."""
    warnings = []
    for i, rule in enumerate(rules):
        for pattern in rule["patterns"]:
            for j, earlier in enumerate(rules[:i]):
                if rule["txn_type"] != earlier["txn_type"] and "both" not in (
                    rule["txn_type"], earlier["txn_type"]
                ):
                    continue
                if pattern in earlier["patterns"] or (
                    not pattern.startswith("re:") and any(
                        pattern_to_regex(p).search(pattern.removeprefix("case:"))
                        for p in earlier["patterns"]
                    )
                ):
                    warnings.append(
                        f"Rule {j + 1} ({earlier['category']}) takes priority over "
                        f"rule {i + 1} ({rule['category']}) for “{pattern}” in the shared direction."
                    )
                    break
    return warnings
