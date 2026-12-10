from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass
class BookMetrics:
    bid: float
    ask: float
    spread_pct: float
    bid_depth: dict[str, float]
    ask_depth: dict[str, float]


def book_metrics(bids: Sequence[Sequence[float]], asks: Sequence[Sequence[float]]) -> BookMetrics:
    if not bids or not asks:
        raise ValueError("Order book needs both sides")
    bid, ask = float(bids[0][0]), float(asks[0][0])
    if bid <= 0 or ask <= 0 or ask < bid:
        raise ValueError("Invalid best prices")
    mid = (bid + ask) / 2
    bands = (0.5, 1, 2, 5, 10)
    bd = {str(x): sum(float(p)*float(q) for p,q in bids if float(p) >= mid*(1-x/100)) for x in bands}
    ad = {str(x): sum(float(p)*float(q) for p,q in asks if float(p) <= mid*(1+x/100)) for x in bands}
    return BookMetrics(bid, ask, (ask-bid)/mid*100, bd, ad)


def simulate_sell(bids: Sequence[Sequence[float]], amount: float, fee_percent: float = 0) -> dict:
    if amount <= 0:
        raise ValueError("Amount must be positive")
    if not bids:
        raise ValueError("No visible bids")
    best = float(bids[0][0])
    remaining, proceeds, sold = amount, 0.0, 0.0
    for price, qty in bids:
        take = min(remaining, float(qty))
        proceeds += take * float(price)
        sold += take
        remaining -= take
        if remaining <= 1e-12:
            break
    avg = proceeds/sold if sold else 0.0
    fee = proceeds * fee_percent / 100
    return {"requested": amount, "sold": sold, "unfilled": max(0, remaining), "average": avg,
            "gross": proceeds, "fee": fee, "net": proceeds-fee,
            "slippage_pct": (best-avg)/best*100 if sold and best else None}


def classify_candle(trade_count: int | None, o: float, h: float, l: float, c: float) -> str:
    if trade_count is None or trade_count < 0:
        return "missing"
    if trade_count == 0:
        return "no_trade"
    if trade_count == 1:
        return "one_trade"
    if o == h == l == c:
        return "multiple_same_price"
    return "price_movement"


def risk_state(metrics: dict, baseline: dict | None, thresholds: dict | None = None) -> tuple[str, list[str]]:
    if not baseline:
        return "ŠEDÁ", []
    thresholds=thresholds or {}
    trade_drop=float(thresholds.get('trades_drop_percent',50))/100
    volume_drop=float(thresholds.get('volume_drop_percent',50))/100
    depth_drop=float(thresholds.get('bid_depth_drop_percent',40))/100
    spread_multiple=float(thresholds.get('spread_multiplier',2))
    critical_trade_drop=float(thresholds.get('critical_trades_drop_percent',80))/100
    critical_volume_drop=float(thresholds.get('critical_volume_drop_percent',80))/100
    critical_depth_drop=float(thresholds.get('critical_bid_depth_drop_percent',70))/100
    critical_spread_multiple=float(thresholds.get('critical_spread_multiplier',4))
    slippage_multiple=float(thresholds.get('slippage_multiplier',2))
    critical_slippage_multiple=float(thresholds.get('critical_slippage_multiplier',4))
    hits = []
    checks = (("trades_15m", trade_drop, critical_trade_drop, "down", f"Počet obchodů klesl o více než {trade_drop*100:g} %", f"Kritický pokles počtu obchodů přesáhl {critical_trade_drop*100:g} %"),
              ("quote_volume_15m", volume_drop, critical_volume_drop, "down", f"Objem obchodů klesl o více než {volume_drop*100:g} %", f"Kritický pokles objemu obchodů přesáhl {critical_volume_drop*100:g} %"),
              ("bid_1pct", depth_drop, critical_depth_drop, "down", f"Nákupní hloubka klesla o více než {depth_drop*100:g} %", f"Kritický pokles nákupní hloubky přesáhl {critical_depth_drop*100:g} %"),
              ("spread_pct", spread_multiple, critical_spread_multiple, "up", f"Spread přesáhl {spread_multiple:g}násobek reference", f"Kritický spread přesáhl {critical_spread_multiple:g}násobek reference"),
              ("slippage_pct", slippage_multiple, critical_slippage_multiple, "up", f"Odhadovaný skluz při prodeji přesáhl {slippage_multiple:g}násobek reference", f"Kritický odhadovaný skluz při prodeji přesáhl {critical_slippage_multiple:g}násobek reference"))
    critical=False
    for key, threshold, critical_threshold, direction, label, critical_label in checks:
        old, cur = baseline.get(key), metrics.get(key)
        if old is None or cur is None or old <= 0:
            continue
        if (direction == "down" and cur <= old*(1-threshold)) or (direction == "up" and cur >= old*threshold):
            hits.append(label)
            if (direction == "down" and cur <= old*(1-critical_threshold)) or (direction == "up" and cur >= old*critical_threshold):
                hits[-1]=critical_label; critical=True
    state="ŠEDÁ" if not hits and not any(baseline.get(k) is not None for k in ('trades_15m','quote_volume_15m','bid_1pct','spread_pct','slippage_pct')) else "ČERVENÁ" if critical else "ORANŽOVÁ" if len(hits)>=2 else "ŽLUTÁ" if hits else "ZELENÁ"
    return state,hits


