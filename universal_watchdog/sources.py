"""Public, unauthenticated spot market API adapters."""
from __future__ import annotations

import json
import re
import time
import urllib.request

from .core import book_metrics


class SourceError(RuntimeError):
    pass


def get_json(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": "Universal-Watchdog/0.1", "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=12) as response:
                if response.status != 200:
                    raise SourceError(f"HTTP {response.status}")
                return json.loads(response.read())
        except Exception as exc:
            if attempt == 2:
                raise SourceError(str(exc)) from exc
            time.sleep(0.5 * (2**attempt))


class Venue:
    name = ""
    def __init__(self, base_asset, quote_asset="USDT"):
        if not re.fullmatch(r"[A-Z0-9]{1,20}", str(base_asset).upper()):
            raise ValueError("Invalid base asset symbol")
        if not re.fullmatch(r"[A-Z0-9]{1,20}", str(quote_asset).upper()):
            raise ValueError("Invalid quote asset symbol")
        self.base_asset=str(base_asset).upper(); self.quote_asset=str(quote_asset).upper()
    @property
    def symbol(self): return self.base_asset+self.quote_asset
    @property
    def currency_pair(self): return self.base_asset+"_"+self.quote_asset
    def book(self):
        raise NotImplementedError
    def candles(self, limit=180):
        raise NotImplementedError
    def trades(self, since_ms, until_ms):
        raise NotImplementedError
    def historical_candles(self, start_ms, end_ms):
        raise NotImplementedError


class MEXC(Venue):
    name = "MEXC"
    def book(self):
        d = get_json(f"https://api.mexc.com/api/v3/depth?symbol={self.symbol}&limit=100")
        return d["bids"], d["asks"]
    def candles(self, limit=180):
        d = get_json(f"https://api.mexc.com/api/v3/klines?symbol={self.symbol}&interval=1m&limit={min(limit,1000)}")
        return [{"ts":int(x[0]),"open":float(x[1]),"high":float(x[2]),"low":float(x[3]),"close":float(x[4]),"base":float(x[5]),"quote":float(x[7]) if len(x)>7 else None,"trades":None} for x in d]
    def historical_candles(self, start_ms, end_ms):
        result=[]; step=3_600_000; cursor=start_ms
        while cursor <= end_ms:
            end=min(end_ms,cursor+999*step)
            url=f"https://api.mexc.com/api/v3/klines?symbol={self.symbol}&interval=60m&startTime={cursor}&endTime={end}&limit=1000"
            rows=get_json(url)
            result.extend({"ts":int(x[0]),"open":float(x[1]),"high":float(x[2]),"low":float(x[3]),"close":float(x[4]),"base":float(x[5]),"quote":float(x[7]) if len(x)>7 else None} for x in rows)
            cursor=end+step
        return result
    def historical_btc_candles(self, start_ms, end_ms):
        result=[]; step=3_600_000; cursor=start_ms
        while cursor <= end_ms:
            end=min(end_ms,cursor+999*step)
            rows=get_json(f"https://api.mexc.com/api/v3/klines?symbol=BTCUSDT&interval=60m&startTime={cursor}&endTime={end}&limit=1000")
            result.extend({"ts":int(x[0]),"open":float(x[1]),"high":float(x[2]),"low":float(x[3]),"close":float(x[4]),"base":float(x[5]),"quote":float(x[7]) if len(x)>7 else None} for x in rows)
            cursor=end+step
        return result
    def trades(self, since_ms, until_ms):
        url=f"https://api.mexc.com/api/v3/aggTrades?symbol={self.symbol}&startTime={since_ms}&endTime={until_ms}&limit=1000"
        data=get_json(url)
        # MEXC aggregates fills by price/order/time. `m` means buyer was maker,
        # so the aggressor was selling when true.
        return [{"id":str(x.get('a') or f"{x['T']}:{x['p']}:{x['q']}:{x['m']}"),"ts":int(x['T']),"price":float(x['p']),"amount":float(x['q']),"quote":float(x['p'])*float(x['q']),"aggressor":"sell" if x['m'] else "buy","count_kind":"aggregate"} for x in data]


