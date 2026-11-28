"""Read-only cache/audit reproduction; optionally save portable regressions."""
import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from tv_history.config import load_settings
from tv_history.storage import CsvStorage
from tv_history.historical_periods import historical_period_evidence
from tv_history.finality import completion_details
from tv_history.sync import HistorySynchronizer
from tv_history.bars import AssetBarsService
from tv_history.metadata import expand_calendar


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--audit', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--fixtures', type=Path)
    args = parser.parse_args()
    cfg = load_settings()
    storage = CsvStorage(cfg)
    verified = json.loads((args.audit / 'verification.json').read_text(encoding='utf-8'))
    now = pd.Timestamp.now(tz='UTC')
    results, cases = [], []
    assets = sorted({e['asset'] for e in verified['results']})
    paths = [p for asset in assets for p in storage.path_for(asset).parent.iterdir() if p.is_file()]
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    sync = object.__new__(HistorySynchronizer)
    sync.settings = cfg
    sync.calendars = {asset: expand_calendar(json.loads((storage.path_for(asset).parent / 'calendar.json').read_text())) for asset in assets}
    sync.coverage = {asset: storage.read_coverage(asset) for asset in assets}
    frames = {(asset, tf): storage.read(asset, tf) for asset in assets for tf in ('1h', '4h', '1D', '1W')}
    sync._read_prices = lambda asset, tf: frames[(asset, tf)]
    class Cached:
        def ensure_available(self, asset, tf, requested, **kwargs):
            return sync._served_view(asset, tf, frames[(asset, tf)], requested), {}
    service = AssetBarsService(cfg, Cached())
    columns = ['open', 'high', 'low', 'close', 'volume']
    for episode in verified['results']:
        asset, week = episode['asset'], episode['week']
        hourly = storage.read(asset, '1h')
        coverage = storage.read_coverage(asset)
        cutoff = pd.Timestamp(week, tz='UTC')
        for item in episode['verified_bars']:
            tf = item['timeframe']
            evidence_path = args.audit / (episode['episode'] + '_' + tf + '.json')
            evidence = json.loads(evidence_path.read_text(encoding='utf-8'))
            payload = evidence['result']['structuredContent']
            bar = next(b for b in payload['bars'] if pd.Timestamp(b['t']) == pd.Timestamp(item['t']))
            raw = pd.Timestamp(bar.get('source_timestamp', bar['t']))
            source = storage.read(asset, tf)
            pos = source.index.get_loc(raw)
            native = source.iloc[pos:pos+2]
            periods = historical_period_evidence(native, hourly, tf, cutoff, coverage, now)
            target = native.iloc[:1].copy()
            target.attrs = {'completion_context': {'timeframe': tf, 'raw_opens': list(native.index),
                            'historical_periods': periods}}
            detail = completion_details(target, pd.Timedelta({'1D':'1D', '1W':'7D', '4h':'4h'}[tf]), cutoff, pd.Timedelta(minutes=5)).iloc[0].to_dict()
            identical = all(float(native.iloc[0][k]) == float(bar[b]) for k,b in zip(columns, ['o','h','l','c','v']))
            result = {'asset': asset, 'week': week, 'timeframe': tf, 'raw': raw.isoformat(),
                      'same_audit_ohlcv': identical, **detail}
            response = service.get_bars(asset, tf, cutoff.isoformat(), count=10)
            returned = next((b for b in response.get('bars', []) if pd.Timestamp(b.get('source_timestamp', b['t'])) == raw), {})
            result['service_bar'] = returned
            result['service_passed'] = (returned.get('is_bar_complete') is True and
                all(returned.get(k) == bar[k] for k in ('o','h','l','c','v')))
            results.append(result)
            print(asset, week, tf, detail['is_bar_complete'], flush=True)
            next_open = native.index[-1]
            hours = hourly.loc[(hourly.index >= raw) & (hourly.index <= next_open + pd.Timedelta(hours=1))]
            relevant = {key: {'unresolved_gaps': [g for g in coverage.get(key, {}).get('unresolved_gaps', [])
                        if pd.Timestamp(g['after']) < next_open and pd.Timestamp(g.get('before', now)) > raw]}
                        for key in {'1h', tf}}
            cases.append({'asset': asset, 'week': week, 'timeframe': tf, 'display_timestamp': bar['t'],
                          'audit_file': evidence_path.name, 'audit_sha256': hashlib.sha256(evidence_path.read_bytes()).hexdigest(),
                          'audit_observed_end': evidence['observed_end'],
                          'expected_boundary': episode['previous_session_close'],
                          'native': [[t.isoformat(), *[float(row[k]) for k in columns]] for t,row in native.iterrows()],
                          'hourly': [[t.isoformat(), *[float(row[k]) for k in columns]] for t,row in hours.iterrows()],
                          'coverage': relevant})
    report = {'validation': 'Existing-cache read-only evaluator checks; no live calls or restart',
              'observed_at': now.isoformat(), 'results': results,
              'runtime_files_unchanged': all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == h for p,h in hashes.items()),
              'passed': all(r['is_bar_complete'] and r['same_audit_ohlcv'] and r['service_passed'] for r in results)}
    report['passed'] = report['passed'] and report['runtime_files_unchanged']
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    if args.fixtures:
        args.fixtures.parent.mkdir(parents=True, exist_ok=True)
        args.fixtures.write_text(json.dumps({'source_report': str(args.audit / 'REPORT.md'), 'cases': cases}, separators=(',', ':')), encoding='utf-8')
    print('Passed:', report['passed'])
    if not report['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
