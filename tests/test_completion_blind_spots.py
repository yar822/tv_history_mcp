import json
from pathlib import Path

import pandas as pd
import pytest

from tv_history.finality import completion_details
from tv_history.historical_periods import historical_period_evidence
from test_historical_periods import frame, NOW, COLS
from test_historical_periods import settings, HistorySynchronizer, AssetBarsService

CASES = json.loads((Path(__file__).parent / 'fixtures/completion_blind_spots_20261017.json').read_text())['cases']


def test_service_exposes_four_hour_fallback_provenance(tmp_path):
    case = next(c for c in CASES if c['asset'] == 'TVC:VIX' and c['timeframe'] == '1W')
    native = frame(case['native'])
    support = {'1h': frame(case['hourly']), '4h': frame(case['four_hour'])}
    cfg = settings(tmp_path)
    sync = object.__new__(HistorySynchronizer)
    sync.settings, sync.calendars = cfg, {}
    sync.coverage = {case['asset']: case['coverage']}
    sync._read_prices = lambda asset, tf: support[tf]

    class Cached:
        def ensure_available(self, asset, tf, cutoff, **kwargs):
            return sync._served_view(asset, tf, native, cutoff), {}

    response = AssetBarsService(cfg, Cached()).get_bars(
        case['asset'], '1W', case['cutoff'], count=1)
    assert 'error' not in response
    bar = response['bars'][0]
    assert bar['is_bar_complete']
    assert bar['completion_evidence']['boundary_kind'] == 'four_hour_duration_upper_bound'
    assert [bar[k] for k in ('o', 'h', 'l', 'c', 'v')] == case['native'][0][1:]


@pytest.mark.parametrize('case', CASES, ids=[f"{c['asset']}-{c['timeframe']}-{c['raw']}" for c in CASES])
def test_audited_blind_spots(case, monkeypatch):
    monkeypatch.setattr('tv_history.finality.current_utc_time', lambda: NOW)
    source, hourly, four = frame(case['native']), frame(case['hourly']), frame(case['four_hour'])
    cutoff, tf = pd.Timestamp(case['cutoff']), case['timeframe']
    original = source.copy()
    evidence = historical_period_evidence(source, hourly, tf, cutoff, case['coverage'], NOW, four_hour=four)
    target = source.iloc[:1].copy()
    target.attrs['completion_context'] = {'timeframe': tf, 'raw_opens': list(source.index), 'historical_periods': evidence}
    duration = pd.Timedelta({'4h':'4h', '1D':'1D', '1W':'7D'}[tf])
    result = completion_details(target, duration, cutoff, pd.Timedelta(0)).iloc[0]
    expected = case['nominal_intraday_end_proves_ended'] or (
        tf == '1W' and (case['asset'], source.index[0].date().isoformat()) in {
            ('RUS:SBER', '2025-09-08'), ('TVC:VIX', '2025-04-28')})
    assert bool(result.is_bar_complete) is expected
    if expected:
        close = pd.Timestamp(result.completion_boundary)
        before = completion_details(target, duration, close - pd.Timedelta(seconds=1), pd.Timedelta(0)).iloc[0]
        assert not before.is_bar_complete
        if tf != '4h':
            assert result.completion_evidence['boundary_kind'] == 'four_hour_duration_upper_bound'
    else:
        assert result.completion_reason == 'historical_boundary_unverified'
    pd.testing.assert_frame_equal(source, original)


def test_shortened_bar_ignores_gap_after_its_maximum_extent():
    raw = pd.Timestamp('2026-01-05T08:00Z')
    successor = raw + pd.Timedelta(hours=8)
    source = pd.DataFrame(100., index=pd.DatetimeIndex([raw, successor]), columns=COLS)
    hourly = pd.DataFrame(100., index=pd.DatetimeIndex([raw, raw + pd.Timedelta(hours=1), successor]), columns=COLS)
    cutoff = raw + pd.Timedelta(hours=2)
    coverage = {tf:{'unresolved_gaps':[]} for tf in ('1h','4h')}
    coverage['1h']['unresolved_gaps'] = [{'after':(raw+pd.Timedelta(hours=5)).isoformat(),
                                       'before':successor.isoformat(),'status':'incomplete'}]
    evidence = historical_period_evidence(source, hourly, '4h', cutoff, coverage, NOW)
    assert pd.Timestamp(evidence[raw.isoformat()]['boundary']) == cutoff
    # A proven missing tail inside the possible 4h extent still blocks early completion.
    coverage['1h']['unresolved_gaps'][0]['after'] = (raw+pd.Timedelta(hours=2)).isoformat()
    assert not historical_period_evidence(source, hourly, '4h', cutoff, coverage, NOW)


@pytest.mark.parametrize('tf,hours', [('1h',1),('4h',4)])
def test_nominal_path_needs_observed_native_successor_and_elapsed_duration(tf,hours,monkeypatch):
    raw = pd.Timestamp('2026-01-05T08:00Z')
    close = raw+pd.Timedelta(hours=hours)
    target = pd.DataFrame(100., index=pd.DatetimeIndex([raw]), columns=COLS)
    monkeypatch.setattr('tv_history.finality.current_utc_time', lambda: NOW)
    for following, complete in [(None,False),(NOW+pd.Timedelta(hours=1),False),(close+pd.Timedelta(days=1),True)]:
        target.attrs['completion_context'] = {'timeframe':tf,'raw_opens':[raw]+([following] if following else [])}
        for cutoff in [close-pd.Timedelta(seconds=1),close]:
            result = completion_details(target,pd.Timedelta(hours=hours),cutoff,pd.Timedelta(0)).iloc[0]
            assert bool(result.is_bar_complete) is (complete and cutoff==close)
