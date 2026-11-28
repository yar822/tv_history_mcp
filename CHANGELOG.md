# Changelog

Meaningful changes to tv-history MCP, newest first. Entries describe implemented
behavior; dates are work dates rather than published release versions.

## 2026-11-22

### Optional start timestamp for asset_bars

- Previously only the end cutoff and backward count/session selection bounded
  returned bars. Add optional `start_timestamp` as an inclusive lower bound on
  bar opening times; count/session limits still apply. Omitting it preserves
  existing behavior. Normalize offsets to UTC (naive times use UTC), reject
  invalid starts or starts after the end cutoff, and return an empty list for
  windows without bars. Rollover bounds remain separate.
- Update the MCP tool documentation and README. Passed 92 automated bars,
  server, rollover, provider-metadata and response tests, including lower-bound
  selection, timezone equivalence, empty windows, validation before fetching,
  and MCP schema/argument forwarding. `git diff --check` passed.
- After restart, all 31 live HTTP MCP checks passed at `127.0.0.1:8010/mcp`:
  optional schema exposure; inclusive and between-open bounds, timezone offsets,
  retained count limits and empty windows across 1h/4h/1D/1W; session filtering;
  and rejection of malformed, empty, NaT and reversed bounds. Responses were
  strict JSON and text matched structured content. See the
  [live report](data/investigations/start_timestamp_live_20261122.json) and
  [check script](study/check_start_timestamp_live.py). No cache-copy checks
  were performed. This filter does not fetch unlimited history.

### Allow up to 5,000 bars in one asset_bars call

- Raise the `count` cap from 1,000 to 5,000 so callers can request the full
  available batch in one call. Update the tool documentation and README;
  shorter history still returns fewer bars, and `sessions` retains precedence.
  Provider download sizes and retry behavior are unchanged.
- Passed 31 automated bars and server tests, including exact 1,001/5,000-bar
  responses, rejection of 5,001 and short history.
- After restart, live HTTP MCP advertised the new limit and returned exactly
  5,000 BTC bars for 1h/4h/1D; smaller requests matched their tails. All four
  timeframes rejected 5,001. Weekly requests accepted the new limit and returned
  905 available rows, but duplicate historical weekly timestamps failed the
  uniqueness check. This remains unresolved; the full live validation did not
  pass. No cache-copy checks were performed. See the
  [live report](data/investigations/asset_bars_5000_live_20261122.json) and
  [check script](study/check_asset_bars_5000_live.py).

### Return strict JSON for optional completion boundaries

- Preserve unset `completion_boundary` values as Python `None` in the shared
  completion table and normalize pandas missing values when serializing bars.
  MCP now returns JSON `null` instead of leaking `NaN`; known ISO timestamps,
  OHLCV, completion flags and reasons retain their existing values. No boundary
  is inferred solely to fill the field, and stored history is unchanged.
- MCP text serialization now uses `allow_nan=False`, rejecting nonfinite numbers
  instead of emitting nonstandard JSON. Text and structured responses share the
  normalized payload.
- Passed 130 automated bars, response, calendar/finality, historical-week,
  analysis, chart and server tests, including missing/mixed boundaries and strict
  serialization. `git diff --check` passed. No cache-copy or live MCP validation
  was performed; restart the running MCP process to load these changes. Consumers
  should retain defensive normalization for older responses and saved evidence.
- After the user's restart, live HTTP MCP validation passed the exact 240-bar
  COMEX:GC1! rollover request and its raw-price counterpart: each returned 239
  null boundaries, one ISO boundary and 240 complete bars. Text and structured
  responses matched and passed strict JSON serialization and SHA-256 hashing;
  rollover preserved timestamps and completion metadata. The dated weekly
  session independently returned the observed November 13 22:00 UTC close.
  See the [live report](data/investigations/completion_boundary_live_20261122.json)
  and [check script](study/check_completion_boundary_live.py). This check did not
  compare prices against the original DEV capture or repair cached data.

## 2026-11-19

### Default unconfigured calendar timezones to UTC

- Resolve omitted timezones to UTC for unconfigured assets, exchange rules and
  legacy configuration, replacing unavailable calendars caused solely by missing
  timezone settings. Explicit timezone overrides retain precedence; invalid
  explicit values remain rejected. Native timestamp labels/profiles are unchanged.
- Startup's existing settings comparison detects the change from no timezone to
  UTC and rebuilds affected calendars on restart. UTC calendars accept seasonal
  schedule uncertainty instead of following the market's local daylight saving.
- Passed 118 market-rule, calendar/finality, synchronization, trading-week,
  session and metadata tests; `git diff --check` passed. A read-only
  [TVC cache replay](data/investigations/default_utc_calendars_20261119.json)
  built a ready US10Y calendar with 30 sessions; DXY and VIX still lack enough
  qualifying session evidence (0 and 22 respectively). The replay did not rewrite
  active calendars.
- After the user restarted MCP, checked all 11 assets through live daily-session
  queries. TVC startup records and saved calendars now use UTC; US10Y returns
  weekday sessions 00:00–22:00 UTC with 30 eligible sessions. DXY/VIX remain
  unavailable because of session evidence, rather than missing timezones.
  Live SI/MX bars remain complete via `session_boundary_delay`. See the
  [post-restart report](data/investigations/calendars_after_utc_restart_20261119.json).

### Validate calendars after the user restarted MCP

- Inspected all 11 registered calendars rebuilt at 01:43–01:44 Istanbul and
  queried their daily sessions through the running HTTP MCP. Seven calendars
  are ready with 30 eligible sessions; SI/MX now include Wednesday's closing-hour
  rule. Saved startup settings use two observations without an agreement threshold.
- Live SI/MX hourly queries both returned the November 18 20:00 UTC bar complete
  with `session_boundary_delay` and a 21:00 UTC boundary. BTC has no physical
  session breaks; TVC DXY/US10Y/VIX still lack configured timezones and usable
  daily calendars. No configuration or calendar repairs were made in this check.
  See the [live report](data/investigations/calendars_after_restart_20261119.json)
  and [check script](study/check_calendars_after_restart.py).

### Fall back to a one-hour post-close delay for native hourly bars

- When no usable calendar boundary exists, native 1h bars can complete at source
  opening + two hours, using a matching OHLCV download requested at or after
  that deadline. Return `hourly_elapsed_fallback` and the nominal hourly close
  as `completion_boundary`. This replaces indefinite successor waiting for these
  fresh, elapsed bars; elapsed time alone still cannot complete stale cache data.
- Available calendar boundaries retain their configured 20-minute delay. The
  fallback does not apply to 4h/daily/weekly bars and has no background timer.
- Passed 104 calendar/finality, bars, chart, analysis and server tests, including missing
  calendars/rules, exact deadlines, stale receipts, changed OHLCV and calendar
  precedence. `git diff --check` passed. No live MCP validation or restart;
  restart to load the new logic.

### Use a 20-minute boundary completion delay for every asset

- Set the project-wide finalization delay to 20 minutes and remove exchange/asset
  overrides, replacing the previous 5-minute default and 15-minute exceptions.
  This affects boundary-based completion across all four native timeframes in
  bars, charts and analysis. Successor confirmation, downloads and token renewal
  keep their existing behavior; fresh post-delay target data is still required.
- Passed 103 synchronization, calendar/finality, bars, chart and analysis tests,
  including configured-delay resolution for existing and unlisted assets.
  `git diff --check` passed. No live MCP run or restart was performed; restart
  the running process to load the new delay.

### Learn recurring session boundaries from two exact matches

- Require two matching observations instead of four for all assets. Session
  templates and native (close, next-opening) pairs now use the uniquely most
  frequent qualifying pattern, replacing the 90% agreement and latest-sample
  match requirements. Ties remain unavailable; combined patterns, the 30-date
  candidate window, completion delays, fresh-download checks and runtime conflict
  suspension remain in place. The shared weekly learner also uses the new minimum.
- Remove `calendar.min_agreement` from active configuration and startup signatures;
  older configuration entries are ignored. Restart MCP to rebuild saved calendars.
- Passed 67 targeted calendar, synchronization and trading-week tests. A read-only
  [cached-history replay](data/investigations/daily_completion_rules_after_20261119.txt)
  restored SI/MX Wednesday closing rules and confirmed their November 18 20:00 UTC
  bars at a 21:05 UTC cutoff using saved post-delay receipts. This is reconstructed
  cache evidence, not proof of receipt availability at that historical cutoff.
  No live MCP validation or restart was performed; active calendars were not changed.
- Broader completion/metadata checks: 286 passed, one unrelated clock-dependent
  historical-period test failed. Its supposed future successor is October 18,
  now in the past; the unchanged intraday completion path accepts it. No test or
  production changes were made for that separate issue. `git diff --check` passed.

