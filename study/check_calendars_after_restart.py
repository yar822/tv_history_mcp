"""Inspect saved calendars and query the existing MCP; never restart it.

Run from the repository root with --output data/investigations/<report>.json.
"""
import argparse
import asyncio
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path("src").resolve()))
import pandas as pd
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from tv_history.config import load_settings
from tv_history.storage import CsvStorage, read_json
from tv_history.metadata import expand_calendar
from tv_history.calendar import expected_boundary
from tv_history.finality import finalization_delay


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    settings = load_settings()
    storage = CsvStorage(settings)
    now = pd.Timestamp.now(tz="UTC")
    registry = read_json(settings.data_root / "ticker_registry.json", {})
    report = {"checked_at": now.isoformat(), "local": [], "live": []}

    def save():
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")

    for asset in registry:
        folder = storage.path_for(asset).parent
        document = read_json(folder / "calendar.json", {})
        cal = expand_calendar(document)
        coverage = read_json(folder / "coverage.json", {})
        row = {"asset": asset, "built_at": cal.get("built_at"),
               "built_at_istanbul": pd.Timestamp(cal["built_at"]).tz_convert("Europe/Istanbul").isoformat(),
               "status": cal.get("status"), "timezone": cal.get("timezone"),
               "eligible_sessions": cal.get("eligible_sessions"),
               "hourly_rule_count": sum(k.startswith("1h|") for k in cal.get("rules", {})),
               "wednesday_sessions": document.get("sessions", {}).get("Wednesday"),
               "wednesday_hourly_rules": document.get("bar_alignment", {}).get("1h", {}).get("Wednesday"),
               "suspended_rules": cal.get("suspended_rules", {}),
               "startup_settings": coverage.get("startup_check", {}).get("settings"),
               "finalization_delay_minutes": int(finalization_delay(settings, asset).total_seconds() / 60)}
        if asset in ("RUS:SI1!", "RUS:MX1!"):
            boundary = expected_boundary(cal, "1h", pd.Timestamp("2026-11-18T20:00Z"), now)
            row["november_18_hourly_close"] = boundary.isoformat() if boundary is not None else None
        report["local"].append(row)
        print(asset, row["status"], "hourly rules", row["hourly_rule_count"], flush=True)
    save()

    async with streamablehttp_client("http://127.0.0.1:8010/mcp", timeout=60, sse_read_timeout=60) as (read, write, _):
        async with ClientSession(read, write) as client:
            await client.initialize()
            listed = await client.list_tools()
            report["tools"] = {t.name: t.inputSchema for t in listed.tools}
            save()
            for asset in registry:
                arguments = {"asset": asset, "session": "daily"}
                result = await client.call_tool("trading_session", arguments)
                payload = result.structuredContent or json.loads(next(c.text for c in result.content if c.type == "text"))
                report["live"].append({"tool": "trading_session", "arguments": arguments,
                                       "is_error": bool(result.isError), "response": payload})
                print("LIVE", asset, "daily", payload.get("status"), payload.get("reason"), flush=True)
                save()
            for asset in ("RUS:SI1!", "RUS:MX1!"):
                arguments = {"asset": asset, "timeframe": "1h", "count": 1, "rollover": False}
                result = await client.call_tool("asset_bars", arguments)
                payload = result.structuredContent or json.loads(next(c.text for c in result.content if c.type == "text"))
                report["live"].append({"tool": "asset_bars", "arguments": arguments,
                                       "is_error": bool(result.isError), "response": payload})
                print("LIVE", asset, "bars", json.dumps(payload.get("bars")), flush=True)
                save()


if __name__ == "__main__":
    asyncio.run(main())
