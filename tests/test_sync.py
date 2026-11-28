from __future__ import annotations

from dataclasses import replace

import pandas as pd
import pytest

from tv_history.config import Settings, load_settings
from tv_history.provider import TvDatafeedProvider, normalize_asset, split_asset
from tv_history.storage import CsvStorage
from tv_history.sync import HistorySynchronizer


class FakeProvider:
    def __init__(self, frames: list[pd.DataFrame]):
        self.frames = frames
        self.requests: list[tuple[str, str, int]] = []

    def get_history(self, asset: str, timeframe: str, n_bars: int) -> pd.DataFrame:
        self.requests.append((asset, timeframe, n_bars))
        return self.frames.pop(0)


def make_settings(tmp_path) -> Settings:
    return Settings(
        project_root=tmp_path,
        data_root=tmp_path / "data",
        provider_naive_timezone="UTC",
        initial_bars=5000,
        refresh_overlap_bars=10,
        indicators={},
    )


def test_project_settings_load_finalization_delays() -> None:
    configured = load_settings()

    assert configured.calendar_min_observations == 2
    assert configured.calendar_sessions == 30

    assert configured.finalization_delay_minutes == 20
    assert not configured.finalization_delay_by_exchange
    assert not configured.finalization_delay_by_asset
    from tv_history.finality import finalization_delay
    for asset in ("RUS:SI1!", "RUS:MX1!", "RUS:SBER", "COMEX:GC1!",
                  "CME_MINI:NQ1!", "ICEEUR:BRN1!", "BITSTAMP:BTCUSD", "OTHER:NEW"):
        assert finalization_delay(configured, asset) == pd.Timedelta(minutes=20)


def frame(start: str, closes: list[float], freq: str = "1h") -> pd.DataFrame:
    index = pd.date_range(start, periods=len(closes), freq=freq, tz="UTC", name="timestamp_utc")
    return pd.DataFrame(
        {
            "open": closes,
            "high": [value + 1 for value in closes],
            "low": [value - 1 for value in closes],
            "close": closes,
            "volume": [100.0] * len(closes),
        },
        index=index,
    )


def test_initial_load_requests_5000_bars(tmp_path) -> None:
    settings = make_settings(tmp_path)
    provider = FakeProvider([frame("2026-01-01", [10, 11]) for _ in range(4)])
    sync = HistorySynchronizer(settings, provider, CsvStorage(settings))

    stored, result = sync.ensure_available(
        "BTCUSD:BITSTAMP", "4h", pd.Timestamp("2026-01-01T08:00Z")
    )

    assert provider.requests == [("BITSTAMP:BTCUSD", tf, 5000) for tf in ("1h", "4h", "1D", "1W")]
    assert result["reason"] == "initial_load"
    assert len(stored) == 2
    control = pd.read_csv(settings.data_root / "download_control.csv")
    assert control.loc[0, "asset"] == "BITSTAMP:BTCUSD"
    assert control.loc[0, "timeframe"] == "1h"
    assert control.loc[0, "requested_at"] == "2026-01-01T08:00:00+00:00"
    assert control.loc[0, "bars_requested"] == 5000
    assert control.loc[0, "status"] == "success"
    assert pd.notna(control.loc[0, "input_timestamp"])


def test_covered_timestamp_does_not_refresh(tmp_path) -> None:
    settings = make_settings(tmp_path)
    provider = FakeProvider([frame("2026-01-01", [10, 11]) for _ in range(4)])
    sync = HistorySynchronizer(settings, provider, CsvStorage(settings))
    sync.ensure_available("BTCUSD:BITSTAMP", "1h", pd.Timestamp("2026-01-01T02:00Z"))

    _, result = sync.ensure_available(
        "BTCUSD:BITSTAMP", "1h", pd.Timestamp("2026-01-01T00:30Z")
    )

    assert len(provider.requests) == 4
    assert result["refreshed"] is False