class Bitget(Venue):
    name = "Bitget"
    def book(self):
        d = get_json(f"https://api.bitget.com/api/v2/spot/market/orderbook?symbol={self.symbol}&type=step0&limit=150")
        if d.get("code") != "00000": raise SourceError(d.get("msg", "Bitget API error"))
        return d["data"]["bids"], d["data"]["asks"]
    def candles(self, limit=180):
        d = get_json(f"https://api.bitget.com/api/v2/spot/market/candles?symbol={self.symbol}&granularity=1min&limit={min(limit,1000)}")
        if d.get("code") != "00000": raise SourceError(d.get("msg", "Bitget API error"))
        return [{"ts":int(x[0]),"open":float(x[1]),"high":float(x[2]),"low":float(x[3]),"close":float(x[4]),"base":float(x[5]),"quote":float(x[6]),"trades":None} for x in d["data"]]
    def historical_candles(self, start_ms, end_ms):
        result=[]; step=3_600_000; cursor=start_ms
        # History endpoint returns at most 100 records; use bounded windows.
        while cursor <= end_ms:
            end=min(end_ms,cursor+99*step)
            url=f"https://api.bitget.com/api/v3/market/history-candles?category=SPOT&symbol={self.symbol}&interval=1H&startTime={cursor}&endTime={end}&limit=100"
            d=get_json(url)
            if d.get('code') != '00000': raise SourceError(d.get('msg','Bitget history candles error'))
            result.extend({"ts":int(x[0]),"open":float(x[1]),"high":float(x[2]),"low":float(x[3]),"close":float(x[4]),"base":float(x[5]),"quote":float(x[6])} for x in d['data'])
            cursor=end+step
        return result
    def historical_btc_candles(self, start_ms, end_ms):
        result=[]; step=3_600_000; cursor=start_ms
        while cursor <= end_ms:
            end=min(end_ms,cursor+99*step)
            d=get_json(f"https://api.bitget.com/api/v3/market/history-candles?category=SPOT&symbol=BTCUSDT&interval=1H&startTime={cursor}&endTime={end}&limit=100")
            if d.get('code') != '00000': raise SourceError(d.get('msg','Bitget BTC history error'))
            result.extend({"ts":int(x[0]),"open":float(x[1]),"high":float(x[2]),"low":float(x[3]),"close":float(x[4]),"base":float(x[5]),"quote":float(x[6])} for x in d['data'])
            cursor=end+step
        return result
    def trades(self, since_ms, until_ms):
        url=f"https://api.bitget.com/api/v2/spot/market/fills-history?symbol={self.symbol}&startTime={since_ms}&endTime={until_ms}&limit=1000"
        d=get_json(url)
        if d.get('code') != '00000': raise SourceError(d.get('msg','Bitget fills history error'))
        return [{"id":str(x['tradeId']),"ts":int(x['ts']),"price":float(x['price']),"amount":float(x['size']),"quote":float(x['price'])*float(x['size']),"aggressor":str(x.get('side','')).lower() or None,"count_kind":"trade"} for x in d['data']]


