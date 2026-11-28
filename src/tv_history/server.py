from __future__ import annotations

import argparse
import asyncio
import os
import socket
import sys
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult
from pydantic import Field

from .analysis import AssetAnalysisService
from .bars import AssetBarsService
from .chart import AssetChartService, ChartResult
from .config import load_settings
from .mcp_response import mcp_result
from .provider import TvDatafeedProvider
from .storage import CsvStorage
from .sync import HistorySynchronizer
from .startup import startup_message
from .trading_session import TradingSessionService
from .tv_auth_refresh import token_refresh_service


settings = load_settings()
storage = CsvStorage(settings)
provider = TvDatafeedProvider(settings)
synchronizer = None
service = None
bars_service = None
chart_service = None

transport_security = TransportSecuritySettings(
    allowed_hosts=[
        "100.123.186.70:*",
        "localhost:*",
        "127.0.0.1:*",
    ],
)

mcp = FastMCP(
    name="TradingView Historical Asset Analysis",
    instructions=(
        "Analyze live or historical market bars, return bar series, or generate "
        "candlestick charts. trading_session returns recurring session times or, with date, "
        "observed historical weekly/daily boundaries; ongoing weeks use learned schedules. "
        "Times are in UTC and exchange-local time; holidays are unknown. "
        "Only asset_bars supports rollover adjustment, default OFF. Explicit rollover=true enables it: for 1h continuous futures, "
        "add the previous close minus rollover open from the switch until that week's close. "
        "Optional rollover_start selects switches from an exact UTC time; rollover_end "
        "is a Monday YYYY-MM-DD label whose week close ends adjustment. With only rollover_end, "
        "use that whole trading week. Explicit intervals include between-week switches. "
        "Analysis and charts always use raw prices. CSV and 4h/1D/1W prices stay raw; rollover=false returns raw hourly prices. "
        "Live analysis and bar series may include the latest "
        "non-final bar while derived analysis uses finalized bars only. "
        "Use EXCHANGE:SYMBOL (preferred) or the legacy "
        "SYMBOL:EXCHANGE format. Supported timeframes: 1h, 4h, 1D, and 1W."
    ),
    transport_security=transport_security,
)


@mcp.tool()
async def trading_session(
    asset: str,
    session: Literal["week", "daily"] = "week",
    date: str | None = None,
) -> CallToolResult:
    """Return recurring or dated observed session windows from cached hourly history.

    asset: EXCHANGE:SYMBOL (preferred), or legacy SYMBOL:EXCHANGE.
    session: week (default) returns the weekly opening/closing window; daily
        returns daily windows for the selected week. Expected templates have
        partial coverage; missing days are unknown.
    date: Optional YYYY-MM-DD, normalized backward to its calendar-week Monday
        even on Sunday. Returns dated observed boundaries for supported history;
        ongoing/future weeks or incomplete history use expectations with metadata.

    UTC is primary with exchange-local times alongside. Undated conversion uses
    the current exchange offset; request again after a daylight-saving offset change.
    Opening is inclusive; closing is exclusive (last hourly open plus one hour).
    Holidays and exceptional closures are unknown. Weekly windows contain breaks.
    Dated boundaries use their own date's timezone offset. Without date, the
    recurring response is unchanged. Reads local caches only; no downloads or initialization.
    """
    result = await asyncio.to_thread(TradingSessionService(storage).get_sessions, asset, session, date)
    return mcp_result(result)


