"""
FastAPI app — financial analyzer web interface.

Routes:
  GET  /                      → upload UI (with date range filter)
  POST /analyze               → process CSV(s), return report URL
  GET  /report/{id}           → serve generated HTML report
  GET  /review/{id}           → uncategorized transaction review UI
  POST /review/{id}           → apply reclassifications, regenerate report
  GET  /settings              → category editor UI
  GET  /api/rules             → return rules as JSON
  POST /api/rules             → save rules
  POST /api/rules/reset       → reset rules to defaults
"""

import asyncio
import json
import os
import pickle
import re
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from html import escape
from pathlib import Path
from typing import AsyncIterator, cast

import pandas as pd
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from jinja2 import Environment, select_autoescape
from python_multipart.exceptions import MultipartParseError
from starlette.datastructures import FormData, UploadFile
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import const
from app.analysis.accounts import load_accounts, save_account
from app.analysis.analyzer import AnalysisResult, analyze
from app.analysis.financial_treatment import ensure_treatments, valid_treatments
from app.analysis.report_preferences import reviewed_session, valid_choices
from app.categorization.categorizer import categorize_dataframe
from app.categorization.merchant_rules import (
    matching_rules,
    merchant_word,
    rule_conflicts,
)
from app.categorization.rules_store import (
    get_category_names,
    get_rules_as_dicts,
    reset_to_defaults,
    save_rules,
    validated_rules,
)
from app.statements.excel_importer import SUPPORTED_EXTENSIONS, parse_statement_content
from app.statements.import_review import (
    MAX_DRAFT_BYTES,
    MAX_SOURCE_ROWS,
    DraftLimitError,
    Preview,
    expire_previews,
    get_preview,
    parse_range,
    previews,
    read_file,
    store_preview,
)
from app.statements.parser import merge_statements
from app.web.app_shell import asset, page
from app.web.report_builder import REPORT_VERSION, generate_report, render_report

# ── Directories ───────────────────────────────────────────────────────────────

BASE_DIR = const.DATA_ROOT
BASE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
UPLOAD_DIR = BASE_DIR / "uploads"
REPORT_DIR = BASE_DIR / "reports"
SESSION_DIR = BASE_DIR / "sessions"
DATA_DIR = BASE_DIR / "data"

for d in (UPLOAD_DIR, REPORT_DIR, SESSION_DIR, DATA_DIR):
    d.mkdir(exist_ok=True)


def _valid_retention(value: object) -> bool:
    return type(value) is int and 1 <= value <= 36500


def retention_days() -> int:
    try:
        days = json.loads((DATA_DIR / "settings.json").read_text(encoding="utf-8"))[
            "retention_days"
        ]
        if _valid_retention(days):
            return days
    except OSError, ValueError, KeyError, TypeError:
        pass
    return const.ARTIFACT_RETENTION_DAYS


def cleanup_interrupted_uploads() -> None:
    """Remove raw upload copies from older versions, before accepting requests."""
    if UPLOAD_DIR.is_dir():
        for path in UPLOAD_DIR.iterdir():
            if (
                re.fullmatch(r"[0-9a-f]{10}_[0-9]+\.(csv|xls|xlsx)", path.name)
                and path.is_file()
                and not path.is_symlink()
            ):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass


def cleanup_expired_artifacts(now: float | None = None) -> None:
    """Remove expired app-generated sessions and reports from their own folders."""
    cutoff = (time.time() if now is None else now) - retention_days() * 86400
    session_pattern = re.compile(r"(?:[0-9a-f]{10}|[0-9a-f]{32})\.pkl")
    report_pattern = re.compile(r"report_(?:[0-9a-f]{10}|[0-9a-f]{32})\.html")

    if SESSION_DIR.is_dir():
        for session_path in SESSION_DIR.iterdir():
            if (
                not session_pattern.fullmatch(session_path.name)
                or not session_path.is_file()
                or session_path.is_symlink()
            ):
                continue
            try:
                expired = session_path.stat().st_mtime < cutoff
            except OSError:
                continue
            if expired:
                session_id = session_path.stem
                matching_report = REPORT_DIR / f"report_{session_id}.html"
                try:
                    if not matching_report.is_symlink():
                        matching_report.unlink(missing_ok=True)
                    session_path.unlink(missing_ok=True)
                except OSError:
                    continue

    if REPORT_DIR.is_dir():
        for report_path in REPORT_DIR.iterdir():
            if (
                not report_pattern.fullmatch(report_path.name)
                or not report_path.is_file()
                or report_path.is_symlink()
            ):
                continue
            try:
                # The saved normalized session is authoritative when both files exist.
                session_id = report_path.stem.removeprefix("report_")
                if (SESSION_DIR / f"{session_id}.pkl").is_file():
                    continue
                if report_path.stat().st_mtime < cutoff:
                    report_path.unlink(missing_ok=True)
            except OSError:
                continue


@dataclass
class PrivateSession:
    data: dict
    html: str
    touched: float = field(default_factory=time.monotonic)


private_sessions: dict[str, PrivateSession] = {}

# Filter text may identify a transaction. Keep it out of URLs, disk and browser
# storage. Only an opaque, single-use handle travels in the history entry.
report_returns: dict[str, tuple[str, float, str]] = {}


def expire_returns() -> None:
    now = time.monotonic()
    for key, (_, deadline, _) in list(report_returns.items()):
        if deadline <= now:
            del report_returns[key]


def expire_private_sessions(now: float | None = None) -> None:
    current = time.monotonic() if now is None else now
    for identifier, session in list(private_sessions.items()):
        if current - session.touched >= const.PRIVATE_IDLE_SECONDS:
            del private_sessions[identifier]


