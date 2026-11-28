import base64
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from threading import Event, current_thread

import pytest

from tv_history import tv_auth_refresh as refresh
from tv_history.storage import atomic_json
from tv_history.tv_auth import auth_record, read_auth, read_token

from test_sync import make_settings


def make_token(expiry):
    claims = base64.urlsafe_b64encode(json.dumps({"exp": expiry.timestamp()}).encode())
    return f"header.{claims.decode().rstrip('=')}.signature"


def test_schedule_uses_expiry_then_configured_interval():
    now = datetime(2026, 11, 17, tzinfo=timezone.utc)
    expiry = now + timedelta(hours=4)
    record = auth_record(make_token(expiry), now, expiry, "manual_import")

    assert refresh.refresh_due(record, timedelta(hours=3)) == expiry - timedelta(minutes=15)
    assert refresh.refresh_due(record, timedelta(hours=4)) == expiry - timedelta(minutes=15)
    assert record["updated_at"] == "2026-11-17T00:00:00"
    record["token"] = "token-without-expiry"
    assert refresh.refresh_due(record, timedelta(hours=3)) == now + timedelta(hours=3)
    record["updated_at"] = "2026-11-17T03:00:00.000000+03:00"
    assert refresh.refresh_due(record, timedelta(hours=3)) == now + timedelta(hours=3)
    assert refresh.refresh_due({}, timedelta(hours=3)) is None


@pytest.mark.parametrize("has_expiry", [True, False])
def test_refresh_preserves_previous_token_until_new_feed_is_valid(tmp_path, monkeypatch, has_expiry):
    auth_file = tmp_path / "tv_auth.json"
    now = datetime.now(timezone.utc)
    expiry = now + timedelta(hours=4) if has_expiry else None
    old_token = make_token(now + timedelta(hours=1))
    new_token = make_token(expiry) if expiry else "token-without-expiry"
    atomic_json(auth_file, auth_record(old_token, now, None, "manual_import"))
    monkeypatch.setattr(refresh, "capture_chart_token", lambda *_: (new_token, expiry))
    metadata = {"resolved_symbol": "RUS_DLY:MX1!", "auth_token": True, "delay_seconds": 900}
    monkeypatch.setattr(refresh, "collect_metadata", lambda *_: metadata)

    assert not refresh.refresh_once(auth_file, None, None, Event())
    assert read_token(auth_file) == old_token

    metadata.update(resolved_symbol="RUS:MX1!", delay_seconds=None)
    assert refresh.refresh_once(auth_file, None, None, Event())
    record = read_auth(auth_file)
    assert set(record) == {"token", "updated_at", "expires_at", "updated_by"}
    assert record["token"] == new_token
    assert record["expires_at"] == (expiry.replace(tzinfo=None).isoformat(timespec="seconds") if expiry else None)
    assert record["updated_by"] == "chrome_refresh_service"


def test_failed_attempts_retry_at_configured_interval(tmp_path, monkeypatch, capsys):
    class Clock(datetime):
        current = datetime(2026, 11, 17, 15, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz):
            return cls.current.astimezone(tz)

    class Stop(Event):
        def wait(self, seconds):
            Clock.current += timedelta(seconds=seconds)
            if len(attempts) == 2:
                self.set()

    attempts = []

    def fail(*_):
        attempts.append(Clock.current)
        return False

    monkeypatch.setattr(refresh, "datetime", Clock)
    monkeypatch.setattr(refresh, "refresh_once", fail)
    record = tmp_path / "tv_auth.json"
    start = Clock.current
    expiry = start - timedelta(hours=1)
    atomic_json(record, auth_record(make_token(expiry), start - timedelta(hours=5), expiry, "manual_import"))
    refresh.run_refresh(timedelta(hours=3), record, None, None, Stop())

    assert attempts == [start, start + timedelta(hours=3)]
    messages = capsys.readouterr().err
    assert "Next retry at 2026-11-17 21:00:00 Istanbul time." in messages
    assert "Next retry at 2026-11-18 00:00:00 Istanbul time." in messages


def test_browser_can_capture_a_token_with_no_expiry():
    from tv_history.tv_browser_auth import chart_token

    def frame(token):
        return json.dumps({"m": "set_auth_token", "p": [token]})

    assert chart_token(frame("token-without-expiry")) == ("token-without-expiry", None)
    assert chart_token(frame("unauthorized_user_token")) is None


def test_enabled_worker_stops_with_server(tmp_path, monkeypatch):
    started = Event()
    workers = []

    def run(interval, auth_file, chrome, profile, stop):
        workers.append(current_thread())
        started.set()
        stop.wait()

    monkeypatch.setattr(refresh, "run_refresh", run)
    settings = replace(make_settings(tmp_path), token_refresh_enabled=True)
    with refresh.token_refresh_service(settings):
        assert started.wait(1)
        assert workers[0].is_alive()
    assert not workers[0].is_alive()
