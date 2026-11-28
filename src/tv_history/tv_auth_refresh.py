"""Refresh the chart credential while the MCP process is running."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from threading import Event, Thread
from zoneinfo import ZoneInfo

from .provider_metadata import collect_metadata
from .startup import startup_message
from .storage import atomic_json
from .tv_auth import AUTH_FILE, auth_record, read_auth, token_expiry
from .tv_browser_auth import DEFAULT_CHROME, capture_chart_token


MX = "RUS:MX1!"
REFRESH_LEAD = timedelta(minutes=15)


def refresh_due(record, interval):
    expires_at = token_expiry(record.get("token"))
    if expires_at is not None:
        return expires_at - REFRESH_LEAD
    try:
        updated_at = datetime.fromisoformat(record["updated_at"])
    except (KeyError, ValueError, TypeError):
        return None
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    return updated_at + interval


def refresh_once(auth_file, chrome, profile, stop):
    previous = read_auth(auth_file)
    captured = capture_chart_token(chrome, profile, stop)
    if stop.is_set():
        return False
    if captured is None or captured[0] == previous.get("token"):
        return False
    token, expiry = captured
    metadata = collect_metadata(MX, token)
    now = datetime.now(timezone.utc)
    if (stop.is_set() or (expiry is not None and expiry <= now + REFRESH_LEAD)
            or metadata["resolved_symbol"] != MX or metadata["auth_token"] is not True
            or metadata["delay_seconds"] not in (None, 0)):
        return False
    if read_auth(auth_file) != previous:
        # A manual update landed during capture. Keep it and recalculate the schedule.
        return True
    atomic_json(auth_file, auth_record(token, now, expiry, "chrome_refresh_service"))
    message = "TradingView chart token renewed."
    if expiry is not None:
        message += f" Expires {expiry.isoformat()}."
    startup_message(message)
    return True


def run_refresh(interval, auth_file, chrome, profile, stop):
    retry_at = None
    while not stop.is_set():
        now = datetime.now(timezone.utc)
        failure = "TradingView token refresh failed."
        try:
            due = retry_at or refresh_due(read_auth(auth_file), interval) or now
            wait = (due - now).total_seconds()
            if wait > 0:
                stop.wait(wait if retry_at is not None else min(wait, 30))
                continue
            if refresh_once(auth_file, chrome, profile, stop):
                retry_at = None
                continue
        except Exception as exc:
            # Some protocol exceptions can contain credential-bearing payloads.
            failure = f"TradingView token refresh failed ({type(exc).__name__})."
        if not stop.is_set():
            retry_at = datetime.now(timezone.utc) + interval
            local_retry = retry_at.astimezone(ZoneInfo("Europe/Istanbul"))
            startup_message(f"{failure} Saved token unchanged. Next retry at "
                            f"{local_retry:%Y-%m-%d %H:%M:%S} Istanbul time.")


@contextmanager
def token_refresh_service(settings):
    if not settings.token_refresh_enabled:
        yield
        return
    stop = Event()
    chrome = settings.token_refresh_chrome or DEFAULT_CHROME
    profile = settings.project_root / "official_tv_mcp" / ".chrome-profile"
    worker = Thread(
        target=run_refresh,
        args=(timedelta(hours=settings.token_refresh_interval_hours), AUTH_FILE, chrome, profile, stop),
        name="tradingview-token-refresh",
        daemon=True,
    )
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join(timeout=8)
