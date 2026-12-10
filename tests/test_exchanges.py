from universal_watchdog import sources
from universal_watchdog.store import Store
from pathlib import Path
import tempfile


def test_binance_uses_raw_fills_and_reports_real_candle_count(monkeypatch):
    def fake(url):
        if '/trades?' in url:return [{'id':10,'time':1000,'price':'2','qty':'3','quoteQty':'6','isBuyerMaker':True}]
        return [[0,'2','3','1','2.5','4',59999,'10',7]]
    monkeypatch.setattr(sources,'get_json',fake)
    venue=sources.Binance('ETH')
    assert venue.trades(0,2000)[0]['aggressor']=='sell'
    assert venue.trades(0,2000)[0]['count_kind']=='trade'
    assert venue.candles(1)[0]['trades']==7


def test_coinbase_maker_side_is_inverted_for_aggressor_and_quote_candle_unknown(monkeypatch):
    def fake(url):
        if '/trades?' in url:return [{'trade_id':10,'time':'2026-12-10T00:00:00Z','price':'2','size':'3','side':'buy'}]
        return [[1000,1,3,2,2.5,4]]
    monkeypatch.setattr(sources,'get_json',fake)
    venue=sources.Coinbase('ETH')
    assert venue.trades(0,2000)[0]['aggressor']=='sell'
    assert venue.candles(1)[0]['quote'] is None


def test_kraken_btc_alias_and_ohlc_count(monkeypatch):
    monkeypatch.setattr(sources,'get_json',lambda url:{'error':[],'result':{'XBTUSDT':[[1000,'1','3','1','2','1.5','4',9]],'last':1000}})
    venue=sources.Kraken('BTC')
    assert venue.symbol=='XBTUSDT'
    assert venue.candles(1)[0]['trades']==9
    assert venue.candles(1)[0]['quote']==6
    assert sources.kraken_catalogue({'result':{'x':{'wsname':'XBT/USDT','status':'online'}}})[0][0]=='BTC'


def test_recent_snapshot_coverage_restarts_on_gap_but_native_4h_can_score():
    span=4*3_600_000;end=1800000000000//span*span;now=end+60_000
    with tempfile.TemporaryDirectory() as folder:
        store=Store(Path(folder)/'a.sqlite')
        try:
            row={'id':'1','ts':now-1000,'price':1,'amount':1,'quote':1,'aggressor':'buy','count_kind':'trade'}
            batch=sources.TradeBatch([row],now-24*3600000,1000)
            store.add_trades('Binance',batch,now-24*3600000,now)
            assert store.four_hour_activity('Binance',now)['state']=='ŠEDÁ'
            store.add_activity_candles('Binance',[{'ts':end-2*span,'trades':100},{'ts':end-span,'trades':10},{'ts':end,'trades':99999}],now)
            result=store.four_hour_activity('Binance',now)
            assert result['state']=='ČERVENÁ' and result['current']==10
            assert result['source']=='burzovní 4h svíčky'
            assert store.four_hour_activity('Binance',now+300001)['state']=='ŠEDÁ'
        finally:store.close()
