"""Synthetic reproductions of conservative completion false negatives."""
import argparse
import json
from pathlib import Path
import pandas as pd
from tv_history.historical_periods import historical_period_evidence
from tv_history.finality import completion_details


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    raw, successor = pd.Timestamp('2026-01-05T08:00Z'), pd.Timestamp('2026-01-05T16:00Z')
    columns = ['open','high','low','close','volume']
    native = pd.DataFrame(100., index=pd.DatetimeIndex([raw, successor]), columns=columns)
    hours = pd.DataFrame(100., index=pd.DatetimeIndex([raw + pd.Timedelta(hours=h) for h in range(4)] + [successor]), columns=columns)
    now, cutoff = pd.Timestamp('2026-10-17T00:00Z'), raw + pd.Timedelta(hours=4)
    cases = []
    for name in ['control', 'missing_hourly_history', 'hourly_successor_missing', 'gap_after_completed_period', 'hourly_price_revision']:
        hourly = hours.copy()
        coverage = {tf: {'unresolved_gaps': []} for tf in ('1h', '4h')}
        if name == 'missing_hourly_history':
            hourly = hourly.iloc[:0]
        elif name == 'hourly_successor_missing':
            hourly = hourly.iloc[:-1]
        elif name == 'gap_after_completed_period':
            coverage['1h']['unresolved_gaps'] = [{'after':'2026-01-05T13:00Z','before':'2026-01-05T15:00Z','status':'incomplete'}]
        elif name == 'hourly_price_revision':
            hourly.iloc[1, 1] += 0.01
        evidence = historical_period_evidence(native, hourly, '4h', cutoff, coverage, now)
        target = native.iloc[:1].copy()
        target.attrs['completion_context'] = {'timeframe':'4h', 'raw_opens':list(native.index),
            'calendar':{'status':'ready','effective_from':'2026-10-01T00:00Z'}, 'historical_periods':evidence}
        detail = completion_details(target, pd.Timedelta(hours=4), cutoff, pd.Timedelta(minutes=5)).iloc[0].to_dict()
        cases.append({'case':name, 'known_native_end':cutoff.isoformat(), 'successor':successor.isoformat(), **detail})
    report = {'validation':'Synthetic known four-hour periods, not observed market incidents', 'cases':cases}
    assert all(r['is_bar_complete'] for r in cases)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
