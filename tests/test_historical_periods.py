import copy
import json
from pathlib import Path

import pandas as pd
import pytest

from tv_history.historical_periods import historical_period_evidence
from tv_history.finality import completion_details
from tv_history.bars import AssetBarsService
from tv_history.sync import HistorySynchronizer
from test_analysis import settings

CASES = json.loads((Path(__file__).parent / 'fixtures/context_completion_20261017.json').read_text())['cases']
NOW = pd.Timestamp('2026-10-17T23:00Z')
COLS = ['open', 'high', 'low', 'close', 'volume']


def frame(rows):
    return pd.DataFrame([r[1:] for r in rows], columns=COLS,
                        index=pd.DatetimeIndex(pd.to_datetime([r[0] for r in rows], utc=True)))


def evaluate(native, hours, tf, cutoff, coverage, label=None):
    evidence = historical_period_evidence(native, hours, tf, cutoff, coverage, NOW)
    target = native.iloc[:1].copy()
    target['source_timestamp'] = native.index[:1].astype(str)
    if label:
        target.index = pd.DatetimeIndex([label])
    target.attrs = {'completion_context': {'raw_opens': list(native.index), 'timeframe': tf,
                                          'historical_periods': evidence}}
    return completion_details(target, pd.Timedelta({'1h':'1h','4h':'4h','1D':'1D','1W':'7D'}[tf]),
                              cutoff, pd.Timedelta(minutes=5)).iloc[0]


@pytest.mark.parametrize('case', CASES, ids=[f"{c['asset']}-{c['week']}-{c['timeframe']}" for c in CASES])
def test_all_27_audited_bars_and_pre_close_cutoffs(case):
    native, hours = frame(case['native']), frame(case['hourly'])
    before_prices = native.copy(deep=True)
    close = pd.Timestamp(case['expected_boundary'])
    cutoff = pd.Timestamp(case['week'], tz='UTC')
    detail = evaluate(native, hours, case['timeframe'], cutoff, case['coverage'], case['display_timestamp'])
    assert detail.is_bar_complete
    assert detail.completion_reason == 'historical_period_close_successor_confirmed'
    assert pd.Timestamp(detail.completion_boundary) == close
    assert pd.Timestamp(detail.completion_evidence['successor']) == native.index[1]
    assert detail.completion_evidence['coverage'] in {'uncertain', 'no_known_gaps'}
    assert not evaluate(native, hours, case['timeframe'], close - pd.Timedelta(seconds=1), case['coverage']).is_bar_complete
    assert evaluate(native, hours, case['timeframe'], close, case['coverage']).is_bar_complete
    pd.testing.assert_frame_equal(native, before_prices)


@pytest.mark.parametrize('fault', ['no_successor', 'unobserved_successor', 'no_hourly_successor',
                                  'missing_coverage', 'confirmed_gap', 'price_mismatch', 'missing_hour'])
def test_insufficient_or_conflicting_evidence_stays_incomplete(fault):
    case = CASES[2]  # first actual 4h bar
    native, hours, coverage = frame(case['native']), frame(case['hourly']), copy.deepcopy(case['coverage'])
    if fault == 'no_successor':
        native = native.iloc[:1]
    elif fault == 'unobserved_successor':
        native.index = pd.DatetimeIndex([native.index[0], NOW + pd.Timedelta(days=1)])
    elif fault == 'no_hourly_successor':
        hours = hours.loc[hours.index < native.index[1]]
    elif fault == 'missing_coverage':
        coverage = {}
    elif fault == 'confirmed_gap':
        coverage['1h']['unresolved_gaps'] = [{'after': native.index[0].isoformat(), 'before': native.index[1].isoformat(), 'status': 'incomplete'}]
    elif fault == 'price_mismatch':
        native.iloc[0, 1] += 100
    else:
        hours = hours.drop(hours.index[1])
    result = evaluate(native, hours, '4h', pd.Timestamp(case['week'], tz='UTC'), coverage)
    if fault in {'no_successor', 'unobserved_successor'}:
        assert not result.is_bar_complete
    else:
        # Lower-timeframe problems cannot undo a native period's elapsed full
        # duration. They still cannot authorize completion before that bound.
        assert result.is_bar_complete
        assert result.completion_reason == 'historical_intraday_elapsed_successor_confirmed'
    assert not evaluate(native, hours, '4h', native.index[0] + pd.Timedelta(hours=4) - pd.Timedelta(seconds=1), coverage).is_bar_complete


@pytest.mark.parametrize('zone,start,next_open', [
    ('America/New_York', '2026-03-07T18:00', '2026-03-08T18:00'),
    ('Europe/London', '2025-10-25T18:00', '2025-10-26T18:00'),
])
def test_daily_dst_periods_use_physical_evidence(zone, start, next_open):
    opened = pd.Timestamp(start).tz_localize(zone).tz_convert('UTC')
    successor = pd.Timestamp(next_open).tz_localize(zone).tz_convert('UTC')
    hours = pd.DataFrame(100., index=pd.date_range(opened, successor, freq='h'), columns=COLS)
    native = hours.loc[[opened, successor]]
    coverage = {tf: {'unresolved_gaps': []} for tf in ('1h', '1D')}
    # Successor outside the cutoff must not complete the unfinished DST day.
    assert not evaluate(native, hours, '1D', successor - pd.Timedelta(seconds=1), coverage).is_bar_complete
    evidence = historical_period_evidence(native, hours, '1D', successor - pd.Timedelta(seconds=1), coverage, NOW)
    assert pd.Timestamp(evidence[opened.isoformat()]['boundary']) == successor


def test_service_full_cache_evidence_and_counts(tmp_path):
    case = CASES[-1]  # shortened 4h bar, UTC+3 cache identity
    native, hours = frame(case['native']), frame(case['hourly'])
    native.index = native.index.tz_convert('Europe/Moscow')
    cfg = settings(tmp_path)
    sync = object.__new__(HistorySynchronizer)
    sync.settings, sync.calendars = cfg, {}
    sync.coverage = {case['asset']: case['coverage']}
    sync._read_prices = lambda asset, tf: hours

    class Cached:
        def ensure_available(self, asset, tf, cutoff, **kwargs):
            return sync._served_view(asset, tf, native, cutoff), {}

    service = AssetBarsService(cfg, Cached())
    for count in (1, 10, 200):
        response = service.get_bars(case['asset'], '4h', case['week'] + 'T00:00Z', count=count)
        assert 'error' not in response
        assert len(response['bars']) == 1
        bar = response['bars'][0]
        assert bar['is_bar_complete']
        assert bar['completion_evidence']['timeframe'] == '4h'
        assert [bar[k] for k in ('o','h','l','c','v')] == case['native'][0][1:]
        assert response['rollover']['enabled'] is False