class Gate(Venue):
    name = "Gate.io"
    def book(self):
        d = get_json(f"https://api.gateio.ws/api/v4/spot/order_book?currency_pair={self.currency_pair}&limit=100")
        return d["bids"], d["asks"]
    def candles(self, limit=180):
        d = get_json(f"https://api.gateio.ws/api/v4/spot/candlesticks?currency_pair={self.currency_pair}&interval=1m&limit={min(limit,1000)}")
        # Gate format: [timestamp, quote_volume, close, high, low, open, base_volume, closed?].
        return [{"ts":int(x[0])*1000,"open":float(x[5]),"high":float(x[3]),"low":float(x[4]),"close":float(x[2]),"quote":float(x[1]),"base":float(x[6]),"trades":None} for x in d]
    def historical_candles(self, start_ms, end_ms):
        result=[]; step=3600; cursor=start_ms//1000; end_sec=end_ms//1000
        while cursor <= end_sec:
            end=min(end_sec,cursor+999*step)
            url=f"https://api.gateio.ws/api/v4/spot/candlesticks?currency_pair={self.currency_pair}&interval=1h&from={cursor}&to={end}"
            rows=get_json(url)
            result.extend({"ts":int(x[0])*1000,"open":float(x[5]),"high":float(x[3]),"low":float(x[4]),"close":float(x[2]),"quote":float(x[1]),"base":float(x[6])} for x in rows)
            cursor=end+step
        return result
    def historical_btc_candles(self, start_ms, end_ms):
        result=[]; step=3600; cursor=start_ms//1000; end_sec=end_ms//1000
        while cursor <= end_sec:
            end=min(end_sec,cursor+999*step)
            rows=get_json(f"https://api.gateio.ws/api/v4/spot/candlesticks?currency_pair=BTC_USDT&interval=1h&from={cursor}&to={end}")
            result.extend({"ts":int(x[0])*1000,"open":float(x[5]),"high":float(x[3]),"low":float(x[4]),"close":float(x[2]),"quote":float(x[1]),"base":float(x[6])} for x in rows)
            cursor=end+step
        return result
    def trades(self, since_ms, until_ms):
        # Gate documents public trades with a time range. Public side is retained
        # as reported, but maker/taker role is not exposed and is not used as CVD.
        start=since_ms//1000; end=until_ms//1000
        url=f"https://api.gateio.ws/api/v4/spot/trades?currency_pair={self.currency_pair}&from={start}&to={end}&limit=1000"
        d=get_json(url)
        return [{"id":str(x.get('id') or x.get('sequence_id') or f"{x['create_time']}:{x['price']}:{x['amount']}"),"ts":int(float(x.get('create_time_ms') or float(x['create_time'])*1000)),"price":float(x['price']),"amount":float(x['amount']),"quote":float(x['price'])*float(x['amount']),"aggressor":None,"count_kind":"trade"} for x in d]


class TradeBatch(list):
    """Recent snapshot with a proven lower time bound, independent of row count."""
    def __init__(self, rows, since_ms, raw_count):
        super().__init__(rows)
        self.complete=True
        self.coverage_start=max(since_ms,min((r['ts'] for r in rows),default=since_ms)+1) if raw_count>=1000 else since_ms


class Binance(Venue):
    name='Binance'
    host='https://data-api.binance.vision'
    def book(self):
        d=get_json(f'{self.host}/api/v3/depth?symbol={self.symbol}&limit=100');return d['bids'],d['asks']
    def _candles(self,symbol,interval,start=None,end=None,limit=1000):
        url=f'{self.host}/api/v3/klines?symbol={symbol}&interval={interval}&limit={limit}'
        if start is not None:url+=f'&startTime={start}&endTime={end}'
        return [{'ts':int(x[0]),'open':float(x[1]),'high':float(x[2]),'low':float(x[3]),'close':float(x[4]),'base':float(x[5]),'quote':float(x[7]),'trades':int(x[8])} for x in get_json(url)]
    def candles(self,limit=180):return self._candles(self.symbol,'1m',limit=min(limit,1000))
    def _history(self,symbol,start,end):
        result=[];cursor=start;step=3_600_000
        while cursor<=end:
            stop=min(end,cursor+999*step);result.extend(self._candles(symbol,'1h',cursor,stop));cursor=stop+step
        return result
    def historical_candles(self,start_ms,end_ms):return self._history(self.symbol,start_ms,end_ms)
    def historical_btc_candles(self,start_ms,end_ms):return self._history('BTCUSDT',start_ms,end_ms)
    def trades(self,since_ms,until_ms):
        data=get_json(f'{self.host}/api/v3/trades?symbol={self.symbol}&limit=1000')
        rows=[{'id':str(x['id']),'ts':int(x['time']),'price':float(x['price']),'amount':float(x['qty']),'quote':float(x.get('quoteQty',float(x['price'])*float(x['qty']))),'aggressor':'sell' if x['isBuyerMaker'] else 'buy','count_kind':'trade'} for x in data]
        return TradeBatch(rows,since_ms,len(data))
    def activity_candles(self):return self._candles(self.symbol,'4h',limit=3)


