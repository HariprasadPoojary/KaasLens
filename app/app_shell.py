"""Shared local navigation and styles for the plain pages and standalone report."""

from base64 import b64encode
from pathlib import Path

TEMPLATES = Path(__file__).parent / "templates"


def asset(name: str) -> str:
    return (TEMPLATES / name).read_text(encoding="utf-8")


def favicon() -> str:
    encoded = b64encode(asset("favicon.svg").encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


def navigation(current: str = "") -> str:
    nav = asset("navigation.html")
    if current:
        link = f'href="{current}"'
        nav = nav.replace(link, f'{link} aria-current="page"')
    return nav


def page(name: str, current: str = "") -> str:
    html = (
        asset(name)
        .replace("__STYLES__", asset("css/base.css"))
        .replace("__NAV__", navigation(current))
        .replace("__FAVICON__", favicon())
    )
    page_assets = {"index.html": "preview", "settings.html": "settings"}
    if name in page_assets:
        stem = page_assets[name]
        html = html.replace("__PAGE_STYLES__", asset(f"css/{stem}.css"))
        html = html.replace("__PAGE_SCRIPT__", asset(f"js/{stem}.js"))
    return html