def _private_session(session_id: str) -> PrivateSession | None:
    expire_private_sessions()
    session = private_sessions.get(session_id)
    if session is not None:
        session.touched = time.monotonic()
    return session


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Run retention cleanup at startup, outside active request handling."""
    cleanup_expired_artifacts()
    cleanup_interrupted_uploads()
    previews.clear()
    private_sessions.clear()

    async def cleanup_reviews():
        while True:
            await asyncio.sleep(30)
            expire_returns()
            expire_previews()
            expire_private_sessions()
            cleanup_expired_artifacts()

    task = asyncio.create_task(cleanup_reviews())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        previews.clear()
        private_sessions.clear()
        report_returns.clear()


app = FastAPI(title="KaasLens", lifespan=lifespan)


class RequestSizeLimitMiddleware:
    """Reject oversized analyze requests before multipart parsing or disk writes."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or not (
                scope["path"] in {"/analyze", "/preview"}
                or scope["path"].startswith("/preview/")
                or scope["path"].endswith("/periods")
            )
            or scope["method"] != "POST"
        ):
            await self.app(scope, receive, send)
            return

        max_bytes = (
            MAX_DRAFT_BYTES
            if scope["path"].endswith("/drafts")
            else const.MAX_REQUEST_SIZE_BYTES
        )
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        content_length = headers.get(b"content-length")
        if content_length:
            try:
                if int(content_length) > max_bytes:
                    await self._reject(scope, receive, send, max_bytes)
                    return
            except ValueError:
                pass

        messages: list[Message] = []
        total_bytes = 0
        while True:
            message = await receive()
            messages.append(message)
            if message["type"] == "http.disconnect":
                break
            if message["type"] == "http.request":
                total_bytes += len(message.get("body", b""))
                if total_bytes > max_bytes:
                    await self._reject(scope, receive, send, max_bytes)
                    return
                if not message.get("more_body", False):
                    break

        async def replay_body() -> Message:
            if messages:
                return messages.pop(0)
            return await receive()

        await self.app(scope, replay_body, send)

    @staticmethod
    async def _reject(
        scope: Scope, receive: Receive, send: Send, max_bytes: int
    ) -> None:
        response = JSONResponse(
            status_code=413,
            content={
                "error": (
                    "Upload request is too large. The maximum total request size is "
                    f"{max_bytes} bytes."
                )
            },
        )
        await response(scope, receive, send)


app.add_middleware(RequestSizeLimitMiddleware)


@app.middleware("http")
async def protect_responses(request: Request, call_next):
    # Compare with the listening socket, never a forwarded host. Reject browser
    # requests from other sites (including another port) before reading a body.
    server_host, port = request.scope["server"]
    suffix = "" if port == 80 else f":{port}"
    host = request.headers.get("host")
    if host not in {f"{server_host}{suffix}", f"localhost{suffix}"}:
        return JSONResponse({"error": "Invalid local address."}, status_code=400)
    if any(
        origin != f"http://{host}" for origin in request.headers.getlist("origin")
    ) or (
        request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}
        and request.method not in {"GET", "HEAD"}
    ):
        return JSONResponse(
            {"error": "Open KaasLens directly to continue."}, status_code=403
        )
    try:
        response = await call_next(request)
    except Exception:
        # Unhandled parser or rendering exceptions may contain financial data.
        # Return a generic error without forwarding an exception to ASGI logging.
        if request.url.path.startswith(
            ("/preview", "/analyze", "/report/", "/review/", "/treatment/")
        ):
            response = JSONResponse(
                status_code=500,
                content={
                    "error": "Could not process this statement or report. Please try again."
                },
            )
        else:
            raise
    # History navigation can reuse stale copies even with no-cache. Reopen
    # reports from the current local session after corrections and rule edits.
    if "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


class MemoryMultipartParser(MultiPartParser):
    async def parse(self) -> FormData:
        # RequestSizeLimitMiddleware bounds the entire multipart body before parsing.
        self.spool_max_size = const.MAX_REQUEST_SIZE_BYTES + 1
        try:
            form = await super().parse()
            # An incomplete part is not included in FormData and must be closed too.
            returned_files = {
                value.file
                for _, value in form.multi_items()
                if isinstance(value, UploadFile)
            }
            if any(
                file not in returned_files for file in self._files_to_close_on_error
            ):
                raise MultiPartException("Incomplete multipart upload.")
            return form
        except BaseException:
            for file in self._files_to_close_on_error:
                file.close()
            raise


async def _upload_form(request: Request, max_files: int) -> FormData:
    if (
        request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        != "multipart/form-data"
    ):
        return await request.form(max_files=max_files)
    try:
        return await MemoryMultipartParser(
            request.headers, request.stream(), max_files=max_files
        ).parse()
    except MultiPartException as exc:
        raise HTTPException(status_code=400, detail=exc.message) from None
    except MultipartParseError:
        raise HTTPException(
            status_code=400, detail="Invalid multipart upload."
        ) from None


def _mode(value: object) -> str:
    if value is None:
        return "standard"
    if value not in ("standard", "private"):
        raise ValueError("Choose standard or private analysis mode.")
    return str(value)


# ── Session helpers ───────────────────────────────────────────────────────────


def _load_session(session_id: str) -> dict | None:
    if not re.fullmatch(r"[0-9a-f]{10}|[0-9a-f]{32}", session_id):
        return None
    private = _private_session(session_id)
    if private is not None:
        return private.data
    cleanup_expired_artifacts()
    return _read_saved_session(session_id, time.time() - retention_days() * 86400)


def _read_saved_session(session_id: str, cutoff: float) -> dict | None:
    """Read a validated standard session ID after the caller has run cleanup."""
    pkl = SESSION_DIR / f"{session_id}.pkl"
    if not pkl.is_file() or pkl.is_symlink():
        return None
    if pkl.stat().st_mtime < cutoff:
        return None
    with open(pkl, "rb") as f:
        data = pickle.load(f)
    if isinstance(data, dict) and "df" in data:
        data.setdefault("warnings", [])
    return data


def _history_summary(result: AnalysisResult) -> dict:
    return {
        "period": f"{result.date_from} – {result.date_to}",
        "income": result.total_income,
        "expenses": result.total_expenses,
        "savings": result.net_savings,
    }


def _save_session(
    session_id: str, data: dict, result: AnalysisResult | None = None
) -> None:
    if result is not None:
        data = {**data, "summary": _history_summary(result)}
    with open(SESSION_DIR / f"{session_id}.pkl", "wb") as f:
        pickle.dump(data, f)