class Kraken(Venue):
    name='Kraken'
    @property
    def symbol(self):return ('XBT' if self.base_asset=='BTC' else self.base_asset)+self.quote_asset
    def _get(self,path):
        d=get_json('https://api.kraken.com/0/public/'+path)
        if d.get('error'):raise SourceError('; '.join(d['error']))
        return d['result']
    def _series(self,data):return next((v for k,v in data.items() if k!='last'),[])
    def book(self):
        d=self._series(self._get(f'Depth?pair={self.symbol}&count=100'));return d['bids'],d['asks']
    def _candles(self,pair,interval,since=None):
        path=f'OHLC?pair={pair}&interval={interval}'
        if since is not None:path+=f'&since={since//1000}'
        data=self._series(self._get(path))
        return [{'ts':int(x[0])*1000,'open':float(x[1]),'high':float(x[2]),'low':float(x[3]),'close':float(x[4]),'base':float(x[6]),'quote':float(x[5])*float(x[6]),'trades':int(x[7])} for x in data]
    def candles(self,limit=180):return self._candles(self.symbol,1)[-limit:]
    def historical_candles(self,start_ms,end_ms):return [r for r in self._candles(self.symbol,60,start_ms) if start_ms<=r['ts']<=end_ms]
    def historical_btc_candles(self,start_ms,end_ms):return [r for r in self._candles('XBTUSDT',60,start_ms) if start_ms<=r['ts']<=end_ms]
    def trades(self,since_ms,until_ms):
        data=self._series(self._get(f'Trades?pair={self.symbol}&count=1000'))
        rows=[{'id':str(x[6]) if len(x)>6 else f'{x[2]}:{x[0]}:{x[1]}','ts':int(float(x[2])*1000),'price':float(x[0]),'amount':float(x[1]),'quote':float(x[0])*float(x[1]),'aggressor':None,'count_kind':'trade'} for x in data]
        return TradeBatch(rows,since_ms,len(data))
    def activity_candles(self):return self._candles(self.symbol,240)[-3:]


class Coinbase(Venue):
    name='Coinbase'
    host='https://api.exchange.coinbase.com'
    @property
    def product(self):return self.base_asset+'-'+self.quote_asset
    def book(self):
        d=get_json(f'{self.host}/products/{self.product}/book?level=2');return d['bids'],d['asks']
    def _candles(self,product,granularity,start=None,end=None):
        from datetime import datetime,timezone
        from urllib.parse import urlencode
        params={'granularity':granularity}
        if start is not None:
            params['start']=datetime.fromtimestamp(start/1000,timezone.utc).isoformat();params['end']=datetime.fromtimestamp(end/1000,timezone.utc).isoformat()
        data=get_json(f'{self.host}/products/{product}/candles?'+urlencode(params))
        return [{'ts':int(x[0])*1000,'low':float(x[1]),'high':float(x[2]),'open':float(x[3]),'close':float(x[4]),'base':float(x[5]),'quote':None,'trades':None} for x in data]
    def candles(self,limit=180):return sorted(self._candles(self.product,60),key=lambda r:r['ts'])[-limit:]
    def _history(self,product,start,end):
        result=[];cursor=start;step=3_600_000
        while cursor<=end:
            stop=min(end,cursor+299*step)
            result.extend(r for r in self._candles(product,3600,cursor,stop) if cursor<=r['ts']<=stop)
            cursor=stop+step;time.sleep(.12)
        return result
    def historical_candles(self,start_ms,end_ms):return self._history(self.product,start_ms,end_ms)
    def historical_btc_candles(self,start_ms,end_ms):return self._history('BTC-USDT',start_ms,end_ms)
    def trades(self,since_ms,until_ms):
        from datetime import datetime
        data=get_json(f'{self.host}/products/{self.product}/trades?limit=1000')
        rows=[{'id':str(x['trade_id']),'ts':int(datetime.fromisoformat(x['time'].replace('Z','+00:00')).timestamp()*1000),'price':float(x['price']),'amount':float(x['size']),'quote':float(x['price'])*float(x['size']),'aggressor':'sell' if x['side']=='buy' else 'buy','count_kind':'trade'} for x in data]
        return TradeBatch(rows,since_ms,len(data))


