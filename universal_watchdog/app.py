from __future__ import annotations

import json
import os
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox
from datetime import datetime, timezone

from .core import simulate_sell, relative_performance, detect_cvd_divergence, combine_risk_score
from .sources import VENUES, snapshot, make_venues, available_spot_tokens
from .store import Store
from .details import MetricDetails
from .styles import configure_styles

SOURCE_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = Path(__file__).with_name('config.example.json')
ROOT = SOURCE_ROOT if (SOURCE_ROOT/'config.example.json').is_file() else Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.local'/'share')))/'UniversalWatchdog'
VENUE_COLORS={'MEXC':'#1261a0','Bitget':'#d97706','Gate.io':'#15803d','Binance':'#a16207','Kraken':'#7c3aed','Coinbase':'#2563eb'}
GRAPH_MODES={'Cena tokenu a BTC (index 100)':((1,4),'index','100 = společný začátek obou cen v tomto pohledu; 110 = růst o 10 %, 90 = pokles o 10 %. Plná čára je token, čárkovaná BTC.'),'Cena tokenu (USDT)':((1,),'USDT','Skutečná cena jednoho tokenu v USDT. Vyšší křivka znamená vyšší cenu.'),'Spread (%)':((2,),'%','Rozdíl mezi nejlepší nákupní a prodejní cenou v procentech. Nižší hodnota obvykle znamená menší náklady na okamžitý obchod.'),'Nákupní hloubka 1 % (USDT)':((3,),'USDT','Hodnota nákupních objednávek do 1 % od středové ceny. Vyšší hodnota znamená více viditelné nákupní likvidity.'),'Skluz prodeje (%)':((6,),'%','Odhad zhoršení ceny při simulovaném prodeji zadaného množství. Nižší hodnota znamená snazší prodej. Jde o průměry hodinových simulací.'),'Poměr token / BTC':((5,),'BTC','Cena tokenu dělená cenou BTC. Rostoucí křivka znamená posilování tokenu vůči BTC.')}
ACTIVITY_COLORS={'ZELENÁ':'#bbf7d0','ŽLUTÁ':'#fef08a','ORANŽOVÁ':'#fed7aa','ČERVENÁ':'#fca5a5','ŠEDÁ':'#e2e8f0'}


