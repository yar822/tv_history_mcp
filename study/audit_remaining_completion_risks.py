"""Read-only scan of historical cache cutoffs; distinguishes proof from candidates."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

import pandas as pd

from tv_history.config import load_settings
from tv_history.storage import CsvStorage, read_json
from tv_history.metadata import expand_calendar
from tv_history.historical_periods import historical_period_evidence
from tv_history.finality import completion_details, finalization_delay


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    cfg = load_settings()
    storage = CsvStorage(cfg)
    now = pd.Timestamp.now(tz='UTC')
    rows, counts = [], Counter()
    for asset in read_json(cfg.data_root / 'ticker_registry.json', {}):
        hourly = storage.read(asset, '1h')
        hourly.attrs = {}
        if hourly.empty:
            continue
        calendar = expand_calendar(read_json(storage.path_for(asset).parent / 'calendar.json', {}))
        coverage = storage.read_coverage(asset)
        four_hour = storage.read(asset, '4h')
        four_hour.attrs = {}
        for tf, duration in [('1h', '1h'), ('4h', '4h'), ('1D', '1D'), ('1W', '7D')]:
            source = storage.read(asset, tf)
            receipts = source.attrs.get('receipts', {})
            source.attrs = {}
            cutoffs = list(pd.date_range(pd.Timestamp('2025-01-06', tz='UTC'), min(now, source.index[-1]).tz_convert('UTC'), freq='W-MON'))
            if tf in {'1h', '4h'}:
                cutoffs.extend(a + pd.Timedelta(duration) for a,b in zip(source.index[:-1], source.index[1:])
                               if a >= pd.Timestamp('2026-07-01', tz='UTC') and b > a + pd.Timedelta(duration))
            for cutoff in sorted(set(cutoffs)):
                pos = source.index.searchsorted(cutoff, side='right') - 1
                if pos < 0 or pos + 1 >= len(source):
                    continue
                raw, successor = source.index[pos:pos+2]
                if raw == cutoff or successor <= cutoff:
                    continue
                counts['evaluations'] += 1
                native = source.iloc[pos:pos+2]
                evidence = historical_period_evidence(native, hourly, tf, cutoff, coverage, now, four_hour=four_hour)
                target = native.iloc[:1].copy()
                target.attrs = {'completion_context': {'raw_opens': list(source.index if tf == '1h' else native.index), 'timeframe': tf,
                    'calendar': calendar, 'receipts': {raw.isoformat():receipts[raw.isoformat()]} if raw.isoformat() in receipts else {}, 'historical_periods': evidence,
                    'hourly_coverage': coverage.get('1h', {})}}
                detail = completion_details(target, pd.Timedelta(duration), cutoff, finalization_delay(cfg, asset)).iloc[0]
                if detail.is_bar_complete:
                    counts['complete'] += 1
                    continue
                upper = min(raw + pd.Timedelta(duration), successor) if tf in {'1h', '4h'} else successor
                part = hourly.loc[(hourly.index >= raw) & (hourly.index < upper)]
                nominal_ended = tf in {'1h', '4h'} and raw + pd.Timedelta(duration) <= cutoff
                candidate_ended = not part.empty and part.index[-1] + pd.Timedelta(hours=1) <= cutoff
                if not nominal_ended and not candidate_ended:
                    counts['not_established_ended'] += 1
                    continue
                problems = []
                next_hour = hourly.index.searchsorted(successor)
                if next_hour == len(hourly) or hourly.index[next_hour] > successor + pd.Timedelta(hours=1):
                    problems.append('hourly_successor_missing_or_offset_gt_1h')
                if part.empty:
                    problems.append('no_hourly_period_history')
                else:
                    if part.index[0] - raw > pd.Timedelta(hours=1):
                        problems.append('hourly_start_offset_gt_1h')
                    fields = ['open','high','low','close'] if tf in {'1h','4h'} else ['open','high','low']
                    aggregates = {'open':part.iloc[0].open, 'high':part.high.max(), 'low':part.low.min(), 'close':part.iloc[-1].close}
                    if not all(math.isclose(float(native.iloc[0][k]), float(aggregates[k]), rel_tol=0, abs_tol=1e-8) for k in fields):
                        problems.append('hourly_price_mismatch')
                for key in {'1h',tf}:
                    if 'unresolved_gaps' not in coverage.get(key, {}):
                        problems.append(key + '_coverage_unknown')
                    for gap in coverage.get(key, {}).get('unresolved_gaps', []):
                        if gap.get('status') == 'incomplete' and pd.Timestamp(gap['after']) < successor and pd.Timestamp(gap.get('before', now)) > raw:
                            problems.append(key + '_confirmed_gap')
                            break
                row = {'asset':asset, 'timeframe':tf, 'cutoff':cutoff.isoformat(), 'raw':raw.isoformat(),
                       'successor':successor.isoformat(), 'nominal_intraday_end_proves_ended':nominal_ended,
                       'observed_hourly_end':(part.index[-1] + pd.Timedelta(hours=1)).isoformat() if not part.empty else None,
                       'completion_reason':detail.completion_reason, 'blockers':problems}
                rows.append(row)
                counts['ended_intraday_false_negative' if nominal_ended else 'unconfirmed_higher_period_candidate'] += 1
        print(asset, dict(counts), flush=True)
    report = {'validation':'Read-only local cache scan; no live MCP calls or service restart',
              'counts':dict(counts), 'blocker_counts':dict(Counter(p for r in rows for p in r['blockers'])), 'cases':rows}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k != 'cases'}, indent=2))


if __name__ == '__main__':
    main()
