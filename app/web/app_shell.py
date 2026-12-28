"""Shared local navigation and styles for the plain pages and standalone report."""

from base64 import b64encode

from app.const import TEMPLATES_DIR


def asset(name: str) -> str:
    return (TEMPLATES_DIR / name).read_text(encoding="utf-8")


def favicon() -> str:
    encoded = b64encode(asset("favicon.svg").encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


def navigation(current: str = "") -> str:
    home = "#top" if current == "/" else "/"
    nav = (
        asset("navigation.html")
        .replace("__HOME__", home)
        .replace("__FAVICON__", favicon())
    )
    if current:
        link = f'<a href="{home if current == "/" else current}"'
        nav = nav.replace(link, f'{link} aria-current="page"')
    return nav.replace("__NAV_SCRIPT__", asset("js/navigation.js"))


def totals_toggle(target: str) -> str:
    return asset("totals_toggle.html").replace("__TARGET__", target)


def page(name: str, current: str = "") -> str:
    html = (
        asset(name)
        .replace("__STYLES__", asset("css/base.css"))
        .replace("__NAV__", navigation(current))
        .replace("__FAVICON__", favicon())
    )
    if name in {"index.html", "reports.html"}:
        html = html.replace("__TOTALS_TOGGLE__", totals_toggle("recent-sessions"))
    if name in {"review.html", "treatment.html"}:
        script = name.removesuffix(".html")
        return html.replace("__PAGE_SCRIPT__", asset(f"js/{script}.js"))
    page_assets = {
        "index.html": ("preview", "preview"),
        "reports.html": ("preview", "history"),
        "settings.html": ("settings", "settings"),
    }
    if name == "index.html":
        html = html.replace("__RESUME_SCRIPT__", asset("js/resume.js"))
    if name in page_assets:
        styles, script = page_assets[name]
        html = html.replace("__PAGE_STYLES__", asset(f"css/{styles}.css"))
        html = html.replace("__PAGE_SCRIPT__", asset(f"js/{script}.js"))
    return html
