"""Recheck saved risk cases against read-only caches; optionally freeze fixtures."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import pandas as pd
from tv_history.config import load_settings
from tv_history.storage import CsvStorage
from tv_history.historical_periods import historical_period_evidence
from tv_history.finality import completion_details


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--fixtures', type=Path)
    args = parser.parse_args()
    original = json.loads(Path('data/investigations/remaining_completion_risks_20261017.json').read_text())
    cfg = load_settings()
    store = CsvStorage(cfg)
    now = pd.Timestamp.now(tz='UTC')
    assets = {r['asset'] for r in original['cases']}
    files = [p for asset in assets for p in store.path_for(asset).parent.iterdir() if p.is_file()]
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    frames = {(asset,tf): store.read(asset,tf) for asset in assets for tf in ('1h','4h','1D','1W')}
    for f in frames.values():
        f.attrs = {}
    coverage = {a:store.read_coverage(a) for a in assets}
    results, fixtures = [], []
    def packed(f):
        return [[t.isoformat(), *map(float,row)] for t,row in zip(f.index, f[['open','high','low','close','volume']].values)]
    for old in original['cases']:
        asset, tf, raw, cutoff = old['asset'], old['timeframe'], pd.Timestamp(old['raw']), pd.Timestamp(old['cutoff'])
        source = frames[asset,tf]
        pos = source.index.get_loc(raw)
        native = source.iloc[pos:pos+2]
        following = native.index[-1]
        hours = frames[asset,'1h']
        four = frames[asset,'4h']
        periods = historical_period_evidence(native,hours,tf,cutoff,coverage[asset],now,four_hour=four)
        target = native.iloc[:1].copy()
        target.attrs['completion_context'] = {'timeframe':tf,'raw_opens':list(native.index),'historical_periods':periods}
        detail = completion_details(target,pd.Timedelta({'4h':'4h','1D':'1D','1W':'7D'}[tf]),cutoff,pd.Timedelta(minutes=5)).iloc[0].to_dict()
        results.append({**old, 'after':detail})
        relevant = {key:{'unresolved_gaps':[g for g in state.get('unresolved_gaps',[])
                       if pd.Timestamp(g['after']) < following and pd.Timestamp(g.get('before',now)) > raw]}
                    for key,state in coverage[asset].items() if key in {'1h','4h',tf} and 'unresolved_gaps' in state}
        fixtures.append({**old,'native':packed(native),
                         'hourly':packed(hours.loc[(hours.index>=raw)&(hours.index<=following+pd.Timedelta(hours=4))]),
                         'four_hour':packed(four.loc[(four.index>=raw)&(four.index<=following+pd.Timedelta(hours=4))]),
                         'coverage':relevant, 'expected_complete':bool(detail['is_bar_complete'])})
    report = {'validation':'Read-only existing-cache recheck; no live MCP calls or restarts',
              'counts':dict(Counter((r['timeframe'] + (' complete' if r['after']['is_bar_complete'] else ' unresolved')) for r in results)),
              'runtime_files_unchanged':all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in hashes.items()),
              'results':results}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    if args.fixtures:
        args.fixtures.parent.mkdir(parents=True,exist_ok=True)
        args.fixtures.write_text(json.dumps({'audit':'remaining_completion_risks_20261017.json', 'cases':fixtures},separators=(',',':')),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='results'},indent=2))
    assert report['runtime_files_unchanged']
    assert all(r['after']['is_bar_complete'] for r in results if r['nominal_intraday_end_proves_ended'])


if __name__ == '__main__':
    main()
