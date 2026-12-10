from universal_watchdog import sources


def test_mexc_aggtrade_marks_aggressor_without_counting_it_as_raw_fill(monkeypatch):
    monkeypatch.setattr(sources,'get_json',lambda url:[{'a':9,'T':1700000000000,'p':'2.5','q':'4','m':True}])
    t=sources.MEXC('ETH').trades(1,2)[0]
    assert t['id']=='9' and t['count_kind']=='aggregate'
    assert t['aggressor']=='sell' and t['quote']==10


def test_bitget_history_trade_parser(monkeypatch):
    monkeypatch.setattr(sources,'get_json',lambda url:{'code':'00000','data':[{'tradeId':'x','ts':'1700','price':'3','size':'2','side':'Buy'}]})
    t=sources.Bitget('ETH').trades(1000,2000)[0]
    assert t['id']=='x' and t['aggressor']=='buy' and t['quote']==6


def test_gate_candle_schema_quote_and_base_volume_order(monkeypatch):
    monkeypatch.setattr(sources,'get_json',lambda url:[['1700000000','200','2','3','1','1.5','100']])
    c=sources.Gate('ETH').candles(1)[0]
    assert c['quote']==200 and c['base']==100
    assert c['open']==1.5 and c['close']==2


def test_gate_trades_do_not_claim_aggressor_side(monkeypatch):
    monkeypatch.setattr(sources,'get_json',lambda url:[{'id':'g1','create_time':'1700000000','price':'2','amount':'4','side':'buy'}])
    t=sources.Gate('ETH').trades(1700000000000,1700000060000)[0]
    assert t['quote']==8 and t['aggressor'] is None


def test_mexc_hourly_history_parser(monkeypatch):
    monkeypatch.setattr(sources,'get_json',lambda url:[[1700000000000,'1','2','0.5','1.5','10',1700003600000,'15']])
    c=sources.MEXC('ETH').historical_candles(1700000000000,1700000000000)[0]
    assert c['ts']==1700000000000 and c['quote']==15 and c['base']==10


def test_generic_market_adapters_use_selected_token_symbol(monkeypatch):
    calls=[]
    def fake(url):
        calls.append(url)
        if 'api.bitget.com' in url:return {'code':'00000','data':{'bids':[['1','2']],'asks':[['2','3']]}}
        return {'bids':[['1','2']],'asks':[['2','3']]}
    monkeypatch.setattr(sources,'get_json',fake)
    sources.MEXC('ETH').book(); sources.Bitget('ETH').book(); sources.Gate('ETH').book()
    assert any('symbol=ETHUSDT' in url for url in calls)
    assert any('currency_pair=ETH_USDT' in url for url in calls)
    assert len(calls)==3


def test_available_spot_tokens_merge_public_usdt_catalogues(monkeypatch):
    def fake(url):
        if 'mexc.com' in url:
            return {'symbols':[{'baseAsset':'ETH','quoteAsset':'USDT','isSpotTradingAllowed':True,'status':1},{'baseAsset':'BAD','quoteAsset':'BTC','isSpotTradingAllowed':True,'status':1}]}
        if 'bitget.com' in url:
            return {'code':'00000','data':[{'baseCoin':'ETH','quoteCoin':'USDT','status':'online'},{'baseCoin':'SOL','quoteCoin':'USDT','status':'online'}]}
        return [{'base':'SOL','quote':'USDT','trade_status':'tradable'},{'base':'OFF','quote':'USDT','trade_status':'untradable'}]
    monkeypatch.setattr(sources,'get_json',fake)
    tokens=sources.available_spot_tokens()
    assert tokens['ETH']==('Bitget','MEXC')
    assert tokens['SOL']==('Bitget','Gate.io')
    assert 'BAD' not in tokens and 'OFF' not in tokens


def test_gate_hourly_history_uses_seconds_and_preserves_quote_volume(monkeypatch):
    seen=[]
    def fake(url):
        seen.append(url)
        return [['1700000000','200','2','3','1','1.5','100']]
    monkeypatch.setattr(sources,'get_json',fake)
    c=sources.Gate('ETH').historical_candles(1700000000000,1700000000000)[0]
    assert 'from=1700000000' in seen[0] and 'to=1700000000' in seen[0]
    assert c['quote']==200 and c['base']==100


def test_bitget_history_endpoint_response_parser(monkeypatch):
    monkeypatch.setattr(sources,'get_json',lambda url:{'code':'00000','data':[['1700000000000','1','2','0.5','1.5','10','15']]})
    c=sources.Bitget('ETH').historical_candles(1700000000000,1700000000000)[0]
    assert c['ts']==1700000000000 and c['quote']==15 and c['base']==10


def test_btc_historical_adapters_request_btcusdt_without_reusing_token_pair(monkeypatch):
    calls=[]
    def fake(url):
        calls.append(url)
        if 'api.bitget.com' in url:return {'code':'00000','data':[['1700000000000','1','2','0.5','1.5','10','15']]}
        if 'api.gateio.ws' in url:return [['1700000000','200','2','3','1','1.5','100']]
        return [[1700000000000,'1','2','0.5','1.5','10',1700003600000,'15']]
    monkeypatch.setattr(sources,'get_json',fake)
    start=1700000000000; end=start
    adapters=(sources.MEXC('ETH'),sources.Bitget('ETH'),sources.Gate('ETH'))
    candles=[v.historical_btc_candles(start,end)[0] for v in adapters]
    assert all(c['close']>0 for c in candles)
    assert all('BTCUSDT' in u or 'BTC_USDT' in u for u in calls)