def _recent_sessions_html(limit: int | None = 10, *, compact: bool = False) -> str:
    """Render links for reports whose session data is still available."""
    cleanup_expired_artifacts()
    cutoff = time.time() - retention_days() * 86400
    reports: list[tuple[float, str]] = []
    for report_path in REPORT_DIR.glob("report_*.html"):
        session_id = report_path.stem.removeprefix("report_")
        if not re.fullmatch(r"[0-9a-f]{10}|[0-9a-f]{32}", session_id):
            continue
        try:
            if not report_path.is_file() or report_path.is_symlink():
                continue
            if not (SESSION_DIR / f"{session_id}.pkl").is_file():
                continue
            modified = report_path.stat().st_mtime
        except OSError:
            continue
        reports.append((modified, session_id))

    reports.sort(reverse=True)
    if not reports:
        return '<p class="recent-empty">No saved reports yet</p>'

    items: list[str] = []
    for modified, session_id in reports:
        if compact and limit is not None and len(items) >= limit:
            break
        updated = datetime.fromtimestamp(modified).strftime("%b %d, %Y · %I:%M %p")
        try:
            session = _read_saved_session(session_id, cutoff)
            if not isinstance(session, dict) or "df" not in session:
                continue
            if limit is not None and len(items) >= limit:
                items.append(
                    '<button id="more-reports" onclick="loadHistory()">Show all reports</button>'
                )
                break
            summary = session.get("summary") or _history_summary(analyze(session["df"]))
            period = escape(summary["period"])
            count = len(session["df"])
            metrics = "".join(
                f'<span>{label}<strong class="total"><span>₹{summary[key]:,.2f}</span></strong></span>'
                for key, label in (
                    ("income", "Income"),
                    ("expenses", "Net expenses"),
                    ("savings", "Net savings"),
                )
            )
        except (
            KeyError,
            TypeError,
            OSError,
            EOFError,
            pickle.UnpicklingError,
            AttributeError,
            ValueError,
        ):
            continue
        source_files = session.get("source_files", [])
        if not isinstance(source_files, list):
            source_files = []
        filenames = [escape(name) for name in source_files if isinstance(name, str)]
        label = ", ".join(filenames) if filenames else "Filename unavailable"
        delete_button = (
            ""
            if compact
            else (
                f'<button class="session-delete" type="button" '
                f'aria-label="Delete report {escape(session_id)}" '
                f"onclick=\"deleteSession('{escape(session_id)}')\">Delete</button>"
            )
        )
        items.append(
            f'<div class="session-entry" data-session-id="{escape(session_id)}">'
            f'<a class="session-item" href="/report/{escape(session_id)}">'
            f'<span class="session-info"><strong>{label}</strong>'
            f"<small>{period} · {count:,} transactions</small>"
            f"<small>Session {escape(session_id)} · <time>{escape(updated)}</time></small></span>"
            f'<span class="history-metrics">{metrics}</span></a>{delete_button}</div>'
        )
    return "".join(items) or ('<p class="recent-empty">No saved reports yet</p>')


# ── Analyze ───────────────────────────────────────────────────────────────────


def _sheet_selection(raw: object, file_count: int) -> dict[int, list[str]]:
    if raw is None:
        return {}
    try:
        selection = json.loads(raw) if isinstance(raw, str) else None
        if not isinstance(selection, dict):
            raise ValueError
        result = {}
        for key, names in selection.items():
            if (
                not key.isdigit()
                or not 0 <= int(key) < file_count
                or not isinstance(names, list)
            ):
                raise ValueError
            if not all(isinstance(name, str) for name in names):
                raise ValueError
            result[int(key)] = names
        return result
    except ValueError, TypeError:
        raise ValueError(
            "Invalid Excel sheet selection. Preview the files again."
        ) from None


@app.post("/preview")
async def preview_statements(request: Request):
    """Parse uploads for a preview, removing every temporary file before returning."""
    try:
        form = await _upload_form(request, const.MAX_UPLOAD_FILES)
    except MultiPartException:
        return JSONResponse(
            status_code=413,
            content={
                "error": f"Too many files uploaded. The maximum is {const.MAX_UPLOAD_FILES} files per request."
            },
        )
    except HTTPException as exc:
        if exc.status_code == 400 and "too many files" in str(exc.detail).lower():
            return JSONResponse(
                status_code=413,
                content={
                    "error": f"Too many files uploaded. The maximum is {const.MAX_UPLOAD_FILES} files per request."
                },
            )
        return JSONResponse(
            status_code=exc.status_code, content={"error": str(exc.detail)}
        )

    files = [value for value in form.getlist("files") if isinstance(value, UploadFile)]
    if not files or all(not file.filename for file in files):
        await form.close()
        return JSONResponse(
            status_code=400,
            content={"error": "Choose at least one CSV, Excel or PDF file to preview."},
        )

    invalid_files = [
        file.filename or "(unnamed file)"
        for file in files
        if not file.filename
        or Path(file.filename).suffix.lower() not in SUPPORTED_EXTENSIONS
    ]
    if invalid_files:
        await form.close()
        return JSONResponse(
            status_code=400,
            content={
                "error": "Only CSV, XLSX, XLS and PDF files are accepted. Invalid file(s): "
                + ", ".join(invalid_files)
            },
        )

    oversized = [
        file.filename or "(unnamed file)"
        for file in files
        if (file.size or 0) > const.MAX_FILE_SIZE_BYTES
    ]
    if oversized:
        await form.close()
        return JSONResponse(
            status_code=413,
            content={
                "error": (
                    f"File size limit exceeded. Each file must be at most {const.MAX_FILE_SIZE_BYTES} bytes. "
                    "Oversized file(s): " + ", ".join(oversized)
                )
            },
        )

    try:
        start, end = parse_range(form.get("date_from"), form.get("date_to"))
        selection = _sheet_selection(form.get("sheet_selection"), len(files))
        preview = Preview(
            [],
            start,
            end,
            mode=_mode(form.get("mode")),
            accounts=load_accounts(DATA_DIR),
        )
        for index, file in enumerate(files):
            name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
            parsed = read_file(name, await file.read(), selection.get(index))
            preview.check_size(parsed)
            preview.files.append(parsed)
        data, _ = preview.snapshot()
        store_preview(preview)
        if all(file.error for file in preview.files):
            data["error"] = " ".join(file.error for file in preview.files)
            return JSONResponse(
                status_code=422, content=data, headers={"Cache-Control": "no-store"}
            )
        return JSONResponse(content=data, headers={"Cache-Control": "no-store"})
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    finally:
        await form.close()


def _review_error(
    identifier: str, revision: object
) -> tuple[Preview | None, JSONResponse | None]:
    preview = get_preview(identifier)
    if preview is None:
        return None, JSONResponse(
            status_code=410,
            content={
                "error": "This preview expired or was cleared. Upload the statements again."
            },
        )
    if type(revision) is not int or revision != preview.revision:
        return None, JSONResponse(
            status_code=409,
            content={
                "error": "This preview revision is stale. Reload the current review before confirming."
            },
        )
    return preview, None


@app.get("/preview/{identifier}")
async def current_preview(identifier: str):
    preview = get_preview(identifier)
    if preview is None:
        return JSONResponse(
            status_code=410,
            content={"error": "This preview has expired. Upload the statements again."},
        )
    preview.refresh_accounts(load_accounts(DATA_DIR))
    data, _ = preview.snapshot()
    return JSONResponse(content=data, headers={"Cache-Control": "no-store"})


@app.post("/preview/{identifier}/drafts")
async def save_preview_drafts(identifier: str, request: Request):
    """Update temporary fields without rebuilding the transaction dataframe."""
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid pending edits.")
        preview, error = _review_error(identifier, body.get("revision"))
        if error is not None:
            return error
        assert preview is not None
        preview.save_drafts(body.get("drafts"))
        return {"revision": preview.revision}
    except DraftLimitError as exc:
        return JSONResponse(status_code=413, content={"error": str(exc)})
    except ValueError:
        return JSONResponse(
            status_code=400, content={"error": "Could not save pending edits."}
        )


