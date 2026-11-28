"""Validate historical completion through the existing HTTP MCP; never restart it."""
import argparse
import asyncio
import json
from pathlib import Path
import time

import pandas as pd
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    original = json.loads(Path('tests/fixtures/context_completion_20261017.json').read_text())['cases']
    blind = json.loads(Path('tests/fixtures/completion_blind_spots_20261017.json').read_text())['cases']
    cases = []
    for c in original:
        cases.append((c, c['week'] + 'T00:00Z', True, 'original'))
    for asset in ('RUS:MX1!', 'RUS:SI1!', 'RUS:SBER', 'TVC:VIX'):
        c = next(c for c in blind if c['asset'] == asset and c['timeframe'] == '4h')
        cases.append((c, c['cutoff'], True, 'intraday'))
    for asset in ('RUS:SBER', 'TVC:VIX'):
        c = next(c for c in blind if c['asset'] == asset and c['timeframe'] == '1W' and c['expected_complete'])
        cases.append((c, c['cutoff'], True, 'four_hour_fallback'))
    c = next(c for c in blind if not c['expected_complete'])
    cases.append((c, c['cutoff'], False, 'unverified'))
    for tf in ('4h', '1D', '1W'):
        c = next(c for c in original if c['timeframe'] == tf)
        cases.append((c, (pd.Timestamp(c['expected_boundary']) - pd.Timedelta(seconds=1)).isoformat(), False, 'before_close'))
    report = {'checked_at': pd.Timestamp.now(tz='UTC').isoformat(), 'url': 'http://127.0.0.1:8010/mcp', 'calls': []}
    def save():
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    async with streamablehttp_client(report['url'], timeout=60, sse_read_timeout=60) as (read, write, _):
        async with ClientSession(read, write) as client:
            await client.initialize()
            for c, cutoff, expected, category in cases:
                arguments = {'asset':c['asset'], 'timeframe':c['timeframe'], 'timestamp':cutoff, 'count':10, 'rollover':False}
                start = time.perf_counter()
                response = await client.call_tool('asset_bars', arguments)
                payload = response.structuredContent or json.loads(next(x.text for x in response.content if x.type == 'text'))
                raw = pd.Timestamp(c['native'][0][0])
                bar = next((b for b in payload.get('bars', []) if pd.Timestamp(b.get('source_timestamp', b['t'])) == raw), {})
                same = [bar.get(k) for k in ('o','h','l','c','v')] == c['native'][0][1:]
                passed = not response.isError and bar.get('is_bar_complete') is expected and same
                item = {'arguments':arguments, 'category':category, 'expected_complete':expected,
                        'elapsed_ms':round((time.perf_counter()-start)*1000, 2), 'same_ohlcv':same,
                        'passed':passed, 'bar':bar, 'response':payload}
                report['calls'].append(item)
                save()
                print(c['asset'], c['timeframe'], cutoff, category, 'PASS' if passed else 'FAIL', bar.get('completion_reason'), flush=True)
    report['passed'] = all(c['passed'] for c in report['calls'])
    save()
    print('RESULT', len(report['calls']), report['passed'], flush=True)


if __name__ == '__main__':
    asyncio.run(main())