@mcp.tool()
async def asset_analysis(
    asset: str,
    timeframe: Literal["1h", "4h", "1D", "1W"] = "1h",
    timestamp: str | None = None,
    response_version: Literal["execution"] = "execution",
    include_indicators: bool = False,
) -> CallToolResult:
    """Return market analysis at a requested time.

    Inputs:
        asset: EXCHANGE:SYMBOL (preferred), for example RUS:MX1!. The legacy
            SYMBOL:EXCHANGE format, for example BTCUSD:BITSTAMP, is also accepted.
        timeframe: 1h, 4h, 1D, or 1W. Default: 1h.
        timestamp: ISO-8601 time cutoff. Default: current UTC time.
        response_version: execution. May be omitted. Default: execution.
        include_indicators: Also include RSI, MACD, SMA200,
            EMA9/20/50, Bollinger Bands, ADX, and momentum change. Default: false.


    With an explicit timestamp, uses only bars whose close is at or before it.
    Without a timestamp, price_data may be the latest received non-final bar;
    indicators, structure, levels, signals, and other derived metrics still use
    finalized bars only. Bar completion uses source confirmation plus the
    asset-specific delay only at a verified session/period end, with a fresh download.
    Without a usable calendar boundary, native hourly bars can also complete one
    hour after their nominal close with a fresh matching download.
    Execution output contains timestamps
    and bar status, OHLCV and previous-bar data, ATR,
    recent path, market structure and trend state, actionable levels and bar
    signal, week context, weekly VWAP, session data when applicable, and data
    quality. Numeric values use two-decimal precision.
    """
    result = await asyncio.to_thread(
        service.analyze,
        asset,
        timeframe,
        timestamp,
        response_version,
        include_indicators,
    )
    await add_provider_metadata(result, asset)
    return mcp_result(result)


@mcp.tool()
async def asset_bars(
    asset: str,
    timeframe: Literal["1h", "4h", "1D", "1W"] = "1h",
    timestamp: str | None = None,
    count: int = 100,
    sessions: Annotated[int, Field(ge=1)] | None = None,
    rollover: bool = False,
    rollover_start: str | None = None,
    rollover_end: str | None = None,
    start_timestamp: str | None = None,
) -> CallToolResult:
    """Return OHLCV bars, ordered oldest-first.

    Inputs:
        asset: EXCHANGE:SYMBOL (preferred), for example ICEEUR:BRN1!. The legacy
            SYMBOL:EXCHANGE form is also accepted.
        timeframe: 1h, 4h, 1D, or 1W. Default: 1h.
        timestamp: ISO-8601 window cutoff. Default: current UTC time.
        start_timestamp: Optional inclusive lower bound on bar opening times.
            ISO-8601; timezone offsets are converted to UTC, naive times use UTC.
            Must be at or before timestamp. Count/sessions still limit the window;
            bars before this bound are excluded. Omitted: no lower bound.
        count: Bars counting backward from timestamp, 1-5000. Default: 100.
            Returns fewer bars when available history is shorter.
        sessions: Return all bars from the last N distinct UTC trading dates.
            When supplied, sessions takes precedence over count.
        rollover: Default false (raw prices). Explicit true smooths confirmed midweek 1h futures roll gaps
            until that week's close; false returns raw hourly prices.
            CSVs and 4h/1D/1W stay raw. Metadata gives offset and start/end.
        rollover_start: Optional timezone-aware execution start; exclude earlier switches.
        rollover_end: Optional Monday YYYY-MM-DD label; end at that week's close.
            With only rollover_end, start at that week's opening. With no rollover_end,
            each offset ends at its rollover week close. With neither bound, keep
            default per-rollover weeks. Explicit intervals include between-week
            switches. Bounds are ignored when rollover=false.

    Returns OHLCV bar objects with t/is_bar_complete/o/h/l/c/v, effective close,
    sessions and bars covered, ATR-14 on the returned series, and gap quality.
    A bar is eligible once its open is at or before the requested cutoff. The latest
    bar may be incomplete; is_bar_complete applies source confirmation plus the
    asset-specific delay at a verified session/period end with fresh target data.
    Responses add completion_reason, completion_boundary and completion_calendar.
    Historical weekly hourly tails share the observed boundary used by dated
    trading_session; confirmation still requires a later cached successor and
    a cutoff at or after that close. Ongoing weeks use the learned schedule.
    A new ticker initializes 1h/4h/1D/1W history before answering.
    """
    result = await asyncio.to_thread(
        bars_service.get_bars, asset, timeframe, timestamp, count, sessions, rollover,
        rollover_start, rollover_end, start_timestamp
    )
    await add_provider_metadata(result, asset)
    return mcp_result(result)