@app.post("/preview/{identifier}")
async def update_preview(identifier: str, request: Request):
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid review submission.")
        preview, error = _review_error(identifier, body.get("revision"))
        if error is not None:
            return error
        assert preview is not None
        preview.update(body)
        data, _ = preview.snapshot()
        return JSONResponse(content=data, headers={"Cache-Control": "no-store"})
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})


@app.delete("/preview/{identifier}")
async def cancel_preview(identifier: str):
    previews.pop(identifier, None)
    return JSONResponse(content={"ok": True})


@app.post("/preview/{identifier}/files/{index}")
async def replace_preview_file(identifier: str, index: int, request: Request):
    try:
        form = await _upload_form(request, 1)
    except HTTPException, MultiPartException:
        return JSONResponse(
            status_code=400, content={"error": "Choose one replacement statement."}
        )
    try:
        file = form.get("file")
        if (
            not isinstance(file, UploadFile)
            or not file.filename
            or Path(file.filename).suffix.lower() not in SUPPORTED_EXTENSIONS
        ):
            return JSONResponse(
                status_code=400,
                content={"error": "Choose a CSV, XLSX, XLS or PDF statement."},
            )
        if (file.size or 0) > const.MAX_FILE_SIZE_BYTES:
            return JSONResponse(
                status_code=413,
                content={"error": "Replacement exceeds the file size limit."},
            )
        content = await file.read()
        try:
            revision = int(str(form.get("revision")))
        except ValueError:
            revision = -1
        preview, error = _review_error(identifier, revision)
        if error is not None:
            return error
        assert preview is not None
        if not 0 <= index < len(preview.files) or preview.files[index].removed:
            return JSONResponse(
                status_code=400, content={"error": "Unknown statement file."}
            )
        replacement = read_file(
            file.filename.replace("\\", "/").rsplit("/", 1)[-1], content
        )
        if replacement.error and replacement.locked_content is None:
            return JSONResponse(status_code=422, content={"error": replacement.error})
        preview.check_size(replacement, index)
        preview.forget_file_drafts(index)
        preview.files[index] = replacement
        preview.decisions.clear()
        preview.transfer_decisions.clear()
        preview.revision += 1
        data, _ = preview.snapshot()
        return JSONResponse(content=data, headers={"Cache-Control": "no-store"})
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    finally:
        await form.close()


def _generate_analysis(
    df: pd.DataFrame,
    warnings: list[str],
    source_files: list[str],
    import_review: dict | None = None,
    mode: str = "standard",
):
    session_id = uuid.uuid4().hex if mode == "private" else uuid.uuid4().hex[:10]
    df = ensure_treatments(categorize_dataframe(df))
    if import_review is not None:
        df.attrs["import_review"] = import_review
    data = {
        "df": df,
        "warnings": warnings,
        "source_files": source_files,
        "import_review": import_review,
    }
    analysis = analyze(df, warnings)
    if mode == "private":
        html = render_report(analysis, session_id=session_id, private=True)
        private_sessions[session_id] = PrivateSession(data, html)
    else:
        report_path = REPORT_DIR / f"report_{session_id}.html"
        try:
            _save_session(session_id, data, analysis)
            generate_report(analysis, str(report_path), session_id=session_id)
        except Exception:
            (SESSION_DIR / f"{session_id}.pkl").unlink(missing_ok=True)
            report_path.unlink(missing_ok=True)
            raise
    other_count = int((df["category"].isin(["Other", "Other Income"])).sum())
    return {
        "report_url": f"/report/{session_id}",
        "other_count": other_count,
        "mode": mode,
    }


def _private_capacity_error(mode: str) -> JSONResponse | None:
    expire_private_sessions()
    if mode == "private" and len(private_sessions) >= const.MAX_PRIVATE_SESSIONS:
        return JSONResponse(
            status_code=409,
            content={
                "error": "Too many active private reports. End one or wait for it to expire."
            },
        )
    return None


def _confirm_review(identifier: str, revision: object):
    try:
        number = int(str(revision))
    except TypeError, ValueError:
        number = -1
    preview, error = _review_error(identifier, number)
    if error is not None:
        return error
    assert preview is not None
    data, df = preview.snapshot()
    if data["drafts"]:
        return JSONResponse(
            status_code=422,
            content={
                "error": "Apply or undo pending edits before confirming this preview."
            },
        )
    if not data["can_confirm"]:
        return JSONResponse(
            status_code=422,
            content={
                "error": "Resolve all review items and include at least one transaction before confirming."
            },
        )
    capacity_error = _private_capacity_error(preview.mode)
    if capacity_error is not None:
        return capacity_error
    counts = data["counts"]
    warnings = data["warnings"]
    # The confirmation retains the reviewed normalized records and audit summary only.
    df = df.drop(
        columns=["account_key", "reference", "row_id", "import_source"], errors="ignore"
    )
    try:
        result = _generate_analysis(
            df,
            warnings,
            [file.name for file in preview.files if not file.removed],
            {"counts": counts, "skipped": data["skipped"], "footers": data["footers"]},
            mode=preview.mode,
        )
    except Exception:
        return JSONResponse(
            status_code=500,
            content={
                "error": "Could not generate the report. Your reviewed transactions are still available. Try confirming again."
            },
        )
    del previews[identifier]
    return JSONResponse(content={**result, "counts": counts})


