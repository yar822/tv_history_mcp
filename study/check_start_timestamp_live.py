"""Validate start_timestamp against running MCP; run from root with --output."""
import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default='http://127.0.0.1:8010/mcp')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = {'checked_at': datetime.now(timezone.utc).isoformat(),
              'url': args.url, 'checks': [], 'passed': False}

    def save():
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')

    def check(name, passed, **evidence):
        report['checks'].append({'name': name, 'passed': bool(passed), **evidence})
        save()
        print(name, 'PASS' if passed else 'FAIL', flush=True)

    def instant(value):
        return datetime.fromisoformat(value.replace('Z', '+00:00'))

    try:
        async with streamablehttp_client(args.url, timeout=60, sse_read_timeout=60) as (read, write, _):
            async with ClientSession(read, write) as client:
                await client.initialize()
                tool = next(t for t in (await client.list_tools()).tools if t.name == 'asset_bars')
                check('optional_schema', 'start_timestamp' in tool.inputSchema['properties']
                      and 'start_timestamp' not in tool.inputSchema.get('required', []),
                      parameter=tool.inputSchema['properties'].get('start_timestamp'))

                async def call(name, arguments, expected=None, error=False):
                    response = await client.call_tool('asset_bars', arguments)
                    def reject(value):
                        raise ValueError(f'Invalid JSON constant: {value}')
                    payload = json.loads(next(c.text for c in response.content if c.type == 'text'),
                                         parse_constant=reject)
                    passed = payload == response.structuredContent and bool(response.isError) == error
                    if error:
                        passed = passed and payload.get('error', {}).get('code') == 'INVALID_PARAMETER'
                    else:
                        bars = payload.get('bars', [])
                        passed = passed and payload.get('bars_returned') == len(bars)
                        if expected is not None:
                            passed = passed and bars == expected
                        if arguments.get('start_timestamp'):
                            passed = passed and all(instant(b['t']) >= instant(arguments['start_timestamp']) for b in bars)
                    check(name, passed, arguments=arguments, response=payload)
                    if not passed:
                        raise AssertionError(name)
                    return payload

                for tf in ('1h', '4h', '1D', '1W'):
                    base = {'asset': 'BITSTAMP:BTCUSD', 'timeframe': tf,
                            'timestamp': report['checked_at'], 'count': 12}
                    baseline = (await call(tf + '_baseline', base))['bars']
                    assert len(baseline) == 12
                    start = baseline[6]['t']
                    await call(tf + '_inclusive', {**base, 'start_timestamp': start}, baseline[6:])
                    offset = instant(start).astimezone(timezone(timedelta(hours=3))).isoformat()
                    await call(tf + '_offset', {**base, 'start_timestamp': offset}, baseline[6:])
                    between = (instant(start) + timedelta(seconds=1)).isoformat()
                    await call(tf + '_between_opens', {**base, 'start_timestamp': between}, baseline[7:])
                    await call(tf + '_early_start_keeps_count',
                               {**base, 'start_timestamp': '2000-01-01T00:00:00Z'}, baseline)
                    # Place both bounds after the final returned opening, without crossing another open.
                    empty_cutoff = (instant(baseline[-1]['t']) + timedelta(seconds=1)).isoformat()
                    await call(tf + '_empty', {**base, 'timestamp': empty_cutoff,
                                              'start_timestamp': empty_cutoff}, [])

                base = {'asset': 'BITSTAMP:BTCUSD', 'timeframe': '1h',
                        'timestamp': report['checked_at'], 'sessions': 2, 'count': 1}
                session_bars = (await call('sessions_baseline', base))['bars']
                start = session_bars[len(session_bars) // 2]['t']
                await call('sessions_filtered', {**base, 'start_timestamp': start},
                           [b for b in session_bars if instant(b['t']) >= instant(start)])
                for name, value in [('malformed', 'bad-date'), ('empty_string', ''), ('nat', 'NaT'),
                                    ('after_cutoff', (instant(report['checked_at']) + timedelta(days=1)).isoformat())]:
                    await call(name, {**base, 'start_timestamp': value}, error=True)
        report['passed'] = all(c['passed'] for c in report['checks'])
    except Exception as exc:
        report['exception'] = repr(exc)
        raise
    finally:
        save()
    print('RESULT', report['passed'], flush=True)
    if not report['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    asyncio.run(main())