def relative_performance(token_rows, btc_rows, now_ms=None):
    """Compare timestamped hourly closes; never forward-fill a missing market hour."""
    f={int(r['ts']):float(r['close']) for r in token_rows if r['close'] is not None and float(r['close'])>0}
    b={int(r['ts']):float(r['close']) for r in btc_rows if r['close'] is not None and float(r['close'])>0}
    common=sorted(set(f)&set(b))
    if not common:return {"periods":{},"correlation_30d":None,"points":0,"stale":True}
    end=common[-1]
    now_ms=now_ms or end
    stale=now_ms-end>2*3_600_000
    periods={}
    for label,hours in (("24h",24),("7d",168),("30d",720),("90d",2160)):
        target=end-hours*3_600_000
        start=next((t for t in common if t>=target),None)
        if start is None or end-start < hours*3_600_000*0.9:
            periods[label]=None; continue
        fp=(f[end]/f[start]-1)*100; bp=(b[end]/b[start]-1)*100
        periods[label]={"token_pct":fp,"btc_pct":bp,"relative_pp":fp-bp}
    tail=[t for t in common if t>=end-30*24*3_600_000]
    rets_f=[]; rets_b=[]
    for t0,t1 in zip(tail,tail[1:]):
        if t1-t0>2*3_600_000: continue
        rets_f.append(f[t1]/f[t0]-1); rets_b.append(b[t1]/b[t0]-1)
    corr=None
    if len(rets_f)>=24:
        mf=sum(rets_f)/len(rets_f); mb=sum(rets_b)/len(rets_b)
        vf=sum((x-mf)**2 for x in rets_f); vb=sum((x-mb)**2 for x in rets_b)
        if vf>0 and vb>0:corr=sum((x-mf)*(y-mb) for x,y in zip(rets_f,rets_b))/(vf*vb)**0.5
    return {"periods":periods,"correlation_30d":None if stale else corr,"points":len(common),"stale":stale}


def detect_cvd_divergence(price_change_pct, cvd):
    """Return a directional price/CVD divergence only when CVD is known."""
    if price_change_pct is None or cvd is None or price_change_pct == 0 or cvd == 0:
        return None
    if price_change_pct > 0 and cvd < 0:
        return "bearish"
    if price_change_pct < 0 and cvd > 0:
        return "bullish"
    return None


def combine_risk_score(components, minimum_domains=2):
    """Average only measured components; unknown domains never become zero."""
    known=[max(0.0,min(100.0,float(value))) for value in components.values() if value is not None]
    if len(known)<minimum_domains:
        return None,len(known)
    return sum(known)/len(known),len(known)


def trade_activity_state(previous, current):
    """Strict thresholds on completed, fully covered 4h trade counts."""
    if previous is None or current is None or previous < 0 or current < 0:
        return 'ŠEDÁ', None
    if previous == 0:
        return ('ZELENÁ', None) if current > 0 else ('ŽLUTÁ', 0.0)
    change = (current - previous) / previous * 100
    if change > 50:return 'ZELENÁ', change
    if change < -80:return 'ČERVENÁ', change
    if change < -50:return 'ORANŽOVÁ', change
    return 'ŽLUTÁ', change
