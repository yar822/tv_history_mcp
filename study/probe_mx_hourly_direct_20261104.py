"""Bounded provider-only probe; never writes to the production cache."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from tvDatafeed import Interval
from tv_history.config import load_settings
from tv_history.provider import TvDatafeedProvider


def main():
    results = []
    for count, extended in ((10, False), (100, False), (100, True)):
        provider = TvDatafeedProvider(load_settings())
        client = provider._get_client()
        record = dict(at=datetime.now(timezone.utc).isoformat(), count=count,
                      extended_session=extended, symbol="RUS:MX1!", timeframe="1h")
        record["auth_token_present"] = bool(client.token and client.token != "unauthorized_user_token")
        decoder = client._TvDatafeed__create_df
        def inspect_decode(raw, symbol):
            chunks = []
            for match in re.finditer(r'"s"\s*:\s*(?=\[)', raw):
                try:
                    values, _ = json.JSONDecoder().raw_decode(raw[match.end():])
                    times = [float(bar["v"][0]) for bar in values]
                    chunks.append(dict(bars=len(times), first=datetime.fromtimestamp(min(times), timezone.utc).isoformat(),
                                       last=datetime.fromtimestamp(max(times), timezone.utc).isoformat()))
                except (ValueError, KeyError, TypeError):
                    continue
            record["raw_series_chunks"] = chunks
            return decoder(raw, symbol)
        client._TvDatafeed__create_df = inspect_decode
        try:
            frame = client.get_hist(symbol="MX1!", exchange="RUS",
                                    interval=Interval.in_1_hour, n_bars=count,
                                    extended_session=extended)
            record["bars_returned"] = 0 if frame is None else len(frame)
            record["tail"] = [] if frame is None else [
                dict(t=t.isoformat(), **{k: float(row[k]) for k in
                     ("open", "high", "low", "close", "volume")})
                for t, row in frame.tail(12).iterrows()]
        except Exception as exc:
            record["error_type"] = type(exc).__name__
        results.append(record)
        print(json.dumps(record), flush=True)
    output = Path("data/investigations/20261104_mx_hourly_direct.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