@app.post("/analyze")
async def analyze_statements(request: Request):
    if request.headers.get("content-type", "").split(";", 1)[0] == "application/json":
        try:
            body = await request.json()
            if (
                not isinstance(body, dict)
                or set(body) != {"preview_id", "revision"}
                or not isinstance(body["preview_id"], str)
            ):
                raise ValueError
        except ValueError:
            return JSONResponse(
                status_code=400,
                content={"error": "Send a preview ID and reviewed revision."},
            )
        return _confirm_review(body["preview_id"], body["revision"])
    try:
        form = await _upload_form(request, const.MAX_UPLOAD_FILES)
    except MultiPartException:
        return JSONResponse(
            status_code=413,
            content={
                "error": (
                    "Too many files uploaded. The maximum is "
                    f"{const.MAX_UPLOAD_FILES} files per request."
                )
            },
        )
    except HTTPException as exc:
        if exc.status_code == 400 and "too many files" in str(exc.detail).lower():
            return JSONResponse(
                status_code=413,
                content={
                    "error": (
                        "Too many files uploaded. The maximum is "
                        f"{const.MAX_UPLOAD_FILES} files per request."
                    )
                },
            )
        return JSONResponse(
            status_code=exc.status_code, content={"error": str(exc.detail)}
        )

    identifier = form.get("preview_id")
    if isinstance(identifier, str):
        try:
            if form.getlist("files") or any(
                form.get(key) is not None
                for key in ("date_from", "date_to", "sheet_selection", "mode")
            ):
                return JSONResponse(
                    status_code=400,
                    content={
                        "error": "Confirm the reviewed revision without additional uploads, filters or mode changes."
                    },
                )
            return _confirm_review(identifier, form.get("revision"))
        finally:
            await form.close()

    files = [value for value in form.getlist("files") if isinstance(value, UploadFile)]
    date_from_value = form.get("date_from")
    date_to_value = form.get("date_to")
    date_from = date_from_value if isinstance(date_from_value, str) else None
    date_to = date_to_value if isinstance(date_to_value, str) else None

    if not files or all(not f.filename for f in files):
        await form.close()
        return JSONResponse(status_code=400, content={"error": "No files uploaded."})

    oversized = [
        f.filename or "(unnamed file)"
        for f in files
        if (f.size or 0) > const.MAX_FILE_SIZE_BYTES
    ]
    if oversized:
        await form.close()
        return JSONResponse(
            status_code=413,
            content={
                "error": (
                    "File size limit exceeded. Each file must be at most "
                    f"{const.MAX_FILE_SIZE_BYTES} bytes. Oversized file(s): "
                    + ", ".join(oversized)
                )
            },
        )

    invalid_files = [
        f.filename or "(unnamed file)"
        for f in files
        if not f.filename or Path(f.filename).suffix.lower() not in SUPPORTED_EXTENSIONS
    ]
    if invalid_files:
        await form.close()
        return JSONResponse(
            status_code=400,
            content={
                "error": "Only CSV, XLSX, XLS and PDF files are accepted. Invalid file(s): "
                + ", ".join(invalid_files)
            },
        )

    def parse_date_filter(value: str | None, label: str) -> date | None:
        if value is None or not value.strip():
            return None
        try:
            parsed = date.fromisoformat(value.strip())
        except ValueError:
            raise ValueError(
                f"{label} must be a valid date in YYYY-MM-DD format."
            ) from None
        if parsed.isoformat() != value.strip():
            raise ValueError(f"{label} must be a valid date in YYYY-MM-DD format.")
        return parsed

    try:
        start_date = parse_date_filter(date_from, "Start date")
        end_date = parse_date_filter(date_to, "End date")
        sheet_selection = _sheet_selection(form.get("sheet_selection"), len(files))
        mode = _mode(form.get("mode"))
    except ValueError as e:
        await form.close()
        return JSONResponse(status_code=400, content={"error": str(e)})

    if start_date and end_date and start_date > end_date:
        await form.close()
        return JSONResponse(
            status_code=400,
            content={"error": "Start date must be on or before end date."},
        )

    parse_results = []
    all_warnings: list[str] = []

    try:
        for index, file in enumerate(files):
            filename = (
                (file.filename or "uploaded file").replace("\\", "/").rsplit("/", 1)[-1]
            )
            try:
                result = parse_statement_content(
                    filename,
                    await file.read(),
                    sheet_selection.get(index),
                    MAX_SOURCE_ROWS,
                )
            except ValueError as exc:
                return JSONResponse(
                    status_code=422,
                    content={
                        "error": f"Could not read {filename} as a valid statement: {exc}"
                    },
                )
            except Exception:
                return JSONResponse(
                    status_code=422,
                    content={
                        "error": f"Could not read {filename} as a valid statement. Check the file or use the import preview."
                    },
                )
            if result.review_required:
                return JSONResponse(
                    status_code=422,
                    content={
                        "error": f"Statement mapping or debit or credit direction requires review in {Path(file.filename or '').name}. Preview the statement to resolve it.",
                        "warnings": result.warnings,
                        "issues": result.issues,
                    },
                )
            if any(issue["excluded"] for issue in result.issues):
                return JSONResponse(
                    status_code=422,
                    content={
                        "error": f"Unresolved transaction rows require review in {Path(file.filename or '').name}. Preview the statement to correct or explicitly skip them.",
                        "warnings": result.warnings,
                        "issues": result.issues,
                    },
                )
            parse_results.append(result)
            all_warnings.extend(
                (
                    f"{Path(file.filename or result.source_file).name}: {warning}"
                    if len(files) > 1
                    else warning
                )
                for warning in result.warnings
            )

        df = merge_statements(parse_results)
        if df.attrs.get("overlap_review_required"):
            return JSONResponse(
                status_code=422,
                content={
                    "error": "Possible overlapping transactions require review. Upload the files for preview and confirm the overlap decisions."
                },
            )

        df.attrs["coverage"] = {
            "start": start_date.isoformat() if start_date else "",
            "end": end_date.isoformat() if end_date else "",
            "gaps": [],
        }
        # ── Date range filter ─────────────────────────────────────────────────────
        if start_date:
            df = df[df["date"] >= pd.Timestamp(start_date)]
        if end_date:
            df = df[df["date"] <= pd.Timestamp(end_date)]

        if df.empty:
            return JSONResponse(
                status_code=422,
                content={
                    "error": "No transactions remain after parsing and applying the selected date range.",
                    "warnings": all_warnings,
                },
            )

        source_files = [
            (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
            for file in files
        ]
        df = df.drop(
            columns=["account_key", "reference", "import_source"], errors="ignore"
        )
        capacity_error = _private_capacity_error(mode)
        if capacity_error is not None:
            return capacity_error
        return JSONResponse(
            content=_generate_analysis(df, all_warnings, source_files, mode=mode)
        )
    except Exception:
        return JSONResponse(
            status_code=500,
            content={
                "error": "Could not generate the report. Try uploading the statements again."
            },
        )
    finally:
        await form.close()


# ── Report ────────────────────────────────────────────────────────────────────


def _with_preferences(html: str, data: dict | None, *, offline: bool = False) -> str:
    # The cached chart HTML need not be regenerated on every preference edit.
    if not isinstance(data, dict) or "periods" not in data:
        return html
    marker = '<script type="application/json" id="period-preferences">'
    periods = data["periods"]
    if offline:
        periods = {key: periods[key] for key in ("choices", "stale") if key in periods}
    state = json.dumps(periods).replace("<", "\\u003c")
    return html.replace(marker + "{}", marker + state, 1)


@app.post("/report/{session_id}/periods")
async def save_periods(session_id: str, request: Request):
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or type(body.get("revision")) is not int:
        return JSONResponse(
            status_code=400, content={"error": "Invalid report preferences."}
        )
    data = _load_session(session_id)
    if data is None:
        return JSONResponse(
            status_code=404, content={"error": "Report expired or deleted."}
        )
    revision = data.get("periods", {}).get("revision", 0)
    if body["revision"] != revision:
        return JSONResponse(
            status_code=409, content={"error": "Report changed. Reload before editing."}
        )
    if not valid_choices(data["df"], body.get("choices")):
        return JSONResponse(
            status_code=400, content={"error": "Invalid reporting choices."}
        )

    state = {"revision": revision + 1, "choices": body["choices"]}
    if session_id in private_sessions:
        data["periods"] = state
    else:
        # An interrupted save must preserve both the report and its retention date.
        path = SESSION_DIR / f"{session_id}.pkl"
        modified = path.stat()
        temporary = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
        try:
            with temporary.open("xb") as stream:
                pickle.dump({**data, "periods": state}, stream)
            os.utime(temporary, ns=(modified.st_atime_ns, modified.st_mtime_ns))
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return {"revision": revision + 1}


@app.post("/report/{session_id}/return")
async def save_return(session_id: str, request: Request):
    if (
        not re.fullmatch(r"[0-9a-f]{10}|[0-9a-f]{32}", session_id)
        or not (REPORT_DIR / f"report_{session_id}.html").is_file()
    ):
        return JSONResponse({}, 404)
    if request.headers.get("content-type") != "application/json":
        return JSONResponse({}, 415)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 16384:
            return JSONResponse({}, 413)
        body.extend(chunk)
    try:
        state = body.decode()
        if not isinstance(json.loads(state), dict):
            raise ValueError
    except ValueError, RecursionError:
        return JSONResponse({}, 400)
    expire_returns()
    if len(report_returns) >= 64:
        del report_returns[next(iter(report_returns))]
    key = uuid.uuid4().hex
    report_returns[key] = (session_id, time.monotonic() + 900, state)
    return {"key": key}


@app.post("/report/{session_id}/return/{key}")
async def take_return(session_id: str, key: str):
    expire_returns()
    if key in report_returns and report_returns[key][0] == session_id:
        return {"state": report_returns.pop(key)[2]}
    return {"state": None}


@app.get("/report/{session_id}")
async def get_report(session_id: str):
    private = _private_session(session_id)
    if private is not None:
        return HTMLResponse(
            _with_preferences(private.html, private.data),
            headers={"Cache-Control": "no-store"},
        )
    cleanup_expired_artifacts()
    path = REPORT_DIR / f"report_{session_id}.html"
    if (
        not re.fullmatch(r"[0-9a-f]{10}|[0-9a-f]{32}", session_id)
        or not path.is_file()
        or path.is_symlink()
    ):
        return HTMLResponse(
            "<link rel='icon' href='data:,'>Report not found. <a href='/'>Open a recent report or import again</a>",
            status_code=404,
        )

    session_path = SESSION_DIR / f"{session_id}.pkl"
    expiry_path = (
        session_path
        if session_path.is_file() and not session_path.is_symlink()
        else path
    )
    if expiry_path.stat().st_mtime < time.time() - retention_days() * 86400:
        return HTMLResponse("Report not found.", status_code=404)

    report_version_marker = (
        f'<meta name="financial-analyzer-report-version" content="{REPORT_VERSION}"'
    )
    try:
        html = path.read_text(encoding="utf-8")
        data = _read_saved_session(session_id, time.time() - retention_days() * 86400)
        if report_version_marker not in html:
            if isinstance(data, dict) and "df" in data and "warnings" in data:
                # Updating the template should not extend the retention period.
                modified = path.stat()
                generate_report(
                    analyze(data["df"], data["warnings"]),
                    str(path),
                    session_id=session_id,
                )
                os.utime(path, ns=(modified.st_atime_ns, modified.st_mtime_ns))
                html = path.read_text(encoding="utf-8")
        return HTMLResponse(_with_preferences(html, data))
    except Exception:
        return HTMLResponse("Could not open this report.", status_code=500)


@app.get("/report/{session_id}/download")
async def download_report(session_id: str, revision: int | None = None):
    try:
        data = _load_session(session_id)
        if data is None:
            return HTMLResponse("Report not found.", status_code=404)
        # A review or a save in another tab may have changed the displayed view.
        if revision is not None and revision != data.get("periods", {}).get(
            "revision", 0
        ):
            return HTMLResponse(
                "Report changed. Reload before downloading.", status_code=409
            )
        # Export without session-specific controls so the file works independently.
        html = render_report(analyze(data["df"], data["warnings"]))
        return HTMLResponse(
            _with_preferences(html, data, offline=True),
            headers={
                "Content-Disposition": 'attachment; filename="kaaslens-report.html"',
                "Cache-Control": "no-store",
            },
        )
    except Exception:
        return HTMLResponse("Could not download this report.", status_code=500)


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str):
    if not re.fullmatch(r"[0-9a-f]{10}|[0-9a-f]{32}", session_id):
        return JSONResponse(status_code=400, content={"error": "Invalid session ID."})

    for key, (owner, _, _) in list(report_returns.items()):
        if owner == session_id:
            del report_returns[key]
    expire_private_sessions()
    if private_sessions.pop(session_id, None) is not None:
        return JSONResponse(content={"ok": True})
    cleanup_expired_artifacts()
    session_path = SESSION_DIR / f"{session_id}.pkl"
    report_path = REPORT_DIR / f"report_{session_id}.html"
    if not session_path.is_file() and not report_path.is_file():
        return JSONResponse(status_code=404, content={"error": "Session not found."})

    try:
        session_path.unlink(missing_ok=True)
        report_path.unlink(missing_ok=True)
    except OSError:
        return JSONResponse(
            status_code=500,
            content={"error": "Could not delete the session and report."},
        )
    return JSONResponse(content={"ok": True})


