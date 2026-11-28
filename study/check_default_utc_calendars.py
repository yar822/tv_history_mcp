"""Replay TVC calendars in memory; run from root with an explicit --output."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path("src").resolve()))
import pandas as pd
from tv_history.calendar import learn_calendar
from tv_history.config import load_settings
from tv_history.market_rules import resolve_market_rule
from tv_history.storage import CsvStorage


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    settings = load_settings()
    storage = CsvStorage(settings)
    now = pd.Timestamp.now(tz="UTC")
    report = {"checked_at": now.isoformat(), "assets": []}
    for asset in ("TVC:DXY", "TVC:US10Y", "TVC:VIX"):
        frames = {tf: storage.read(asset, tf) for tf in ("1h", "4h", "1D", "1W")}
        cal = learn_calendar(asset, frames, settings, now)
        row = {"asset": asset, "resolved_timezone": resolve_market_rule(settings, asset).timezone,
               "status": cal["status"], "eligible_sessions": cal["eligible_sessions"],
               "last_hourly_open": frames["1h"].index.max().isoformat(), "calendar": cal}
        assert row["resolved_timezone"] == "UTC"
        report["assets"].append(row)
        print(asset, row["resolved_timezone"], row["status"], row["eligible_sessions"], flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
