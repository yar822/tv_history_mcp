"""Check optional boundary JSON through the running MCP; run from repo root.

Usage: .venv/Scripts/python.exe study/check_completion_boundary_live.py
       --output data/investigations/completion_boundary_live_20261122.json
"""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


def reject_constant(value):
    raise ValueError(f"Nonstandard JSON constant: {value}")


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    request = {"asset": "COMEX:GC1!", "timeframe": "1h",
               "timestamp": "2026-11-13T22:00:00Z", "count": 240,
               "rollover": True, "rollover_start": "2026-11-09T00:00:00Z",
               "rollover_end": "2026-11-09"}
    cases = [("asset_bars", request),
             ("asset_bars", {k: v for k, v in {**request, "rollover": False}.items()
                             if k not in {"rollover_start", "rollover_end"}}),
             ("trading_session", {"asset": "COMEX:GC1!", "session": "week", "date": "2026-11-09"})]
    report = {"checked_at": datetime.now(timezone.utc).isoformat(),
              "url": "http://127.0.0.1:8010/mcp", "calls": [], "passed": False}

    def save():
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")

    try:
        async with streamablehttp_client(report["url"], timeout=60, sse_read_timeout=60) as (read, write, _):
            async with ClientSession(read, write) as client:
                initialized = await client.initialize()
                report["server"] = initialized.serverInfo.model_dump(mode="json")
                for tool, arguments in cases:
                    result = await client.call_tool(tool, arguments)
                    text = next(c.text for c in result.content if c.type == "text")
                    payload = json.loads(text, parse_constant=reject_constant)
                    structured = result.structuredContent
                    encoded = json.dumps(structured, allow_nan=False, sort_keys=True).encode()
                    assert not result.isError, payload
                    assert structured is not None and payload == structured
                    item = {"tool": tool, "arguments": arguments, "strict_json": True,
                            "text_matches_structured": True,
                            "structured_sha256": hashlib.sha256(encoded).hexdigest(),
                            "text": text, "response": structured}
                    if tool == "asset_bars":
                        bars = payload["bars"]
                        assert len(bars) == payload["bars_returned"] == 240
                        for bar in bars:
                            boundary = bar["completion_boundary"]
                            assert boundary is None or isinstance(boundary, str)
                            if boundary is not None:
                                assert datetime.fromisoformat(boundary.replace("Z", "+00:00")).tzinfo is not None
                            assert type(bar["is_bar_complete"]) is bool
                            assert isinstance(bar["completion_reason"], str)
                            assert all(math.isfinite(bar[k]) for k in ("o", "h", "l", "c", "v"))
                        item["summary"] = {"bars": len(bars),
                            "null_boundaries": sum(b["completion_boundary"] is None for b in bars),
                            "timestamp_boundaries": sum(b["completion_boundary"] is not None for b in bars),
                            "complete_bars": sum(b["is_bar_complete"] for b in bars), "last_bar": bars[-1]}
                        assert bars[-1]["completion_boundary"] == "2026-11-13T22:00:00+00:00"
                        assert bars[-1]["is_bar_complete"] is True
                    else:
                        assert payload["status"] == "observed"
                        assert payload["sessions"][-1]["close"]["datetime"] == "2026-11-13T22:00:00Z"
                    item["passed"] = True
                    report["calls"].append(item)
                    save()
                    print(tool, json.dumps(item.get("summary", payload), allow_nan=False), flush=True)
        adjusted, raw = [call["response"]["bars"] for call in report["calls"][:2]]
        keys = ("t", "is_bar_complete", "completion_reason", "completion_boundary")
        assert [[b[k] for k in keys] for b in adjusted] == [[b[k] for k in keys] for b in raw]
        report["rollover_preserves_completion_metadata"] = True
        report["passed"] = True
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        save()
    print("RESULT PASS", args.output, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