# ── Uncategorized Review ──────────────────────────────────────────────────────


@app.get("/review/{session_id}", response_class=HTMLResponse)
async def review_page(session_id: str):
    data = _load_session(session_id)
    if data is None:
        return HTMLResponse(
            "Session not found. <a href='/'>Open a recent report or import again</a>",
            status_code=404,
        )

    df = ensure_treatments(data["df"])
    refunds = df["treatment"].eq("refund")
    df.loc[refunds, "category"] = df.loc[refunds, "refund_category"]
    private = session_id in private_sessions
    other_df = df[df["category"].isin(["Other", "Other Income"])].copy()

    if other_df.empty:
        return HTMLResponse(
            f'<p>All transactions have categories.</p><a href="/report/{session_id}">Back to report</a>'
        )

    options = {
        refund: "".join(
            f'<option value="{escape(c, quote=True)}">{escape(c)}</option>'
            for c in sorted(_category_choices(refund))
        )
        for refund in (True, False)
    }

    records = []
    for row in other_df.itertuples():
        kind = "refund" if row.treatment == "refund" else "normal"
        amount = f"{'+' if row.amount > 0 else '−' if row.amount < 0 else ''}₹{abs(row.amount):,.2f}"
        records.append(
            f'<div data-idx="{int(row.Index)}" data-kind="{kind}" '
            f'data-date="{escape(str(row.date)[:10])}" data-amount="{amount}" '
            f'data-category="{escape(str(row.category))}">{escape(str(row.description))}</div>'
        )

    return HTMLResponse(
        page("review.html", "/report")
        .replace("__RULE_ACTIONS__", asset("js/rule_actions.js"))
        .replace("__SESSION_ID__", json.dumps(session_id))
        .replace("__REVIEW_MODE__", "private" if private else "standard")
        .replace(
            "__REMEMBER_CONTROL__",
            (
                ""
                if private
                else '<label><input type="checkbox" id="remember-rules"> Remember recognized merchants for payments in the same direction</label>'
            ),
        )
        .replace("__REPORT_URL__", f"/report/{session_id}")
        .replace(
            "__RECORDS__",
            (
                f'<template id="normal"><select>{options[False]}</select></template>'
                f'<template id="refund"><select>{options[True]}</select></template>'
                f'<template id="records">{"".join(records)}</template>'
            ),
        )
    )


