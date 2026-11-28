# TradingView official MCP probe

Run this from the repository root in PowerShell.

```powershell
uv run python study/probe_official_tv_mcp.py
```

The probe opens TradingView in your default browser. Sign in if needed and
select **Allow**. TradingView returns authorization through a temporary listener
on `127.0.0.1`. The probe prints the server and tool names, access-token TTL if
reported, whether a refresh token was issued, and the `get_ohlcv` response for
three hourly `RUS:MX1!` bars. Look at `symbol` and `notice` for the returned
listing and feed mode. OAuth credentials stay in memory for the run.

TradingView requires an active paid plan for MCP authorization. If the browser
shows **A paid plan is required**, stop the waiting probe with **Ctrl+C** and
retry with an eligible account.

```powershell
uv run python study/probe_official_tv_mcp.py --symbol 'RUS:MX1!' --interval 15m --count 5
```

If your TradingView session is in Chrome, you can open the consent page there.

```powershell
uv run python study/probe_official_tv_mcp.py --browser 'C:\Program Files\Google\Chrome\Application\chrome.exe'
```

See [TradingView's official MCP documentation](https://www.tradingview.com/mcp/docs)
for account eligibility, usage limits, and terms.

## Local chart-token test

From the repository root, run this command with Chrome installed.

```powershell
uv run --no-sync python study/probe_tv_browser_token.py
```

The probe opens a separate Chrome window using the ignored `.chrome-profile`
directory here. Sign in through TradingView and reload the chart in that window.
The probe listens for the chart's outgoing authentication message, checks the
token expiry, and makes one MX symbol lookup. It prints the expiry and feed
metadata. The token stays in memory. The dedicated
window closes when the probe finishes, and its profile preserves sign-in for the
next run. Use `--chrome` to specify a different Chrome executable.

The main MCP's `provider.token_refresh` service reuses this profile in headless
Chrome and stores a validated credential in `_secrets/tv_auth.json`. This probe
can restore an expired browser sign-in for the service's next retry.
