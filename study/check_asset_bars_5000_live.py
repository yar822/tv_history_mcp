"""Check the running HTTP MCP count contract; run from root with --output."""
import argparse
import asyncio
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--url', default='http://127.0.0.1:8010/mcp')
    args = parser.parse_args()
    report = {'checked_at': datetime.now(timezone.utc).isoformat(), 'url': args.url, 'checks': []}

    def save():
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')

    async with streamablehttp_client(args.url, timeout=60, sse_read_timeout=60) as (read, write, _):
        async with ClientSession(read, write) as client:
            await client.initialize()
            tool = next(t for t in (await client.list_tools()).tools if t.name == 'asset_bars')
            report['checks'].append({'name': 'advertised_limit', 'passed': '1-5000' in tool.description})
            for tf in ('1h', '4h', '1D', '1W'):
                large = None
                for count in (5000, 1001, 1, 5001):
                    arguments = {'asset': 'BITSTAMP:BTCUSD', 'timeframe': tf,
                                 'timestamp': report['checked_at'], 'count': count}
                    response = await client.call_tool('asset_bars', arguments)
                    texts = [json.loads(c.text, parse_constant=lambda v: (_ for _ in ()).throw(ValueError(v)))
                             for c in response.content if c.type == 'text']
                    payload = response.structuredContent or texts[0]
                    bars = payload.get('bars', [])
                    times = [b['t'] for b in bars]
                    expected = min(count, len(large)) if large is not None else count
                    size_ok = (0 < len(bars) <= count) if tf == '1W' and count == 5000 else len(bars) == expected
                    passed = (response.isError and payload.get('error', {}).get('code') == 'INVALID_PARAMETER') if count == 5001 else (
                        not response.isError and size_ok and payload['bars_returned'] == len(bars)
                        and times == sorted(set(times)) and all(datetime.fromisoformat(t.replace('Z', '+00:00')) <= datetime.fromisoformat(report['checked_at']) for t in times))
                    if count == 5000:
                        large = bars
                    elif count < 5000 and large:
                        passed = passed and bars == large[-count:]
                    item = {'arguments': arguments, 'passed': bool(passed), 'is_error': bool(response.isError),
                            'bars_returned': payload.get('bars_returned'), 'size_ok': size_ok,
                            'ordered_unique': times == sorted(set(times)), 'first': times[0] if times else None,
                            'ordered': times == sorted(times),
                            'duplicate_timestamps': {t: n for t, n in Counter(times).items() if n > 1},
                            'last': times[-1] if times else None, 'error': payload.get('error')}
                    report['checks'].append(item)
                    save()
                    print(tf, count, 'PASS' if passed else 'FAIL', payload.get('bars_returned'), flush=True)
    report['passed'] = all(c['passed'] for c in report['checks'])
    save()
    print('RESULT', report['passed'], flush=True)
    if not report['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    asyncio.run(main())