def _category_choices(refund: bool) -> set[str]:
    categories = set(get_category_names()) | {"Other", "Other Income", "Salary"}
    if refund:
        return (categories - const.INCOME_CATEGORIES) | {"Unallocated refunds"}
    return categories


@app.get("/review/{session_id}/categories/{index}")
async def category_choices(session_id: str, index: int):
    data = _load_session(session_id)
    if data is None or index not in data["df"].index:
        return JSONResponse(
            status_code=404,
            content={"error": "Session not found. Reopen or import the statement."},
        )
    df = ensure_treatments(data["df"])
    description = str(df.at[index, "description"])
    amount = cast(float, df.at[index, "amount"])
    direction = str(df.at[index, "type"]) if amount else ""
    refund = cast(str, df.at[index, "treatment"]) == "refund"
    choices: dict = {"categories": sorted(_category_choices(refund))}
    if session_id not in private_sessions:
        choices.update(
            direction=direction,
            merchant=merchant_word(description),
            matches=matching_rules(get_rules_as_dicts(), description, direction),
        )
    return choices


@app.post("/review/{session_id}")
async def apply_review(session_id: str, request: Request):
    try:
        body = await request.json()
    except ValueError, UnicodeDecodeError:
        return JSONResponse(
            status_code=400, content={"error": "Invalid review submission."}
        )
    if not isinstance(body, dict) or not isinstance(body.get("overrides"), dict):
        return JSONResponse(
            status_code=400, content={"error": "Invalid review submission."}
        )
    data = _load_session(session_id)
    if data is None:
        return JSONResponse(status_code=404, content={"error": "Session not found."})
    private = private_sessions.get(session_id)
    remember = body.get("remember", False)
    if type(remember) is not bool:
        return JSONResponse(
            status_code=400, content={"error": "Remember must be true or false."}
        )
    if private is not None and remember:
        return JSONResponse(
            status_code=400,
            content={
                "error": "Private reviews cannot save categorization rules. Choose current-analysis corrections only."
            },
        )

    submitted = body["overrides"]
    df = ensure_treatments(data["df"])
    supplied = body.get("merchant")
    if supplied is not None and (not isinstance(supplied, str) or len(submitted) != 1):
        return JSONResponse(
            status_code=400, content={"error": "Choose a merchant for one transaction."}
        )
    new_rules: dict[tuple[str, str], str] = {}
    skipped = False
    allowed = {refund: _category_choices(refund) for refund in (True, False)}
    if not submitted:
        return JSONResponse(status_code=400, content={"error": "No changes submitted."})
    for raw_idx, category in submitted.items():
        if (
            not isinstance(raw_idx, str)
            or not re.fullmatch(r"-?\d{1,10}", raw_idx)
            or int(raw_idx) not in df.index
        ):
            return JSONResponse(
                status_code=400, content={"error": "Invalid transaction index."}
            )
        idx = int(raw_idx)
        refund = cast(str, df.at[idx, "treatment"]) == "refund"
        if not isinstance(category, str) or category not in allowed[refund]:
            return JSONResponse(
                status_code=400,
                content={
                    "error": "Invalid category. Choose a category for this treatment."
                },
            )
        df.at[idx, "refund_category" if refund else "category"] = category
        if remember:
            pattern = merchant_word(str(df.at[idx, "description"]), supplied)
            if not pattern or not cast(float, df.at[idx, "amount"]):
                skipped = True
                continue
            key = (pattern, str(df.at[idx, "type"]))
            if key in new_rules and new_rules[key] != category:
                return JSONResponse(
                    status_code=400,
                    content={
                        "error": "The same merchant has conflicting categories. Save without remembering rules."
                    },
                )
            new_rules[key] = category

    response: dict = {"report_url": f"/report/{session_id}"}
    if skipped:
        response["notice"] = (
            "Correction saved. A rule needs a more specific merchant word. "
            "Select the category again and enter a business name from the payment."
        )
    try:
        analysis = analyze(df, data["warnings"])
        if private is not None:
            html = render_report(analysis, session_id=session_id, private=True)
            private_sessions[session_id] = PrivateSession(
                reviewed_session(data, df), html
            )
        else:
            generate_report(
                analysis,
                str(REPORT_DIR / f"report_{session_id}.html"),
                session_id=session_id,
            )
            _save_session(session_id, reviewed_session(data, df), analysis)
            if new_rules:
                rules = [
                    {
                        "category": category,
                        "patterns": [pattern],
                        "txn_type": direction,
                        "source": "merchant",
                    }
                    for (pattern, direction), category in new_rules.items()
                ]
                existing = get_rules_as_dicts()
                # Repeating a submission must not duplicate the leading rules.
                additions = [] if existing[: len(rules)] == rules else rules
                if additions:
                    try:
                        save_rules(additions + existing)
                        response["rules"] = additions
                    except OSError, ValueError:
                        response["notice"] = (
                            "Correction saved. Could not save the merchant rule. Check Settings."
                        )
    except Exception:
        return JSONResponse(
            status_code=500,
            content={"error": "Could not save the review. Please try again."},
        )

    return JSONResponse(content=response)


@app.get("/treatment/{session_id}", response_class=HTMLResponse)
async def treatment_page(session_id: str):
    data = _load_session(session_id)
    if data is None:
        return HTMLResponse("Session not found.", status_code=404)
    frame = ensure_treatments(data["df"])
    template = Environment(autoescape=select_autoescape(["html"])).from_string(
        page("treatment.html", "/report")
    )
    rows = [
        {
            "index": int(cast(int, idx)),
            "date": str(row["date"])[:10],
            "description": row["description"],
            "amount": row["amount"],
            "account": row["account"],
            "category": row["category"],
            "treatment": row["treatment"],
            "options": valid_treatments(cast(float, row["amount"])),
            "refund_category": row["refund_category"],
        }
        for idx, row in frame.iterrows()
    ]
    categories = (set(get_category_names()) - const.INCOME_CATEGORIES) | {
        "Unallocated refunds"
    }
    return HTMLResponse(
        template.render(rows=rows, session_id=session_id, categories=sorted(categories))
    )