## 2026-11-17

### Read the chart token from the secrets directory

- Schedule renewal 15 minutes before the token's own expiry. Use the configured
  three-hour interval for tokens with no expiry and for failed-attempt retries,
  replacing the previous three-hour cap and five-minute retry. Failures keep
  the token and print the next retry time in Istanbul. Passed 46 targeted tests,
  including clock-driven retries. No live refresh was run for this change.
- Log to stderr once when an existing `tvDatafeed` client picks up a replacement
  token. Include the expiry in Istanbul time when available. Passed 31 targeted
  tests, including exact console output and duplicate suppression. The running
  HTTP process was not restarted to test the message live.
- Migrate the active credential to `_secrets/tv_auth.json` with `token`,
  `updated_at`, `expires_at`, and `updated_by`. Legacy text input remains
  supported when the JSON file is absent.
- Format both JSON timestamps as UTC whole seconds without a suffix. The
  scheduler also accepts existing offset-bearing timestamps. Reformatted the
  active file and passed 12 targeted tests without restarting the running MCP.
- Enable three-hour refresh in the project configuration. While MCP is running,
  the worker reuses the dedicated headless Chrome profile, refreshes ahead of
  expiry, validates the MX feed, and atomically publishes the JSON record.
  Failures keep the saved credential and retry in five minutes.
- Passed 42 targeted tests. A live check used an isolated auth file and an
  in-memory MCP session with a stubbed bar payload. Real Chrome capture and
  TradingView metadata switched the same MCP session from 900 seconds of MX
  delay to no numeric delay. The existing HTTP process was not restarted.

- Load `_secrets/tv_token.txt` in place of the root-level `_token.txt`. Update
  the study probes and ignore `_secrets/` in Git. Restart the MCP to use the new path.
- Passed 23 provider and server tests. A fresh provider loaded the token from a
  different working directory and resolved `RUS:MX1!` in a live TradingView lookup
  with no numeric delay reported. The running MCP was not restarted or retested.
- The provider now checks the file before TradingView requests in the same
  process. A changed nonempty token is applied before the next download or
  lookup and invalidates per-symbol feed metadata on demand. Missing or empty
  files leave the current token in use. Scheduled writers can atomically replace
  the file after preparing the replacement in the same directory.
- Passed 39 targeted tests, including rotation and metadata invalidation. A
  live provider check switched from anonymous MX data with a 900-second delay
  to `RUS:MX1!` with no numeric delay using the same provider instance. The
  running MCP was not restarted or retested.

### Probe TradingView's official MCP

- Add an interactive [OAuth and MX data probe](official_tv_mcp/README.md) for
  TradingView's hosted MCP. It requests a small OHLCV sample and reports the
  feed mode and token lifetime fields while keeping OAuth credentials in memory.
- Verified live OAuth discovery and client registration. TradingView confirmed
  browser sign-in and blocked consent because the account lacked an active paid
  plan, so token issuance and the OHLCV response remain unverified.
- Add a separate Chrome probe for the local MCP's chart token. It uses an
  isolated persistent profile and validates one MX lookup without printing or
  replacing the saved token. Synthetic checks covered valid, expired, anonymous,
  and malformed frames. Live checks captured a token after interactive sign-in
  and captured another on relaunch without sign-in. Both lookups resolved to
  `RUS:MX1!` with no numeric delay reported.

### Clean up Ctrl+C exit for streamable HTTP

- Handle the `KeyboardInterrupt` that Uvicorn replays after shutdown at the
  HTTP CLI boundary. The command now exits successfully without the previous
  traceback after a normal Ctrl+C.
- Verified with a Windows console Ctrl+C event against the running CLI on a
  temporary port with an isolated empty cache. Uvicorn logged completed
  shutdown, the command exited with code 0, and the port could be rebound.
  This check did not exercise in-flight MCP requests.
- All five server tests passed. The full suite had 634 passes and one
  historical-period failure (`unobserved_successor`), reproduced in isolation.
- The HTTP CLI now serves the existing FastMCP app with Uvicorn configured for
  a five-second connection/request drain. On Windows it uses the selector
  event loop to avoid Proactor socket cleanup failures that can stall shutdown.
- In a live Windows check with an isolated cache, an MCP client initialized,
  reset one event stream, and kept a second stream open during Ctrl+C. The
  command exited with code 0 in under one second and released the port.
  Uvicorn logged an incomplete response for the interrupted stream. This check
  did not exercise the drain timeout or a blocking history request.
- All six server tests passed with the updated launcher.

## 2026-10-17

### Verify completion fixes on the running MCP

- All 37 live `asset_bars` checks at `127.0.0.1:8010/mcp` passed: the original
  27 SI1/MX1 bars, four full-duration intraday cases, two weekly `4h` fallback
  cases, one unverified boundary and three pre-close cutoffs. Returned OHLCV
  matched the saved fixtures in every case; unverified/pre-close bars remained
  incomplete with the expected reasons.
- The listening process started at 23:10 local time, after the optimized source
  files were updated at 23:04. This validates live completion behavior, not a
  live cache hit-rate or latency benchmark. No service restart was performed
  during validation. See [live evidence](data/investigations/completion_fix_live_20261017.json)
  and `study/check_completion_fix_live.py`.

### Reduce repeated historical completion work

- Reuse up to 16 parsed price frames per storage instance, invalidating entries
  on file size, nanosecond modification/change time or file identity changes.
  Deletions evict entries; callers receive independent data/index copies and
  current receipt metadata. Completion results are not cached.
- Historical reconstruction now attempts hourly evidence once and lazily loads
  `4h` fallback evidence only when needed. Completion rules, OHLCV and rollover
  behavior are unchanged.
- Four local warm-cache samples improved evidence preparation from 29–61 ms to
  2–12 ms. Cold/evicted files still require parsing; this is not end-to-end MCP
  latency. See [profile](data/investigations/historical_completion_profile_optimized_20261017.json).
  Read-only [case validation](data/investigations/completion_blind_spots_optimized_20261017.json)
  retained 96 intraday and two weekly completions, with 68 candidates unverified
  and runtime-file hashes unchanged. No live calls or service restart performed.
- All 634 automated tests passed, including cache reuse, caller isolation,
  receipt refresh, rewrite/replacement/deletion invalidation, bounded eviction
  and single-pass lazy fallback tests.

### Measure historical completion overhead

- Local profiling of four historical request cases measured median evidence
  preparation at 29 ms for an intraday case and 53–61 ms for daily/weekly
  fallback cases. Repeated CSV parsing dominates; hourly reconstruction itself
  took under 1 ms in these samples. The fallback also repeats the failed hourly
  reconstruction. No production behavior changed in this measurement.
- Five measured warm repetitions per case after one warmup; excludes request
  normalization, finality evaluation, transport and provider refresh. See
  [profile](data/investigations/historical_completion_profile_20261017.json) and
  `study/profile_historical_completion.py`. No live MCP calls or service restart.

### Close remaining historical completion blind spots

- Historical `1h`/`4h` tails with an observed native successor now complete
  once their full duration has elapsed at the requested cutoff, even without
  hourly history. Provenance identifies a conservative duration upper bound;
  earlier shortened closes still require matching reconstructed evidence.
- Narrowed intraday reconstruction coverage checks to the maximum period
  extent. Daily/weekly reconstruction can fall back to matching bracketed `4h`
  evidence, preserving coverage checks and rejecting overlap with the next
  period. Missing boundary proof now reports `historical_boundary_unverified`
  instead of misleadingly awaiting a successor already present in cache.
- Read-only validation of the prior audit resolves all 96 confirmed intraday
  false negatives and verifies two weekly candidates. The other 68 higher-period
  candidates remain incomplete because boundary evidence is unverified. Runtime
  file hashes are unchanged; OHLCV and rollover behavior are unchanged.
  See [case validation](data/investigations/completion_blind_spots_fixed_20261017.json)
  and [repeat scan](data/investigations/remaining_completion_risks_after_fix_20261017.json)
  of 3,457 cutoffs across nine cached assets.
- Validation: 626 automated tests passed, including all 166 prior audit cases,
  pre-boundary cutoffs, absent/future successors and the original 27 regressions.
  A subsequent focused run passed 170 tests, including an additional service
  regression for public `4h` fallback provenance. All five synthetic blind-spot
  probes now complete at their verified full duration.
  These are automated and local-cache checks, not cache-copy or live MCP
  validation. No service restart performed; running services must load this code.

### Audit remaining historical completion risks