class TokenPanel:
    def __init__(self, parent, app, symbol, venues):
        self.app=app; self.root=app.root; self.cfg=app.cfg; self.active_symbol=symbol
        self.frame=ttk.Frame(parent);self.frame.pack(fill='both',expand=True)
        self.page_canvas=tk.Canvas(self.frame,highlightthickness=0)
        page_scroll=ttk.Scrollbar(self.frame,orient='vertical',command=self.page_canvas.yview)
        self.page_canvas.configure(yscrollcommand=page_scroll.set);page_scroll.pack(side='right',fill='y');self.page_canvas.pack(side='left',fill='both',expand=True)
        root=ttk.Frame(self.page_canvas);page_window=self.page_canvas.create_window(0,0,window=root,anchor='nw')
        root.bind('<Configure>',lambda _:self.page_canvas.configure(scrollregion=self.page_canvas.bbox('all')))
        self.page_canvas.bind('<Configure>',lambda event:self.page_canvas.itemconfigure(page_window,width=event.width))
        self.wheel_binding=self.root.bind('<MouseWheel>',self.scroll_page,add='+')
        self.store=Store(ROOT/'data'/'tokens'/f"{symbol.lower()}_watchdog.sqlite3")
        self.venues=make_venues(symbol,'USDT',venues)
        self.latest={}; self.busy=False; self.last_errors={}; self.last_trade_errors={}; self.backfill_running=False; self.cvd_streaks={}; self.relative_streaks={}; self.seasonal_streaks={}; self.last_prune_ms=0; self.stopped=False
        self.status=tk.StringVar(value="Spuštění")
        top=ttk.Frame(root,padding=10); top.pack(fill='x')
        self.token_title=ttk.Label(top,text=f"{symbol}/USDT spot",font=('Segoe UI',18,'bold')); self.token_title.pack(side='left')
        ttk.Label(top,textvariable=self.status).pack(side='right')
        ctr=ttk.Frame(root,padding=(10,0)); ctr.pack(fill='x')
        ttk.Label(ctr,text="Obnova (s):").pack(side='left')
        self.interval=tk.StringVar(value=str(self.cfg.get('refresh_seconds',60)))
        ttk.Entry(ctr,style='Watchdog.TEntry',textvariable=self.interval,width=6).pack(side='left',padx=5)
        self.simulation_label=ttk.Label(ctr,text=f"Simulace prodeje ({symbol}):"); self.simulation_label.pack(side='left',padx=(18,4))
        self.amount=tk.StringVar(value=str(self.cfg.get('default_sell_amount',10000)))
        ttk.Combobox(style='Watchdog.TCombobox',master=ctr,textvariable=self.amount,values=('1000','10000','50000','100000'),width=10).pack(side='left')
        ttk.Label(ctr,text="Poplatek %:").pack(side='left',padx=(12,4))
        self.fee=tk.StringVar(value=str(self.cfg.get('fee_percent',0.1)))
        ttk.Entry(ctr,style='Watchdog.TEntry',textvariable=self.fee,width=6).pack(side='left')
        ttk.Button(ctr,text="Obnovit nyní",command=self.refresh).pack(side='left',padx=10)
        ttk.Button(ctr,text="Export CSV",command=self.export).pack(side='right')
        legend=ttk.Frame(root,padding=(10,5)); legend.pack(fill='x')
        descriptions=[('ZELENÁ','Vzestup > 50 %'),('ŽLUTÁ','Střed: −50 až +50 %'),('ORANŽOVÁ','Pokles > 50 až 80 %'),('ČERVENÁ','Pokles > 80 %'),('ŠEDÁ','Nedostatečná data')]
        for state,description in descriptions:
            item=ttk.Frame(legend); item.pack(side='left',padx=(0,12))
            square=tk.Canvas(item,width=14,height=14,highlightthickness=0)
            square.create_rectangle(1,1,13,13,fill=ACTIVITY_COLORS[state],outline='#64748b'); square.pack(side='left',padx=(0,4))
            ttk.Label(item,text=description).pack(side='left')
        ttk.Label(root,text='Barva řádku = změna počtu obchodů: poslední uzavřená 4h svíčka proti předchozí uzavřené 4h svíčce (UTC 00–04–08–12–16–20). Rozpracovaná svíčka se nehodnotí.',padding=(10,0)).pack(anchor='w')
        treewrap=ttk.Frame(root); treewrap.pack(fill='x',padx=10,pady=10)
        cols=('venue','state','price','spread','bid','ask','trades4h','previous4h','change4h','trades','trades1h','trades24','empty','vol','vol24','cvd','last','age','sell')
        self.tree=ttk.Treeview(treewrap,columns=cols,show='headings',height=6)
        headings={'venue':'Burza','state':'Aktivita 4h','price':'Středová cena','spread':'Spread %','bid':'Bid hloubka 1% USDT','ask':'Ask hloubka 1% USDT','trades4h':'Obchody 4h uzavřené','previous4h':'Obchody předchozí 4h','change4h':'Změna počtu 4h %','trades':'Obchody 15m','trades1h':'Obchody 1h','trades24':'Obchody 24h','empty':'Minuty bez obchodu','vol':'Objem 15m USDT','vol24':'Objem 24h USDT','cvd':'CVD 24h USDT','last':'Od posledního obchodu','age':'Stáří','sell':'Prodej · čistý USDT / skluz'}
        for c in cols: self.tree.heading(c,text=headings[c]); self.tree.column(c,width=120 if c not in ('venue','state') else 95,anchor='w')
        for state,color in ACTIVITY_COLORS.items():self.tree.tag_configure(state,background=color,foreground='#111827')
        self.tree.column('sell',width=190)
        hscroll=ttk.Scrollbar(treewrap,orient='horizontal',command=self.tree.xview); self.tree.configure(xscrollcommand=hscroll.set)
        self.tree.pack(side='top',fill='x'); hscroll.pack(side='bottom',fill='x')
        chartbar=ttk.Frame(root,padding=(10,0)); chartbar.pack(fill='x')
        ttk.Label(chartbar,text="Historie:").pack(side='left')
        self.period=tk.StringVar(value='7 dní')
        periodbox=ttk.Combobox(style='Watchdog.TCombobox',master=chartbar,textvariable=self.period,values=('24 hodin','7 dní','30 dní','90 dní','Celé období'),state='readonly',width=14)
        periodbox.pack(side='left',padx=5); periodbox.bind('<<ComboboxSelected>>',self.reset_chart_view)
        ttk.Label(chartbar,text="Burza:").pack(side='left',padx=(10,2))
        self.chartvenue=tk.StringVar(value='MEXC')
        venuebox=ttk.Combobox(style='Watchdog.TCombobox',master=chartbar,textvariable=self.chartvenue,values=(*self.venues,'Vše'),state='readonly',width=12)
        if self.chartvenue.get() not in (*self.venues,'Vše'): self.chartvenue.set(next(iter(self.venues),'MEXC'))
        venuebox.pack(side='left'); venuebox.bind('<<ComboboxSelected>>',self.reset_chart_view); self.venuebox=venuebox
        ttk.Label(chartbar,text='Zobrazit:').pack(side='left',padx=(14,4))
        self.chartmode=tk.StringVar(value='Cena tokenu a BTC (index 100)')
        modebox=ttk.Combobox(style='Watchdog.TCombobox',master=chartbar,textvariable=self.chartmode,values=tuple(GRAPH_MODES),state='readonly',width=33)
        modebox.pack(side='left'); modebox.bind('<<ComboboxSelected>>',self.reset_chart_view)
        self.chart=tk.Canvas(root,height=230,background='white',highlightthickness=2,highlightbackground='#64748b',highlightcolor='#334155')
        self.chart.pack(fill='x',padx=10,pady=(5,8)); self.chart.bind('<Motion>',self.chart_hover); self.chart.bind('<MouseWheel>',self.chart_zoom_event); self.chart.bind('<ButtonPress-1>',self.chart_pan_start); self.chart.bind('<B1-Motion>',self.chart_pan)
        self.chart_points=[]; self.chart_view=None; self.chart_drag_x=None
        self.chart_legend=ttk.Frame(root,padding=(10,0)); self.chart_legend.pack(fill='x')
        self.chart_explanation=ttk.Label(root,wraplength=1100,justify='left',padding=(10,3)); self.chart_explanation.pack(anchor='w')
        self.chart_note=ttk.Label(root,text="Kolečko myši přiblíží čas, tažením posuneš období; najetím na čáru zjistíš hodnotu. Barvy v grafu rozlišují burzy, nejsou to barvy rizika.",padding=(10,0)); self.chart_note.pack(anchor='w')
        self.details=MetricDetails(root,self);self.details.pack(fill='x',padx=10,pady=8)
        frame=ttk.LabelFrame(root,style='Watchdog.TLabelframe',text="Upozornění a kvalita dat",padding=10); frame.pack(fill='both',expand=True,padx=10,pady=5)
        self.notes=tk.Text(frame,wrap='word',height=6,state='disabled',font=('Segoe UI',10)); self.notes.pack(fill='both',expand=True)
        self.say("Barva vychází pouze ze dvou uzavřených 4h svíček s úplným pokrytím. Růst z ověřené nuly je zelený; 0 → 0 je žlutá. Jiné metriky barvu neovlivňují. Trade count/volume: veřejné trade feedy; MEXC počítá agregované printy. CVD se zobrazuje jen při známé straně agresora. Varování o poklesu obchodů vzniká jednou za uzavřenou 4h svíčku. Ostatní trendové ukazatele mají vlastní podmínky a nemění barvu řádku.")
        ttk.Label(root,text="Zdroj dat: veřejná burzovní API · Token znamená obchodní symbol, ne ověřenou identitu kontraktu · Simulace používá pouze právě viditelné nabídky · nedostupná data zůstávají N/A",padding=8).pack(anchor='w')
        self.after_id=None; self.stopped=False
        self.refresh(); self.schedule()

    def scroll_page(self,event):
        if self.stopped or isinstance(event.widget,(ttk.Combobox,tk.Text)):return
        widget=event.widget;area=None;inside=False
        while widget is not None:
            if hasattr(widget,'_scroll_canvas') and area is None:area=widget._scroll_canvas
            if widget==self.frame:inside=True;break
            widget=getattr(widget,'master',None)
        if inside:
            target=area if area is not None and area.yview()!=(0.0,1.0) else self.page_canvas
            target.yview_scroll(-1 if event.delta>0 else 1,'units');return 'break'

    def say(self,text):
        if self.stopped:return
        self.notes.configure(state='normal'); self.notes.insert('end',text+'\n'); self.notes.see('end'); self.notes.configure(state='disabled')

    def show_toast(self,title,message,state='ORANŽOVÁ'):
        """Non-modal, auto-dismissing desktop notification; no OS/network dependency."""
        if not self.cfg.get('notifications',True):return
        try:
            old=getattr(self,'toast_window',None)
            if old and old.winfo_exists():old.destroy()
            toast=tk.Toplevel(self.root); self.toast_window=toast; toast.overrideredirect(True); toast.attributes('-topmost',True)
            colors={'ŽLUTÁ':'#854d0e','ORANŽOVÁ':'#9a3412','ČERVENÁ':'#991b1b'}
            toast.configure(background=colors.get(state,'#334155'))
            ttk.Label(toast,text=title,font=('Segoe UI',11,'bold'),background=colors.get(state,'#334155'),foreground='white').pack(anchor='w',padx=12,pady=(10,3))
            ttk.Label(toast,text=message[:220],wraplength=360,background=colors.get(state,'#334155'),foreground='white').pack(anchor='w',padx=12,pady=(0,10))
            toast.geometry(f"390x105+{self.root.winfo_screenwidth()-410}+{self.root.winfo_screenheight()-145}")
            toast.after(9000,toast.destroy)
        except tk.TclError:
            pass

    def draw_history(self):
        if self.stopped:return
        c=self.chart; c.delete('all'); self.chart_points=[]
        for child in self.chart_legend.winfo_children():child.destroy()
        self.chart_explanation.configure(text=f'{self.chartmode.get()} — {GRAPH_MODES[self.chartmode.get()][2]}')
        w=max(c.winfo_width(),800); h=230; left,right,top,bottom=58,w-15,15,h-30
        c.create_rectangle(left,top,right,bottom,outline='#64748b',width=2)
        periods={'24 hodin':24*3600_000,'7 dní':7*86400_000,'30 dní':30*86400_000,'90 dní':90*86400_000}
        now=int(time.time()*1000); selected=self.chartvenue.get()
        if self.chart_view is None:
            view_start=now-periods[self.period.get()] if self.period.get() in periods else 0
            view_end=now
        else:view_start,view_end=self.chart_view
        view_end=max(view_end,view_start+60_000)
        names=list(self.venues) if selected=='Vše' else [selected]
        datasets=[]
        for name in names:
            since=view_start
            candles=[r for r in self.store.hourly_range(name,since) if r['ts']<=view_end]
            btc_candles=[r for r in self.store.hourly_range(f"{name}:BTC",since) if r['ts']<=view_end]
            token_by_ts={int(r['ts']):float(r['close']) for r in candles if r['close'] is not None}
            btc_by_ts={int(r['ts']):float(r['close']) for r in btc_candles}
            books=self.store.book_hourly_points(name,since)
            books=[r for r in books if r['ts']<=view_end and r['spread'] is not None and r['bid_depth']]
            book_by_hour={}
            for b in books:
                try: book_by_hour.setdefault(b['ts']//3_600_000,(b['spread'],json.loads(b['bid_depth'])['1']))
                except Exception: pass
            try: sell_amount=float(self.amount.get())
            except ValueError: sell_amount=10000.0
            slip_rows=[r for r in self.store.sell_slippage_history(name,since,sell_amount) if r['hour_ts']<=view_end]
            slip_by_hour={int(r['hour_ts']):float(r['avg_slippage']) for r in slip_rows}
            rows=[]
            timestamps=sorted(set(token_by_ts)|set(btc_by_ts)|set(book_by_hour)|set(slip_by_hour))
            for ts in timestamps:
                vals=book_by_hour.get(ts//3_600_000)
                token=token_by_ts.get(ts); btc=btc_by_ts.get(ts)
                ratio=token/btc if token and btc and token>0 else None
                rows.append((ts,token,vals[0] if vals else None,vals[1] if vals else None,btc,ratio,slip_by_hour.get((int(ts)//3_600_000)*3_600_000)))
            if rows: datasets.append((name,rows))
        if not datasets:
            self.details.refresh()
            c.create_text((left+right)//2,(top+bottom)//2,text='Pro tento pohled zatím nejsou uložená data. Zkus jiné období nebo jiný ukazatel.',fill='#555')
            return
        indices,unit,explanation=GRAPH_MODES[self.chartmode.get()]
        self.chart_explanation.configure(text=f'{self.chartmode.get()} — {explanation}')
        for child in self.chart_legend.winfo_children():child.destroy()
        lines=[]; legend=[]
        for name,rows in datasets:
            if indices==(1,4):
                common=[r for r in rows if r[1] is not None and r[4] is not None and r[1]>0 and r[4]>0]
                if not common:continue
                origin=common[0]
            for index in indices:
                series=[r for r in rows if r[index] is not None]
                if indices==(1,4):series=[r for r in series if r[0]>=origin[0]]
                if not series:continue
                points=[(r[0],r[index],r[index]/origin[index]*100 if indices==(1,4) else r[index]) for r in series]
                lines.append((name,index,points))
            if any(line[0]==name for line in lines):legend.append(name)
        if not lines:
            self.details.refresh()
            c.create_text((left+right)//2,(top+bottom)//2,text='Pro zvolený ukazatel zatím nejsou uložená data. Zkus jiné období nebo jiný pohled.',width=650,fill='#555')
            return
        if self.period.get()=='Celé období' and self.chart_view is None:view_start=min(p[0] for _,_,points in lines for p in points)
        t0,t1=view_start,max(view_end,view_start+60_000)
        values=[p[2] for _,_,points in lines for p in points];low,high=min(values),max(values)
        padding=(high-low)*.1 if high>low else max(abs(high)*.05,.001)
        low-=padding;high+=padding
        for i in range(5):
            y=top+(bottom-top)*i/4;value=high-(high-low)*i/4
            c.create_line(left,y,right,y,fill='#eeeeee');c.create_text(left-8,y,text=f'{value:.5g}',anchor='e',fill='#555')
        c.create_text(left,3,text=unit,anchor='w',fill='#555')
        if low<=100<=high and indices==(1,4):
            y=bottom-(100-low)/(high-low)*(bottom-top);c.create_line(left,y,right,y,fill='#94a3b8',dash=(2,4))
        for name,index,points in lines:
            coords=[]
            for ts,raw,display in points:
                x=left+(ts-t0)/(t1-t0)*(right-left);y=bottom-(display-low)/(high-low)*(bottom-top)
                coords.extend((x,y));self.chart_points.append((x,y,name,ts,raw,index,display,unit))
            color=VENUE_COLORS.get(name,'#475569')
            if len(coords)>=4:c.create_line(*coords,fill=color,width=2,dash=(6,4) if index==4 else ())
            elif coords:c.create_oval(coords[0]-2,coords[1]-2,coords[0]+2,coords[1]+2,fill=color,outline=color)
        for position,name in enumerate(legend):
            item=ttk.Frame(self.chart_legend);item.grid(row=position//3,column=position%3,sticky='w',padx=(0,15))
            sample=tk.Canvas(item,width=52,height=22,highlightthickness=0)
            sample.create_line(2,7,48,7,fill=VENUE_COLORS.get(name,'#475569'),width=2)
            if indices==(1,4):sample.create_line(2,16,48,16,fill=VENUE_COLORS.get(name,'#475569'),width=2,dash=(6,4))
            sample.pack(side='left')
            text=f'{name}: {self.active_symbol} plná / BTC čárkovaná' if indices==(1,4) else name
            ttk.Label(item,text=text).pack(side='left')
        c.create_text(left,bottom+12,text=datetime.fromtimestamp(t0/1000).strftime('%d.%m %H:%M'),anchor='w',fill='#666')
        c.create_text(right,bottom+12,text=datetime.fromtimestamp(t1/1000).strftime('%d.%m %H:%M'),anchor='e',fill='#666')
        self.details.refresh()

    def reset_chart_view(self,_event=None):
        self.chart_view=None; self.draw_history()

    def chart_zoom_event(self,event):
        if self.chart_view is None:
            now=int(time.time()*1000); periods={'24 hodin':24*3600_000,'7 dní':7*86400_000,'30 dní':30*86400_000,'90 dní':90*86400_000}
            self.chart_view=[now-periods[self.period.get()] if self.period.get() in periods else 0,now]
        start,end=self.chart_view; span=end-start; left=58; right=max(self.chart.winfo_width()-15,left+1)
        fraction=min(1,max(0,(event.x-left)/(right-left))); anchor=start+fraction*span
        factor=1.3 if event.delta>0 else 1/1.3; new_span=min(365*86_400_000,max(3_600_000,span/factor))
        self.chart_view=[anchor-fraction*new_span,anchor+(1-fraction)*new_span]
        self.draw_history(); return 'break'

    def chart_pan_start(self,event):
        self.chart_drag_x=event.x

    def chart_pan(self,event):
        if self.chart_drag_x is None:return
        if self.chart_view is None:
            now=int(time.time()*1000); periods={'24 hodin':24*3600_000,'7 dní':7*86400_000,'30 dní':30*86400_000,'90 dní':90*86400_000}
            self.chart_view=[now-periods[self.period.get()] if self.period.get() in periods else 0,now]
        width=max(1,self.chart.winfo_width()-73); shift=-(event.x-self.chart_drag_x)*(self.chart_view[1]-self.chart_view[0])/width
        self.chart_view=[self.chart_view[0]+shift,self.chart_view[1]+shift]; self.chart_drag_x=event.x
        self.draw_history()

    def chart_hover(self,event):
        if not self.chart_points:return
        point=min(self.chart_points,key=lambda p:(p[0]-event.x)**2+(p[1]-event.y)**2)
        x,y,name,ts,value,index,display,unit=point
        if (x-event.x)**2+(y-event.y)**2>400:return
        label={1:f'Cena {self.active_symbol} USDT',2:'Spread %',3:'Bid hloubka USDT',4:'Cena BTC USDT',5:f'Poměr {self.active_symbol}/BTC',6:'Skluz simulace %'}[index]
        self.chart_note.configure(text=f"{name} · {datetime.fromtimestamp(ts/1000).strftime('%d.%m.%Y %H:%M')} · {label}: {value:.8g}{f' · index {display:.2f}' if unit=='index' else ''}")

    def schedule(self):
        try: seconds=max(15,int(self.interval.get()))
        except ValueError: seconds=60
        self.after_id=self.root.after(seconds*1000,self.scheduled_refresh)

    def scheduled_refresh(self):
        if self.stopped:return
        self.refresh(); self.schedule()

    def refresh(self):
        if self.busy or self.stopped:return
        if not self.active_symbol:
            self.status.set('Nejprve vyber token v horní kartě.'); return
        if hasattr(self,'pending_venues'):
            self.venues=self.pending_venues; del self.pending_venues
            self.venuebox.configure(values=(*self.venues,'Vše'))
            if self.chartvenue.get() not in self.venues:self.chartvenue.set('Vše')
        if not self.venues:
            self.status.set('Nedostupné: na vybraných burzách nebyl nalezen aktivní USDT pár.'); return
        self.busy=True; self.status.set("Načítám veřejná API…")
        threading.Thread(target=self.worker,daemon=True).start()

    def worker(self):
        results=[]; now=int(time.time()*1000)
        if now-self.last_prune_ms>86_400_000:
            self.store.prune(now,self.cfg.get('retention_days')); self.last_prune_ms=now
        for name,venue in self.venues.items():
            if self.stopped:break
            try:
                m,bids=snapshot(venue); candles=venue.candles(180); self.store.book(now,name,m); self.store.candles(name,candles)
                self.latest[name]=(m,bids,now,None)
                previous=self.store.latest_trade_ts(name)
                # Requery a bounded 24 h window; SQLite deduplicates overlaps and
                # this repairs short shutdown gaps without an unbounded pull.
                since=max(now-24*3600*1000,(previous-90_000) if previous else now-24*3600*1000)
                trade_error=None
                try:
                    incoming=venue.trades(since,now); self.store.add_trades(name,incoming,since,now,int(self.cfg.get('refresh_seconds',60)))
                    self.store.update_candle_trade_counts(name,since,now)
                except Exception as e: trade_error=str(e)
                if hasattr(venue,'activity_candles'):
                    try:self.store.add_activity_candles(name,venue.activity_candles(),now)
                    except Exception as exc:self.root.after(0,lambda n=name,e=str(exc):self.say(f'{n}: 4h svíčky nedostupné: {e}'))
                activity=self.store.trade_metrics(name,now-15*60*1000,now)
                daily=self.store.trade_metrics(name,now-24*3600*1000,now)
                results.append((name,m,bids,activity,daily,None,trade_error))
            except Exception as e:
                self.store.book(now,name,error=str(e)); self.latest[name]=(None,[],now,str(e)); results.append((name,None,[],None,None,str(e),None))
        self.root.after(0,lambda:self.render(results))

    def risk_components(self,venue,now):
        hour=3_600_000; closed=(now//hour)*hour; week=7*24*hour
        components={'activity':None,'liquidity':None,'pressure':None,'relative':None}
        current=self.store.trade_window_metrics(venue,closed-week,closed,asof_ms=now)
        previous=self.store.trade_window_metrics(venue,closed-2*week,closed-week,asof_ms=now)
        if current and previous and previous['count']>0 and previous['volume']>0:
            count_drop=max(0,(previous['count']-current['count'])/previous['count'])
            volume_drop=max(0,(previous['volume']-current['volume'])/previous['volume'])
            components['activity']=min(100,max(count_drop,volume_drop)*125)
        books=self.store.book_hourly_points(venue,closed-2*week)
        prior=[]; recent=[]
        for row in books:
            try: depth=json.loads(row['bid_depth'])['1'] if row['bid_depth'] else None
            except Exception: depth=None
            if depth is None or row['spread'] is None:continue
            item=(float(row['spread']),float(depth))
            if closed-2*week<=row['ts']<closed-week:prior.append(item)
            elif closed-week<=row['ts']<closed:recent.append(item)
        if len(prior)>=120 and len(recent)>=120:
            def med(values):
                ordered=sorted(values); middle=len(ordered)//2
                return ordered[middle] if len(ordered)%2 else (ordered[middle-1]+ordered[middle])/2
            old_spread,new_spread=med([x[0] for x in prior]),med([x[0] for x in recent])
            old_depth,new_depth=med([x[1] for x in prior]),med([x[1] for x in recent])
            depth_drop=max(0,(old_depth-new_depth)/old_depth) if old_depth>0 else 0
            spread_rise=max(0,new_spread/old_spread-1) if old_spread>0 else 0
            components['liquidity']=min(100,max(depth_drop/.8,spread_rise/3)*100)
        if current and current['cvd'] is not None and current['volume']>0:
            components['pressure']=max(0,min(100,50-50*current['cvd']/current['volume']))
        token=self.store.hourly_range(venue,closed-week)
        btc=self.store.hourly_range(f"{venue}:BTC",closed-week)
        relative=relative_performance(token,btc,now)
        performance=relative['periods'].get('7d')
        if performance and not relative['stale']:
            components['relative']=max(0,min(100,50-performance['relative_pp']*2))
        return components

    def render(self,results):
        self.busy=False
        if self.stopped:return
        now=int(time.time()*1000)
        self.busy=False; self.tree.delete(*self.tree.get_children()); errors=[]
        try: amount=float(self.amount.get()); fee=float(self.fee.get())
        except ValueError: amount,fee=10000,0.1
        for name,m,bids,activity,daily,error,trade_error in results:
            if error:
                self.tree.insert('', 'end',values=(name,'ŠEDÁ',*(['N/A']*(len(self.tree['columns'])-2))),tags=('ŠEDÁ',))
                errors.append(f"{name}: {error}")
                continue
            try:
                sim=simulate_sell(bids,amount,fee); sell=f"{sim['net']:.2f} / {sim['slippage_pct']:.3f}%"
                self.store.add_sell_simulation(now,name,amount,sim)
            except Exception:
                sim=None; sell="N/A"
            bid1=m.bid_depth['1']; ask1=m.ask_depth['1']
            candle_activity=self.store.four_hour_activity(name,now)
            if trade_error and candle_activity.get('source')!='burzovní 4h svíčky':candle_activity={**candle_activity,'state':'ŠEDÁ','current':None,'previous':None,'change_pct':None}
            state=candle_activity['state']
            cur4=candle_activity['current']; prev4=candle_activity['previous']; pct4=candle_activity['change_pct']
            change4=(f'{pct4:+.1f}' if pct4 is not None else 'nová aktivita z 0' if state=='ZELENÁ' else 'N/A')
            signal=str(candle_activity['end']); alert_source=f'ACTIVITY4H:{name}'
            self.store.clear_alerts(alert_source,[signal] if state in ('ORANŽOVÁ','ČERVENÁ') else [])
            if state in ('ORANŽOVÁ','ČERVENÁ'):
                start=datetime.fromtimestamp(candle_activity['start']/1000,timezone.utc).strftime('%d.%m %H:%M')
                end=datetime.fromtimestamp(candle_activity['end']/1000,timezone.utc).strftime('%d.%m %H:%M')
                msg=f'Počet obchodů 4h: {prev4} → {cur4} ({change4} %). Uzavřená UTC svíčka {start}–{end} proti předchozím 4h. Zdroj: {name} {candle_activity.get('source','trade feed')}; úplné uzavřené intervaly.'
                if self.store.alert(now,alert_source,state,msg,signal=signal):
                    self.say(f'[{name}] {state}: {msg}'); self.show_toast(f'{self.active_symbol} Watchdog · {name}',msg,state)
            price=(m.bid+m.ask)/2
            hourly=self.store.trade_metrics(name,now-3600_000,now) if not trade_error else None
            def trade_value(metric,key,formatted=False):
                if metric is None:return 'N/A'
                value=metric[key]
                prefix='≥' if metric.get('saturated') else ''
                return prefix+(f"{value:,.2f}" if formatted else str(value))
            count=(f"≥{activity['count']}" if activity['count']>=1000 else str(activity['count'])) if not trade_error else "N/A"
            if activity.get('aggregate') and not trade_error: count += " agg."
            empty=f"{activity['empty_minute_pct']:.1f} %" if not trade_error and not activity.get('saturated') else "N/A"
            cvd=f"{daily['cvd']:.2f}" if daily.get('cvd') is not None and not trade_error else "N/A"
            vol=("≥" if activity.get('saturated') else "")+f"{activity['volume']:.2f}" if not trade_error else "N/A"
            last_ts=daily.get('last_ts')
            last_trade=f"{max(0,(now-last_ts)/1000):.0f} s" if last_ts is not None and not trade_error else ("> 24 h" if not trade_error else "N/A")
            count1h=trade_value(hourly,'count')
            count24=trade_value(daily,'count')
            volume24=trade_value(daily,'volume',True)
            self.tree.insert('', 'end',values=(name,state,f"{price:.8g}",f"{m.spread_pct:.4f}",f"{bid1:.2f}",f"{ask1:.2f}",cur4 if cur4 is not None else 'N/A',prev4 if prev4 is not None else 'N/A',change4,count,count1h,count24,empty,vol,volume24,cvd,last_trade,"čerstvá",sell),tags=(state,))
            if trade_error:
                if self.last_trade_errors.get(name)!=trade_error:self.say(f"[{name}] Obchodní aktivita nedostupná: {trade_error}")
                self.last_trade_errors[name]=trade_error
            else:self.last_trade_errors.pop(name,None)
        for name,_,_,_,_,error,_ in results:
            if error:continue
            token=self.store.hourly_range(name,now-90*86_400_000); btc=self.store.hourly_range(f"{name}:BTC",now-90*86_400_000)
            rel=relative_performance(token,btc,now)
            period=rel['periods'].get('7d')
            threshold=float(self.cfg.get('thresholds',{}).get('relative_underperformance_pp',10))
            critical=float(self.cfg.get('thresholds',{}).get('critical_relative_underperformance_pp',30))
            signal_active=period is not None and not rel['stale'] and period['relative_pp']<=-threshold
            signal='7d_underperformance'
            key=f"{name}|{signal}"
            if signal_active:
                self.relative_streaks[key]=self.relative_streaks.get(key,0)+1
                msg=(f"{self.active_symbol} za 7 dní zaostalo proti BTC o {period['relative_pp']:.1f} procentního bodu. "
                     f"{self.active_symbol} {period['token_pct']:+.1f} %, BTC {period['btc_pct']:+.1f} %. Referenční rozdíl 0 p. b.; "
                     "zdroj: spárované hodinové spot svíčky. Jistota nízká až střední; ceny mohou být při malé aktivitě zastaralé.")
                state='ČERVENÁ' if period['relative_pp']<=-critical else 'ŽLUTÁ'
                if (state=='ČERVENÁ' or self.relative_streaks[key]>=3) and self.store.alert(now,f"RELATIVE:{name}",state,msg,signal=signal):
                    self.say(f"[BTC srovnání {name}] {state}: {msg}")
                    self.show_toast(f"{self.active_symbol} Watchdog · BTC srovnání · {name}",msg,state)
            else:self.relative_streaks.pop(key,None)
            self.store.clear_alerts(f"RELATIVE:{name}",[signal] if signal_active else [])
            closed_hour=(now//3_600_000)*3_600_000
            current_hour=self.store.trade_window_metrics(name,closed_hour-3_600_000,closed_hour,asof_ms=now)
            seasonal_signals=[]
            if current_hour:
                seasonal_drop=float(self.cfg.get('thresholds',{}).get('seasonal_activity_drop_percent',50))/100
                for metric,label in (("trade_count","počet obchodů"),("quote_volume","objem")):
                    baseline=self.store.trade_seasonal_baseline(name,closed_hour-3_600_000,metric)
                    value=current_hour['count'] if metric=='trade_count' else current_hour['volume']
                    if baseline is None or baseline<=0 or value>baseline*(1-seasonal_drop):continue
                    signal=f"{metric}_seasonal_drop"; seasonal_signals.append(signal)
                    key=f"{name}|{signal}"; self.seasonal_streaks[key]=self.seasonal_streaks.get(key,0)+1
                    change=(value/baseline-1)*100
                    msg=(f"Hodinový {label} klesl proti mediánu stejné hodiny v týdnu o {change:.1f} %. "
                         f"Aktuálně {value:,.2f}; medián {baseline:,.2f}. Okno: dokončená UTC hodina, srovnání s alespoň 3 odpovídajícími hodinami z období 7–35 dní. "
                         f"Zdroj: veřejný trade feed {name} a lokální hodinová agregace. Jistota nízká až střední; pokrytí historie je ověřeno.")
                    if self.seasonal_streaks[key]>=3 and self.store.alert(now,f"SEASONAL:{name}",'ŽLUTÁ',msg,signal=signal):
                        self.say(f"[Historický trend {name}] ŽLUTÁ: {msg}")
                        self.show_toast(f"{self.active_symbol} Watchdog · trend · {name}",msg,'ŽLUTÁ')
            for key in list(self.seasonal_streaks):
                if key.startswith(name+'|') and key.split('|',1)[1] not in seasonal_signals:self.seasonal_streaks.pop(key,None)
            self.store.clear_alerts(f"SEASONAL:{name}",seasonal_signals)
        trade_feed_errors=sum(bool(x[6]) for x in results)
        if errors or trade_feed_errors:
            self.status.set(f"Aktualizace {datetime.now().strftime('%H:%M:%S')} · {len(errors)} order book/svíčkových zdrojů a {trade_feed_errors} trade feedů nedostupných")
            for e in errors:
                name,_,message=e.partition(': ')
                if self.last_errors.get(name)!=message: self.say(f"API nedostupné: {e}")
                self.last_errors[name]=message
        else:self.status.set(f"Poslední úspěšná aktualizace {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}")
        if not errors:self.last_errors.clear()
        if not self.backfill_running:
            self.backfill_running=True
            threading.Thread(target=self.backfill_history,args=(self.active_symbol,self.store,self.venues.copy()),daemon=True).start()
        self.draw_history()
        cvd_rows=[]
        hour_ms=3_600_000; closed_hour=(now//hour_ms)*hour_ms
        for name in self.venues:
            h1=self.store.trade_window_metrics(name,closed_hour-hour_ms,closed_hour,asof_ms=now)
            d1=self.store.trade_window_metrics(name,closed_hour-24*hour_ms,closed_hour,asof_ms=now)
            d7=self.store.trade_window_metrics(name,closed_hour-7*24*hour_ms,closed_hour,asof_ms=now)
            d30=self.store.trade_window_metrics(name,closed_hour-30*24*hour_ms,closed_hour,asof_ms=now)
            candles=self.store.hourly_range(name,closed_hour-30*24*hour_ms)
            prices=[]
            divergences=[]
            negative_cvd=[]
            for days,window,metric in ((7,7*24*hour_ms,d7),(30,30*24*hour_ms,d30)):
                if metric and metric.get('cvd') is not None and metric['cvd']<0:
                    prices.append(f"{days}d negativní CVD")
                    negative_cvd.append((days,metric['cvd']))
                start=closed_hour-window
                window_rows=[r for r in candles if start<=r['ts']<closed_hour and r['close']]
                if metric and len(window_rows)>=window/hour_ms*.9 and window_rows[-1]['ts']>=closed_hour-2*hour_ms and window_rows[-1]['ts']-window_rows[0]['ts']>=window*.9:
                    old_price=float(window_rows[0]['close']); current_price=float(window_rows[-1]['close'])
                    delta=(current_price/old_price-1)*100
                    direction=detect_cvd_divergence(delta,metric['cvd'])
                    if direction:
                        div_label='medvědí' if direction=='bearish' else 'býčí'
                        prices.append(f"{days}d {div_label} divergence")
                        divergences.append((days,direction,old_price,current_price,delta,metric['cvd']))
            active_cvd=[]
            for days,direction,old_price,current_price,delta,cvd_value in divergences:
                signal=f"{days}d_{direction}"
                active_cvd.append(signal)
                key=f"{name}|{signal}"; self.cvd_streaks[key]=self.cvd_streaks.get(key,0)+1
                div_label='medvědí' if direction=='bearish' else 'býčí'
                msg=(f"{days}denní {div_label} divergence ceny a CVD. Cena: {old_price:.8g} → {current_price:.8g} USDT ({delta:+.1f} %); "
                     f"CVD: {cvd_value:+,.2f} USDT. Zdroj: hodinové svíčky a veřejný trade feed {name}; historie je úplná a čerstvá. "
                     "Jistota nízká až střední; divergence není sama o sobě potvrzením distribuce.")
                if self.cvd_streaks[key]>=3 and self.store.alert(now,f"CVD:{name}",'ŽLUTÁ',msg,signal=signal):
                    self.say(f"[CVD {name}] ŽLUTÁ: {msg}")
                    self.show_toast(f"{self.active_symbol} Watchdog · CVD · {name}",msg,'ŽLUTÁ')
            for days,value in negative_cvd:
                signal=f"{days}d_negative_cvd"; active_cvd.append(signal)
                key=f"{name}|{signal}"; self.cvd_streaks[key]=self.cvd_streaks.get(key,0)+1
                msg=(f"Negativní CVD za {days} dní: {value:+,.2f} USDT (referenční hodnota 0; procentní změna není definována). "
                     f"Zdroj: úplné hodinové součty veřejného trade feedu {name}. Jistota střední; CVD není důkaz prodeje konkrétního držitele.")
                if self.cvd_streaks[key]>=3 and self.store.alert(now,f"CVD:{name}",'ŽLUTÁ',msg,signal=signal):
                    self.say(f"[CVD {name}] ŽLUTÁ: {msg}")
                    self.show_toast(f"{self.active_symbol} Watchdog · CVD · {name}",msg,'ŽLUTÁ')
            for key in list(self.cvd_streaks):
                if key.startswith(name+'|') and key.split('|',1)[1] not in active_cvd:self.cvd_streaks.pop(key,None)
            self.store.clear_alerts(f"CVD:{name}",active_cvd)
            def fmt(metric):
                return "N/A" if metric is None or metric.get('cvd') is None else f"{metric['cvd']:+,.0f} USDT"
            cvd_rows.append(f"{name}: 1h {fmt(h1)} · 24h {fmt(d1)} · 7d {fmt(d7)} · 30d {fmt(d30)}" + (" · " + ", ".join(prices) if prices else ""))
        self.details.refresh()

    def backfill_history(self,symbol,store,venues):
        days=max(90,int(self.cfg.get('history_days',90)))
        current=int(time.time()*1000); hour=3_600_000
        end=(current//hour)*hour-1  # only request fully closed hourly candles
        floor=((current-days*24*3600*1000)//hour)*hour; total=0
        for name,venue in venues.items():
            if self.stopped:break
            try:
                last=store.hourly_latest(name)
                start=max(floor,last+3_600_000 if last else floor)
                if start<end:
                    rows=venue.historical_candles(start,end)
                    store.hourly_candles(name,rows); total+=len(rows)
            except Exception as e:
                self.root.after(0,lambda n=name,err=str(e):self.say(f"Historický backfill {n} nedostupný: {err}"))
            try:
                btc_name=f"{name}:BTC"; last_btc=store.hourly_latest(btc_name)
                btc_start=max(floor,last_btc+3_600_000 if last_btc else floor)
                if btc_start<end:
                    rows=venue.historical_btc_candles(btc_start,end)
                    store.hourly_candles(btc_name,rows); total+=len(rows)
            except Exception as e:
                self.root.after(0,lambda n=name,err=str(e):self.say(f"BTC benchmark {n} nedostupný: {err}"))
        self.root.after(0,lambda:self.say(f"{symbol}: historický backfill uložil {total} nových hodinových svíček; cíl {days} dní. Chybějící trhy zůstávají N/A."))
        self.root.after(0,self.draw_history)
        self.backfill_running=False

    def export(self):
        out=ROOT/'exports'/self.active_symbol.lower(); self.store.export(out)
        now=int(time.time()*1000); lines=[f"{self.active_symbol} Watchdog – lokální přehled",f"Vygenerováno UTC: {datetime.now(timezone.utc).isoformat()}","", "Trhy (veřejné spot API; věk dat se počítá od poslední lokální aktualizace):"]
        for name,item in self.latest.items():
            m,bids,updated,error=item; age=max(0,(now-updated)/1000)
            lines.append(f"\n{name}: věk dat {age:.0f} s"+(f"; chyba order booku: {error}" if error else ""))
            if m is None:lines.append("  Cena, spread, hloubka a simulace: N/A"); continue
            lines.append(f"  Mid cena {((m.bid+m.ask)/2):.8g} USDT; spread {m.spread_pct:.4f}%; bid/ask hloubka 1% {m.bid_depth['1']:.2f}/{m.ask_depth['1']:.2f} USDT")
            activity4=self.store.four_hour_activity(name,now)
            lines.append(f"  Barva 4h: {activity4['state']}; předchozí {activity4['previous']}, aktuální {activity4['current']}, změna {activity4['change_pct']} %; UTC konec {activity4['end']}")
            activity=self.store.trade_metrics(name,now-15*60_000,now)
            daily=self.store.trade_metrics(name,now-24*3600_000,now)
            if self.last_trade_errors.get(name):lines.append(f"  Obchodní metriky: N/A; chyba feedu: {self.last_trade_errors[name]}")
            else:
                lines.append(f"  Obchody 15m/24h: {activity['count']}/{daily['count']}; objem 15m/24h: {activity['volume']:.2f}/{daily['volume']:.2f} USDT; bezobchodové minuty 15m: {activity['empty_minute_pct']:.1f}%; poslední obchod: {daily['last_ts'] if daily['last_ts'] is not None else 'žádný v 24h'}")
                lines.append(f"  CVD 24h: {daily['cvd'] if daily['cvd'] is not None else 'N/A (neznámá strana agresora nebo limit feedu)'} USDT")
                candle_activity=self.store.candle_activity_metrics(name,now-24*3600_000,now,asof_ms=now)
                if candle_activity:
                    lines.append(f"  Svíčky při ověřeném pokrytí: {candle_activity['candles']}; bez obchodu {candle_activity['no_trade']} ({candle_activity['no_trade_pct']:.1f}%); nejdelší souvisle bez obchodů {candle_activity['longest_no_trade_seconds']/60:.0f} min; bez pohybu ceny {candle_activity['longest_no_price_move_seconds']/60:.0f} min")
                else:lines.append("  Svíčková klasifikace: N/A (trade-feed pokrytí neúplné nebo zastaralé)")
            components=self.risk_components(name,now); score,domains=combine_risk_score(components)
            lines.append(f"  Rizikové skóre: {score:.0f}/100" if score is not None else "  Rizikové skóre: N/A")
            lines.append(f"  Pokrytí domén {domains}/4: "+", ".join(f"{key}={'N/A' if value is None else f'{value:.0f}/100'}" for key,value in components.items()))
            candles=self.store.hourly_range(name,now-90*86_400_000); btc=self.store.hourly_range(f"{name}:BTC",now-90*86_400_000)
            relative=relative_performance(candles,btc,now)['periods'].get('7d')
            lines.append(f"  Výkon vůči BTC 7d: {self.active_symbol} {relative['relative_pp']:+.2f} p. b." if relative else "  Výkon vůči BTC 7d: N/A (nedostatečná historie)")
        lines.extend(["", "Upozornění (CSV export obsahuje úplnou historii):"])
        with self.store.lock:
            alerts=self.store.db.execute("SELECT ts,venue,state,message FROM alerts ORDER BY ts DESC LIMIT 20").fetchall()
        lines.extend([f"  {datetime.fromtimestamp(r['ts']/1000,timezone.utc).isoformat()} [{r['state']}] {r['venue']}: {r['message']}" for r in alerts] or ["  Žádná uložená upozornění."])
        lines.extend(["", "Rizikové stavy jsou transparentní heuristiky, nikoli predikce selhání. N/A znamená chybějící nebo nedostatečně pokrytá data. Prodejní výstup je simulace podle právě viditelného order booku."])
        report=out/'report.txt'; report.write_text("\n".join(lines),encoding='utf-8')
        messagebox.showinfo("Export dokončen",f"CSV a textový report byly uloženy do {out}")


class App:
    def __init__(self,root):
        self.root=root; self.style=configure_styles(root); root.title('Universal Watchdog'); root.geometry(f'1200x{min(900,root.winfo_screenheight()-90)}')
        ROOT.mkdir(parents=True,exist_ok=True)
        self.cfg_path=ROOT/'config.json'
        if not self.cfg_path.exists():self.cfg_path.write_text(((ROOT/'config.example.json') if (ROOT/'config.example.json').is_file() else DEFAULT_CONFIG).read_text(encoding='utf-8'),encoding='utf-8')
        self.cfg=json.loads(self.cfg_path.read_text(encoding='utf-8'))
        if self.cfg.get('exchange_catalog_version',1)<2:
            self.cfg['venues']=list(dict.fromkeys([*self.cfg.get('venues',list(VENUES)),'Binance','Kraken','Coinbase']))
            self.cfg['exchange_catalog_version']=2
            self.cfg_path.write_text(json.dumps(self.cfg,ensure_ascii=False,indent=2),encoding='utf-8')
        self.catalog={}; self.entries={}; self.panels={}; self.plus=None
        self.catalog_note=tk.StringVar(value='Načítám seznam veřejných USDT spot trhů…')
        self.tabs=ttk.Notebook(root,style='Watchdog.TNotebook'); self.tabs.pack(fill='both',expand=True,padx=5,pady=5)
        ttk.Label(root,textvariable=self.catalog_note,padding=(8,3)).pack(fill='x')
        self.tabs.bind('<<NotebookTabChanged>>',self.tab_changed)
        configured=self.cfg.get('tokens',[])
        symbols=list(dict.fromkeys(str(s).upper() for s in configured if valid_symbol(s))) or ['']
        for symbol in symbols:self.add_tab(symbol)
        self.add_plus(); self.tabs.select(next(iter(self.entries)))
        cache=ROOT/'data'/'token_catalog.json'
        try:
            data=json.loads(cache.read_text(encoding='utf-8'))
            self.catalog={k:v for k,v in data.items() if valid_symbol(k) and isinstance(v,list)}
            self.catalog_note.set('Používám uložený seznam; ověřuji aktuální dostupnost burz.')
        except (OSError,ValueError,TypeError):pass
        for key in self.entries:self.update_choices(key)
        root.after(0,self.start_saved)
        threading.Thread(target=self.load_catalog,daemon=True).start()
        root.protocol('WM_DELETE_WINDOW',self.close)

    def start_saved(self):
        for key,entry in list(self.entries.items()):
            symbol=entry['variable'].get()
            if symbol:self.start_panel(key,symbol)

    def add_tab(self,symbol=''):
        frame=ttk.Frame(self.tabs); key=str(frame)
        bar=ttk.Frame(frame,padding=(10,7)); bar.pack(fill='x')
        ttk.Label(bar,text='Token (USDT spot):').pack(side='left')
        variable=tk.StringVar(value=symbol)
        combo=ttk.Combobox(style='Watchdog.TCombobox',master=bar,textvariable=variable,width=30,height=22)
        combo.pack(side='left',padx=7)
        ttk.Button(bar,text='Sledovat',command=lambda k=key:self.choose(k)).pack(side='left')
        ttk.Label(bar,text='Piš začátek symbolu: B → BT → BTC.').pack(side='left',padx=10)
        ttk.Button(bar,text='Smazat záložku',command=lambda k=key:self.remove_tab(k)).pack(side='right')
        content=ttk.Frame(frame); content.pack(fill='both',expand=True)
        self.entries[key]={'frame':frame,'variable':variable,'combo':combo,'content':content,'symbol':symbol}
        self.tabs.add(frame,text=symbol or 'Nový token')
        combo.bind('<<ComboboxSelected>>',lambda e,k=key:self.choose(k))
        combo.bind('<Return>',lambda e,k=key:self.choose(k))
        combo.bind('<KeyRelease>',lambda e,k=key:self.filter_choices(k))
        self.update_choices(key)
        return key

    def add_plus(self):
        frame=ttk.Frame(self.tabs); self.plus=str(frame); self.tabs.add(frame,text='+ Přidat token')

    def tab_changed(self,_event=None):
        if self.tabs.select()==self.plus:
            old=self.plus; self.plus=None; self.tabs.forget(old); self.root.nametowidget(old).destroy()
            key=self.add_tab(); self.add_plus(); self.tabs.select(key)
            self.entries[key]['combo'].focus_set()

    def update_choices(self,key):
        entry=self.entries[key]
        entry['combo'].configure(values=sorted(set(self.catalog)|{e['symbol'] for e in self.entries.values() if e['symbol']}))

    def filter_choices(self,key):
        entry=self.entries[key]; query=entry['variable'].get().upper()
        entry['combo'].configure(values=[s for s in sorted(self.catalog) if s.startswith(query)])

    def choose(self,key):
        entry=self.entries[key]; symbol=entry['variable'].get().strip().upper()
        if not valid_symbol(symbol) or symbol not in self.catalog:
            messagebox.showinfo('Token není v seznamu','Vyber token z načteného veřejného seznamu USDT spot párů. Pokud seznam není dostupný, obnov jej příštím spuštěním.'); return
        if symbol==entry['symbol'] and key in self.panels:return
        if key in self.panels:
            messagebox.showinfo('Přidat token','Pro další token použij kartu + Přidat token. Již běžící monitor uchovává historii svého tokenu.'); entry['variable'].set(entry['symbol']); return
        for other,e in self.entries.items():
            if other!=key and e['symbol']==symbol:
                self.tabs.select(other); entry['variable'].set(''); return
        entry['symbol']=symbol; entry['variable'].set(symbol); self.tabs.tab(key,text=symbol)
        self.start_panel(key,symbol); self.save()

    def start_panel(self,key,symbol):
        if key in self.panels:return
        names=[n for n in self.cfg.get('venues',list(VENUES)) if n in VENUES]
        if symbol in self.catalog:names=[n for n in names if n in self.catalog[symbol]]
        self.panels[key]=TokenPanel(self.entries[key]['content'],self,symbol,names)
        self.entries[key]['symbol']=symbol
        self.entries[key]['combo'].configure(state='disabled')

    def remove_tab(self,key):
        if key not in self.entries:return
        panel=self.panels.pop(key,None)
        if panel:
            panel.stopped=True
            self.root.unbind('<MouseWheel>',panel.wheel_binding)
            if panel.after_id:self.root.after_cancel(panel.after_id)
            self.close_retired_store(panel)
        frame=self.entries.pop(key)['frame'];self.tabs.forget(key);frame.destroy()
        if not self.entries:
            old=self.plus;self.tabs.forget(old);self.root.nametowidget(old).destroy();self.plus=None
            new=self.add_tab();self.add_plus();self.tabs.select(new)
        else:
            selected=self.tabs.select()
            if selected==self.plus or not selected:self.tabs.select(next(iter(self.entries)))
        self.save()

    def close_retired_store(self,panel):
        if panel.busy or panel.backfill_running:
            self.root.after(500,lambda:self.close_retired_store(panel))
        else:panel.store.close()

    def save(self):
        self.cfg['tokens']=[e['symbol'] for e in self.entries.values() if e['symbol']]
        self.cfg_path.write_text(json.dumps(self.cfg,ensure_ascii=False,indent=2),encoding='utf-8')

    def load_catalog(self):
        try:
            catalog=available_spot_tokens()
            path=ROOT/'data'/'token_catalog.json'; path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(catalog),encoding='utf-8')
            self.root.after(0,lambda:self.apply_catalog(catalog))
        except Exception as exc:
            self.root.after(0,lambda error=str(exc):self.catalog_note.set(f'Seznam tokenů: nedostupný ({error}). Uložené tokeny zůstávají sledované.'))

    def apply_catalog(self,catalog):
        self.catalog=catalog
        for key,panel in self.panels.items():
            symbol=panel.active_symbol
            names=[n for n in self.cfg.get('venues',list(VENUES)) if n in catalog.get(symbol,())]
            panel.pending_venues=make_venues(symbol,'USDT',names)
        for key in self.entries:self.update_choices(key)
        self.catalog_note.set(f'{len(catalog)} symbolů z veřejných USDT spot trhů MEXC / Bitget / Gate.io / Binance / Kraken / Coinbase. Sběr běží na všech přidaných kartách.')

    def close(self):
        self.save()
        for panel in self.panels.values():
            panel.stopped=True
            if panel.after_id:self.root.after_cancel(panel.after_id)
        self.root.destroy()


def valid_symbol(value):
    import re
    return re.fullmatch(r'[A-Z0-9]{1,20}',str(value).upper()) is not None


def main():
    root=tk.Tk(); App(root); root.mainloop()
