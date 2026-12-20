"""Shared local navigation and styles for the plain pages and standalone report."""

from pathlib import Path

TEMPLATES = Path(__file__).parent / "templates"


def asset(name: str) -> str:
    return (TEMPLATES / name).read_text(encoding="utf-8")


def navigation(current: str = "") -> str:
    nav = asset("navigation.html")
    if current:
        link = f'href="{current}"'
        nav = nav.replace(link, f'{link} aria-current="page"')
    return nav


def page(name: str, current: str = "") -> str:
    return (
        asset(name)
        .replace("__STYLES__", asset("base.css"))
        .replace("__NAV__", navigation(current))
    )