- Read-only scan of registered caches evaluated 3,457 eligible historical tail
  cutoffs (Monday samples since January 2025 and intraday gaps since July 2026).
  Found 96 distinct 4h bars still incomplete after their nominal duration with
  a cached native successor: MX1 26, SBER 36, SI1 17, VIX 17. All lack hourly
  period history, showing the new reconstruction path is still too dependent
  on lower-timeframe retention for full-duration intraday completion.
- Found another 70 higher-period candidates blocked by hourly/native price
  mismatch (SBER 31 daily/38 weekly, VIX one weekly). Observed hourly ends precede
  the cutoffs, but ownership/period boundaries need independent verification;
  these are not counted as proven false negatives. Synthetic 4h probes also
  reproduce rejection for absent hourly successor evidence, out-of-period gaps
  and hourly price revisions. No production logic changed in this audit.
- Reports: [cache scan](data/investigations/remaining_completion_risks_20261017.json)
  and [synthetic probes](data/investigations/completion_risk_probes_20261017.json).
  Scripts are in `study/`; no live MCP validation or service restart performed.

### Confirm historical native periods beyond the request cutoff

- Extended retrospective completion to `1h`, `4h`, `1D` and `1W`, replacing
  the previous hourly-week-tail-only exception for otherwise unconfirmed bars.
  A full-cache native successor can now confirm a tail when bracketed hourly
  price evidence establishes its period end at or before the requested cutoff.
  Native source identity, not normalized display labels or fixed daily/weekly
  durations, determines ownership; UTC comparisons preserve exchange/DST offsets.
- Intraday evidence requires contiguous hourly prefixes and matching OHLC;
  daily/weekly evidence matches O/H/L, allowing settlement-close and volume
  differences. Native opens can precede the first hourly timestamp by at most
  one hour, as observed in the MOEX audit. Missing successors, unknown coverage,
  confirmed gaps and price contradictions do not authorize completion. Existing
  fallback rules remain. Uncertain observed gaps are retained, not claimed to
  prove complete exchange history.
- Added `historical_period_close_successor_confirmed`, the resolved boundary,
  and conditional `asset_bars.completion_evidence` containing source/successor
  identity, hourly extent/count, matching basis, coverage and observation time.
  Evidence is retrospective and does not establish original publication time.
  OHLCV, normalized timestamps, returned price windows and rollover behavior
  remain unchanged. Audit response hashes/times are retained in regression fixtures.
- Validation: all 457 automated tests passed, including the 27 audited bars,
  exact/pre-close cutoffs, missing/conflicting evidence, shortened 4h periods,
  DST daily periods, timezone-equivalent source identities and response counts.
  Read-only existing-cache checks also passed all 27 through `asset_bars`, with
  identical audit OHLCV and unchanged runtime-file hashes. This was not a
  cache-copy or live MCP run. See [validation evidence](data/investigations/context_completion_20261017.json)
  and `study/validate_context_period_completion.py`.
- No service restart, live service mutation or classification/return replay
  performed. Running services still need to load the updated code.

## 2026-10-07

### Share observed historical week boundaries with completion

- Ended historical weeks now share one hourly-history selection and coverage
  check between dated `trading_session` and hourly completion, across assets.
  This replaces recurring-only weekly-tail confirmation: Brent's October 27
  week closes at its observed 22:00 UTC, while November 3 closes at 23:00 UTC,
  without a Brent-specific rule or single-date override.
- Week state uses the current clock and existing asset week ownership.
  Ongoing/future weeks keep the learned schedule; cache edges, unknown coverage,
  and confirmed missing data retain the learned fallback. Uncertain gaps preserve
  observed history with uncertainty metadata. A cached successor and cutoff at
  or after the observed hourly close remain required for the new
  `historical_week_close_successor_confirmed` reason. Later OHLCV remains outside
  the query window. Other timeframes retain existing completion rules.
- Undated sessions remain recurring. Historical consumers must supply `date`;
  observed cache boundaries do not guarantee complete exchange history.
- Automated validation: all 420 tests passed, including cross-market boundaries,
  ongoing/future weeks, missing evidence, pre-close cutoffs, and price/ATR isolation.
  Existing-cache validation: 25 checks passed across six assets and two weeks;
  hourly CSV hashes were unchanged. This was direct-cache evaluation, not a
  cache-copy run. See [local validation](data/investigations/historical_week_completion_local_20261007.json).
- Restarted the local HTTP MCP at `127.0.0.1:8010` through its normal startup
  refresh, activating dated-session support previously present only on disk.
  Post-restart validation passed all 80 combined local/live checks, including
  27 live tool calls: dated sessions agree with completion for six assets over
  both weeks, Brent remains incomplete one second before each close, and the
  ongoing week remains expected. Both Brent weeks return 112/112 completed
  bars at their observed closes. Hourly CSVs were unchanged during validation;
  no manual data repair was performed. See [live evidence](data/investigations/historical_week_completion_live_20261007.json).
- Stopped the validation MCP server afterward at the user's request; port 8010
  has no listener. Start the server again when needed.
- Rechecked the user's subsequently restarted MCP on port 8010: all 80 combined
  checks passed again, including 27 live tool calls across six assets and both
  historical weeks. Brent returns 112/112 complete at each observed close;
  dated support, pre-close guards and ongoing-week fallback passed. Hourly CSV
  hashes were unchanged during validation. Left the user's server running.
  See [user-restart validation](data/investigations/historical_week_completion_user_restart_20261007.json).

### Investigate Brent historical weekly completion

- Expanded live checks to all 112 returned hourly bars in the October 27
  trading week, including its Sunday opening. At October 31 22:00 and 23:00
  UTC cutoffs, 111 are complete and only the 21:00 Friday bar is unconfirmed;
  at November 3 01:00 UTC all 112 are complete. These are query-time flags,
  not proof of complete exchange history. See [full-week flag evidence](data/investigations/brent_all_week_flags_20261007.json).
- Live `trading_session` inspection found the running server advertises only
  `asset` and `session`; supplying `date="2025-10-27"` is ignored and returns
  the recurring Sunday/Friday 22:00 UTC schedule using the current +01:00
  London offset. This differs from the dated implementation present on disk;
  the live response is not historical session evidence. Three calls (October
  27, November 3 and omitted date) and schema inspection reproduced this;
  no restart or production change performed.
  See [live session evidence](data/investigations/brent_dated_session_live_20261007.json).
- Added `study/check_brent_week_completion.py` to inspect the 2025-10-27 week.
  The saved recurring rule expects Friday 23:00 UTC; the cached final hourly
  bar opens at 21:00 and ends at 22:00. The dated local session lookup returns
  an observed 22:00 close with uncertain coverage, not proven complete history.
- Local evaluation and three live MCP calls confirm successful tool responses
  but an unconfirmed Friday tail at both 22:00 and 23:00 cutoffs. The same bar
  becomes confirmed when the next cached opening is within the cutoff.
  The exact recurring-close match prevents earlier weekly-close confirmation.
  No production behavior or session rule changed; the cause of the schedule
  discrepancy remains unverified. See [investigation evidence](data/investigations/brent_week_completion_20261007.json).

## 2026-09-28

### Add optional dated trading-session lookup

- Simplified gap metadata to `uncertain_1h_gap_count`, replacing
  `uncertain_gap_count` and removing the briefly added `gap_timeframe` and
  `gap_count_unit` fields. Counts still measure intervals in hourly history,
  not individual missing bars. Restart MCP to load this response change.
  Validation: all 37 dated-session tests and diff whitespace checks passed;
  no live MCP rerun for this rename/removal.
- Corrected the all-gap historical fallback: unexplained gaps can be holidays
  or normal closures and now preserve observed weekly bounds/daily hourly runs.
  Metadata reports uncertain/confirmed missing-gap counts and uncertain coverage;
  no holiday cause is asserted. Only gaps marked `incomplete` by saved coverage
  trigger the missing-data fallback; cache edges, absent history and missing
  coverage metadata retain their existing expectation fallback.
- Validation for holiday-gap handling: 84 session/coverage tests passed,
  including skipped opening, internal and closing sessions and mixed proven/
  uncertain gaps. Repeated 48 dated local-service checks across six tickers;
  sampled historical futures now retain observations with uncertain coverage.
  Runtime hashes were unchanged. See [holiday-gap validation](data/study/dated_sessions_holiday_gaps_20260928/report.json).
  Diff whitespace checks passed. No live MCP rerun; restart to load this change.
- Implemented optional `date="YYYY-MM-DD"` for `trading_session` in weekly and
  daily modes. All input weekdays normalize backward to Monday, including
  Sunday; actual cached bars retain their existing trading-week ownership.
  Dated windows add UTC/local ISO datetimes and observed/expected basis. Omitted
  or null dates preserve the existing recurring response.