@mcp.tool()
async def asset_chart(
    asset: str,
    timeframe: Literal["1h", "4h", "1D", "1W"] = "1h",
    timestamp: str | None = None,
    days: int | str = 10,
    response_version: Literal["execution"] = "execution",
    sessions: Annotated[int, Field(ge=1)] | None = None,
) -> CallToolResult:
    """Return a PNG candlestick and volume chart ending at a requested time.

    Inputs:
        asset: EXCHANGE:SYMBOL (preferred), for example RUS:MX1!. The legacy
            SYMBOL:EXCHANGE format, for example BTCUSD:BITSTAMP, is also accepted.
        timeframe: 1h, 4h, 1D, or 1W. Default: 1h.
        timestamp: ISO-8601 chart cutoff. Default: current UTC time.
        days: Calendar days to display, from 1 through 365. Default: 10.
        response_version: execution. May be omitted. Default: execution.
        sessions: Display the last N distinct UTC trading dates. When supplied,
            sessions takes precedence over days.


    Renders only bars confirmed complete by a later received bar or the configured
    asset-specific delay at a verified session/period end with fresh target data.
    Returns a PNG plus metadata with
    requested/effective times, latest-bar status, sessions covered, requested
    window, chart coverage, last_close, chart_low, chart_high, and price_decimals.
    """
    result = await asyncio.to_thread(
        chart_service.render,
        asset,
        timeframe,
        timestamp,
        days,
        response_version,
        sessions,
    )
    if isinstance(result, dict):
        await add_provider_metadata(result, asset)
        return mcp_result(result)
    assert isinstance(result, ChartResult)
    await add_provider_metadata(result.metadata, asset)
    return mcp_result(result.metadata, result.image_bytes)


async def add_provider_metadata(result, asset):
    if synchronizer is not None:
        try:
            result["provider_metadata"] = await asyncio.to_thread(
                synchronizer.get_provider_metadata, asset)
        except (ValueError, OSError):
            from .provider_metadata import unknown_metadata
            result["provider_metadata"] = unknown_metadata()


def main() -> None:
    global synchronizer, service, bars_service, chart_service
    parser = argparse.ArgumentParser(description="TradingView historical analysis MCP server")
    parser.add_argument(
        "transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
        nargs="?",
    )
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8010")))
    args = parser.parse_args()
    if args.transport == "streamable-http":
        startup_message("Checking HTTP listen address availability...")
        try:
            check_listen_address(args.host, args.port)
        except OSError as exc:
            parser.error(f"Cannot start MCP on {args.host}:{args.port}: {exc}. "
                         "Stop the existing listener or choose another port. "
                         "No history refresh was started.")
    synchronizer = HistorySynchronizer(settings, provider, storage, refresh_on_start=True)
    startup_message("Preparing analysis, bars, and chart services...")
    service = AssetAnalysisService(settings, synchronizer)
    bars_service = AssetBarsService(settings, synchronizer)
    chart_service = AssetChartService(settings, synchronizer, storage)

    startup_message(f"Starting MCP transport ({args.transport})...")
    with token_refresh_service(settings):
        if args.transport == "stdio":
            mcp.run()
        else:
            try:
                run_http(args.host, args.port)
            except KeyboardInterrupt:
                # Uvicorn replays SIGINT after completing graceful shutdown.
                return


def run_http(host: str, port: int) -> None:
    import uvicorn

    config = uvicorn.Config(
        mcp.streamable_http_app(),
        host=host,
        port=port,
        log_level=mcp.settings.log_level.lower(),
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)
    # A reset during Windows Proactor socket cleanup can prevent detachment.
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with asyncio.Runner(loop_factory=loop_factory) as runner:
        runner.run(server.serve())


def check_listen_address(host: str, port: int) -> None:
    """Fail before backups/downloads if another process already owns the port."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as probe:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        probe.bind((host, port))


if __name__ == "__main__":
    main()
