import pytest
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from universal_watchdog.core import book_metrics, classify_candle, risk_state, simulate_sell, relative_performance, detect_cvd_divergence, combine_risk_score
from universal_watchdog.store import Store


def test_book_depth_and_spread():
    m=book_metrics([[99,10],[98,20]],[[101,10],[102,20]])
    assert m.spread_pct == pytest.approx(2)
    assert m.bid_depth['1'] == pytest.approx(990)


def test_sell_walks_book_and_keeps_unfilled():
    x=simulate_sell([[10,2],[9,1]],4,0.1)
    assert x['sold']==3
    assert x['unfilled']==1
    assert x['gross']==29
    assert x['slippage_pct']==pytest.approx((10-29/3)/10*100)
    assert x['net']==pytest.approx(28.971)


@pytest.mark.parametrize(('count','ohlc','expected'),[
    (0,(1,1,1,1),'no_trade'),(1,(1,1,1,1),'one_trade'),
    (4,(1,1,1,1),'multiple_same_price'),(3,(1,2,1,2),'price_movement'),
    (None,(1,1,1,1),'missing')])
def test_candle_classification(count,ohlc,expected):
    assert classify_candle(count,*ohlc)==expected


def test_no_baseline_is_gray_and_not_zero_risk():
    assert risk_state({},None)[0]=='ŠEDÁ'


def test_synthetic_liquidity_decay_warns_before_price_change():
    baseline={'trades_15m':100,'bid_1pct':1000,'spread_pct':0.2}
    # Price is intentionally absent: this alert is driven by depth deterioration.
    state,hits=risk_state({'trades_15m':None,'bid_1pct':550,'spread_pct':0.2},baseline)
    assert state=='ŽLUTÁ'
    assert hits==['Nákupní hloubka klesla o více než 40 %']


def test_risk_thresholds_can_be_calibrated_in_config():
    state,hits=risk_state({'bid_1pct':800,'spread_pct':0.2,'trades_15m':None},
                          {'bid_1pct':1000,'spread_pct':0.2},
                          {'bid_depth_drop_percent':15})
    assert state=='ŽLUTÁ' and len(hits)==1


def test_synthetic_trade_and_volume_decline_are_detected_before_price_change():
    state,hits=risk_state(
        {'trades_15m':40,'quote_volume_15m':400,'bid_1pct':None,'spread_pct':None},
        {'trades_15m':100,'quote_volume_15m':1000},
        {'trades_drop_percent':50,'volume_drop_percent':50})
    assert state=='ORANŽOVÁ'
    assert len(hits)==2 and all('klesl' in hit for hit in hits)


def test_critical_single_signal_is_red_and_severe_thresholds_are_configurable():
    state,hits=risk_state({'trades_15m':10},
                          {'trades_15m':100},
                          {'trades_drop_percent':50,'critical_trades_drop_percent':80})
    assert state=='ČERVENÁ' and len(hits)==1 and hits[0].startswith('Kritický')


def test_sell_slippage_increase_is_a_configurable_risk_signal():
    state,hits=risk_state({'slippage_pct':1.2},{'slippage_pct':0.5},
                          {'slippage_multiplier':2,'critical_slippage_multiplier':4})
    assert state=='ŽLUTÁ' and len(hits)==1 and 'skluz' in hits[0].lower()


@pytest.mark.parametrize(('price','cvd','expected'),[(8,-20,'bearish'),(-8,20,'bullish'),(8,20,None),(-8,-20,None),(8,None,None)])
def test_price_cvd_divergence_requires_opposing_known_directions(price,cvd,expected):
    assert detect_cvd_divergence(price,cvd)==expected


def test_combined_risk_score_excludes_unknown_components_and_requires_two_domains():
    assert combine_risk_score({'activity':90,'liquidity':None})==(None,1)
    score,coverage=combine_risk_score({'activity':80,'liquidity':40,'onchain':None})
    assert score==60 and coverage==2
    score,coverage=combine_risk_score({'activity':-20,'liquidity':140})
    assert score==50 and coverage==2