- Ended weeks use observed hourly boundaries only with bracketing cached groups
  and no relevant unresolved saved coverage. Incomplete, absent or unreadable
  history now returns expectations from saved rules, superseding the proposed
  partial/unavailable historical behavior. Metadata reports `history_fallback`,
  `expectation_reason`, cache coverage and week state. Missing expectation rules
  still return unavailable. Ongoing/future weeks always use expectations.
- Expected dates apply each boundary's own DST offset rather than today's;
  ambiguous/nonexistent local boundaries remain unavailable. Daily expectations
  retain partial template coverage; no holidays or missing weekdays are invented.
  The tool performs no downloads or runtime writes. Restart MCP to activate the
  optional argument; live validation of dated calls remains pending.
- Validation: all 401 automated tests passed; an additional focused rerun of
  the MCP adapter test passed after adding dated-argument forwarding assertions.
  Read-only local validation exercised 48 dated calls plus omitted/null parity
  across six assets; runtime hashes were unchanged. Sampled futures histories
  fell back due to unresolved saved coverage, while BTC historical weeks were
  observed. See [dated validation](data/study/dated_trading_session_20260928/report.json)
  and `study/validate_dated_trading_session.py`. This was direct service/cache
  validation, not live MCP validation. Diff whitespace checks passed.

- Simplified proposed date selection: every input date normalizes backward to
  its calendar-week Monday, including Sunday, for every asset. Actual session
  boundaries and cached-bar ownership still follow the asset's trading schedule.
  Replaces the earlier next-Monday weekend input rule; documentation only.
- Added the [optional-date plan](study/dated_trading_session_plan.md): preserve
  undated output, resolve a local date to its trading week, use hourly-cache
  observations for ended weeks and dated expectations for ongoing/future weeks.
  Specify cache-edge/coverage limitations, daily mode, date-specific DST and
  holiday uncertainty. Proposal only; no tool behavior changed. Reviewed current
  grouping, storage and coverage code; no live run for this documentation edit.

### Confirm historical hourly weekly closes from cached successors

- Added a narrow completion fallback for a `1h` bar whose end matches the
  recurring weekly close: when the cutoff reaches that close and a later raw
  bar is cached, return `weekly_close_successor_confirmed`. Unlike the earlier
  cutoff-only successor check, this fallback can use evidence beyond the cutoff
  and a weekly schedule built later. Returned prices and indicators stay bounded
  by the cutoff; other bars, timeframes and existing completion paths are unchanged.
- Automated validation: 64 calendar-finality, bars and trading-week tests passed,
  including intrabar cutoffs, absent evidence, other timeframes, winter offsets
  and exclusion of successor prices from bars/ATR. Four local evaluator checks
  against cached Gold passed; no runtime cache edits or cache-copy checks were
  performed. See [cached-data evidence](data/investigations/gold_weekly_close_fixed_20260928.json)
  and `study/validate_gold_weekly_close.py`. Diff whitespace checks passed.
- After the operator restart, live HTTP MCP validation passed 25 checks across
  five Gold queries: Friday 21:00/21:15 now confirm the weekly closing bar;
  20:30 remains incomplete, an ordinary 19:30 cutoff retains its prior behavior,
  and the later Monday query retains `successor_received`. OHLCV matches the
  original evidence and Friday responses exclude later prices. See the
  [live report](data/live_checks/gold_weekly_close_20260928/report.json) and
  `study/check_gold_weekly_close_live.py`. Unknown/exceptional weekly closes
  retain the prior rules.

### Investigate Gold historical closing-bar confirmation

- Live HTTP MCP queries reproduced `COMEX:GC1!` September 18 20:00 UTC
  remaining incomplete (`awaiting_successor`, no completion boundary) at both
  21:00 and 21:15 UTC. A September 21 01:00 cutoff marks the same bar complete
  via `successor_received`, with identical OHLCV. The current calendar is
  effective September 27 and cannot authorize the earlier boundary exception.
- Added `study/check_gold_closing_confirmation.py` and saved the three live
  responses in the [investigation evidence](data/investigations/gold_closing_confirmation_20260928.json).
  No production code or configuration changed in this investigation. Original
  runner completion/workaround behavior was not independently audited.

### Add recurring trading_session MCP tool

- Added `metadata.utc_offset_collected_at_utc` alongside the existing
  `utc_offset_applied` in weekly and daily schedule responses. The timestamp is
  the exact request-time UTC instant used to calculate the exchange offset,
  distinct from calendar build/training dates. All 15 session tests passed,
  including both sides of Chicago's winter-time transition; diff whitespace
  checks passed. Restart MCP to activate this addition; live validation of the
  new timestamp field remains pending.
- After the operator restart, live HTTP MCP validation passed all 73 checks
  across 12 calls (weekly/default and daily for SI, MX, GC, Brent, NQ and BTC).
  Confirmed the two-parameter schema, saved weekly boundaries, UTC/local
  equivalence, construction metadata, holiday notes and daily template counts.
  Five daily responses are partial; BTC daily is unavailable because no daily
  breaks were learned. Selected runtime files and download log hashes were
  unchanged. See the [live report](data/live_checks/trading_session_20260928/report.json)
  and `study/check_trading_session_live.py`.
- Implemented `trading_session(asset, session="week")` with `week`/`daily` modes
  and no date input. Reads saved calendars only and returns UTC weekday/time
  windows, exchange-local equivalents, construction evidence, and explicit
  holiday uncertainty. Weekly ends remain exclusive (last hourly open plus one
  hour). Restart MCP to expose the fourth tool.
- UTC conversion uses the current exchange offset; responses note that callers
  must request again after DST changes. Daily templates remain partial without
  filling missing weekdays. BTC's weekly rule works independently of its absent
  daily sessions; missing/unsupported/corrupt calendars return unavailable with
  a reason. No provider metadata fetch, initialization, or runtime writes occur.
- Automated validation: full-suite run passed 356 tests and found one outdated
  three-tool count assertion. Updated it for four tools; that regression and all
  13 new session tests passed in a focused rerun (14 total), including an added
  Moscow weekday-conversion case. No full-suite rerun after that test-only fix.
  Diff whitespace checks passed.
- Direct read-only service validation covered both modes for all nine saved
  tickers (18 calls); calendar hashes were unchanged. See the
  [validation report](data/study/trading_session_20260928/report.json) and
  `study/validate_trading_session.py`. This was local service/cache validation,
  not a live MCP transport check. README and the agreed plan now document the
  implemented interface and limitations.

### Inspect available hourly week boundaries and propose a read-only tool

- Updated [the tool plan](study/week_tool_plan.md) to propose
  `trading_session(asset, session="week")`, with `week`/`daily` modes and no date
  input. Recurring weekday/time windows use UTC with exchange-local information,
  construction metadata, and explicit holiday uncertainty. This replaces the
  earlier optional-week-date proposal; MCP behavior is unchanged.
- Defined current-exchange-offset UTC conversion and its DST limitation. Daily
  mode exposes saved templates as partial, without inventing missing weekdays.
  Added weekly/daily examples. Documentation-only revision; no live MCP rerun.
- Read-only local inspection of nine saved calendars and hourly CSVs found eight
  ready week rules and VIX unavailable without a timezone. Recorded weak MOEX
  agreement, older cache evidence, and incomplete daily session templates in the
  [evidence report](data/study/week_tool_20260928/report.json). No live MCP or
  provider validation was performed; runtime data and calendars were unchanged.
- Validation: all five existing trading-week automated tests passed; diff
  whitespace checks passed. The proposed tool itself is not implemented or tested.

## 2026-09-24

### Serve optional hourly rollover-week price adjustments

- Latest scope change: only `asset_bars` supports rollover adjustment. Removed
  adjustment parameters, processing and response metadata from analysis and chart
  tools; they always consume raw prices. Renamed `rollover_end_week` to
  `rollover_end` in bars inputs, response metadata and errors, preserving Monday
  week-label / exclusive week-close semantics. This supersedes the all-tool
  adjustment interface described below. Default remains `rollover=false`.
  Updated README and the live-check script; restart MCP to activate the new schema.
  Validation: all 345 automated tests passed, including bars-only schemas and raw
  analysis/chart prices after a saved bars adjustment. The 31 adjustment tests
  also passed after test cleanup. Live MCP validation remains pending.
- Added optional `rollover_start` and `rollover_end_week` consistently to bars,
  analysis and charts. No bounds preserve per-event weeks; start-only excludes
  earlier switches with per-event closes; end-only selects that one trading week;
  both select an exact start through the labelled week's timezone/DST-aware close.
  Explicit intervals include between-week switches and accumulate active raw gaps.
  Response metadata reports requested/resolved bounds, independent/cumulative
  offsets and provenance. Invalid inputs or an unresolvable explicit end fail clearly.
