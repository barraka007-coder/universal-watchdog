import json
import sqlite3
import threading
from pathlib import Path


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS books(ts INTEGER NOT NULL, venue TEXT NOT NULL, bid REAL, ask REAL, spread REAL, bid_depth TEXT, ask_depth TEXT, error TEXT);
        CREATE INDEX IF NOT EXISTS books_idx ON books(venue,ts);
        CREATE TABLE IF NOT EXISTS candles(ts INTEGER NOT NULL, venue TEXT NOT NULL, open REAL, high REAL, low REAL, close REAL, base REAL, quote REAL, trades INTEGER, PRIMARY KEY(venue,ts));
        CREATE TABLE IF NOT EXISTS hourly_candles(ts INTEGER NOT NULL, venue TEXT NOT NULL, open REAL, high REAL, low REAL, close REAL, base REAL, quote REAL, PRIMARY KEY(venue,ts));
        CREATE TABLE IF NOT EXISTS alerts(ts INTEGER NOT NULL, venue TEXT, state TEXT, message TEXT);
        CREATE TABLE IF NOT EXISTS alert_state(venue TEXT NOT NULL, signal TEXT NOT NULL, state TEXT NOT NULL, active INTEGER NOT NULL, PRIMARY KEY(venue,signal));
        CREATE TABLE IF NOT EXISTS trades(venue TEXT NOT NULL, trade_id TEXT NOT NULL, ts INTEGER NOT NULL, price REAL NOT NULL, amount REAL NOT NULL, quote REAL NOT NULL, aggressor TEXT, count_kind TEXT NOT NULL, PRIMARY KEY(venue,trade_id));
        CREATE TABLE IF NOT EXISTS trade_hourly(venue TEXT NOT NULL, hour_ts INTEGER NOT NULL, trade_count INTEGER NOT NULL, quote_volume REAL NOT NULL, buy_quote REAL NOT NULL, sell_quote REAL NOT NULL, known_side_count INTEGER NOT NULL, aggregate_count INTEGER NOT NULL, PRIMARY KEY(venue,hour_ts));
        CREATE TABLE IF NOT EXISTS activity_candles(venue TEXT NOT NULL, ts INTEGER NOT NULL, trade_count INTEGER NOT NULL, observed INTEGER NOT NULL, PRIMARY KEY(venue,ts));
        CREATE TABLE IF NOT EXISTS trade_coverage(venue TEXT PRIMARY KEY, coverage_start INTEGER NOT NULL, last_success INTEGER NOT NULL, complete INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS sell_slippage_hourly(venue TEXT NOT NULL, hour_ts INTEGER NOT NULL, amount REAL NOT NULL, sample_count INTEGER NOT NULL, avg_slippage REAL NOT NULL, min_slippage REAL NOT NULL, max_slippage REAL NOT NULL, last_slippage REAL NOT NULL, avg_net REAL NOT NULL, last_net REAL NOT NULL, PRIMARY KEY(venue,hour_ts,amount));
        CREATE TABLE IF NOT EXISTS daily_metrics(day_ts INTEGER NOT NULL, venue TEXT NOT NULL, metric TEXT NOT NULL, value REAL NOT NULL, sample_count INTEGER NOT NULL, PRIMARY KEY(day_ts,venue,metric));
        CREATE INDEX IF NOT EXISTS trades_time_idx ON trades(venue,ts);
        CREATE INDEX IF NOT EXISTS daily_metrics_idx ON daily_metrics(venue,metric,day_ts);
        """)
        self.db.commit()
    def close(self):
        with self.lock: self.db.close()
    def book(self, ts, venue, m=None, error=None):
        with self.lock:
            self.db.execute("INSERT INTO books VALUES(?,?,?,?,?,?,?,?)", (ts,venue,m.bid if m else None,m.ask if m else None,m.spread_pct if m else None,json.dumps(m.bid_depth) if m else None,json.dumps(m.ask_depth) if m else None,error)); self.db.commit()
    def candles(self, venue, rows):
        with self.lock:
            self.db.executemany("""INSERT INTO candles VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(venue,ts) DO UPDATE SET open=excluded.open,high=excluded.high,low=excluded.low,close=excluded.close,base=excluded.base,quote=excluded.quote,trades=COALESCE(excluded.trades,candles.trades)""", [(r['ts'],venue,r['open'],r['high'],r['low'],r['close'],r['base'],r['quote'],r.get('trades')) for r in rows]); self.db.commit()
    def hourly_candles(self, venue, rows):
        with self.lock:
            self.db.executemany("INSERT OR IGNORE INTO hourly_candles VALUES(?,?,?,?,?,?,?,?)",[(r['ts'],venue,r['open'],r['high'],r['low'],r['close'],r['base'],r['quote']) for r in rows]); self.db.commit()
    def hourly_range(self, venue, since):
        with self.lock:
            return self.db.execute("SELECT * FROM hourly_candles WHERE venue=? AND ts>=? ORDER BY ts",(venue,since)).fetchall()
    def hourly_latest(self, venue):
        with self.lock:
            row=self.db.execute("SELECT MAX(ts) AS ts FROM hourly_candles WHERE venue=?",(venue,)).fetchone()
            return row['ts'] if row and row['ts'] is not None else None
    def recent_books(self, venue, limit=1440):
        with self.lock: return self.db.execute("SELECT * FROM books WHERE venue=? ORDER BY ts DESC LIMIT ?",(venue,limit)).fetchall()
    def book_hourly_points(self, venue, since):
        hour_ms=3_600_000
        with self.lock:
            return self.db.execute("""SELECT b.* FROM books b JOIN (
                SELECT (ts / ?)*? AS hour_ts,MAX(ts) AS latest_ts FROM books
                WHERE venue=? AND ts>=? AND error IS NULL GROUP BY (ts / ?)
            ) h ON b.venue=? AND b.ts=h.latest_ts ORDER BY b.ts""",
                (hour_ms,hour_ms,venue,since,hour_ms,venue)).fetchall()
    def recent_candles(self, venue, since):
        with self.lock: return self.db.execute("SELECT * FROM candles WHERE venue=? AND ts>=? ORDER BY ts",(venue,since)).fetchall()
    def add_trades(self, venue, rows, since_ms=None, until_ms=None, refresh_seconds=60):
        with self.lock:
            hour_ms=3_600_000
            for r in rows:
                cur=self.db.execute("INSERT OR IGNORE INTO trades VALUES(?,?,?,?,?,?,?,?)",(venue,str(r['id']),r['ts'],r['price'],r['amount'],r['quote'],r.get('aggressor'),r.get('count_kind','trade')))
                if cur.rowcount:
                    side=r.get('aggressor'); quote=float(r['quote']); hour=(int(r['ts'])//hour_ms)*hour_ms
                    self.db.execute("""INSERT INTO trade_hourly VALUES(?,?,?,?,?,?,?,?)
                        ON CONFLICT(venue,hour_ts) DO UPDATE SET
                        trade_count=trade_count+excluded.trade_count,
                        quote_volume=quote_volume+excluded.quote_volume,
                        buy_quote=buy_quote+excluded.buy_quote,
                        sell_quote=sell_quote+excluded.sell_quote,
                        known_side_count=known_side_count+excluded.known_side_count,
                        aggregate_count=aggregate_count+excluded.aggregate_count""",
                        (venue,hour,1,quote,quote if side=='buy' else 0.0,quote if side=='sell' else 0.0,1 if side in ('buy','sell') else 0,1 if r.get('count_kind')=='aggregate' else 0))
            # Keep a rolling proof of trade-feed coverage. A saturated 1000-row
            # response cannot prove completeness, so longer-window indicators
            # restart their coverage clock at the successful sample.
            if since_ms is not None and until_ms is not None:
                prior=self.db.execute("SELECT coverage_start,last_success,complete FROM trade_coverage WHERE venue=?",(venue,)).fetchone()
                complete=getattr(rows,'complete',len(rows)<1000)
                since_ms=max(since_ms,getattr(rows,'coverage_start',since_ms))
                continuous=prior and prior['complete'] and since_ms<=prior['last_success'] and until_ms-prior['last_success']<=max(refresh_seconds*3_000,300_000)
                start=min(prior['coverage_start'],since_ms) if complete and continuous else (since_ms if complete else until_ms)
                self.db.execute("INSERT INTO trade_coverage VALUES(?,?,?,?) ON CONFLICT(venue) DO UPDATE SET coverage_start=excluded.coverage_start,last_success=excluded.last_success,complete=excluded.complete",(venue,start,until_ms,1 if complete else 0))
            self.db.commit()
    def latest_trade_ts(self, venue):
        with self.lock:
            row=self.db.execute("SELECT MAX(ts) AS ts FROM trades WHERE venue=?",(venue,)).fetchone()
            return row['ts'] if row and row['ts'] is not None else None
    def update_candle_trade_counts(self, venue, since, until, max_staleness_ms=300_000):
        """Set counts only for candles covered by a complete recent trade query."""
        with self.lock:
            coverage=self.db.execute("SELECT * FROM trade_coverage WHERE venue=?",(venue,)).fetchone()
            now=int(__import__('time').time()*1000)
            if not coverage or not coverage['complete'] or now-coverage['last_success']>max_staleness_ms:
                return 0
            start=max(since,coverage['coverage_start'],now-7*86_400_000)
            end=min(until,coverage['last_success'])
            if start>=end:return 0
            cur=self.db.execute("""UPDATE candles AS c SET trades=(SELECT COUNT(*) FROM trades t
                WHERE t.venue=c.venue AND t.ts>=c.ts AND t.ts<c.ts+60000)
                WHERE c.venue=? AND c.ts>=? AND c.ts+60000<=?""",(venue,start,end))
            self.db.commit()
            return cur.rowcount
    def candle_activity_metrics(self, venue, since, until, asof_ms=None, max_staleness_ms=300_000):
        with self.lock:
            coverage=self.db.execute("SELECT * FROM trade_coverage WHERE venue=?",(venue,)).fetchone()
            now=asof_ms if asof_ms is not None else int(__import__('time').time()*1000)
            if not coverage or not coverage['complete'] or coverage['coverage_start']>since or now-coverage['last_success']>max_staleness_ms:
                return None
            rows=self.db.execute("SELECT ts,open,high,low,close,trades FROM candles WHERE venue=? AND ts>=? AND ts+60000<=? AND trades IS NOT NULL ORDER BY ts",(venue,since,until)).fetchall()
        if not rows:return None
        total=len(rows); no_trade=sum(r['trades']==0 for r in rows)
        traded=[r for r in rows if r['trades']>0]
        flat=sum(r['open']==r['high']==r['low']==r['close'] for r in traded)
        no_trade_streak=flat_streak=longest_no_trade=longest_flat=0; prior_ts=prior_close=None
        for row in rows:
            if prior_ts is not None and row['ts']!=prior_ts+60_000:no_trade_streak=flat_streak=0
            if row['trades']==0:no_trade_streak+=1
            else:no_trade_streak=0
            longest_no_trade=max(longest_no_trade,no_trade_streak)
            stable=(row['open']==row['high']==row['low']==row['close'] and (prior_close is None or row['open']==prior_close))
            flat_streak=flat_streak+1 if stable else 0
            longest_flat=max(longest_flat,flat_streak)
            prior_ts=row['ts']; prior_close=row['close']
        return {"candles":total,"no_trade":no_trade,"one_trade":sum(r['trades']==1 for r in rows),
                "multiple_same_price":sum(r['trades']>1 and r['open']==r['high']==r['low']==r['close'] for r in rows),
                "price_movement":sum(r['trades']>0 and not (r['open']==r['high']==r['low']==r['close']) for r in rows),
                "no_trade_pct":no_trade/total*100,"flat_price_pct":flat/len(traded)*100 if traded else None,
                "longest_no_trade_seconds":longest_no_trade*60,"longest_no_price_move_seconds":longest_flat*60}
    def add_sell_simulation(self, ts, venue, amount, simulation):
        slip=simulation.get('slippage_pct')
        if slip is None:return
        hour=(int(ts)//3_600_000)*3_600_000
        with self.lock:
            self.db.execute("""INSERT INTO sell_slippage_hourly VALUES(?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(venue,hour_ts,amount) DO UPDATE SET
                avg_slippage=(sell_slippage_hourly.avg_slippage*sell_slippage_hourly.sample_count+excluded.avg_slippage)/(sell_slippage_hourly.sample_count+1),
                sample_count=sell_slippage_hourly.sample_count+1,
                min_slippage=MIN(sell_slippage_hourly.min_slippage,excluded.min_slippage),
                max_slippage=MAX(sell_slippage_hourly.max_slippage,excluded.max_slippage),
                last_slippage=excluded.last_slippage,
                avg_net=(sell_slippage_hourly.avg_net*sell_slippage_hourly.sample_count+excluded.avg_net)/(sell_slippage_hourly.sample_count+1),
                last_net=excluded.last_net""",
                (venue,hour,float(amount),1,float(slip),float(slip),float(slip),float(slip),float(simulation['net']),float(simulation['net'])))
            self.db.commit()
    def sell_slippage_history(self, venue, since, amount):
        with self.lock:
            return self.db.execute("SELECT * FROM sell_slippage_hourly WHERE venue=? AND hour_ts>=? AND amount=? ORDER BY hour_ts",(venue,since,float(amount))).fetchall()
    def sell_slippage_baseline(self, venue, since, before, amount, min_hours=6):
        with self.lock:
            rows=self.db.execute("SELECT avg_slippage FROM sell_slippage_hourly WHERE venue=? AND hour_ts>=? AND hour_ts<? AND amount=? ORDER BY hour_ts",(venue,since,before,float(amount))).fetchall()
        values=sorted(float(r['avg_slippage']) for r in rows)
        if len(values)<min_hours:return None
        middle=len(values)//2
        return values[middle] if len(values)%2 else (values[middle-1]+values[middle])/2
    def trade_metrics(self, venue, since, until=None):
        until=until or since+15*60*1000
        with self.lock:
            rows=self.db.execute("SELECT ts,quote,amount,price,aggressor,count_kind FROM trades WHERE venue=? AND ts>=? AND ts<=? ORDER BY ts",(venue,since,until)).fetchall()
        if not rows:return {"count":0,"volume":0.0,"last_ts":None,"median_gap":None,"mean_gap":None,"max_gap":(until-since)/1000,"empty_minute_pct":100.0,"empty_15m_pct":100.0,"avg_quote_size":None,"median_quote_size":None,"avg_base_size":None,"median_base_size":None,"cvd":0.0,"aggregate":False,"saturated":False}
        gaps=[(rows[0]['ts']-since)/1000]+[(b['ts']-a['ts'])/1000 for a,b in zip(rows,rows[1:])]+[(until-rows[-1]['ts'])/1000]
        quotes=sorted(float(r['quote']) for r in rows)
        bases=sorted(float(r['amount']) for r in rows)
        buy=sum(r['quote'] for r in rows if r['aggressor']=='buy')
        sell=sum(r['quote'] for r in rows if r['aggressor']=='sell')
        known=sum(1 for r in rows if r['aggressor'] in ('buy','sell'))
        saturated=len(rows)>=1000
        minutes=max(1,(until-since+60_000-1)//60_000)
        active_minutes=len({r['ts']//60_000 for r in rows})
        bins=max(1,(until-since+900_000-1)//900_000)
        active_bins=len({r['ts']//900_000 for r in rows})
        def median(values):
            mid=len(values)//2
            return values[mid] if len(values)%2 else (values[mid-1]+values[mid])/2
        cvd=buy-sell if known==len(rows) and not saturated else None
        return {"count":len(rows),"volume":sum(r['quote'] for r in rows),"last_ts":rows[-1]['ts'],"median_gap":median(sorted(gaps)),"mean_gap":sum(gaps)/len(gaps),"max_gap":max(gaps),"empty_minute_pct":max(0,(minutes-active_minutes)/minutes*100),"empty_15m_pct":max(0,(bins-active_bins)/bins*100),"avg_quote_size":sum(quotes)/len(quotes),"median_quote_size":median(quotes),"avg_base_size":sum(bases)/len(bases),"median_base_size":median(bases),"cvd":cvd,"aggregate":any(r['count_kind']=='aggregate' for r in rows),"saturated":saturated}
    def trade_window_metrics(self, venue, since, until, max_staleness_ms=300_000, asof_ms=None):
        hour_ms=3_600_000
        first=((since+hour_ms-1)//hour_ms)*hour_ms
        last=(until//hour_ms)*hour_ms-hour_ms
        with self.lock:
            coverage=self.db.execute("SELECT * FROM trade_coverage WHERE venue=?",(venue,)).fetchone()
            observed_now=asof_ms if asof_ms is not None else int(__import__('time').time()*1000)
            if not coverage or not coverage['complete'] or coverage['coverage_start']>since or observed_now-coverage['last_success']>max_staleness_ms:return None
            if first>last:return None
            rows=self.db.execute("SELECT SUM(trade_count) AS n,SUM(quote_volume) AS v,SUM(buy_quote) AS b,SUM(sell_quote) AS s,SUM(known_side_count) AS k,SUM(aggregate_count) AS a FROM trade_hourly WHERE venue=? AND hour_ts>=? AND hour_ts<=?",(venue,first,last)).fetchone()
        n=int(rows['n'] or 0); known=int(rows['k'] or 0)
        return {"count":n,"volume":float(rows['v'] or 0),"cvd":(float(rows['b'] or 0)-float(rows['s'] or 0)) if n==0 or known==n else None,"aggregate":bool(rows['a'] or 0),"coverage_start":coverage['coverage_start'],"bucket":"hourly"}
    def add_activity_candles(self,venue,rows,observed):
        span=4*3_600_000
        closed=[r for r in rows if r['ts']%span==0 and r['ts']+span<=observed and r.get('trades') is not None]
        with self.lock:
            self.db.executemany('INSERT INTO activity_candles VALUES(?,?,?,?) ON CONFLICT(venue,ts) DO UPDATE SET trade_count=excluded.trade_count,observed=excluded.observed',[(venue,r['ts'],r['trades'],observed) for r in closed]);self.db.commit()

    def four_hour_activity(self, venue, now_ms):
        """Two adjacent UTC-aligned CLOSED 4h candles, with full feed coverage."""
        from .core import trade_activity_state
        span=4*3_600_000; end=(now_ms//span)*span
        unavailable={'state':'ŠEDÁ','change_pct':None,'previous':None,'current':None,'start':end-span,'end':end,'previous_start':end-2*span}
        with self.lock:
            candles=self.db.execute('SELECT * FROM activity_candles WHERE venue=? AND ts IN (?,?) ORDER BY ts',(venue,end-2*span,end-span)).fetchall()
            if len(candles)==2 and all(0<=now_ms-r['observed']<=300_000 for r in candles):
                state,change=trade_activity_state(candles[0]['trade_count'],candles[1]['trade_count'])
                return {**unavailable,'state':state,'change_pct':change,'previous':candles[0]['trade_count'],'current':candles[1]['trade_count'],'source':'burzovní 4h svíčky'}
            coverage=self.db.execute('SELECT * FROM trade_coverage WHERE venue=?',(venue,)).fetchone()
            if not coverage or coverage['last_success']<end:return unavailable
        old=self.trade_window_metrics(venue,end-2*span,end-span,asof_ms=now_ms)
        current=self.trade_window_metrics(venue,end-span,end,asof_ms=now_ms)
        if old is None or current is None:return unavailable
        state,change=trade_activity_state(old['count'],current['count'])
        return {**unavailable,'state':state,'change_pct':change,'previous':old['count'],'current':current['count'],'source':'úplný trade feed'}

    def trade_seasonal_baseline(self, venue, hour_ts, metric, lookback_days=35, exclude_recent_days=7, min_samples=3):
        """Median completed-hour activity for the same UTC hour-of-week.

        Excludes the most recent week so a gradual decline does not immediately
        redefine its own baseline. Requires proven feed coverage over the full
        comparison window and a fresh successful sample.
        """
        if metric not in ('trade_count','quote_volume'):raise ValueError('unsupported metric')
        hour_ms=3_600_000; week_ms=7*86_400_000
        offsets=[]; days=exclude_recent_days
        while days<lookback_days:
            offsets.append(days*86_400_000); days+=7
        since=int(hour_ts)-lookback_days*86_400_000
        with self.lock:
            coverage=self.db.execute("SELECT * FROM trade_coverage WHERE venue=?",(venue,)).fetchone()
            now=int(__import__('time').time()*1000)
            if not coverage or not coverage['complete'] or coverage['coverage_start']>since or now-coverage['last_success']>300_000:return None
            rows=self.db.execute(f"SELECT hour_ts,{metric} AS value FROM trade_hourly WHERE venue=? AND hour_ts IN ({','.join('?' for _ in offsets)})",(venue,*[int(hour_ts)-offset for offset in offsets])).fetchall()
        present={int(r['hour_ts']):float(r['value']) for r in rows}
        values=sorted(present.get(int(hour_ts)-offset,0.0) for offset in offsets)
        if len(values)<min_samples:return None
        middle=len(values)//2
        return values[middle] if len(values)%2 else (values[middle-1]+values[middle])/2
    def alert(self, ts, venue, state, message, signal='general'):
        with self.lock:
            prior=self.db.execute("SELECT state,active FROM alert_state WHERE venue=? AND signal=?",(venue,signal)).fetchone()
            if prior and prior['active'] and prior['state']==state:return False
            self.db.execute("INSERT INTO alert_state VALUES(?,?,?,1) ON CONFLICT(venue,signal) DO UPDATE SET state=excluded.state,active=1",(venue,signal,state))
            self.db.execute("INSERT INTO alerts VALUES(?,?,?,?)",(ts,venue,state,message)); self.db.commit(); return True
    def clear_alerts(self, venue, active_signals):
        with self.lock:
            rows=self.db.execute("SELECT signal FROM alert_state WHERE venue=? AND active=1",(venue,)).fetchall()
            for row in rows:
                if row['signal'] not in active_signals:
                    self.db.execute("UPDATE alert_state SET active=0 WHERE venue=? AND signal=?",(venue,row['signal']))
            self.db.commit()
    def daily_history(self, venue, metric, since=0):
        with self.lock:
            return self.db.execute("SELECT day_ts,value,sample_count FROM daily_metrics WHERE venue=? AND metric=? AND day_ts>=? ORDER BY day_ts",(venue,metric,since)).fetchall()
    def rollup_daily(self, now_ms, retention_days=730):
        """Persist completed UTC-day aggregates before raw hourly/detailed pruning."""
        day_ms=86_400_000; last_day=(int(now_ms)//day_ms)*day_ms-day_ms
        floor=max(0,last_day-max(1,int(retention_days))*day_ms)
        out=[]
        with self.lock:
            venues={r[0] for table in ('activity_candles','books','trade_hourly','hourly_candles','sell_slippage_hourly') for r in self.db.execute(f"SELECT DISTINCT venue FROM {table}")}
            for venue in venues:
                # The oldest source row bounds the backfill; absent observations stay absent.
                mins=[]
                for table,col in (('books','ts'),('trade_hourly','hour_ts'),('hourly_candles','ts'),('sell_slippage_hourly','hour_ts')):
                    row=self.db.execute(f"SELECT MIN({col}) FROM {table} WHERE venue=?",(venue,)).fetchone()
                    if row[0] is not None:mins.append(int(row[0]))
                if not mins:continue
                start=max(floor,(min(mins)//day_ms)*day_ms)
                for day in range(start,last_day+1,day_ms):
                    end=day+day_ms
                    # Recompute the last three completed days for late writes;
                    # older persisted days are stable and need no raw rescans.
                    if day<last_day-3*day_ms and self.db.execute("SELECT 1 FROM daily_metrics WHERE venue=? AND day_ts=? LIMIT 1",(venue,day)).fetchone():continue
                    book_rows=self.db.execute("SELECT spread,bid_depth,ask_depth FROM books WHERE venue=? AND ts>=? AND ts<? AND error IS NULL",(venue,day,end)).fetchall()
                    if book_rows:
                        spreads=[float(r['spread']) for r in book_rows if r['spread'] is not None]
                        if spreads:
                            out.extend(((day,venue,'book_samples',len(spreads),len(spreads)),(day,venue,'spread_avg_pct',sum(spreads)/len(spreads),len(spreads)),(day,venue,'spread_max_pct',max(spreads),len(spreads))))
                        for side in ('bid','ask'):
                            for band in ('0.5','1','2','5','10'):
                                vals=[]
                                for row in book_rows:
                                    try:
                                        value=json.loads(row[f'{side}_depth']).get(band)
                                        if value is not None:vals.append(float(value))
                                    except Exception:pass
                                if vals:out.append((day,venue,f'{side}_depth_{band}pct_avg_usdt',sum(vals)/len(vals),len(vals)))
                    trade=self.db.execute("SELECT SUM(trade_count),SUM(quote_volume),SUM(buy_quote),SUM(sell_quote),SUM(known_side_count) FROM trade_hourly WHERE venue=? AND hour_ts>=? AND hour_ts<?",(venue,day,end)).fetchone()
                    if trade[0] is not None:
                        n=int(trade[0]); out.extend(((day,venue,'trade_count',n,n),(day,venue,'quote_volume_usdt',float(trade[1] or 0),n)))
                        if int(trade[4] or 0)==n:out.append((day,venue,'cvd_usdt',float(trade[2] or 0)-float(trade[3] or 0),n))
                    else:
                        coverage=self.db.execute("SELECT coverage_start,last_success,complete FROM trade_coverage WHERE venue=?",(venue,)).fetchone()
                        if coverage and coverage['complete'] and coverage['coverage_start']<=day and coverage['last_success']>=end and int(now_ms)-coverage['last_success']<=300_000:
                            out.extend(((day,venue,'trade_count',0,0),(day,venue,'quote_volume_usdt',0.0,0),(day,venue,'cvd_usdt',0.0,0)))
                    candles=self.db.execute("SELECT open,high,low,close,base,quote FROM hourly_candles WHERE venue=? AND ts>=? AND ts<? ORDER BY ts",(venue,day,end)).fetchall()
                    if candles:
                        for metric,value in (('open',candles[0]['open']),('high',max(float(r['high']) for r in candles)),('low',min(float(r['low']) for r in candles)),('close',candles[-1]['close']),('base_volume',sum(float(r['base']) for r in candles) if all(r['base'] is not None for r in candles) else None),('quote_volume',sum(float(r['quote']) for r in candles) if all(r['quote'] is not None for r in candles) else None)):
                            if value is not None:out.append((day,venue,f'candle_{metric}',float(value),len(candles)))
                    slips=self.db.execute("SELECT amount,AVG(avg_slippage),MAX(max_slippage),COUNT(*) FROM sell_slippage_hourly WHERE venue=? AND hour_ts>=? AND hour_ts<? GROUP BY amount",(venue,day,end)).fetchall()
                    for row in slips:
                        amount=f"{float(row['amount']):g}"
                        out.append((day,venue,f'sell_slippage_avg_pct:{amount}',float(row[1]),int(row[3])))
                        out.append((day,venue,f'sell_slippage_max_pct:{amount}',float(row[2]),int(row[3])))
            # Fundamentals are global series, represented under a stable source key.

            self.db.executemany("INSERT INTO daily_metrics VALUES(?,?,?,?,?) ON CONFLICT(day_ts,venue,metric) DO UPDATE SET value=excluded.value,sample_count=excluded.sample_count",out)
            self.db.commit()
        return len(out)
    def prune(self, now_ms, retention=None):
        retention=retention or {}
        table_days={'books':180,'candles':30,'trades':8,'hourly_candles':730}
        table_days.update({k:int(v) for k,v in retention.items() if k in table_days and int(v)>0})
        daily_days=int(retention.get('daily_metrics',730))
        self.rollup_daily(now_ms,daily_days)
        with self.lock:
            for table,days in table_days.items():
                self.db.execute(f"DELETE FROM {table} WHERE ts<?",(now_ms-days*86_400_000,))
            self.db.execute("DELETE FROM trade_hourly WHERE hour_ts<?",(now_ms-35*86_400_000,))
            self.db.execute("DELETE FROM sell_slippage_hourly WHERE hour_ts<?",(now_ms-730*86_400_000,))
            self.db.execute("DELETE FROM daily_metrics WHERE day_ts<?",(now_ms-daily_days*86_400_000,))
            self.db.commit()
    def export(self, folder):
        import csv
        folder.mkdir(parents=True,exist_ok=True)
        for table in ('activity_candles','books','candles','hourly_candles','trades','trade_hourly','sell_slippage_hourly','daily_metrics','alerts'):
            with self.lock:
                order_col='hour_ts' if table in ('trade_hourly','sell_slippage_hourly') else 'day_ts' if table=='daily_metrics' else 'ts'
                rows=self.db.execute(f"SELECT * FROM {table} ORDER BY {order_col}").fetchall()
            with (folder/f"{table}.csv").open('w',newline='',encoding='utf-8-sig') as f:
                w=csv.writer(f); w.writerow(rows[0].keys() if rows else []); w.writerows([tuple(r) for r in rows])