def test_relative_performance_requires_matched_hourly_data_and_reports_staleness():
    start=1_700_000_000_000//3_600_000*3_600_000
    token=[]; btc=[]
    for i in range(2201):
        ts=start+i*3_600_000
        token.append({'ts':ts,'close':100+i*.2})
        btc.append({'ts':ts,'close':200+i*.1})
    result=relative_performance(token,btc,start+2200*3_600_000)
    assert result['periods']['24h']['relative_pp']>0
    assert result['periods']['90d'] is not None
    assert result['correlation_30d']>0.99
    stale=relative_performance(token,btc,start+2200*3_600_000+3*3_600_000)
    assert stale['stale'] is True and stale['correlation_30d'] is None


def test_missing_orderbook_side_rejected():
    with pytest.raises(ValueError): book_metrics([],[[1,1]])


def test_trade_metrics_deduplicates_and_only_computes_cvd_with_full_side_coverage():
    with TemporaryDirectory() as d:
        s=Store(Path(d)/'watch.sqlite3')
        rows=[{'id':'1','ts':1000,'price':2,'amount':5,'quote':10,'aggressor':'buy','count_kind':'aggregate'},
              {'id':'2','ts':3000,'price':1,'amount':4,'quote':4,'aggressor':'sell','count_kind':'aggregate'}]
        s.add_trades('MEXC',rows); s.add_trades('MEXC',rows)
        m=s.trade_metrics('MEXC',0)
        assert m['count']==2
        assert m['volume']==14
        assert m['cvd']==6
        assert m['median_gap']==2
        assert m['median_quote_size']==7
        assert m['empty_15m_pct']==0
        assert m['aggregate'] is True
        rows[1]['id']='3'; rows[1]['aggressor']=None
        s.add_trades('Gate.io',[rows[1]])
        assert s.trade_metrics('Gate.io',0)['cvd'] is None
        empty=s.trade_metrics('missing venue',0,900_000)
        assert empty['count']==0 and empty['empty_minute_pct']==100 and empty['empty_15m_pct']==100
        s.close()