- Saved adjustment schema 2 freezes independent raw gaps instead of cumulative
  offsets/end dates. Existing records migrate using their saved raw gap, so a
  request excluding earlier events cannot inherit their offsets. `rollover=false`
  remains default; CSVs and 4h/1D/1W prices stay raw. Restart MCP to load the new
  parameters. No live MCP validation of episode parameters has been performed yet.
- Episode validation: all 345 automated tests passed, including optional bounds,
  exclusive ends, DST, between-week switches, legacy gap migration and all three
  service/schema paths. Copied-cache checks covered all five assets and Brent
  episode intervals; all 20 production CSV hashes remained unchanged. See the
  [episode validation report](data/study/rollover_episode_20260924/report.json).

- Read-only Friday audit of 66 saved events found Brent Friday rolls on
  2025-07-25 and 2026-04-24; GC also has Friday trading-date labels (overnight
  anchors). Cached Brent 2026-04-24 prices imply +5.66 offset: the next-week raw
  opening gap is +1.02, or -4.64 when the prior week is adjusted. No prices or
  behavior changed. See [Friday audit](data/study/friday_rollovers_20260924.json).

- All three MCP tools now default to `rollover=false` (raw prices), replacing
  the initial default-on behavior. Adjustment requires explicit `rollover=true`
  in MCP requests and direct service calls. Tool instructions and README agree.
  Confirmed midweek
  `1h` continuous-futures rollovers add the previous raw close minus new open
  through the exclusive learned week close. Bars, hourly analysis/indicators,
  and chart prices use this view. Other timeframes, volume, CSVs and daily-derived
  analysis context stay raw; `rollover=false` disables adjustment.
- Completion and receipt checks run before adjustment. Response metadata reports
  offsets and UTC/local application bounds. Offsets are frozen atomically in a
  separate `rollover_adjustments.json`, survive restarts, and accumulate for
  multiple switches within a week. Between-week rolls are skipped; missing or
  unconfirmed evidence remains raw with an explicit status. The existing
  startup-only source-calendar refresh is unchanged. Restart MCP to activate.
- Local-price validation with copied metadata covered all five requested assets:
  OHLC shifts agree, volume and other timeframes are unchanged, and all 20
  production price CSV hashes are unchanged. See the
  [validation report](data/study/rollover_adjustment_20260924/report.json).
  After restart, live MCP schemas confirmed `rollover=true` on all three tools;
  Brent bars, analysis and chart prices shifted by +5.25 with matching application
  metadata. 4h/1D/1W on/off prices matched. Those requests triggered normal source
  refreshes of the higher-timeframe CSVs; sampled hourly CSV values still matched
  the raw response. See the [live report](data/live_checks/rollover_20260924/report.json)
  and `study/check_rollover_live.py`.
- Automated validation: all 327 tests passed. New checks cover the default tool
  parameter, all three service paths, raw receipt-based finality, week reset,
  disabled/other-timeframe behavior, frozen offsets across restart, multiple
  switches, daily-only anchors, session breaks and confirmed missing history.
  Diff whitespace checks passed.
- Default-off follow-up: 57 targeted tool/service/adjustment tests passed,
  including omitted-parameter raw results in all three services and false defaults
  in all MCP schemas. No live MCP rerun for this follow-up; restart to activate.

### Simplify hourly trading-week ownership

- After the operator restart, live MCP initialization/tool listing succeeded.
  All eight active saved calendars rebuilt at 11:00 UTC with ready schema-2
  week rules and no legacy interval lists. This was a metadata/handshake check,
  not a price-tool execution test; see the
  [restart report](data/study/calendar_restart_20260924/report.json).

- Replaced the earlier daily-dependent `trading_weeks` interval lists with one
  recurring local opening/closing rule learned from hourly history (schema 2).
  Fresh daily bars are no longer required. The most frequent repeated pair is
  applied to incoming bars using the exchange timezone and DST; holidays and
  daily breaks do not reset the week. Ties/insufficient history are unavailable,
  and bars outside the normal window are unassigned. Futures weekend openings
  belong to the following Monday-labelled week by explicit convention.
- Calendar builds now include this metadata; startup rebuilds older calendars
  using the older schema. The internal hourly lookup returns UTC/local bounds;
  no prices, MCP responses, or rollover refresh timing changed.
- Local-cache validation populated the five requested futures calendars, keeping
  before-copies in the report folder. All 20 price CSV hashes were unchanged.
  See [validation report](data/study/recurring_weeks_20260924/report.json) and
  `study/validate_trading_weeks.py`. No live provider or end-to-end MCP validation
  was performed. Exceptional sessions/schedule changes outside the learned
  window remain unassigned; existing session-close learning is unchanged.
- Validation: all 314 automated tests passed, including future/DST assignment,
  exclusive close, holiday outliers, MOEX weekend boundaries, unavailable rules,
  and metadata round-trip. Local cache checks assigned 29,835 of 29,870 hours;
  35 outside the dominant windows remain unassigned. Latest Brent/MX rollover
  bars now have week labels without fresh daily data. Diff checks passed.

### Show startup progress by logical stage

- Added brief, flushed stderr messages for HTTP address validation, cache backup,
  asset discovery, metadata/rollover and history/calendar initialization, registry
  saving, service preparation, and transport launch. Messages are emitted per
  stage, not per ticker; stdout remains reserved for MCP protocol traffic.
- Replaced the combined initialization message and interleaved per-asset work
  with separate phases for cached metadata loading, symbol metadata refresh,
  rollover collection, and history/calendar checks and repairs. Each message
  appears immediately before its phase runs across the known assets.
- Startup checks and rollover refresh timing are unchanged. Restart MCP to
  see the messages. No live MCP or cache-copy validation was performed.
- Automated validation: 63 server, rollover, synchronizer, and history-coverage tests passed,
  including stderr-only startup progress with no per-ticker messages. Diff
  whitespace checks passed.

### Make history downloads independent of the PC timezone

- Replaced tvDatafeed's host-local naive timestamp decoding and configured-zone
  correction with a client-specific decoder that converts TradingView Unix
  timestamps directly to timezone-aware UTC. DST fold timestamps retain their
  distinct instants; unexpected naive results fail instead of silently shifting.
- Removed `storage.provider_naive_timezone` from the project configuration;
  legacy configurations still load, but that setting no longer affects downloads.
  Restart MCP once to activate this code; subsequent PC timezone changes require
  no configuration edits or restart. Existing UTC caches and market rules are
  unchanged; this does not repair data previously downloaded with a wrong zone.
- Regression coverage exercises the installed dependency's `get_hist` path with
  mocked transport and simulated UTC/UTC+3/UTC-5 clocks, historical DST folds,
  missing volume, empty replies and rejection of naive timestamps. The adapter
  relies on tvDatafeed's private decoder hook, covered by the integration test.
  Automated validation: all 309 tests passed; diff whitespace checks passed.
- After the operator restarted MCP, live HTTP validation passed for BTCUSD,
  MX1! and GC1! at 1h/4h: all 48 served timestamps matched independent provider
  downloads, all 42 completed bars matched source OHLC, and 120 raw wire epochs
  matched decoded UTC. All 18 captured-data replays under simulated UTC/UTC+3/
  UTC-5 clocks were identical. The PC remained on UTC+3; its actual timezone was
  not changed. Requests refreshed production caches normally; no cache-copy
  validation or data repair was performed. See
  [live report](data/live_checks/utc_timezone_20260924/report.json) and
  `study/validate_utc_downloads.py` (explicit `--output` required).

### Persist source-reported futures rollover calendars

- Read-only week-boundary investigation: all 33 hourly rollover timestamps within
  the current five asset caches had matching bars, but none of their saved
  calendars contained a learned `1W` close rule. Raw weekly timestamps remain
  candidate boundaries requiring trading-date/session validation. See the
  [inspection report](data/study/rollover_weeks_20260924.json) and
  `study/inspect_rollover_weeks.py`. No price adjustment or live fetch was performed.

- Previously the MCP only collected basic symbol metadata and had no rollover
  calendar. Continuous front-month (`1!`) assets now query TradingView's separate
  roll-date study, discovering its version from server metadata, and atomically
  save historical/published future events in one `rollovers.json` per asset.
  UTC timestamps, explicit source-local timestamps with DST offsets, source
  trading dates, IANA timezone, contract pairs and collection timestamps are
  retained in schema 2; older files upgrade on their next startup.
- The initial hourly-only query returned one future Brent event and none for
  the other four assets. Separate hourly and daily queries now target at least
  three future events. Hourly anchors take precedence; daily anchors are labelled
  `timestamp_basis: 1D` and require hourly confirmation before adjustment.
  Saved coverage counts/status expose source limitations without inventing dates.