def test_refresh_adds_ten_overlap_and_fresh_rows_replace_by_timestamp(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("tv_history.sync.current_utc_time", lambda: pd.Timestamp("2026-01-01T03:00Z"))
    settings = make_settings(tmp_path)
    provider = FakeProvider(
        [
            *[frame("2026-01-01T00:00Z", [10, 11]) for _ in range(4)],
            frame("2026-01-01T01:00Z", [99, 12, 13]),
        ]
    )
    sync = HistorySynchronizer(settings, provider, CsvStorage(settings))
    sync.ensure_available("BTCUSD:BITSTAMP", "1h", pd.Timestamp("2026-01-01T01:00Z"))
    # This test models a later refresh, outside the successful-fetch reuse window.
    later = 100.0 + sync._successful_refresh_at[("BITSTAMP:BTCUSD", "1h")]
    monkeypatch.setattr("tv_history.sync.time.monotonic", lambda: later)

    stored, result = sync.ensure_available(
        "BTCUSD:BITSTAMP", "1h", pd.Timestamp("2026-01-01T03:00Z")
    )

    assert provider.requests[-1] == ("BITSTAMP:BTCUSD", "1h", 12)
    assert stored.loc[pd.Timestamp("2026-01-01T01:00Z"), "close"] == 99
    assert len(stored) == 4
    assert result["refreshed"] is True


def test_failed_download_is_retried_and_recorded_once(tmp_path, monkeypatch) -> None:
    class FailingProvider:
        def __init__(self):
            self.requests = []

        def get_history(self, asset: str, timeframe: str, n_bars: int) -> pd.DataFrame:
            self.requests.append((asset, timeframe, n_bars))
            raise RuntimeError("provider unavailable")

    settings = make_settings(tmp_path)
    provider = FailingProvider()
    waits = []
    monkeypatch.setattr("tv_history.sync.time.sleep", waits.append)
    sync = HistorySynchronizer(settings, provider, CsvStorage(settings))

    with pytest.raises(RuntimeError, match="provider unavailable"):
        sync.ensure_available(
            "ETHUSD:BITSTAMP", "1W", pd.Timestamp("2026-01-01T02:00Z")
        )

    control = pd.read_csv(settings.data_root / "download_control.csv")
    assert control.loc[0, "asset"] == "BITSTAMP:ETHUSD"
    assert control.loc[0, "timeframe"] == "1h"
    assert control.loc[0, "bars_requested"] == 5000
    assert control.loc[0, "status"] == "failure"
    assert len(control) == 1
    assert [request[2] for request in provider.requests] == [5000, 5000, 5000, 4000, 2000]
    assert waits == [5, 5, 5, 5]


def test_fourth_attempt_uses_4000_and_records_one_success(tmp_path, monkeypatch) -> None:
    class EventuallySuccessfulProvider:
        def __init__(self):
            self.requests = []

        def get_history(self, asset: str, timeframe: str, n_bars: int) -> pd.DataFrame:
            self.requests.append(n_bars)
            if len(self.requests) < 4:
                raise RuntimeError("temporary provider failure")
            return frame("2026-01-01", [10, 11])

    settings = make_settings(tmp_path)
    provider = EventuallySuccessfulProvider()
    waits = []
    monkeypatch.setattr("tv_history.sync.time.sleep", waits.append)
    sync = HistorySynchronizer(settings, provider, CsvStorage(settings))

    stored, result = sync.ensure_available(
        "BTCUSD:BITSTAMP", "1D", pd.Timestamp("2026-01-03T00:00Z")
    )

    assert provider.requests == [5000, 5000, 5000, 4000, 5000, 5000, 5000]
    assert waits == [5, 5, 5]
    assert len(stored) == 2
    assert result["bars_requested"] == 5000
    control = pd.read_csv(settings.data_root / "download_control.csv")
    assert len(control) == 4
    assert control.loc[0, "bars_requested"] == 5000
    assert control.loc[0, "status"] == "success"


def test_storage_path_cannot_escape_data_root(tmp_path) -> None:
    settings = make_settings(tmp_path)
    storage = CsvStorage(settings)

    with pytest.raises(ValueError, match="path separators"):
        storage.path_for("BTCUSD:..\\escape")


def test_asset_formats_resolve_to_symbol_and_exchange(tmp_path) -> None:
    assert split_asset("RUS:MX1!") == ("MX1!", "RUS")
    assert split_asset("BTCUSD:BITSTAMP") == ("BTCUSD", "BITSTAMP")
    assert normalize_asset("rus:mx1!") == "RUS:MX1!"

    path = CsvStorage(make_settings(tmp_path)).path_for("RUS:MX1!", "4h")
    assert path.parent.parent.name == "RUS"
    assert path.name == "4h.csv"


def test_provider_sends_exchange_symbol_input_in_tvdatafeed_argument_order(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr('tv_history.provider.TOKEN_FILE', tmp_path / 'tv_auth.json')
    class FakeClient:
        def __init__(self):
            self.arguments = None

        def get_hist(self, **kwargs):
            self.arguments = kwargs
            result = frame("2026-01-01", [10.0])
            return result

    provider = TvDatafeedProvider(make_settings(tmp_path))
    provider._client = FakeClient()

    provider.get_history("RUS:MX1!", "4h", 25)

    assert provider._client.arguments["symbol"] == "MX1!"
    assert provider._client.arguments["exchange"] == "RUS"
    assert provider._client.arguments["n_bars"] == 25


def test_provider_rejects_naive_timestamps_instead_of_guessing_timezone(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr('tv_history.provider.TOKEN_FILE', tmp_path / 'tv_auth.json')
    class FoldHourClient:
        def get_hist(self, **kwargs):
            index = pd.DatetimeIndex(["2013-10-27 03:00:00"])
            return pd.DataFrame(
                {"open": [10.0], "high": [11.0], "low": [9.0], "close": [10.5], "volume": [1.0]},
                index=index,
            )

    configured = replace(make_settings(tmp_path), provider_naive_timezone="Europe/Istanbul")
    provider = TvDatafeedProvider(configured)
    provider._client = FoldHourClient()

    with pytest.raises(RuntimeError, match="timezone-naive"):
        provider.get_history("BITSTAMP:BTCUSD", "1D", 5000)


def test_each_timeframe_is_downloaded_cached_and_stored_separately(tmp_path) -> None:
    settings = make_settings(tmp_path)
    four_hour = frame("2026-01-01", [100, 101], "4h")
    weekly = frame("2025-12-29", [90, 100], "7D")
    provider = FakeProvider([four_hour, four_hour, four_hour, weekly])
    storage = CsvStorage(settings)
    sync = HistorySynchronizer(settings, provider, storage)

    first, _ = sync.ensure_available(
        "BTCUSD:BITSTAMP", "4h", pd.Timestamp("2026-01-01T08:00Z")
    )
    second, _ = sync.ensure_available(
        "BTCUSD:BITSTAMP", "1W", pd.Timestamp("2026-01-05T00:00Z")
    )

    assert len(first) == 2
    assert len(second) == 2
    assert storage.path_for("BTCUSD:BITSTAMP", "4h").exists()
    assert storage.path_for("BTCUSD:BITSTAMP", "1W").exists()
    assert storage.path_for("BTCUSD:BITSTAMP", "1h").exists()


def test_download_control_migrates_old_schema(tmp_path) -> None:
    settings = make_settings(tmp_path)
    settings.data_root.mkdir(parents=True)
    control_path = settings.data_root / "download_control.csv"
    control_path.write_text(
        "asset,requested_at,bars_requested,status,input_timestamp\n"
        "BTCUSD:BITSTAMP,2026-01-01T00:00:00+00:00,10,success,2026-01-01T00:01:00+00:00\n",
        encoding="utf-8",
    )
    provider = FakeProvider([frame("2026-01-01", [10]) for _ in range(4)])
    sync = HistorySynchronizer(settings, provider, CsvStorage(settings))

    sync.ensure_available("ETHUSD:BITSTAMP", "1D", pd.Timestamp("2026-01-02T00:00Z"))

    control = pd.read_csv(control_path, keep_default_na=False)
    assert list(control.columns) == [
        "asset", "timeframe", "requested_at", "bars_requested", "status", "input_timestamp"
    ]
    assert control.loc[0, "timeframe"] == ""
    assert control.loc[1, "timeframe"] == "1h"
