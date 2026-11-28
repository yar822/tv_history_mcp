"""Dated native-period ends verified against bracketed intraday price evidence.

Native opens delimit ownership, including overnight sessions and DST. Display
labels and elapsed calendar-day guesses never determine a daily/weekly end.
"""
import math

import pandas as pd

HOUR = pd.Timedelta(hours=1)


def historical_period_evidence(source, hourly, timeframe, cutoff, coverage, now, four_hour=None):
    result = _period_evidence(source, hourly, timeframe, cutoff, coverage, now, "1h")
    if not result and timeframe in {"1D", "1W"} and four_hour is not None:
        # A loader avoids reading fallback history when hourly evidence suffices.
        if callable(four_hour):
            four_hour = four_hour()
        result = _period_evidence(source, four_hour, timeframe, cutoff, coverage, now, "4h")
    return result


def _period_evidence(source, hourly, timeframe, cutoff, coverage, now, support_tf):
    """Resolve only the native tail lacking a successor inside the cutoff."""
    result = {}
    step = HOUR if support_tf == "1h" else 4 * HOUR
    if source.empty or hourly.empty or timeframe not in {"1h", "4h", "1D", "1W"}:
        return result
    position = source.index.searchsorted(cutoff, side="right") - 1
    if position < 0 or position + 1 >= len(source):
        return result
    opened, successor = source.index[position:position + 2]
    opened, successor = opened.tz_convert("UTC"), successor.tz_convert("UTC")
    if successor > now or hourly.index.has_duplicates or not hourly.index.is_monotonic_increasing:
        return result
    # Native exchange/auction opens can precede the first supporting timestamp
    # by up to one support interval. Require brackets and matching prices below.
    next_position = hourly.index.searchsorted(successor)
    if next_position == len(hourly) or hourly.index[next_position] > min(successor + step, now):
        return result
    upper = min(opened + (HOUR if timeframe == "1h" else 4 * HOUR), successor) if timeframe in {"1h", "4h"} else successor
    part = hourly.loc[(hourly.index >= opened) & (hourly.index < upper)]
    if part.empty:
        return result
    if part.index[0] - opened > step:
        return result
    boundary = part.index[-1].tz_convert("UTC") + step
    if boundary > upper or boundary > now:
        return result
    # Intraday prefixes must be contiguous. A shortened bar needs a physical
    # break after its last hour, not just a truncated query or missing cache tail.
    if timeframe in {"1h", "4h"} and not part.index.tz_convert("UTC").equals(pd.date_range(opened, boundary, freq="h", inclusive="left")):
        return result
    row = source.iloc[position]
    fields = ("open", "high", "low", "close") if timeframe in {"1h", "4h"} else ("open", "high", "low")
    aggregate = {"open": part.iloc[0].open, "high": part.high.max(), "low": part.low.min(), "close": part.iloc[-1].close}
    if not all(math.isclose(float(row[k]), float(aggregate[k]), rel_tol=0, abs_tol=1e-8) for k in fields):
        return result
    # Daily/weekly settlement closes and separately revised volume are not
    # compared to intraday prices. Native OHLCV itself is preserved verbatim.
    uncertain = 0
    for tf in {support_tf, timeframe}:
        state = coverage.get(tf, {})
        if "unresolved_gaps" not in state:
            return result
        gaps = [g for g in state["unresolved_gaps"]
                if pd.Timestamp(g["after"]) < upper and pd.Timestamp(g.get("before", now)) > opened]
        if any(g.get("status") == "incomplete" for g in gaps):
            return result
        uncertain += len(gaps)
    prefix = "hourly" if support_tf == "1h" else "four_hour"
    result[opened.tz_convert("UTC").isoformat()] = {
        "boundary": boundary.isoformat(), "successor": successor.isoformat(),
        "source_timestamp": opened.isoformat(), "timeframe": timeframe,
        "basis": "native_successor_bracketed_" + prefix + "_" + "".join(k[0] for k in fields),
        "boundary_kind": "observed_hourly_end" if support_tf == "1h" else "four_hour_duration_upper_bound",
        prefix + "_first": part.index[0].isoformat(), prefix + "_last": part.index[-1].isoformat(),
        "successor_" + prefix + "_open": hourly.index[next_position].isoformat(),
        prefix + "_bars": len(part), "coverage": "uncertain" if uncertain else "no_known_gaps",
        "uncertain_gap_intervals": uncertain, "observed_at": now.isoformat(),
        "ohlcv": [float(row[k]) for k in ("open", "high", "low", "close", "volume")],
    }
    return result