- Rollover collection now runs once per known asset at every MCP startup,
  regardless of saved freshness. This replaces the earlier daily/hourly
  request-driven refresh policy. Data/analysis/chart requests perform no rollover
  updates; failures preserve successful data and wait for the next startup.
  Empty/shortened replies retain old records with
  their original last-seen timestamps. No background polling, offset calculation,
  price adjustment, or MCP response-field changes were introduced.
- Live provider/storage validation populated SI/MX/GC/BRN/NQ calendars and matched
  all 51 independently identified 2025–2026 historical events, with three future
  events per asset and valid local timestamps. All 20 production
  price CSV hashes remained unchanged. See the
  [validation report](../tv_app_test/rollover_three_future_20260924_verified/result.json)
  and `study/validate_rollover_collection.py`. No cache-copy or end-to-end live MCP
  validation was performed. Source history/future coverage is not guaranteed;
  records are source-reported, not individually OHLC-verified by this feature.
  Restart MCP to activate automatic collection.
  The subsequent startup-only scheduling change was checked with automated tests;
  the live provider collection was not repeated for that change.
- Automated validation: all 300 tests passed, including the extended collector's
  15 focused tests covering fragmented/heartbeat
  protocol handling, version discovery, malformed/error replies, event merging,
  startup/restart/concurrent-call deduplication, no refresh on historical requests, and unchanged
  price storage, hourly precedence, and local timestamps across DST changes.
  Documentation and diff whitespace checks also passed.

## 2026-09-17

### Omit internal metadata from MCP responses

- All three tools now omit `timestamp_normalization`,
  `daily_timestamp_normalization`, `history_coverage`, and
  `daily_history_coverage` from text and structured responses, including nested
  error details. Previously these blocks exposed large timestamp and gap lists.
- Filtering occurs at serialization without mutating internal metadata. Coverage
  checks, repairs, per-bar provenance, error codes/messages, and chart images
  remain unchanged. Updated README to reflect the public response contract.
- Validation: 113 focused automated tests passed across response serialization,
  bars, charts, analysis, coverage, timestamp profiles, and provider metadata.
  No cache-copy or live MCP validation was performed. Restart MCP to activate.

### Stop constructing unused diagnostics during tool requests

- Removed timestamp summary lists/counts and the profile verification passes
  that only populated those summaries. Previously the response filter hid them
  after construction. Daily/weekly label mapping, OHLCV, source timestamps,
  evidence, and ambiguity flags remain intact.
- Services no longer attach discarded metadata. Tool calls skip the optional
  synchronizer coverage report, and charts skip their output-only coverage
  calculation. Repair eligibility, analysis coverage gates, and bars' missing-data
  checks remain active; internal callers can still request coverage reports.
- Validation: the initial full suite passed 276 tests and found four obsolete
  metadata assertions, which were updated. The focused rerun passed 142 tests;
  two new repair cases then passed after correcting a frequency-only assertion
  for CSV-loaded indexes. Tests cover preserved provenance and repair behavior,
  plus skipping redundant coverage work. No cache-copy/live MCP validation or
  latency benchmark was performed. Restart MCP to activate.

## 2026-09-15

### Saved provider delay metadata

- Added a separate symbol-only lookup at startup for known tickers and before
  the first MCP response for new tickers. Saved once per ticker per process in
  existing `coverage.json`; analysis, bars, and chart responses expose
  `provider_metadata` with resolved symbol, delay seconds, and token auth status.
- Existing OHLCV extraction is unchanged. Metadata lookups use the provider lock;
  concurrent callers reuse a ticker-specific saved result. Failures produce
  unknown metadata; absent delay is null rather than an assumed zero.
- Live metadata-only validation with the configured token returned RUS:SI1!
  with null delay and COMEX_DL:GC1! with 600 seconds, both authenticated.
  Invalid-token protocol probing confirmed explicit rejection. No live MCP
  restart or production history refresh was performed.
- Validation: 44 focused tests passed, covering metadata isolation, persistence,
  startup, auth/failure cases, all three MCP response types, history coverage,
  and refresh reuse. An initial full-suite run passed 270 tests and caught four
  startup-check regressions from a misplaced return; corrected and verified by
  the focused rerun. Restart MCP to activate.

### Load TradingView authentication token from the project root

- The provider now reads `_token.txt` when creating its client and applies a
  non-empty token before fetching bars. Previously only username/password
  environment variables were used. Missing or empty files retain that fallback.
  The path is independent of the working directory; token contents are not logged.
- Validation: [token-loading check](study/check_token_loading.py) verified loading
  from another working directory, client reuse, and missing/empty-file fallback.
  A direct provider-client request at 14:34:47 UTC+3 returned the current 14:34
  RUS:SI1! one-minute candle. No live MCP process was restarted or MCP cache changed.
- Restart MCP to load the change or a replacement token. Real-time availability
  still depends on the supplied token's access to each exchange.

## 2026-09-10

### Ten-second reuse for simultaneous monitor requests

- Successful fetches now suppress redundant ordinary refreshes for 10 seconds
  per canonical asset/timeframe, checked under the synchronizer lock. Multiple
  monitors reuse stored prices while retaining individual cutoff/window and
  completion evaluation. Original receipt evidence is preserved.
- The in-memory monotonic timer starts only after a successful fetch is stored.
  Failures clear it; explicit coverage repairs and disjoint fallback bypass it.
  Forming prices can be up to 10 seconds older than a fresh provider response.
- Restart MCP to activate. The full run passed 266 tests and exposed two test
  fixture/expectation issues: the new response test needed indicator settings,
  and the existing overlap-refresh test needed to advance beyond the reuse window.
  After those test-only corrections, all 15 reuse/synchronizer tests passed,
  covering the two failures. No live server was restarted during implementation.

### Investigated lagging RUS hourly output

- Live MCP/direct-source checks found no UTC conversion mismatch for GC/MX/SI.
  MX/SI downloads through 06:13 UTC lacked the 06:00 successor; gold had it at
  06:11. Agent retries exhausted at 06:13 and scheduled the next check for 07:03.
  Checks at 06:22 returned completed 05:00 bars for all three assets. No finality
  or timezone code changed; live requests refreshed the caches normally.
- Evidence and recommended polling adjustment are in the
  [timestamp investigation](data/live_checks/20260910_062230_hourly_timestamp/report.md).

### Investigation code moved to study

- Moved 38 investigation/validation Python source files, including the frozen
  comparison baseline, from `data/` into matching paths under `study/`.
- Updated tool references and preserved existing data/report output locations.
  AGENTS.md now requires ad hoc tool code and source baselines under `study/`.
- Checked Python syntax and confirmed no executable source files remain in data.
  This organization-only change requires no MCP restart.

### Smaller coverage state and shared session calendar

- Calendar schema 2 stores readable weekday session ranges once for all four
  timeframes. Verified native bar alignment references session endings; reopening
  is derived from the shared schedule unless an explicit provider override is
  necessary. Runtime lookup preserves verified boundaries, unknown alignments,
  DST behavior, date exceptions, suspensions and public completion fields.
- Coverage stores each unresolved gap once with its repair-attempt flag, removes
  the duplicate startup result snapshot, and drops resolved repair markers when
  persisting state. The latest startup signatures remain for unchanged-cache reuse.
- Receipt pruning removes evidence only when the successor is at or before the
  calendar effective date: earlier cutoffs cannot use that calendar, and later
  cutoffs already have the successor. Remaining evidence keeps request start and
  OHLCV fingerprint. This supersedes the earlier retain-every-receipt policy;
  latest-only pruning is deliberately avoided when historical evidence can matter.
- Migration runs automatically on restart after the normal backup. Calendar
  version/effective time are preserved for unchanged inputs. Revision logs and
  price CSV formats are unchanged.
- Full suite: **265 tests passed**. Copied-cache validation preserved all 32 CSVs,
  all verified boundary/resumption offsets and 672 completion comparisons.
  MX coverage shrank from 5,333,192 to 421,315 bytes and its calendar from 11,169
  to 3,408 bytes. All eight copied tickers retained four necessary receipts each.
  See the [validation report](data/live_checks/20260909_213742_metadata_simplification/report.md).
  Subsequent live validation after the user restarted MCP confirmed schema 2
  across all eight tickers, 32 cached requests without downloads (0.064–1.420
  seconds each), and four MX refreshes with valid completion evidence. Another
  startup on a migrated cache copy took 1.034 seconds including backup, with no
  price reads, provider requests or metadata rewrites. See the
  [live restart report](data/live_checks/20260909_214256_simplified_live/report.md).