def test_long_window_cvd_requires_continuous_complete_and_fresh_coverage():
    with TemporaryDirectory() as d:
        s=Store(Path(d)/'coverage.sqlite3')
        hour=3_600_000; now=(int(time.time()*1000)//hour)*hour
        since=now-30*24*hour
        rows=[]
        for i,ts in enumerate((since+hour, since+2*hour, now-hour)):
            rows.append({'id':str(i),'ts':ts,'price':2,'amount':5,'quote':10,
                         'aggressor':'buy' if i!=1 else 'sell'})
        s.add_trades('MEXC',rows,now-24*hour,now,60)
        # A first fetch provides only the requested 24h history, not 30 days.
        assert s.trade_window_metrics('MEXC',since,now,asof_ms=now) is None
        # Seed the persisted coverage state as a month of successful polling
        # would produce, then verify rollups, including dedupe, are queryable.
        with s.lock:
            s.db.execute("UPDATE trade_coverage SET coverage_start=?,last_success=?,complete=1 WHERE venue='MEXC'",(since,now))
            s.db.commit()
        result=s.trade_window_metrics('MEXC',since,now,asof_ms=now)
        assert result['cvd']==10 and result['bucket']=='hourly'
        # An incomplete fetch or an old successful observation must hide it.
        with s.lock:
            s.db.execute("UPDATE trade_coverage SET last_success=?,complete=0 WHERE venue='MEXC'",(now,))
            s.db.commit()
        assert s.trade_window_metrics('MEXC',since,now,asof_ms=now) is None
        with s.lock:
            s.db.execute("UPDATE trade_coverage SET last_success=?,complete=1 WHERE venue='MEXC'",(now-600_000,))
            s.db.commit()
        assert s.trade_window_metrics('MEXC',since,now,asof_ms=now) is None
        s.close()


def test_trade_hourly_rollup_deduplicates_and_saturated_feed_invalidates_coverage():
    with TemporaryDirectory() as d:
        s=Store(Path(d)/'rollup.sqlite3')
        hour=3_600_000; now=(int(time.time()*1000)//hour)*hour; since=now-8*hour
        rows=[{'id':'one','ts':since+hour,'price':2,'amount':5,'quote':10,'aggressor':'buy'}]
        s.add_trades('Bitget',rows,since,now,60)
        s.add_trades('Bitget',rows,since,now,60)
        # A saturated response is potentially truncated and invalidates claims.
        capped=[{'id':str(i),'ts':now-hour,'price':1,'amount':1,'quote':1,'aggressor':'sell'} for i in range(1000)]
        s.add_trades('Bitget',capped,since,now+60_000,60)
        assert s.trade_window_metrics('Bitget',since,now,asof_ms=now) is None
        with s.lock:
            roll=s.db.execute("SELECT trade_count,quote_volume FROM trade_hourly WHERE venue='Bitget' AND hour_ts=?",(since+hour,)).fetchone()
        assert roll['trade_count']==1 and roll['quote_volume']==10
        s.close()


def test_candle_activity_uses_trade_coverage_and_keeps_missing_minutes_unknown():
    with TemporaryDirectory() as d:
        s=Store(Path(d)/'candle-activity.sqlite3')
        minute=60_000; now=int(time.time()*1000); until=(now//minute)*minute; since=until-5*minute
        candle_rows=[]
        for offset,ohlc in ((0,(5,5,5,5)),(1,(5,5,5,5)),(2,(5,5,5,5)),(4,(5,6,5,6))):
            candle_rows.append({'ts':since+offset*minute,'open':ohlc[0],'high':ohlc[1],'low':ohlc[2],'close':ohlc[3],'base':0,'quote':0,'trades':None})
        s.candles('MEXC',candle_rows)
        rows=[{'id':'one','ts':since+minute+1000,'price':5,'amount':1,'quote':5,'aggressor':'buy'},
              {'id':'same-a','ts':since+2*minute+1000,'price':5,'amount':1,'quote':5,'aggressor':'buy'},
              {'id':'same-b','ts':since+2*minute+2000,'price':5,'amount':1,'quote':5,'aggressor':'buy'},
              {'id':'move-a','ts':since+4*minute+1000,'price':5,'amount':1,'quote':5,'aggressor':'buy'},
              {'id':'move-b','ts':since+4*minute+2000,'price':6,'amount':1,'quote':6,'aggressor':'buy'}]
        s.add_trades('MEXC',rows,since,until,60)
        assert s.update_candle_trade_counts('MEXC',since,until)>0
        m=s.candle_activity_metrics('MEXC',since,until,asof_ms=now)
        assert m['candles']==4 and m['no_trade']==1 and m['one_trade']==1
        assert m['multiple_same_price']==1 and m['price_movement']==1
        assert m['no_trade_pct']==25 and m['flat_price_pct']==pytest.approx(2/3*100)
        assert m['longest_no_trade_seconds']==60 and m['longest_no_price_move_seconds']==180
        # The absent minute is not synthesized into a candle or counted as a no-trade candle.
        assert s.db.execute("SELECT COUNT(*) FROM candles WHERE venue='MEXC'").fetchone()[0]==4
        s.candles('MEXC',[dict(candle_rows[0],close=5.1)])
        assert s.candle_activity_metrics('MEXC',since,until,asof_ms=now)['no_trade']==1
        s.close()


def test_sell_simulation_history_rolls_up_hourly_and_provides_baseline():
    with TemporaryDirectory() as d:
        s=Store(Path(d)/'slippage.sqlite3')
        hour=3_600_000; current=(int(time.time()*1000)//hour)*hour
        for i in range(6,0,-1):
            s.add_sell_simulation(current-i*hour,'MEXC',1000,{'slippage_pct':i/10,'net':100-i})
        base=s.sell_slippage_baseline('MEXC',current-7*24*hour,current,1000)
        assert base==pytest.approx(.35)
        s.add_sell_simulation(current,'MEXC',1000,{'slippage_pct':1.0,'net':90})
        s.add_sell_simulation(current+60_000,'MEXC',1000,{'slippage_pct':2.0,'net':80})
        history=s.sell_slippage_history('MEXC',current,1000)
        assert len(history)==1 and history[0]['sample_count']==2
        assert history[0]['avg_slippage']==pytest.approx(1.5)
        assert history[0]['min_slippage']==1 and history[0]['max_slippage']==2
        assert history[0]['last_net']==80
        assert s.sell_slippage_history('MEXC',current,2000)==[]
        out=Path(d)/'export'
        s.export(out)
        assert (out/'sell_slippage_hourly.csv').exists() and (out/'trade_hourly.csv').exists()
        s.close()


def test_alert_is_deduplicated_until_signal_clears():
    with TemporaryDirectory() as d:
        s=Store(Path(d)/'alerts.sqlite3')
        assert s.alert(1,'MEXC','ORANŽOVÁ','depth warning','depth') is True
        assert s.alert(2,'MEXC','ORANŽOVÁ','same warning, new reading','depth') is False
        s.clear_alerts('MEXC',[])
        assert s.alert(3,'MEXC','ORANŽOVÁ','depth warning again','depth') is True
        s.close()


def test_retention_prunes_only_configured_raw_time_series():
    with TemporaryDirectory() as d:
        s=Store(Path(d)/'retention.sqlite3')
        s.add_trades('MEXC',[
            {'id':'old','ts':1000,'price':1,'amount':1,'quote':1,'aggressor':'buy'},
            {'id':'fresh','ts':9*86_400_000+1000,'price':1,'amount':1,'quote':1,'aggressor':'buy'}])
        s.prune(10*86_400_000,{'trades':1})
        assert s.trade_metrics('MEXC',0,10*86_400_000)['count']==1
        s.close()


def test_seasonal_trade_baseline_uses_same_weekday_hour_and_counts_verified_silence():
    with TemporaryDirectory() as d:
        s=Store(Path(d)/'seasonal.sqlite3')
        hour_ms=3_600_000; current=(int(time.time()*1000)//hour_ms)*hour_ms-hour_ms
        since=current-35*86_400_000
        s.db.execute("INSERT INTO trade_coverage VALUES(?,?,?,1)",('MEXC',since,int(time.time()*1000)))
        for days,value in ((7,100),(21,300),(28,500)):
            hour=current-days*86_400_000
            s.db.execute("INSERT INTO trade_hourly VALUES(?,?,?,?,?,?,?,?)",('MEXC',hour,value,float(value),0,0,0,0))
        s.db.commit()
        # The absent 14-day bucket is verified zero because feed coverage is continuous.
        assert s.trade_seasonal_baseline('MEXC',current,'trade_count')==pytest.approx(200)
        assert s.trade_seasonal_baseline('MEXC',current,'quote_volume')==pytest.approx(200)
        s.close()


def test_daily_rollups_keep_compact_history_after_raw_retention():
    with TemporaryDirectory() as d:
        s=Store(Path(d)/'daily.sqlite3')
        observed_now=int(time.time()*1000); day=(observed_now//86_400_000)*86_400_000-86_400_000
        s.book(day+1000,'MEXC',book_metrics([[9,10]],[[11,20]]))
        s.book(day+1000,'Bitget',book_metrics([[9,10]],[[11,20]]))
        s.db.execute("INSERT INTO trade_coverage VALUES(?,?,?,1)",('Bitget',day,observed_now))
        s.hourly_candles('MEXC',[{'ts':day+3_600_000,'open':10,'high':12,'low':9,'close':11,'base':5,'quote':55}])
        s.add_trades('MEXC',[{'id':'daily-1','ts':day+3_600_000,'price':11,'amount':2,'quote':22,'aggressor':'buy'}])
        s.add_sell_simulation(day+3_600_000,'MEXC',1000,{'slippage_pct':0.5,'net':1094})
        s.rollup_daily(observed_now)
        assert s.daily_history('MEXC','trade_count',day)[0]['value']==1
        assert s.daily_history('MEXC','candle_close',day)[0]['value']==11
        assert s.daily_history('MEXC','spread_avg_pct',day)[0]['sample_count']==1
        assert s.daily_history('MEXC','sell_slippage_avg_pct:1000',day)[0]['value']==pytest.approx(.5)
        assert s.daily_history('Bitget','trade_count',day)[0]['value']==0
        future=day+200*86_400_000
        s.prune(future,{'books':1,'hourly_candles':1,'trades':1,'daily_metrics':730})
        assert s.db.execute('SELECT COUNT(*) FROM books').fetchone()[0]==0
        assert s.daily_history('MEXC','trade_count',day)[0]['value']==1
        s.close()
