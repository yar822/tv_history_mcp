"""Check whether a dedicated Chrome session can supply a TradingView chart token."""

import argparse
import json
from pathlib import Path
from threading import Event

from tv_history.provider_metadata import collect_metadata
from tv_history.tv_browser_auth import DEFAULT_CHROME, capture_chart_token


WORKSPACE = Path(__file__).resolve().parents[1] / "official_tv_mcp"


def probe(chrome, timeout):
    print("Sign in to TradingView in the Chrome window, then reload that chart tab.", flush=True)
    captured = capture_chart_token(chrome, WORKSPACE / ".chrome-profile", Event(),
                                   timeout=timeout, headless=False)
    if captured is None:
        print("No unexpired chart token observed. Check chart sign-in and retry.")
        return 1

    token, expiry = captured
    metadata = collect_metadata("RUS:MX1!", token)
    print(json.dumps({
        "captured": True,
        "expires_at_utc": expiry.isoformat() if expiry is not None else None,
        "provider_metadata": metadata,
    }, indent=2))
    return int(metadata.get("resolved_symbol") != "RUS:MX1!" or metadata.get("auth_token") is not True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=180, help="Seconds to wait for chart sign-in")
    parser.add_argument("--chrome", type=Path, default=DEFAULT_CHROME)
    args = parser.parse_args()
    raise SystemExit(probe(args.chrome, args.timeout))