### Consolidated revision logs

- Store new OHLCV revision records in one `revisions.jsonl` per ticker, retaining
  the timeframe in each record. Updates to the previously latest cached bar,
  including its closing refresh when a successor arrives, are no longer logged.
  Prices still update normally; later changes to older bars remain recorded.
- At startup or on the next merge, consolidate legacy timeframe revision logs atomically before
  removing them. Existing records are preserved; duplicate records from an
  interrupted migration are not appended twice.

### Receipt evidence consolidated into coverage metadata

- Replaced per-timeframe receipt files with `coverage.json.receipt_evidence`,
  grouped by timeframe and raw timestamp. Preserved all historical fetch times
  and OHLCV fingerprints; completion rules and historical-cutoff behavior remain
  unchanged. Public response fields do not expose the receipt maps.
- Startup migrates legacy receipt files after the usual backup, including when
  cached prices/calendars are unchanged. Storage merges also handle migration.
  Old files are removed only after successful atomic persistence; retries retain
  newer consolidated records if both formats exist.
- Coverage writes and receipt updates share the storage lock so diagnostic saves
  cannot overwrite new evidence or another timeframe's receipts. A bounded cache
  of 16 parsed coverage documents uses file size/modification time for invalidation;
  returned data is isolated from the internal cached maps.
- Copied-cache validation preserved 131,969 receipt records across eight tickers,
  all 32 price CSVs byte-for-byte, and completion results at live/historical cutoffs.
  Legacy receipt/revision files were removed from the migrated copy. Mean cached
  storage-read time was 0.043 seconds. Targeted migration, revision, calendar and
  coverage tests passed (69 tests).
- Final full suite: **261 tests passed** in 87.61 seconds. See the
  [migration validation report](data/live_checks/20260909_211343_receipt_migration/report.md).
- Live validation after the user restarted MCP confirmed migration of all 131,969
  receipt records and unchanged price CSVs against the startup backup. Legacy
  files remained absent after provider refreshes; completion evidence and public
  response checks passed. All 32 fully cached HTTP requests returned without
  downloads in 0.122–1.751 seconds each. The initial historical weekly requests
  triggered refreshes under the existing cutoff rule; see the
  [live validation report](data/live_checks/20260909_211949_consolidation_live/report.md).

## 2026-09-09

This entry consolidates the MCP changes made during the investigation of changing
bar prices between agent-loop runs, missing NQ history, and slow MCP startup.

### Daily/weekly trading-date correction (September 7–9 work)

- **Problem:** TradingView raw timestamps describe session openings rather than
  the trading-date labels shown on its chart. MX/SI Monday bars could open on
  Saturday or an earlier evening; other futures also open the preceding evening.
  Treating those timestamps as calendar-day/week labels and adding 24 hours or
  seven days admitted episode-week prices into pre-week context. For MX on
  September 7, different snapshots of the same live daily bar changed startup
  classification from `SIDE_VOLATILE/SWINGS` to `UP/CONTINUATION`.
- **Fix:** Normalize served 1D bars to their trading date at `00:00 UTC`, and 1W
  bars to the Monday of the opening daily bar's corrected trading week. Preserve
  raw CSV timestamps and OHLCV; expose the original as `source_timestamp`, with
  timestamp basis, evidence and ambiguity metadata. This transformation does not
  resample prices or modify 1h/4h timestamps. The consumer `run.py`, agent-loop and
  engine adapter required no timestamp-repair changes.
- **Standard fallback:** Evaluate openings in the configured exchange timezone,
  including DST. Evening ranges are local `[18:00, 24:00)` for MOEX,
  `[16:00, 24:00)` for CME/COMEX, and `[22:00, 24:00)` for Brent. Evening openings
  advance to the next weekday; MOEX's observed `06:00 UTC` additional-session
  template also advances to the next weekday. Other daytime openings retain the
  local date; Bitcoin retains its UTC calendar date. Ranges replaced fixed-hour
  recognition, including historical GC Sunday 16:00 Chicago openings that had
  otherwise been assigned to the previous week.
- **Intraday correction:** Cached 4h evidence can correct the fallback when it
  brackets successive daily openings and matches daily open/high/low. A shortened
  final 4h bar requires a matching contiguous hourly prefix. Holiday handling
  checks the final contiguous session after a full-day gap, using exchange-specific
  shapes: MOEX daytime sessions require matching volume; CME overnight and Brent
  daytime/overnight sessions permit separately revised volume and report that
  difference. This replaced the MOEX-only shape/volume checks previously applied
  to other exchanges. Weekly ownership follows the corrected opening daily bar.
- **Verified examples:** MX/SI `2026-09-05T06:00Z` maps to September 7;
  `2025-12-30T16:00Z` maps to January 5, 2026. NQ/GC `2026-06-18T22:00Z` maps to
  June 22 for both daily and weekly bars. The earlier NQ fallback labelled these
  June 19 and June 15 respectively, exposing Monday's daily high and the episode
  week's weekly low to the June 22 run. Corrected labels exclude those bars at
  the Monday opening cutoff through the consumers' existing completed-session
  filters.
- **Validation:** September 9 timestamp-specific validation passed 131 targeted
  automated tests and 22 live 1D/1W requests across MX, SI, GC, NQ, Brent and BTC.
  Actual `run.py` filters excluded all 22 target bars at their Monday cutoffs and
  retained preceding context. This was a targeted regression check, not a repeat
  of the earlier 59-episode audit or a claim that all historical leaks are solved.
- **Limits:** Date ownership remains calendar-free, separate from the completion
  calendars described below. Missing or inconclusive intraday evidence retains
  the operator-requested standard fallback; it does not omit the bar. That date
  can occasionally be a holiday. Duplicate labels are preserved and flagged,
  never silently merged. Later cached evidence can refine ownership, and source
  price revisions remain possible; this is not a point-in-time data archive.

### Bar completion and trading calendars

- Replaced ordinary latest-bar completion based on elapsed time with successor
  evidence: a later raw bar in the same asset/timeframe confirms the preceding
  bar. Normalized daily/weekly labels do not determine successor ordering.
- Restricted delayed completion without a successor to verified physical
  session/period boundaries. It requires a download started after the boundary
  plus the asset's delay, containing the target bar. Stored receipt times and an
  OHLCV fingerprint prevent stale evidence from authenticating changed prices.
- Kept asset-specific delays, with asset overrides taking precedence over exchange
  defaults and the global default. The same configured delay applies to 1h, 4h,
  1D and 1W boundary exceptions. RUS examples use five minutes; configured COMEX,
  CME_MINI and ICEEUR defaults use fifteen minutes.
- Added per-ticker calendars learned from 30 qualifying completed trading-session
  dates within a 90-day lookback. Weekday/session patterns require at least four
  observations and 90% agreement. Partial cache-edge sessions, anomalous shapes
  and missing session segments are excluded rather than learned as closures.
- Added native-timeframe boundary checks, date-specific close overrides, and
  runtime suspension of rules contradicted by received hourly bars. Ordinary
  requests do not continuously relearn the calendar. Calendar reuse/rebuilding at
  launch follows the startup metadata policy below.
- Added `completion_reason`, `completion_boundary`, and `completion_calendar`
  response metadata. Bars, analysis and charts share completion evaluation.
  Existing fields and their types are retained; consumers that reject unknown
  JSON keys need to allow the added fields.

### Exchange rules and new tickers

- Unified calendar timezones and timestamp profiles in
  `market_rules.exchanges`, with exchange defaults and per-symbol overrides.
  An omitted symbol field inherits its exchange setting; an explicit
  `timestamp_profile: null` preserves native timestamp labels.
- Configured RUS as `Europe/Moscow` / `moex_futures`, with null profile overrides
  for SBER and YDEX; COMEX and CME_MINI as `America/Chicago` / `cme_overnight`;
  ICEEUR as `Europe/London` / `ice_brent`; and BITSTAMP as `UTC` / `utc_calendar`.
  These are application configuration rules, not timezone metadata supplied by
  tvDatafeed. Provider naive-timestamp parsing remains a separate setting.
- Used the resolved timezone for both profiles and calendar boundaries, including
  local civil-time calculations across DST. Legacy configuration is supported
  when unified rules are absent; mixing both formats is rejected.
- New tickers initialize all four native timeframes (1h, 4h, 1D, 1W) before
  responding, using the configured history limit, currently 5,000. Retained retry
  caps of 5,000/5,000/5,000/4,000/2,000 bounded by that limit. Successful timeframe
  initialization persists so later requests retry only missing timeframes.
