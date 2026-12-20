"""Local account registrations; statement ownership is always explicitly assigned."""

import json
import re
import uuid
from pathlib import Path


def load_accounts(directory: Path) -> list[dict[str, str]]:
    path = directory / "accounts.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def save_account(directory: Path, body: object, identifier: str | None = None) -> list[dict[str, str]]:
    accounts = load_accounts(directory)
    if identifier is not None and not any(account["id"] == identifier for account in accounts):
        raise ValueError("Account registration not found.")
    if body is None and identifier is not None:
        accounts = [account for account in accounts if account["id"] != identifier]
    else:
        if not isinstance(body, dict):
            raise ValueError("Enter account details.")
        details = {}
        for key, label in (("nickname", "Nickname"), ("bank", "Bank"), ("masked_number", "Masked number")):
            value = body.get(key)
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > 80:
                raise ValueError(f"{label} is required (up to 80 characters).")
            details[key] = value.strip()
        if not re.fullmatch(r"[*Xx•]{2,12}[0-9]{1,4}", details["masked_number"]):
            raise ValueError("Use a masked number such as ****1234 (at most four visible digits).")
        details["masked_number"] = "****" + re.sub(r"[^0-9]", "", details["masked_number"])
        if identifier is None:
            if len(accounts) >= 100:
                raise ValueError("At most 100 accounts can be registered.")
            accounts.append({"id": uuid.uuid4().hex, **details})
        else:
            accounts = [
                {"id": identifier, **details} if account["id"] == identifier else account
                for account in accounts
            ]
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "accounts.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(accounts, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return accounts


def account_label(account: dict[str, str]) -> str:
    return f"{account['nickname']} · {account['bank']} · {account['masked_number']}"
