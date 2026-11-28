import json
import os

import pandas as pd
import pytest

from test_analysis import settings
from tv_history.storage import CsvStorage
from tv_history.historical_periods import historical_period_evidence


def write_prices(path, value=100):
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(value, columns=['open', 'high', 'low', 'close', 'volume'],
                 index=pd.date_range('2026-01-01', periods=2, freq='h', tz='UTC',
                                     name='timestamp_utc')).to_csv(path)


def test_cache_reuses_parse_but_isolates_prices_and_refreshes_metadata(tmp_path, monkeypatch):
    store = CsvStorage(settings(tmp_path))
    path = store.path_for('RUS:SI1!', '1h')
    write_prices(path)
    calls = []
    original = pd.read_csv
    monkeypatch.setattr(pd, 'read_csv', lambda *a, **k: (calls.append(a[0]), original(*a, **k))[1])
    first = store.read('RUS:SI1!')
    first.iloc[0, 0] = -1
    first.attrs['completion_context'] = {'bad': True}
    (path.parent / 'coverage.json').write_text(json.dumps({'receipt_evidence': {'1h': {'new': {'ohlcv': [1]}}}}))
    second = store.read('RUS:SI1!')
    assert second.iloc[0, 0] == 100
    assert 'completion_context' not in second.attrs
    assert second.attrs['receipts']['new']['ohlcv'] == [1]
    second.attrs['receipts']['new']['ohlcv'][0] = 2
    assert store.read('RUS:SI1!').attrs['receipts']['new']['ohlcv'] == [1]
    assert len(calls) == 1


@pytest.mark.parametrize('change', ['rewrite', 'replace', 'delete_recreate'])
def test_file_changes_invalidate_cache(tmp_path, change):
    store = CsvStorage(settings(tmp_path))
    path = store.path_for('RUS:SI1!')
    write_prices(path)
    store.read('RUS:SI1!')
    old = path.stat()
    if change == 'delete_recreate':
        path.unlink()
        assert store.read('RUS:SI1!').empty
    if change == 'replace':
        replacement = path.with_suffix('.new')
        write_prices(replacement, 200)
        os.utime(replacement, ns=(old.st_atime_ns, old.st_mtime_ns))
        os.replace(replacement, path)
    else:
        write_prices(path, 200)
        os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns + 1_000_000))
    assert store.read('RUS:SI1!').iloc[0, 0] == 200


def test_price_cache_is_bounded(tmp_path):
    store = CsvStorage(settings(tmp_path))
    for i in range(18):
        asset = f'RUS:TEST{i}'
        write_prices(store.path_for(asset))
        store.read(asset)
    assert len(store._price_cache) == 16
    assert store.path_for('RUS:TEST0') not in store._price_cache


@pytest.mark.parametrize('hourly_success', [True, False])
def test_fallback_loader_is_lazy_and_hourly_runs_once(monkeypatch, hourly_success):
    calls = []
    loads = []
    def probe(*args):
        calls.append(args[-1])
        return {'ok': True} if hourly_success or args[-1] == '4h' else {}
    monkeypatch.setattr('tv_history.historical_periods._period_evidence', probe)
    def loader():
        loads.append(True)
        return pd.DataFrame()
    assert historical_period_evidence(None, None, '1W', None, None, None, four_hour=loader)
    assert calls == (['1h'] if hourly_success else ['1h', '4h'])
    assert len(loads) == (0 if hourly_success else 1)