- Canonical ticker registration prevents duplicate caches for aliases. Both
  `EXCHANGE:SYMBOL` and `SYMBOL:EXCHANGE` remain accepted; response asset strings
  preserve the requested ordering, uppercased. SBER inherits the RUS timezone
  while retaining its native daily/weekly labels.

### History continuity, repairs and diagnostics

- Corrected incremental request sizing to use actual download time rather than
  the historical query cutoff: tvDatafeed returns recent history and does not
  receive that cutoff. Requests include an overlap, currently five bars, and
  escalate to a full batch when a small response does not overlap the cache.
- Added requested-window coverage checks for count, session and date windows.
  Being earlier than the cache maximum no longer establishes complete coverage.
  Unexplained gaps or insufficient historical reach can trigger a full-batch
  repair for the affected ticker/timeframe.
- Added persisted gap/repair records and download range/overlap diagnostics.
  Repeated requests and restarts do not repeatedly download for the same recorded
  unsuccessful repair. Valid data is merged by raw timestamp, with refreshed
  values replacing overlaps and OHLCV revisions recorded separately.
- Added `history_coverage` with `no_known_gaps`, `uncertain`, or `incomplete`.
  Confirmed missing/unavailable analysis history returns
  `INSUFFICIENT_HISTORY_COVERAGE`. Exact learned resumptions can explain closures;
  crossing a weekend alone cannot. Daily/weekly date labels and holiday tails do
  not independently prove missing intraday candles. No synthetic bars are inserted.
- Recovered 171 missing NQ hourly bars in the previously identified August gap.
  Subsequent live checks confirmed all recovered timestamps remained present and
  the August 24 requested window returned the correct bars.

### Startup safety and metadata reuse

- Added a startup ZIP snapshot before history mutations. Removed history download
  side effects from importing the server module. Added an early HTTP address check
  so an occupied port is rejected before backups and history refreshes begin.
- Replaced the initial implementation's unconditional full startup refresh
  (eight assets times four timeframes: 32 downloads) with selective checking.
  This supersedes the full-refresh startup policy described in earlier reports.
- Added `startup_check` metadata in each ticker's `coverage.json`: four CSV file
  sizes/modification times, relevant settings/checker version, saved calendar file
  signature, checked range, and result. Unchanged inputs reuse both the saved
  calendar and gap-check result without scanning price files or downloading data.
- Changed inputs or missing metadata trigger calendar rebuilding and a local check
  of 100 calendar days ending at the ticker's latest cached timestamp. A preceding
  bar is retained to detect gaps crossing the window's start. Staleness relative
  to wall-clock time alone does not trigger a startup download.
- Startup repairs only affected timeframes with newly detected, unattempted gaps.
  A shorter intraday tail can be repaired when another cached intraday timeframe
  proves trading continued. Repairs are merged and rechecked; failures retain
  cached data, errors and attempt records while other affected timeframes continue.
- Historical requests outside the startup window still receive a full local audit.
  Ordinary downloads invalidate startup file signatures for the next launch but
  do not rebuild calendars during the request. Current completion and fresh-receipt
  checks remain evaluated per response, not cached as startup results.

### Performance and validation

- Removed repeated copying of large pandas receipt/calendar metadata during row
  iteration, storage comparisons, normalization, indicator and structure work.
  The recorded live NQ analysis case improved from 104.88 seconds to 4.56 seconds;
  these are observed runs, not a guaranteed latency bound.
- Final automated suite after the startup metadata change: **246 tests passed**
  in 85.51 seconds, including unchanged-cache reuse, changed-input invalidation,
  selective repair, failed repair persistence, boundary-crossing gaps, proven
  missing tails, and historical checks outside the startup window.
- On a copy of the eight-asset cache, the initial local check/calendar build took
  **11.799 seconds** and an unchanged restart took **1.151 seconds**, including
  backup work. Neither run made a provider request.
- Final live validation: **56 checks passed** across eight assets and all four
  timeframes, including analysis, charts, SBER aliases, recovered NQ history and
  unavailable-history behavior. The latest launch reused all eight calendars and
  metadata records with **zero startup downloads**.
- Those live requests caused 59 incremental downloads of six or seven bars and
  one 5,000-bar attempt for the deliberate year-2000 NQ request. Repeating the
  unavailable-history request caused no further download. Calendars retained their
  versions during the calls; latest bars without successors stayed incomplete.

### Cached-request speed optimization

- Removed repeated normalized-view construction on cache hits. Coverage-only
  changes update the attached diagnostics without normalizing prices again;
  repairs still rebuild the view with current prices, receipts and calendar state.
- Weekly profiles now pass their computed daily mapping into weekly normalization,
  reducing full daily-normalization passes from four to one per cached weekly
  request. Tuple iteration and indexed slices replace repeated pandas row/boolean
  allocations while retaining the complete evidence and timestamp diagnostics.
- Raw-bar responses evaluate completion for selected output rows while retaining
  the complete raw successor and receipt context. Analysis still evaluates its
  required full history. Download and mutation locking remains in place.
- All 39 frozen-cache before/after responses matched exactly across eight assets,
  including 36 bar requests, two analyses and one chart (including image hash).
  NQ count-100 local service times changed from 4.191 to 1.201 seconds for 1D,
  and from 7.138 to 1.332 seconds for 1W. Neither version downloaded data.
- Thirty optimized HTTP requests on a temporary MCP with copied data also matched
  the frozen baseline exactly and made no provider calls. A concurrent daily/weekly
  pair took 2.514 seconds and 22 alternating requests took 28.326 seconds, compared
  with the earlier live measurements of 10.763 and 121.564 seconds. The temporary
  test server was shut down; the user's MCP was not restarted by this task.
- Final full suite: **254 tests passed** in 87.08 seconds, including repaired-view
  invalidation and selected-bar successor/boundary-receipt regression tests.
- These are cached-path measurements, not tvDatafeed latency guarantees. No
  persistent response cache, history truncation or weaker finality/gap checks were
  introduced. Restart MCP to load the changed code.

### Documentation and remaining limits

- Investigated cached-request latency without changing production request logic.
  For NQ `asset_bars` at `2026-09-04T12:00:00Z`, count 100, two sequential runs
  measured 0.770/0.785 seconds (1h), 4.028/4.157 seconds (1D), and 7.107/6.734
  seconds (1W). A concurrent daily/weekly pair took 10.763 seconds; 22 alternating
  daily/weekly requests took 121.564 seconds. The download log remained unchanged.
  Local cache-copy profiling identified duplicate normalized-view construction,
  four full daily-normalization passes per weekly request, completion evaluation
  across all opened history, and the synchronizer-wide lock around cached work.
  No request-time gap audit or calendar rebuild occurred in the profiled calls;
  coverage metadata writes took about three milliseconds. These measurements do
  not establish an exact regression against earlier batches with unspecified
  inputs. The subsequent optimization above removes repeated processing; the
  synchronizer-wide lock remains. See the investigation and optimization reports.
- Added this changelog and the requirement in [AGENTS.md](AGENTS.md) to maintain it
  alongside future meaningful MCP changes. Added a changelog link to the README.
- Later provider/settlement revisions can still change historical prices;
  completion evidence does not make TradingView history immutable. Existing
  agent-loop decisions are not rewritten, and agent-loop source was not changed.
- Some historical intervals and current tails remain explicitly uncertain.
  Provider history limits can leave gaps unrecoverable. Calendars with insufficient
  evidence cannot authorize learned boundary exceptions; hourly data cannot infer
  exact sub-hour closures.
- The final live run did not cross an actual session/day/week closing boundary;
  delayed-boundary behavior was covered by automated tests. First-time ticker
  initialization was covered by automated tests; the final live run used existing
  tickers. Validation results describe the observed runs, not perpetual server state.

Supporting local evidence (generated data artifacts may be absent from a fresh
checkout):

- [Timestamp restart validation, 22 live responses](../../202607_algo_llm/agent-judge-release-h4/agent_calibrated_v19/research_execution/mcp_timestamp_restart_20260909.json)
- [Earlier exchange holiday validation](../../202607_algo_llm/agent-judge-release-h4/agent_calibrated_v19/research_execution/exchange_holiday_profiles_live_20260908.json)
- [Initial repair and performance report](data/live_checks/coverage_repair_20260909/report.md)
- [Earlier restart validation](data/live_checks/20260909_192321_restart_validation/report.md)
- [Cache-copy startup timings](data/live_checks/startup_metadata_20260909_195822/result.json)
- [Final live metadata/startup validation](data/live_checks/20260909_200449_metadata_live_validation/report.md)
- [Cached-request latency investigation](data/live_checks/20260909_201841_cached_latency/report.md)
- [Cached-response optimization and equivalence checks](data/live_checks/20260909_202640_speed_optimization/report.md)
