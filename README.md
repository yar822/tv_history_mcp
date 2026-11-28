# tv-history MCP

Standalone historical asset-analysis MCP server backed by tvDatafeed and local
timeframe-specific CSV files.

See [CHANGELOG.md](CHANGELOG.md) for dated changes and validation results.

Assets are loaded dynamically. TradingView-style `EXCHANGE:SYMBOL` is preferred,
for example `RUS:MX1!`. The existing `SYMBOL:EXCHANGE` format remains accepted
for backward compatibility. A new ticker request initializes all four native
timeframes (1h, 4h, 1D, 1W) before answering, independent of response count.

## Install and run

The provider reads `_secrets/tv_auth.json` before each TradingView request. The
file contains `token`, `updated_at`, `expires_at`, and `updated_by`. Timestamps
use UTC at whole-second precision, for example `2026-11-17T12:37:40`. If the
JSON file is absent, the provider can read the legacy
`_secrets/tv_token.txt`. A changed nonempty token takes effect without a restart.
When the provider replaces the token in an existing client, it prints one
message to stderr with the expiry in Istanbul time if available.

The `provider.token_refresh` section of `config.yaml` controls the MCP's
background refresh service. The service refreshes 15 minutes before the token's
expiry. If the token has no expiry claim, it uses `updated_at` plus
`interval_hours`, which defaults to three hours. It reuses the dedicated Chrome profile,
validates the new token with one MX lookup, and atomically replaces the JSON
file. Failed refreshes keep the saved token, log the next retry time in Istanbul,
and retry after the same `interval_hours` setting.
Set `enabled: false` to disable the worker or `chrome_executable` to specify a
different Chrome path. Run one refresh worker per dedicated profile. If sign-in
expires, use the [interactive Chrome probe](official_tv_mcp/README.md#local-chart-token-test)
to sign in again. The service runs while the MCP process is active.

Bar timestamps are decoded directly from TradingView Unix timestamps into
timezone-aware UTC. Changing the PC timezone requires no configuration change
or restart after this version is running. Restart once to activate this update.
The legacy `storage.provider_naive_timezone` setting is accepted but ignored.
Existing correctly stored UTC caches and exchange timezone rules are unchanged.
Timezone-naive provider results are rejected rather than assigned a guessed zone.

### Provider metadata

Startup prints brief progress messages to stderr: HTTP address validation when
applicable, cache backup, asset discovery, cached metadata loading, symbol metadata
refresh, futures rollover refresh, history/calendar checks and repairs, registry
saving, service preparation, and transport launch. Each phase runs across the
known assets before the next phase begins.
Messages describe logical stages rather than individual tickers. Stdout remains
reserved for the MCP stdio protocol.

Analysis, bars, and chart MCP responses include `provider_metadata`, for example:

```json
{"provider_metadata": {"resolved_symbol": "COMEX_DL:GC1!", "delay_seconds": 600, "auth_token": true}}
```

A separate symbol-only lookup runs once per known ticker at startup, and once
before the first response for a new ticker. The result is stored in the ticker's
existing `coverage.json` and reused until the token changes or the server
restarts. It does not change OHLCV
extraction or completion rules. Lookups are serialized with provider downloads.
`delay_seconds: null` means no numeric delay was reported. `auth_token` is true
when symbol resolution succeeds after token authentication, false for anonymous
access or explicit rejection, and null when status cannot be established.
Lookup failures return unknown metadata without preventing normal bar requests.
Each unavailable ticker can add up to the lookup timeout (5 seconds, plus connection
cleanup) to startup. After token rotation, the next metadata request for each
ticker refreshes its observation.

```powershell
cd C:\_tools\202607_tradingview_mcp\tv_history
uv sync
uv run tv-history-mcp
```

HTTP transport:

```powershell
uv run tv-history-mcp streamable-http --host 127.0.0.1 --port 8010

#or for Tailscale IP
uv run tv-history-mcp streamable-http --host 0.0.0.0 --port 8010 
```

The MCP endpoint is `http://127.0.0.1:8010/mcp`.

Codex registration for the HTTP server:

```powershell
codex mcp add tv-history --url http://127.0.0.1:8010/mcp
```

Or let Codex launch the stdio server:

```powershell
codex mcp add tv-history -- C:\_tools\202607_tradingview_mcp\tv_history\.venv\Scripts\python.exe -m tv_history.server
```

## Tool

```text
asset_analysis(
  asset="BITSTAMP:BTCUSD",
  timeframe="1h",
  timestamp="2026-07-01T12:00:00Z"
)
```

When `timestamp` is omitted, `price_data` may contain the latest received
non-final bar. Its `is_bar_complete` status uses successor confirmation, a
verified session-boundary exception, or the hourly elapsed fallback with fresh data;
all derived analysis continues to use finalized bars only.

The compact execution response is the only response format and is returned by
default. The `response_version` parameter may be omitted. Use
`include_indicators=true` when raw indicators are needed.

```text
asset_analysis(
  asset="BITSTAMP:BTCUSD",
  timeframe="4h",
  timestamp="2026-07-01T12:00:00Z",
  include_indicators=true
)
```

```text
asset_bars(
  asset="ICEEUR:BRN1!",
  timeframe="1h",
  timestamp="2026-03-23T00:00:00Z",
  sessions=4
)
```

`asset_bars` returns OHLCV bars oldest-first. It includes an opened latest bar by
default and marks each bar with `is_bar_complete`. Use `count` (1–5000) or `sessions`;
when both are supplied, `sessions` wins. A single call can return up to 5,000 bars;
shorter available history returns fewer bars.

Use optional `start_timestamp="2000-01-01T00:00:00Z"` to exclude bars whose
opening time is earlier than that instant (inclusive start). `timestamp` remains
the end cutoff and must be at or after `start_timestamp`. The existing `count`
or `sessions` selection still applies, so the first returned bar may be later
than the requested start. Offsets are converted to UTC; timestamps without an
offset use UTC. Omit `start_timestamp` for the existing behavior. An empty
window returns an empty `bars` list.

```text
asset_chart(
  asset="BITSTAMP:BTCUSD",
  timeframe="4h",
  timestamp="2026-07-01T12:00:00Z",
  days="10"
)
```

`asset_chart` returns a PNG candlestick chart with red/green bodies, wicks, and
volume, plus a compact metadata block describing the asset and chart range.
Use `sessions` instead of `days` to request a fixed number of trading dates;
`sessions` wins when both are supplied. All tool errors use the same structured
error object and are marked as MCP errors.

Supported timeframes are `1h`, `4h`, `1D`, and `1W`. Each timeframe is fetched
directly from tvDatafeed and stored independently as `1h.csv`, `4h.csv`,
`1D.csv`, or `1W.csv`. Analysis and charts read the requested timeframe file;
they do not construct higher-timeframe bars from `1h.csv`.

### Recurring trading sessions

`trading_session(asset, session="week", date=None)` reads the saved calendar and returns
recurring weekday/time windows learned from hourly history. `asset` accepts
`EXCHANGE:SYMBOL` or the legacy `SYMBOL:EXCHANGE` format. Omit `date` to keep the
recurring weekday/time response described below.

```python
trading_session(asset="CME_MINI:NQ1!")
trading_session(asset="CME_MINI:NQ1!", session="daily")
trading_session(asset="CME_MINI:NQ1!", date="2025-09-28")
```

The default `week` mode returns one weekly opening/closing pair. `daily` returns
available daily templates, preserving overnight sessions and separate runs
around breaks. Each entry in `sessions` contains `open` and `close` objects with
`day` and UTC `time` (for example Sunday `22:00:00Z` to Friday `21:00:00Z` for NQ
at Chicago offset -05:00), plus a `local` opening/closing pair and the response's
`local_timezone`. Weekdays come from each ticker's rule. Equal weekly endpoints
mean a full seven-day window, as with BTC Monday-to-Monday.

UTC conversion uses the exchange's **current offset**, recorded in metadata as
`utc_offset_applied` (for example `-05:00`). `utc_offset_collected_at_utc` records
the UTC date/time when that offset was calculated for this response, using the
same instant as the conversion. It is separate from the saved calendar's build
and training dates. Request again after a daylight-saving offset change. This is not a dated or
all-year UTC timetable. Opening is inclusive; closing is exclusive, inferred
as the last hourly opening plus one hour. Holidays and exceptional closures are
unknown, and weekly windows can contain daily breaks.

Metadata reports construction method, saved build/training times and available
evidence counts. Weekly results use `status="recurring_rule"`; daily templates
use `status="partial"` and `coverage="observed_templates_only"` because missing
weekdays are unknown, not confirmed closures. Daily per-pattern agreement counts
are not stored and are not invented. BTC can have a ready weekly rule but no
learned daily sessions. Missing/unusable evidence returns `status="unavailable"`,
a reason, and an empty `sessions` list.

This tool performs no downloads, ticker initialization, retraining or cache
writes. Initialize a new ticker through an existing price tool first. Restart
the MCP server after upgrading to expose the new tool/parameters.

#### Optional dated week

`date` accepts a strict `YYYY-MM-DD` and always normalizes backward to Monday,
including on Sunday, for every ticker. For example `2025-09-28` selects the week
labelled `2025-09-22`. Actual bars retain their existing asset-specific week
ownership: NQ's selected week can open on Sunday September 21. The response
echoes `requested_date` and `week`. Daily mode returns windows within that same
selected week, not only the requested day.

Dated `sessions` retain their weekday/time fields and add `datetime` to every
UTC/local opening and closing, plus `basis="observed"` or `"expected"` per window.
Ended weeks use observed hourly boundaries only when cached groups bracket the
selected week and saved coverage contains no overlapping **confirmed missing-data**
gaps (`status="incomplete"`). A gap classified `uncertain` does not trigger a
fallback: it could be a holiday or normal closure. Such weeks retain observed
boundaries with `metadata.coverage="uncertain"`, `uncertain_1h_gap_count` and
`confirmed_missing_gap_count`. These counts represent gap intervals in hourly
history, not individual missing bars. The existing hourly coverage checker flags
confirmed missing data when other cached bars demonstrate trading inside the
hole (for example a complete 4h interval inside a gap in 1h history).
Historical observations are not clipped to the current recurring pattern.
Daily observations split contiguous hourly runs at physical gaps, preserving
overnight, shortened and skipped sessions. Unexplained gaps remain unknown;
these runs are not claimed to be verified exchange sessions or named holidays.
Closing remains the last hourly opening plus one
hour, not an independently verified exchange closing timestamp.

Weeks are classified against the current clock and the asset's week-ownership
convention, not the historical query cutoff. The current owning week continues
to use the learned schedule even after its expected Friday close.

Ongoing/future weeks return `status="expected"`. Incomplete, missing, unreadable
or unverified historical coverage also returns expected boundaries when a saved
rule exists, with `metadata.history_fallback=true` and `expectation_reason` such
as `incomplete_history`, `history_unavailable` or `coverage_unknown`. Historical
expectations are never labelled observed. Metadata distinguishes `week_state`,
cache coverage and available evidence. Expected daily templates retain partial
coverage via `template_coverage="observed_templates_only"`; unknown weekdays
are not filled in. Without a usable rule, expectations remain unavailable.

Dated conversions use each boundary's historical/future timezone offset, not
today's offset. Local ISO timestamps expose those offsets; metadata reports
`utc_basis="boundary_dates"` and `evaluated_at_utc`. The single
`utc_offset_applied`/`utc_offset_collected_at_utc` pair belongs to undated
responses only. Ambiguous/nonexistent expected DST boundary times return an
unavailable reason. No holiday calendar is available; observed history can
reflect holidays, while expected boundaries cannot account for them. All dated
lookups are read-only and perform no history refresh.

### Futures rollover calendar

Only `asset_bars` accepts `rollover: bool = false`; omitted requests return raw
prices. Explicit `rollover=true` enables adjustment. On `1h` continuous front-month
futures, the served OHLC view adds `previous raw close - rollover raw open` from
a confirmed hourly rollover until the exclusive trading-week close. Volume is
unchanged. `rollover=false` returns raw hourly prices. Native `4h`, `1D`, `1W`,
and all price CSVs remain unchanged. Analysis and chart tools always use raw prices and expose no rollover parameters
or adjustment metadata.
Completion/receipt checks always run against raw prices before adjustment.

`asset_bars` also accepts optional `rollover_start` (timezone-aware ISO timestamp,
normalized to UTC) and `rollover_end` (Monday label, `YYYY-MM-DD`):

| Bounds supplied | Effective interval |
| --- | --- |
| Neither | Each rollover's own trading week, preserving the between-week skip |
| Start only | Exclude earlier switches; each included offset ends at its own week close |
| End week only | From that trading week's opening through its close |
| Both | From the exact start through the specified week's close |

Start is inclusive and end exclusive. Only switches inside the interval count;
prices before the first included switch remain raw. Explicit intervals include
between-week switches, and offsets accumulate across weeks until the resolved end.
An omitted end is resolved per event, never left open indefinitely. Bounds are
ignored when `rollover=false`; other timeframes stay raw. Invalid date labels,
naive start timestamps, reversed intervals, or an unavailable calendar for an
explicit end return `INVALID_PARAMETER` rather than guessing.

For example, `rollover=true, rollover_start="2026-09-18T19:00:00Z",
rollover_end="2026-09-21"` includes Brent's September 24 switch and ends
September 25 at 22:00 UTC. End week `2026-09-28` instead extends adjustment to
October 2 at 22:00 UTC. Exchange timezone/DST rules determine both boundaries.

The response's `rollover` object contains `enabled`, `applied`, `status`,
`latest_bar_offset`, requested bounds, resolved UTC/local bounds, `end_basis`,
and relevant `events`. Without a shared end, each event reports its own bounds.
Applied events give contract pairs,
week, `offset`, `applied_from_utc`, `applied_until_utc` (exclusive), local bounds,
and source prices. Events in the supplied history can affect indicators even
when the latest bar is outside the rollover week; `latest_bar_offset` then is 0.

Independent raw price gaps are calculated once and saved atomically in
`rollover_adjustments.json` (schema 2), without request-specific ends or cumulative
offsets. Older records migrate using their saved `gap_offset`, preserving the
original source-price provenance. Each request sums only included active gaps;
changing episode bounds cannot inherit an excluded event's cumulative offset.
Without explicit bounds a rollover at the week boundary is skipped.
Daily-only rollover anchors, missing rollover/previous bars, unknown
weeks, confirmed missing history at the switch, or revised switch timestamps
remain raw with a reason in metadata. Ordinary session breaks are allowed: the
formula removes the entire observed gap, including any intervening market move.
The discontinuity returns after the adjustment interval ends. Missing/corrupt metadata
or persistence failure leaves the view raw with an unavailable status.

The existing `calendar.json` also stores `trading_weeks` for future hourly-only
rollover adjustment. Schema 2 stores one recurring local opening/closing pair
relative to a Monday week label, plus timezone and observation counts. Only 1h
timestamps are used: no daily, 4h or weekly data dependency remains.

The learner uses the configured calendar lookback, excludes both edge weeks,
and selects the most frequent opening/closing pair with at least the configured
minimum observations (default four). Tied patterns remain unavailable. A close
is the final hourly opening plus one hour. For futures, weekend openings are
grouped with the following Monday; `utc_calendar` assets use Monday–Sunday.
This is an explicit week-label convention, not inferred holiday ownership.

`hourly_trading_week` applies the local boundaries, including DST, to a supplied
bar timestamp and returns its Monday label and UTC/local week bounds. It works
for incoming/future bars without a daily refresh. The start is inclusive and
the close exclusive. Outside the normal window, or without a supported rule,
it returns no assignment. This is week membership, not a session-open check:
daily breaks and holidays inside the window do not create new weeks.

This compact rule replaces the earlier daily-dependent interval list. Unusual
weekend sessions and historical schedule changes may lie outside the dominant
pattern. Rules rebuild with the existing calendar lifecycle; old schemas
rebuild on startup. Existing candle-close rules remain unchanged.

Continuous front-month symbols (`1!`) also collect TradingView's separate
`BarSetContinuousRollDates` study. The versioned study ID is discovered from
the server; this is an internal TradingView interface, not a guaranteed API.
Historical and published future events are stored in one `rollovers.json`
beside the asset's existing CSVs, for example
`data/ICEEUR/BRN1_-094a59d238/rollovers.json`. Ordinary assets, individual
contracts and `2!` symbols are not queried by this collector.

The file contains `schema_version: 2`, the source study ID, the source IANA
`timezone`, successful `checked_at_utc`, `last_attempt_at_utc`, `last_result`
(`events` or `empty`), and an ordered `events` list. Each event stores:

```json
{
  "from": "ICEEUR:BRNZ2026",
  "to": "ICEEUR:BRNF2027",
  "trading_date": "2026-10-26",
  "scheduled_at_utc": "2026-10-25T22:00:00+00:00",
  "scheduled_at_local": "2026-10-25T22:00:00+00:00",
  "timestamp_basis": "1h",
  "first_seen_at_utc": "2026-09-24T08:21:24+00:00",
  "last_seen_at_utc": "2026-09-24T08:21:24+00:00"
}
```

UTC is authoritative; local time is also saved using the document's timezone,
including DST. Local means source/exchange time, not the computer's timezone.
The source trading-date label can differ from the calendar date of the
scheduled bar. Source timezone is used even if the analysis profile uses another
zone (COMEX reports New York, while the configured profile uses Chicago).
`timestamp_basis` identifies an hourly (`1h`) or daily (`1D`) source bar anchor.
Daily anchors provide advance calendar coverage, not confirmation of the exact
first hourly switch bar; holiday/session mapping can place the anchor before the
trading date. Hourly anchors take precedence when available. Only events with
an hourly anchor can activate the adjustment described above.

Collection runs once per known asset at each normal MCP startup
(`refresh_on_start=True`), regardless of how recently its calendar was saved.
Requests never refresh the source rollover schedule (`asset_bars` may
save newly calculated offsets separately). There are no timed
updates or retries during the running process; failed attempts wait until the
next startup and preserve the saved calendar. Assets first requested after startup
are collected on the next startup. Schedule revisions are picked up on restart.

The study uses separate hourly and daily chart sessions; supporting OHLCV is
discarded. All hourly events are retained, including historical negative indices
and future indices outside the supporting series. The daily query adds the next
three future events, with hourly timestamps taking precedence for matching pairs.
Later startups replace daily anchors when hourly ones become available.
`future_target: 3`, `future_available`, and `future_status` (`ready` or `limited`)
describe coverage at the last successful check. `ready` means at least three
published future events, not confirmed execution timestamps. The source controls
coverage; absence of an event is **not** proof that no rollover will occur.
September 24 validation retained all 51 previously identified 2025–2026 events
and collected three future events for each of SI/MX/GC/BRN/NQ. This replaces the
initial hourly-only query, which returned just one future Brent event.

Events merge by old/new contract pair: a revised timestamp updates that pair,
and events missing from a later response are retained with their older
`last_seen_at_utc`. Only records seen at the latest successful check are part of
that latest source snapshot. This compact file retains collection dates, not a
full schedule revision archive. Empty completed responses are marked `empty`
without erasing prior events; failed requests preserve the last successful
calendar and add a sanitized `last_error`. On a first failure the file contains
attempt/error metadata only. Writes are atomic and calendars are included in
the existing startup backup. Corrupt/unwritable calendar files do not prevent
price requests and produce a sanitized warning.

Live provider/storage validation can be run from the repository root with
`study/validate_rollover_collection.py --output <explicit-directory> --reference
<historical-study-results.json> --minimum-future 3`. Its optional `--populate` writes only rollover
metadata after comparison succeeds; it verifies existing price CSV hashes.
Restart the MCP to activate automatic collection in the running process.

### Completion policy and frozen calendars (2026-09-09)

Restart MCP to activate these changes. Running agent-loop processes retain bars
they already consumed; this update does not rewrite earlier trading decisions.

Live validation on September 9 identified repeated pandas metadata copies during
row iteration, especially with large BTC history. The follow-up fix keeps receipt
and calendar evidence outside per-row iteration and normalization inputs. Restart
MCP again if it was launched before that fix. The completion policy is unchanged.

Cached responses reuse the normalized price view when coverage checking has not
changed source data. Weekly profiles share the already computed daily mapping;
raw-bar responses evaluate completion only for returned rows while retaining full
raw successor and receipt evidence. Normalization still examines the supporting
history and returns its existing diagnostics. Data repairs rebuild the view.
Download/mutation locking is retained. See the changelog for before/after response
comparisons and cached-request timing results; restart MCP to load the optimization.

Elapsed time alone never completes a latest bar. A later raw
source bar in the same asset/timeframe series confirms the preceding bar. Raw
source timestamps determine ordering even when 1D/1W labels are normalized.

Without a successor, calendar-based completion requires a learned physical boundary
and a successful download **started at or after boundary + asset delay**, containing
the target candle. Receipt metadata includes an OHLCV fingerprint so stale receipt
evidence cannot authenticate a changed CSV row. The project delay is 20 minutes;
asset overrides take precedence over exchange overrides and the default. The
same asset delay applies to calendar boundaries for 1h/4h/1D/1W. Native hourly
bars without a usable boundary have a separate one-hour post-close fallback,
also requiring a fresh matching download.
These delays do not guarantee immunity from later provider/settlement corrections.

Startup first backs up the caches, then checks per-ticker metadata in
`coverage.json`. If the four CSV file sizes/modification times, relevant settings,
checker version and saved calendar file are unchanged, it reuses the calendar and
gap-check result without reading price files or downloading history. Missing
metadata or changed inputs trigger calendar rebuilding and a local gap check of
the last 100 calendar days ending at the ticker's latest cached timestamp. One
preceding bar is retained to detect holes crossing the check window's boundary.
An old cache alone does not trigger a startup download. A shorter intraday tail
can trigger repair if another cached intraday timeframe proves trading continued;
the check never treats the interval from the cache end to now as a missing range.

Only timeframes with unexplained gaps not already attempted receive a full-batch
repair. After merging, startup rechecks coverage and rebuilds the calendar if data
changed. Failed repairs retain cached data and error/attempt records; other
affected timeframes continue. Unresolved intervals remain explicit, and a restart
alone does not repeat the same unsuccessful repair. Metadata is saved after the
check and any repairs. Historical requests older than the startup window still
receive a full local coverage audit in the normal request path.

New tickers build calendars after completing four-timeframe initialization.
Ordinary downloads do not rebuild calendars; changed files invalidate their
startup metadata for the next launch. Runtime hourly observations contradicting
a predicted break suspend the affected rule without learning a replacement.
Completion flags still evaluate current cutoff and fresh receipt evidence per
request; they are not cached in startup metadata. Importing the server module
does not start downloads. Direct synchronizer users opt into the startup check
and selective repair lifecycle with `refresh_on_start=True` (the MCP entry point
does so).

For HTTP transport, the entry point checks the configured listen address before
starting backups or history downloads. If another process owns the port, it exits
with a clear error and does not refresh the caches. Stop the old MCP instance
before launching its replacement on the same port.

The learner selects 30 qualifying trading-session dates within a 90-day bound.
Contiguous hourly segments are grouped by their local starting date, so multiple
segments around an intraday break count once. Overnight segments retain their
starting date. The first/last partial runs, anomalous segment shapes, and dates
missing expected segments are excluded. From the latest 30 candidate session dates,
each weekday/start-time group uses its most frequent exact pattern with at least
two matches. Tied patterns leave the group unavailable. Native boundary rules use
the same selection, keeping close and next-opening times together; no percentage
agreement or latest-sample match is required. Older matching dates may fill the
30 qualifying dates. Missing timezone configuration defaults to UTC; insufficient
data still disables learned exceptions.
`market_rules.exchanges` is the shared source for calendar timezones and daily/
weekly timestamp profiles. Each ticker inherits its exchange's `timezone` and
`timestamp_profile`; entries under `symbols` override individual fields. An
omitted field inherits its default, while `timestamp_profile: null` explicitly
preserves native timestamp labels. Symbol names are case-insensitive bare ticker
names, and requests accept both EXCHANGE:SYMBOL and SYMBOL:EXCHANGE.

RUS defaults to Europe/Moscow and moex_futures, with explicit null profile
exceptions for SBER and YDEX. COMEX/CME_MINI default to America/Chicago and
cme_overnight, ICEEUR to Europe/London and ice_brent, and BITSTAMP to UTC and
utc_calendar. This intentionally applies the configured profile to new tickers;
add symbol exceptions for instruments using different date conventions. Session
hours and breaks are still learned separately per ticker. Unconfigured exchanges
retain native labels and learn calendars in UTC. Omitted exchange timezones also
default to UTC; explicit exchange/symbol timezones take precedence. UTC-based
calendars do not follow a market's seasonal local-time changes automatically.

Restart MCP after changes to rebuild existing calendars. Local civil times,
rather than fixed UTC offsets, instantiate boundaries across DST. Profiles now
receive the same resolved timezone used by the calendar. Legacy profile/timezone
configuration remains supported when `market_rules` is absent; mixing both
formats is rejected to avoid ambiguous precedence. Legacy defaults in Python
exist only for compatibility, not as a timezone source for unified market rules.

1h exceptions apply before physical breaks; 4h exceptions require the native
candle to end there (including verified shortened final candles). 1D/1W exceptions
require the final segment of the native daily/weekly period. Native O/H/L must
match the corresponding hourly history; settlement close and volume are not used
to infer ownership. There must be sufficient repeated evidence for **each** rule.
A ready calendar may therefore have no verified weekly rule: those weekly bars
continue waiting for successors. Continuous markets have no midnight physical-break
exception. Sub-hour closures cannot be inferred from hourly timestamps; learned
ends conservatively use the last hourly opening plus one hour.

Date-specific overrides support known special closes. Example (illustrative only):

```yaml
market_rules:
  exchanges:
    RUS:
      timezone: Europe/Moscow
      timestamp_profile: moex_futures
      symbols:
        SBER: {timestamp_profile: null}
        YDEX: {timestamp_profile: null}
    NASDAQ:
      timezone: America/New_York
      timestamp_profile: null
calendar:
  completed_sessions: 30
  lookback_days: 90
  min_observations: 2
  boundary_overrides:
    "NASDAQ:EXAMPLE":
      1D:
        "2026-09-01T13:30:00Z": "2026-09-01T17:00:00Z"
```

Overrides map the **raw native opening**, not the normalized trading label, to
the actual period close. They still require the asset delay and fresh target data.

New ticker initialization downloads 1h, 4h, 1D, and 1W at `provider.initial_bars`
(currently 5000). Each download retains retry caps 5000/5000/5000/4000/2000, each
bounded by that configured limit, with five-second retry waits. Concurrent
requests share initialization. Successful timeframes persist across failures and
restarts; subsequent requests retry missing timeframes. MCP startup selectively
repairs gaps detected in changed caches. Initialization and gap-repair downloads
can take longer than ordinary calls.

New local artifacts, beside the unchanged OHLCV CSV files:

- `data/ticker_registry.json`: initialized timeframes by canonical ticker.
- `<asset>/calendar.json`: one shared weekday session schedule in the exchange
  timezone, with named start/end times and day offsets for overnight sessions.
  Verified native bar alignments refer to those sessions across 1h/4h/1D/1W;
  reopening times are derived from the schedule unless a verified provider
  exception requires an explicit override. Unknown alignments remain unknown.
- `<asset>/coverage.json`: the latest startup check, each unresolved gap once
  with its repair-attempt flag, and the remaining completion receipt evidence.
  Resolved repair markers and duplicate startup gap snapshots are not stored.
- `<asset>/revisions.jsonl`: changed OHLCV values, timeframe and observation time;
  routine updates of the previously latest cached bar are excluded. Legacy
  timeframe revision logs are consolidated at startup or on the next merge.
- `data/download_coverage.jsonl`: actual response sizes/ranges, overlap and added rows.
- `data/backups/<UTC timestamp>.zip`: cache, metadata and log snapshot before startup downloads.

Legacy `<timeframe>.receipts.json` files are migrated into `coverage.json` at
startup (after the normal backup), or before a storage merge. They are removed
only after the consolidated document is written successfully. Receipt evidence
is pruned conservatively: when a bar's successor is at or before the calendar's
effective date, no historical cutoff can need that receipt. Earlier cutoffs
cannot use that calendar; later cutoffs already have the successor. The latest
bar and all potentially relevant later evidence remain, retaining the request
start time and OHLCV fingerprint. This is deliberately safer than keeping only
one receipt per timeframe. Historical-cutoff completion behavior is preserved. Coverage updates preserve receipt
evidence under the storage write lock. Storage keeps at most 16 parsed coverage
documents in memory, invalidated by file size/modification time, to avoid parsing
all four timeframe receipt maps on every read. Receipt evidence is internal and
does not appear in MCP responses.

Bars add `completion_reason` and nullable `completion_boundary`; all endpoints
add `completion_calendar` metadata. Reasons include `successor_received`,
`session_boundary_delay`, `period_boundary_delay`, `hourly_elapsed_fallback`, `awaiting_successor`,
`awaiting_boundary_delay`, `awaiting_fresh_data`, and `calendar_unavailable`.
Existing fields/types are retained. Legacy nominal `bar_close`/`effective_bar_close`
fields retain their prior timestamp convention; `completion_boundary` carries the
boundary used for confirmation (sometimes a conservative upper bound rather
than the exact physical close). Strict consumers asserting exact JSON key
sets must allow the additions. Bars, explicit/live analysis, and charts use the
same completion evaluator; downstream daily indicators receive finalized data.

The project config sets `provider.finalization_delay_minutes: 20` for all assets,
with no exchange or asset overrides. This delay applies to learned or explicitly
overridden session/period boundaries across 1h, 4h, 1D and 1W bars. Completion
requires a successful target-bar download requested at least 20 minutes after
the boundary. Successor confirmation does not wait for this delay. These settings
do not control download frequency, polling or token refresh. Restart MCP after
changing the configuration.

For native 1h bars only, when no usable calendar boundary exists (including a
missing or suspended rule), completion can instead use a fixed one-hour delay
after the nominal close: source opening + one hour + one hour. This does not use
the configured 20-minute delay. It requires both a cutoff at or after that
deadline and a matching OHLCV download requested at or after it, and returns
`hourly_elapsed_fallback`. For example, a 20:00 UTC bar can qualify from 22:00 UTC
(01:00 Istanbul). A usable calendar boundary keeps its configured delay even if
fresh data is missing. Evaluation occurs on requests; there is no background timer.

A historical cutoff limits eligible source bars and ordinary successor evidence.
All native timeframes (`1h`, `4h`, `1D`, `1W`) can additionally confirm a
historical tail using a later cached same-timeframe successor and a verified
dated period end at or before the requested cutoff. The end is reconstructed
from hourly bars within the native source-open/successor interval, not from
the displayed trading-date label or today's recurring schedule. Intraday
prefixes must be contiguous and match native OHLC; daily/weekly periods must
match O/H/L (settlement closes and revised volumes need not equal intraday
aggregates). Both ends need hourly evidence, allowing at most a one-hour
native-to-hourly opening offset. Unknown coverage, confirmed missing intervals,
price contradictions, absent successors and future observations cannot use
this path. Uncertain gaps remain explicitly uncertain.

When hourly reconstruction is unavailable or contradictory, daily/weekly tails
can use matching, successor-bracketed native `4h` evidence under the same
coverage checks. The last supporting opening plus four hours is a conservative
upper bound; it must not overlap the next native period. Supporting opening
offsets may be at most one support interval. Evidence identifies `four_hour`
bounds/counts and `four_hour_duration_upper_bound` explicitly.

For `1h` and `4h`, a cached native successor also confirms a tail once its full
native duration has elapsed by the requested cutoff, without requiring hourly
history or a learned calendar. This returns
`historical_intraday_elapsed_successor_confirmed` with
`native_duration_upper_bound` evidence. Earlier, shortened closes still need
verified reconstruction. Coverage gaps outside the maximum intraday extent no
longer veto that reconstruction. No fixed daily/weekly duration is assumed.
An observed successor without a verified boundary yields
`historical_boundary_unverified`; a reconstructed end after the cutoff yields
`period_end_after_cutoff`. Historical age alone never confirms a bar.

Successful reconstruction returns `historical_period_close_successor_confirmed`,
`completion_boundary`, and, in `asset_bars`, `completion_evidence` with the raw
source identity, successor, hourly bounds/count, matching basis, coverage and
evaluation observation time. This is retrospective evidence, not a claim that
the final revision was available at the original decision time. Source OHLCV,
rollover behavior and the requested price window are unchanged; no service
restart or historical data download is needed to compute evidence from cache.
Running services must load the new code before returning the changed metadata.

Storage reuses up to 16 parsed price frames per storage instance, checking file
size, nanosecond modification/change times and file identity on every read.
Changed, replaced or deleted files invalidate the corresponding entry. Callers
receive independent copies; receipts are obtained separately and completion is
re-evaluated for each cutoff. Historical reconstruction tries hourly evidence
once and loads `4h` support lazily only if a daily/weekly fallback is needed.
Cold reads and evicted entries still parse their CSV files.

For the final `1h` bar of an ended historical week, completion uses the same
observed boundaries and coverage safeguards as dated `trading_session`. A later
cached successor can confirm that bar once the requested cutoff reaches its
observed close, returning `historical_week_close_successor_confirmed` and that
close as `completion_boundary`. This applies to all assets with supported week
ownership, including continuous markets, without ticker-specific DST overrides.
Ongoing/future weeks and insufficient historical evidence retain the learned
weekly boundary fallback (`weekly_close_successor_confirmed`), still requiring
a matching hourly end, a cutoff at or after it, and a cached successor.
The schedule or observations may be newer than the cutoff. Later prices remain
excluded from returned bars and indicators; completion reconstructs history.
Unknown boundaries without verified period evidence retain existing rules. Undated
`trading_session` remains recurring; historical callers must pass `date`.
A calendar built
today cannot authorize a boundary exception before its effective time. Historical
OHLCV remains reconstructed, potentially revised history, not an immutable record
of what was received live. Live download responses can arrive after their request
timestamp; that transport delay does not invalidate fresh boundary evidence.

### RUS daily trading-date timestamps (2026-09-07)

For assets listed in `provider.rus_daily_trading_date_assets` (initially
`RUS:MX1!` and `RUS:SI1!`), `1D` responses now label each daily
bar with its inferred owning trading date at `00:00Z`. This is a trading-date
label, not the physical session-open time. Raw CSVs and provider timestamps
remain unchanged, as do OHLCV values. `1h`, `4h`, and other assets retain
their existing timestamps. Restart the MCP server to load this change;
`agent_loop.py` requires no changes.

The symbol list is configurable in `config.yaml`:

```yaml
provider:
  rus_daily_trading_date_assets:
    - "RUS:MX1!"
    - "RUS:SI1!"
```

Add another verified RUS symbol to this list and restart MCP to apply it.
The existing setting name is retained for compatibility; it selects both
daily (`1D`) and weekly (`1W`) normalization.
An empty list disables this normalization; omitting the setting retains the
MX1/SI1 defaults. Asset strings are canonicalized; malformed entries, other
exchanges, and duplicate symbols fail configuration loading. The list selects
the existing session rules; it does not automatically make those rules suitable
for every stock on the exchange.

**YDEX is not compatible with this profile.** A direct September 7 check of 500
daily source bars found weekday opens at `04:00Z` and separate weekend bars at
`07:00Z`: September 5, 6, and 7 are three distinct daily rows. It should retain
each calendar date if a separate same-date normalization is implemented.
The MX1/SI1 profile rejects its `07:00Z` daily template instead of relabeling
weekend prices as Monday. YDEX has therefore not been added to the list.

No exchange calendar is used. The standard UTC-hour rules are:

| Source hour | Standard daily date |
| --- | --- |
| `03`, `04`, `05` | Same date |
| `06` (additional session), `15`, `16`, `17` (old evening session) | Next Monday-Friday date |

A following recorded daily session bounds this inference: it cannot be
assigned past that successor's date. This handles recorded working Saturdays
even when old intraday history is absent. Unrecognized source timestamp
patterns return an error rather than being guessed.

Existing local `4h.csv` data can correct or confirm the standard date. Both
the daily open and its successor must be present in the 4h cache; the successor
must have opened, and their aggregate open/high/low must match the daily bar.
Normally all nominal four-hour intervals must end before the successor. A final
session-end bar may cross that nominal boundary only when cached `1h` bars cover
every hour up to the boundary, a successor hourly bar exists, and the pre-boundary
hourly OHLC exactly matches that final 4h bar. Post-boundary prices are not used.
Missing or mismatching hourly evidence retains the standard fallback. The ending
intraday Moscow date then determines ownership. Daily closes may use settlement
prices, and volumes can be revised independently, so neither is a matching
requirement. No additional 4h downloads are initiated. A live daily tail without
a successor always keeps the standard assumption.

`asset_bars` includes `source_timestamp`, `timestamp_basis`,
`timestamp_evidence`, and `timestamp_ambiguous` on normalized daily bars.
Normalization retains per-bar evidence without building history-wide diagnostic
summaries. Charts and analysis
use the same normalized view. Original source opens are checked before exposing
rows at a historical cutoff, so moving a morning label to midnight does not make
the bar available before its source session opened.

**Fallback policy:** absent, incomplete, or mismatching 4h evidence retains the
standard date. It is an assumption, not calendar-verified finality. Holiday
ownership can remain wrong until suitable evidence exists. If fallback assigns
two source rows the same date, both are retained in source order and flagged;
use `source_timestamp` as their unique identity. In the audited cache this occurs
for the February 19/22, 2021 source rows in each asset. Never deduplicate by the
normalized `t`. No source rows are excluded to resolve these collisions.

This supplies conservative midnight completion boundaries to consumers using
`t + 24h`. It also means the unchanged agent-loop partial-daily logic cannot
reconstruct pre-Monday weekend prices from the Monday-labeled daily bar; those
prices remain available in the unchanged intraday series. Source revisions and
calendar-free fallback still prevent a guarantee of identical historical/live
classification inputs. This change does not freeze existing episodes.

Validation: `tests/test_trading_dates.py` covers standard rules, holiday and
working-Saturday corrections, unusable evidence, live tails, cutoff eligibility,
collision preservation, and raw-key refreshes. The read-only full-cache audit is
`D:/PY/202607_algo_llm/agent-judge-release-h4/agent_calibrated_v19/research_execution/rus_daily_timestamp_audit.py`;
its September 7 report is in the adjacent `rus_daily_timestamp_audit_20260907/`
directory. All 3,771 MX1 and 5,032 SI1 rows and their OHLCV were preserved;
daily bars, analysis, and charts passed, and both September 7 preweek contexts
end on September 4. Audit files retain raw hashes and mapping provenance.

### RUS weekly timestamps (2026-09-07)

Configured symbols also return `1W` bars stamped Monday `00:00Z` of their owning
trading week. The opening daily bar is matched by raw timestamp and open price;
its inferred trading date (including the local 4h correction when available)
determines the Monday label. Missing or mismatching daily evidence uses the
standard opening-session rule. Only existing local daily/4h caches are consulted;
no auxiliary downloads or calendar lookups are introduced.

For example, raw `2026-08-29T06:00Z` becomes `2026-08-31T00:00Z`, and raw
`2026-09-05T06:00Z` becomes `2026-09-07T00:00Z`. A Monday-morning source opening
also becomes Monday midnight. Original source opens still gate availability.
Consumers using `t + 7 days <= anchor` now retain the prior week exactly at
Monday midnight and exclude the current week. Raw weekly OHLCV and source
timestamps are preserved; this does not rebuild weekly prices from daily bars.

Weekly responses identify convention `rus_weekly_trading_week_v1` and expose
the same per-bar provenance fields as daily responses. Calendar-free historical
fallback can produce repeated labels around exceptional holidays. Both rows
remain, flagged as ambiguous; do not deduplicate by `t`. The full cache audit
found 29 flagged rows per symbol (including propagated daily ambiguity), and
no ambiguous labels in the checked August 31/September 7 weeks. Historical
fallback labels are assumptions, not verified holiday ownership.

The read-only audit preserved all 780 MX1 and 1,082 SI1 weekly rows and OHLCV,
verified Monday-midnight labels and both week cutoffs, and recorded raw CSV hashes
in `D:/PY/202607_algo_llm/agent-judge-release-h4/agent_calibrated_v19/research_execution/rus_weekly_timestamp_audit_20260907.json`.
Restart MCP to load the weekly change. No agent-loop change is required.

September 8 correction: the November 3, 2025 `16:00Z` MX1 daily source bar now
maps to November 5 `00:00Z`, rather than the November 4 fallback. The final
November 5 `13:00Z` 4h bar is verified against hourly bars through `15:00Z`, all
ending by the `16:00Z` successor boundary. This applies to daily normalization
and weekly opening-day evidence, uses only existing local hourly storage, and
does not alter source prices or require agent-loop changes. Restart MCP to load.

An empty timeframe store requests the full configured batch (currently 5,000).
For a tail refresh, estimate bars from the newest cached raw timestamp to the
actual download time, plus `refresh_overlap_bars` (currently five). Never size a
latest-history download from a historical query cutoff: tvDatafeed does not
receive that cutoff. If a small response has no shared timestamps with the cache,
try the full batch. Valid rows are merged by raw timestamp, with fresh values
winning and changes recorded in the revision log.

Historical coverage is checked within the requested count/session/date window,
not inferred from the cache maximum. Unexplained gaps or insufficient historical
reach trigger one full-batch repair attempt. Persisted interval markers prevent
the same unresolved gap causing repeated full downloads; startup rechecks changed
caches and preserves those repair markers.
An exact resumption matching a verified calendar rule can explain a closure;
merely overlapping a weekend cannot. Cross-timeframe activity confirms intraday
holes, while ambiguous daily/weekly ownership remains uncertain. Native daily or
weekly candles can legitimately span holiday tails. No synthetic candles are
inserted. Provider history limits may leave old gaps unresolved.

Internal coverage checks track `no_known_gaps`, `uncertain`, or `incomplete`,
plus unresolved intervals and available range. These metadata blocks are omitted
from MCP responses. Coverage evidence is not a guarantee the provider itself has
a perfect history. Bar requests can return partial data. Analysis returns
`INSUFFICIENT_HISTORY_COVERAGE` if confirmed missing/unavailable data affects its
calculation history, including its daily auxiliary input. A stale cache without
proof of missing trading bars remains uncertain rather than being called covered.
`data_quality.unexpected_missing_bars` preserves null for unknown cases.

Provider failures are retried five times with a five-second wait between
attempts. Attempts 1–3 use the original request capped at 5,000 bars, attempt 4
caps it at 4,000, and attempt 5 caps it at 2,000.

Every triggered provider download is appended to `data/download_control.csv`.
The control rows contain `asset`, `timeframe`, `requested_at`, `bars_requested`,
`status` (`success` or `failure`), and the UTC `input_timestamp`. Existing rows
from the older schema are preserved with a blank timeframe because it cannot be
inferred reliably. Requests already covered by local data do not trigger a
download and are not logged.

### Holiday reopening segment verification (2026-09-08)
If full-interval RUS daily O/H/L verification fails, normalization may verify only
its final contiguous 4h segment after a gap of at least 28 hours between opens
(at least 24 hours after the preceding nominal 4h close). The segment must start
at 03/04/05/06 UTC, contain at least two consecutive 4h bars on one Moscow date,
reach the next daily opening, and match daily open/high/low AND volume exactly.
Existing hourly verification remains mandatory when the final 4h bar overlaps
the successor opening. Settlement close differences are allowed; source OHLCV
is never rewritten. Evidence is reported as `four_hour_holiday_tail_ohlv_matches`
with `_hourly_session_end` when applicable. Missing/mismatching evidence retains
the existing fallback; this is not a universal holiday-calendar replacement.

This corrects MX1/SI1 source 2025-12-30T16:00Z to daily 2026-01-05T00:00Z and
therefore weekly 2026-01-05T00:00Z, eliminating that December 29 collision and
preventing admission into January 5 pre-week context. Restart MCP to load the
change; no agent-loop/adapter changes or raw-cache migration are needed.

## Shared timestamp profiles v2 (2026-09-08)

`provider.timestamp_profiles` now explicitly maps MX1/SI1 to `moex_futures`,
GC1/NQ1 to `cme_overnight`, BRN1 to `ice_brent`, and BTCUSD to `utc_calendar`.
This mapping supersedes the legacy RUS list when present; `{}` disables all
profiles, while removing the key restores the legacy RUS behavior. Unknown assets
remain raw and are NOT certified for execution. Add symbols only after checking
compatibility with a profile. CME uses America/Chicago and ICE Europe/London for
initial hour-based dates; this handles DST rather than fixing an opening UTC hour.

Daily output `t` is trading-date midnight UTC; weekly output `t` is Monday midnight.
`source_timestamp` preserves the actual source stamp. Intraday times and all raw
storage/prices remain unchanged. Intraday evidence verifies/corrects daily
ownership; absent or mismatching evidence retains the profile's standard date.
Weekly labels use the opening daily mapping when opening prices match, with
standard-date fallback otherwise. Diagnostic-only weekly aggregate checks have
been removed; they previously populated summary counts without changing bars.
Daily settlement closes/weekly volume revisions are not forced to match. Bitcoin
uses its UTC calendar convention without requiring an intraday cache for daily
labels; weekly mapping can use the opening daily evidence.

Operator-selected policy: retain all eligible bars. Missing intraday history,
mismatching prices or no successor does not remove a bar. Normal evening opens
advance to the next weekday; normal morning opens retain the date. Matching
intraday evidence overrides this fallback. Duplicate labels are preserved and
flagged, never merged. History-wide timestamp diagnostic lists, counts, and
verification-only passes are no longer constructed. Per-bar timestamp basis,
evidence, source timestamps, and ambiguity flags remain available.
MCP responses omit `timestamp_normalization`, `daily_timestamp_normalization`,
`history_coverage`, and `daily_history_coverage`, including coverage error details,
from both text and structured output. Tools skip the synchronizer's optional
returned coverage report, and charts skip their output-only coverage report.
Coverage repair decisions, analysis eligibility checks, and bar data-quality
checks remain active; error codes/messages and per-bar provenance are retained.
The loop ignores ambiguity/completeness flags: retaining fallback bars means
unresolved holiday ownership can still cause future-data leakage. This policy
preserves history; it is not a universal all-history causality guarantee.

Restart MCP to activate. Re-run affected research before comparing with artifacts
created under the old timestamp policy. Raw caches need no migration; consumer
caches keyed by returned timestamps must distinguish v2. No engine/adapter code
or saved episodes are modified.

Profile timezone correction (2026-09-08): intraday-confirmed ending dates use
Europe/Moscow for MOEX, America/Chicago for CME, Europe/London for Brent and UTC
for Bitcoin. Using Moscow for every profile incorrectly advanced Brent weekday
labels when the last 4h opening was 21:00 UTC. Fixed in code; restart required.

### Evening-range fallback (2026-09-08)
Profiles now use local-time ranges including the start and excluding midnight:
MOEX Europe/Moscow 18:00–24:00; CME America/Chicago 16:00–24:00;
Brent Europe/London 22:00–24:00. Opening minutes within the range are accepted.
Evening openings advance to the next weekday labelled at 00:00 UTC; daytime
openings retain their local date. MOEX's separate observed 06:00 UTC additional
session rule remains. Bitcoin retains its UTC calendar convention. Matching 4h
(and required hourly) evidence can override the standard date. Missing or failed
verification keeps the fallback even when it is a holiday, per operator choice.
No bars are dropped. Weekly dates use Monday of the derived daily date; this
corrects the nine legacy GC Sunday21UTC openings in 1983 to the following Monday.
The range definitions live in timestamp_profiles.py::SESSION_PROFILES. Restart
MCP to load this change. Raw storage, OHLCV, loop and adapter are unchanged.

### Exchange/product-specific 4h holiday verification (2026-09-08)
`timestamp_profiles.py::SESSION_PROFILES` owns the evening range,
holiday-tail session shape and volume policy. Timezones now come from the unified
market rules described above (superseding the original profile timezone). MOEX retains daytime
03–06UTC reopening, one local date and exact O/H/L/volume. CME allows an evening
opening in its local range followed by the next local date, bounded to at most
25 elapsed hours (DST allowance). Brent permits that overnight shape or a morning
opening before05 local on one date. Bitcoin disables holiday-tail reinterpretation.
All tail checks retain the post-gap requirement, contiguous4h intervals, at least
two bars, next-daily boundary and existing hourly validation for shortened ends.
CME/Brent require matching O/H/L; volume disagreement is reported in evidence as
`four_hour_holiday_tail_ohl_matches_volume_differs`, not rewritten or used to reject
the ownership match. MOEX's stronger exact-volume requirement remains unchanged.
Failed verification still retains standard fallback per operator instruction.

Stored cases verified: GC July7,2025 / June22,2026 / July6,2026; NQ July7,2025 /
June22,2026; MX/SI January5,2026. Both daily and weekly labels belong to the proper
Monday and fail that Monday's pre-week admission filter. Restart MCP to activate;
this is not a guarantee for other unmatched historical cases.

Calendar schema 2 is a storage format: the runtime derives its existing boundary
lookup from the shared sessions and verified bar alignment. This retains native
provider ownership checks, date overrides, suspended rules, DST handling and the
public completion response shape. Existing files convert on startup after the
usual backup; unchanged calendars retain their effective date and version.

### Reusing simultaneous monitor refreshes

A successful provider fetch is reused for 10 seconds per canonical asset and
native timeframe within one MCP process. The timer starts after the fetch is
successfully stored and uses a monotonic clock. Waiting callers check it under
the synchronizer lock, so monitors can share a fetch without overlapping provider
calls. Each response still applies its own cutoff, count/sessions and completion
rules to the cached prices. Fetch timestamps and completion evidence are never
advanced by reuse. Forming-bar prices may therefore be up to 10 seconds older
than a new fetch would return. Failed fetches do not enable reuse; coverage repair
and disjoint-history fallback still perform their required downloads. Restart MCP
to load this change; the reuse timer is in memory and resets on restart.
