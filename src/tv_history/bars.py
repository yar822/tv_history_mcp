from __future__ import annotations

import pandas as pd

from .analysis import parse_timestamp, timeframe_duration
from .config import Settings
from .errors import error_response, is_transient_error
from .execution import data_quality
from .finality import finality_flags, finalization_delay, completion_details, calendar_metadata
from .indicators import calculate_indicators
from .provider import normalize_asset
from .resample import iso_utc
from .sync import HistorySynchronizer
from .windows import select_sessions, sessions_covered
from .coverage import window_coverage
from .rollover_adjustment import rollover_view, validate_rollover_parameters, RolloverParameterError


MAX_COUNT = 5000


class AssetBarsService:
    def __init__(self, settings: Settings, synchronizer: HistorySynchronizer):
        self.settings = settings
        self.synchronizer = synchronizer

    def get_bars(
        self,
        asset: str,
        timeframe: str,
        timestamp: str | None,
        count: int = 100,
        sessions: int | None = None,
        rollover: bool = False,
        rollover_start: str | None = None,
        rollover_end: str | None = None,
        start_timestamp: str | None = None,
    ) -> dict:
        try:
            validate_rollover_parameters(rollover, rollover_start, rollover_end)
            normalized_asset = normalize_asset(asset)
            requested_at = parse_timestamp(timestamp)
            requested_start = None
            if start_timestamp is not None:
                if not isinstance(start_timestamp, str) or not start_timestamp.strip():
                    raise ValueError("start_timestamp must be a valid ISO-8601 timestamp")
                requested_start = parse_timestamp(start_timestamp)
                if pd.isna(requested_start):
                    raise ValueError("start_timestamp must be a valid ISO-8601 timestamp")
                if requested_start > requested_at:
                    raise ValueError("start_timestamp must be at or before timestamp")
            duration = timeframe_duration(timeframe)
            parsed_sessions = parse_positive_integer(sessions, "sessions") if sessions is not None else None
            parsed_count = parse_count(count) if parsed_sessions is None else count
        except (TypeError, ValueError) as exc:
            return error_response("INVALID_PARAMETER", str(exc))

        try:
            source, _refresh = self.synchronizer.ensure_available(
                normalized_asset, timeframe, requested_at, count=parsed_count if parsed_sessions is None else None,
                sessions=parsed_sessions, include_coverage_metadata=False,
            )
            evaluated_at = min(requested_at, current_utc_time())
            # Selection and indicators need prices, not copies of full-history
            # receipts/calendar metadata on every pandas slice.
            opened = source.copy(deep=False)
            opened.attrs = {}
            opened = opened.loc[opened.index <= evaluated_at]
            bars = (
                select_sessions(opened, parsed_sessions)
                if parsed_sessions is not None
                else opened.tail(parsed_count)
            )
            if requested_start is not None:
                bars = bars.loc[bars.index >= requested_start]
            delay = finalization_delay(self.settings, normalized_asset)
            completion_input = bars.copy(deep=False)
            context = dict(source.attrs.get("completion_context", {}))
            context.setdefault("raw_opens", list(opened.index))
            completion_input.attrs = {"completion_context": context}
            details = completion_details(completion_input, duration, evaluated_at, delay)
            bars, rollover_metadata = rollover_view(self.synchronizer, source, bars,
                normalized_asset, timeframe, evaluated_at, rollover, rollover_start, rollover_end)
            bars = bars.copy(deep=False)
            bars.attrs = {}
            atr = None
            if not bars.empty:
                atr = calculate_indicators(bars, self.settings.indicators).iloc[-1].get("ATR")
            quality = data_quality(bars, timeframe, normalized_asset,
                                   source.attrs.get("completion_context", {}).get("calendar"))
            coverage = window_coverage(source, evaluated_at, bars.index.min() if not bars.empty else None,
                                       count=parsed_count if parsed_sessions is None else None, sessions=parsed_sessions)
            return {
                "asset": normalized_asset,
                "rollover": rollover_metadata,
                "completion_calendar": calendar_metadata(source),
                "timeframe": timeframe,
                "requested_at": requested_at.isoformat(),
                "effective_bar_close": (
                    (bars.index[-1] + duration).isoformat() if not bars.empty else None
                ),
                "bars": [
                    {**serialize_bar(index, row, bool(detail["is_bar_complete"]), detail["completion_reason"], detail["completion_boundary"]),
                     **({"completion_evidence": detail["completion_evidence"]} if isinstance(detail.get("completion_evidence"), dict) else {})}
                    for (index, row), detail in zip(
                        bars.iterrows(), details.to_dict("records")
                    )
                ],
                "sessions_covered": sessions_covered(bars),
                "bars_returned": len(bars),
                "atr_14": finite_number(atr),
                "data_quality": {
                    "unexpected_missing_bars": True if coverage["status"] == "incomplete" else quality["unexpected_missing_bars"],
                    "scheduled_session_gaps": quality["scheduled_session_gaps"],
                },
            }
        except RolloverParameterError as exc:
            return error_response("INVALID_PARAMETER", str(exc))
        except Exception as exc:
            code = "ASSET_NOT_FOUND" if "returned no data" in str(exc) else "DATA_PROVIDER_ERROR"
            return error_response(code, str(exc), retryable=is_transient_error(exc))


def parse_count(value: int) -> int:
    parsed = parse_positive_integer(value, "count")
    if parsed > MAX_COUNT:
        raise ValueError(f"count must be between 1 and {MAX_COUNT}")
    return parsed


def parse_positive_integer(value, name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a positive integer")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if str(value).strip() != str(parsed) or parsed < 1:
        raise ValueError(f"{name} must be a positive integer")
    return parsed


def serialize_bar(index: pd.Timestamp, row: pd.Series, is_final: bool, reason: str = "successor_received", boundary: str | None = None) -> dict:
    return {
        **({key: row[key] for key in ("source_timestamp", "timestamp_basis", "timestamp_evidence", "timestamp_ambiguous")}
           if "source_timestamp" in row else {}),
        "t": iso_utc(index),
        "is_bar_complete": is_final,
        "completion_reason": reason,
        "completion_boundary": None if pd.isna(boundary) else boundary,
        "o": float(row["open"]),
        "h": float(row["high"]),
        "l": float(row["low"]),
        "c": float(row["close"]),
        "v": float(row["volume"]),
    }


def finite_number(value):
    return round(float(value), 2) if value is not None and not pd.isna(value) else None


def current_utc_time() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")