@app.post("/treatment/{session_id}")
async def apply_treatment(session_id: str, request: Request):
    try:
        body = await request.json()
    except ValueError, UnicodeDecodeError:
        return JSONResponse(
            status_code=400,
            content={"error": "Invalid financial treatment submission."},
        )
    data = _load_session(session_id)
    if data is None:
        return JSONResponse(status_code=404, content={"error": "Session not found."})
    if (
        not isinstance(body, dict)
        or not isinstance(body.get("overrides"), dict)
        or not body["overrides"]
    ):
        return JSONResponse(
            status_code=400, content={"error": "Choose at least one treatment change."}
        )
    df = ensure_treatments(data["df"])
    categories = (set(get_category_names()) - const.INCOME_CATEGORIES) | {
        "Unallocated refunds"
    }
    for idx, change in body["overrides"].items():
        if (
            not isinstance(idx, str)
            or not re.fullmatch(r"-?\d{1,10}", idx)
            or int(idx) not in df.index
        ):
            return JSONResponse(
                status_code=400, content={"error": "Invalid transaction index."}
            )
        treatment = change.get("treatment") if isinstance(change, dict) else change
        if treatment not in valid_treatments(cast(float, df.at[int(idx), "amount"])):
            return JSONResponse(
                status_code=400,
                content={"error": "Treatment must match the transaction direction."},
            )
        df.at[int(idx), "treatment"] = treatment
        if isinstance(change, dict) and treatment == "refund":
            category = change.get("refund_category", "")
            if not isinstance(category, str) or (
                category
                and category not in categories | {df.at[int(idx), "refund_category"]}
            ):
                return JSONResponse(
                    status_code=400,
                    content={"error": "Choose a valid refund category."},
                )
            df.at[int(idx), "refund_category"] = category
    df = ensure_treatments(df)
    try:
        analysis = analyze(df, data["warnings"])
        if session_id in private_sessions:
            html = render_report(analysis, session_id=session_id, private=True)
            private_sessions[session_id] = PrivateSession(
                reviewed_session(data, df), html
            )
        else:
            generate_report(
                analysis,
                str(REPORT_DIR / f"report_{session_id}.html"),
                session_id=session_id,
            )
            _save_session(session_id, reviewed_session(data, df), analysis)
    except Exception:
        return JSONResponse(
            status_code=500,
            content={"error": "Could not save the treatment changes. Try again."},
        )
    return {"report_url": f"/report/{session_id}"}


# ── Settings / Category Editor ────────────────────────────────────────────────


@app.get("/accounts", response_class=HTMLResponse)
def accounts_page():
    return HTMLResponse(page("accounts.html", "/accounts"))


@app.get("/api/accounts")
async def get_accounts():
    return {"accounts": load_accounts(DATA_DIR)}


@app.post("/api/accounts")
@app.put("/api/accounts/{identifier}")
async def update_account(request: Request, identifier: str | None = None):
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Enter account details.")
        return {"accounts": save_account(DATA_DIR, body, identifier)}
    except (ValueError, UnicodeDecodeError) as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})


@app.delete("/api/accounts/{identifier}")
async def delete_account(identifier: str):
    try:
        return {"accounts": save_account(DATA_DIR, None, identifier)}
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})


@app.get("/settings", response_class=HTMLResponse)
def settings_page():
    return page("settings.html", "/settings")


@app.get("/api/settings")
async def get_settings():
    return JSONResponse(content={"retention_days": retention_days()})


@app.post("/api/settings")
async def save_settings(request: Request):
    try:
        body = await request.json()
        if (
            not isinstance(body, dict)
            or set(body) != {"retention_days"}
            or not _valid_retention(body["retention_days"])
        ):
            raise ValueError
    except ValueError:
        return JSONResponse(
            status_code=400,
            content={
                "error": "Enter a whole number of retention days from 1 to 36500."
            },
        )
    try:
        DATA_DIR.mkdir(exist_ok=True)
        (DATA_DIR / "settings.json").write_text(json.dumps(body), encoding="utf-8")
        cleanup_expired_artifacts()
    except OSError:
        return JSONResponse(
            status_code=500, content={"error": "Could not save retention settings."}
        )
    return JSONResponse(content=body)


@app.get("/api/rules")
def get_rules_api():
    return JSONResponse(content=get_rules_as_dicts())


@app.post("/api/rules")
async def save_rules_api(request: Request):
    try:
        rules = await request.json()
        save_rules(rules)
        return JSONResponse(content={"ok": True, "count": len(rules)})
    except Exception as e:
        return JSONResponse(status_code=400, content={"error": str(e)})


@app.delete("/api/rules/merchant")
async def delete_merchant_rule(request: Request):
    try:
        rule = await request.json()
        rules = get_rules_as_dicts()
        if (
            not isinstance(rule, dict)
            or rule.get("source") != "merchant"
            or rule not in rules
        ):
            return JSONResponse(
                status_code=409,
                content={"error": "Rule changed. Check the current list in Settings."},
            )
        rules.remove(rule)
        save_rules(rules)
    except ValueError, OSError:
        return JSONResponse(
            status_code=400,
            content={"error": "Could not remove the rule. Check Settings."},
        )
    return {"ok": True}


@app.post("/api/rules/check")
async def check_rules(request: Request):
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Provide rules to check.")
        rules = validated_rules(body.get("rules"))
        direction = body.get("direction")
        description = body.get("description", "")
        if direction not in ("credit", "debit") or not isinstance(description, str):
            raise ValueError("Choose a direction and enter an example payment.")
        return {
            "conflicts": rule_conflicts(rules),
            "matches": matching_rules(rules, description, direction)
            if description
            else [],
        }
    except ValueError as error:
        return JSONResponse(status_code=400, content={"error": str(error)})


@app.post("/api/rules/reset")
def reset_rules_api():
    reset_to_defaults()
    return JSONResponse(content={"ok": True})


# ── Upload UI ─────────────────────────────────────────────────────────────────


@app.get("/report", response_class=HTMLResponse)
def reports_page():
    return page("reports.html", "/report").replace(
        "__RECENT_SESSIONS__", _recent_sessions_html()
    )


@app.get("/api/history", response_class=HTMLResponse)
def saved_history():
    return _recent_sessions_html(limit=None)


@app.get("/", response_class=HTMLResponse)
def index():
    """Serve the main HTML page with the file upload form."""
    template = page("index.html", "/")
    mib = 1024 * 1024
    return (
        template.replace(
            "__RECENT_SESSIONS__", _recent_sessions_html(limit=3, compact=True)
        )
        .replace("__MAX_UPLOAD_FILES__", str(const.MAX_UPLOAD_FILES))
        .replace("__MAX_FILE_SIZE__", f"{const.MAX_FILE_SIZE_BYTES / mib:g} MiB")
        .replace("__MAX_REQUEST_SIZE__", f"{const.MAX_REQUEST_SIZE_BYTES / mib:g} MiB")
    )
