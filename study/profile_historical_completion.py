"""Measure local historical-tail evidence overhead without starting services."""
import argparse
import json
import statistics
import time
from pathlib import Path

import pandas as pd

from tv_history.config import load_settings
from tv_history.storage import CsvStorage
from tv_history.historical_periods import historical_period_evidence


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    store = CsvStorage(load_settings())
    cases = json.loads(Path('data/investigations/remaining_completion_risks_20261017.json').read_text())['cases']
    results = []
    for asset, tf in [('RUS:MX1!', '4h'), ('RUS:SBER', '1D'), ('RUS:SBER', '1W'), ('TVC:VIX', '1W')]:
        case = next(c for c in cases if c['asset'] == asset and c['timeframe'] == tf)
        source = store.read(asset, tf)
        source.attrs = {}
        coverage = store.read_coverage(asset)
        cutoff = pd.Timestamp(case['cutoff'])
        samples = []
        for _ in range(6):
            start = time.perf_counter()
            hourly = store.read(asset, '1h')
            hourly.attrs = {}
            read_end = time.perf_counter()
            fallback = False
            def load_four():
                nonlocal fallback
                fallback = True
                four = store.read(asset, '4h')
                four.attrs = {}
                return four
            evidence = historical_period_evidence(source, hourly, tf, cutoff, coverage, pd.Timestamp.now(tz='UTC'), four_hour=load_four)
            end = time.perf_counter()
            samples.append({'hourly_read_ms': (read_end-start)*1000,
                            'reconstruction_including_fallback_ms': (end-read_end)*1000,
                            'total_ms': (end-start)*1000})
        results.append({'asset':asset, 'timeframe':tf, 'cutoff':str(cutoff),
                        'native_rows':len(source), 'hourly_rows':len(hourly), 'fallback':fallback,
                        'median_warm_ms':{key:round(statistics.median(s[key] for s in samples[1:]),3) for key in samples[0]}})
    report = {'scope':'Local evidence preparation only; warm filesystem, five measured repetitions after one warmup. Excludes normalization, finality evaluation, transport and provider refresh. No live MCP calls or service restart.', 'results':results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