def kraken_catalogue(data):
    if data.get('error'):raise SourceError('; '.join(data['error']))
    rows=[]
    for value in data.get('result',{}).values():
        pair=value.get('wsname','').split('/')
        if len(pair)==2:rows.append(('BTC' if pair[0]=='XBT' else pair[0],pair[1],True,value.get('status')))
    return rows


VENUE_TYPES = {cls.name:cls for cls in (MEXC, Bitget, Gate, Binance, Kraken, Coinbase)}
VENUES = VENUE_TYPES


def make_venues(base_asset, quote_asset="USDT", names=None):
    selected=VENUE_TYPES.keys() if names is None else names
    return {name:VENUE_TYPES[name](base_asset,quote_asset) for name in selected if name in VENUE_TYPES}


def available_spot_tokens():
    """Merge symbols listed in public USDT spot markets; no credentials required."""
    found={}
    fetchers=(
        ("MEXC", "https://api.mexc.com/api/v3/exchangeInfo", lambda d:[(x.get('baseAsset'),x.get('quoteAsset'),x.get('isSpotTradingAllowed',True),x.get('status')) for x in d.get('symbols',[])]),
        ("Bitget", "https://api.bitget.com/api/v2/spot/public/symbols", lambda d:[(x.get('baseCoin'),x.get('quoteCoin'),True,x.get('status',x.get('symbolStatus'))) for x in d.get('data',[])]),
        ("Gate.io", "https://api.gateio.ws/api/v4/spot/currency_pairs", lambda d:[(x.get('base'),x.get('quote'),True,x.get('trade_status')) for x in d]),
        ('Binance','https://data-api.binance.vision/api/v3/exchangeInfo',lambda d:[(x.get('baseAsset'),x.get('quoteAsset'),x.get('isSpotTradingAllowed',True),x.get('status')) for x in d.get('symbols',[])]),
        ('Kraken','https://api.kraken.com/0/public/AssetPairs',kraken_catalogue),
        ('Coinbase','https://api.exchange.coinbase.com/products',lambda d:[(x.get('base_currency'),x.get('quote_currency'),not x.get('trading_disabled',False),x.get('status')) for x in d]),
    )
    errors=[]
    for venue,url,parse_rows in fetchers:
        try:
            payload=get_json(url)
            for base,quote,enabled,status in parse_rows(payload):
                base=str(base or '').upper(); quote=str(quote or '').upper(); status=str(status or '').lower()
                if quote!='USDT' or not enabled:continue
                allowed={'MEXC':{'1','online','enabled'},'Bitget':{'online'},'Gate.io':{'tradable','buyable','sellable'},'Binance':{'trading'},'Kraken':{'online'},'Coinbase':{'online'}}
                if status not in allowed[venue]:continue
                if not re.fullmatch(r"[A-Z0-9]{1,20}",base):continue
                found.setdefault(base,set()).add(venue)
        except Exception as exc:errors.append(f"{venue}: {exc}")
    if not found:
        raise SourceError("No spot-token catalogue available; " + "; ".join(errors))
    return {symbol:tuple(sorted(venues)) for symbol,venues in sorted(found.items())}


def snapshot(venue: Venue):
    bids, asks = venue.book()
    # Normalize and validate format before calculations.
    bids = [[float(p),float(q)] for p,q,*_ in bids]
    asks = [[float(p),float(q)] for p,q,*_ in asks]
    return book_metrics(bids, asks), bids
