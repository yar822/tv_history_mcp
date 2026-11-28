"""Validate project token loading without printing credentials or changing caches."""
import logging
import os
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from tvDatafeed import Interval
from tv_history.provider import TvDatafeedProvider
from tv_history.tv_auth import read_token

logging.disable(logging.CRITICAL)
project = Path(__file__).resolve().parents[1]
expected = read_token()
assert expected, "Token file is empty"
previous_cwd = Path.cwd()
try:
    os.chdir(project.parent)
    provider = TvDatafeedProvider(None)
    client = provider._get_client()
    if client.token != expected:
        raise RuntimeError("Project token was not loaded")
    assert provider._get_client() is client
    print("Project token loaded from a different working directory; client reused.")
finally:
    os.chdir(previous_cwd)

with patch("tv_history.provider_client.UtcTvDatafeed") as factory:
    factory.return_value.token = "login-fallback"
    with patch("tv_history.provider.read_token", return_value=""):
        fallback = TvDatafeedProvider(None)._get_client()
    assert fallback.token == "login-fallback"
print("Missing and empty token files preserve login fallback.")

client._TvDatafeed__ws_timeout = 10
try:
    bars = client.get_hist("SI1!", "RUS", Interval.in_1_minute, n_bars=2)
    if bars is None or bars.empty:
        raise RuntimeError("No live bars returned")
    print("Direct provider client check:", datetime.now().isoformat(),
          "last bar:", str(bars.index[-1]), "close:", float(bars.iloc[-1]["close"]))
finally:
    if client.ws:
        client.ws.close()
