"""Readable value fields for the selected venue, without packed prose rows."""
import time
import tkinter as tk
from tkinter import ttk
from .core import relative_performance, combine_risk_score


class MetricDetails(ttk.LabelFrame):
    def __init__(self,parent,owner):
        super().__init__(parent,style='Watchdog.TLabelframe',text='Podrobné údaje — hodnoty a vysvětlivky',padding=8)
        self.owner=owner;self.values={};self.groups=[]
        bar=ttk.Frame(self);bar.pack(fill='x',pady=(0,5))
        ttk.Label(bar,text='Burza:').pack(side='left')
        self.venue=tk.StringVar(value=next(iter(owner.venues),''))
        self.selector=ttk.Combobox(style='Watchdog.TCombobox',master=bar,textvariable=self.venue,values=tuple(owner.venues),state='readonly',width=15)
        self.selector.pack(side='left',padx=6);self.selector.bind('<<ComboboxSelected>>',lambda _:self.refresh())
        self.status=tk.StringVar(value='Čeká na první načtení')
        ttk.Label(bar,textvariable=self.status,wraplength=700).pack(side='left',padx=8)
        self.tabs=ttk.Notebook(self,style='Watchdog.TNotebook');self.tabs.pack(fill='both',expand=True)
        liquidity=[('cross','Rozdíl cen mezi dostupnými burzami (%) — vyžaduje alespoň dvě aktuální knihy.'),('share','Podíl této burzy na viditelné nákupní hloubce do 1 % (%).'),('bid','Nákupní objednávky do 1 % od středové ceny (USDT).'),('ask','Prodejní objednávky do 1 % od středové ceny (USDT).')]+[(f'ratio{band}',f'Poměr nákupní / prodejní likvidity do {band} %. Nad 1 převažují nákupní objednávky.') for band in ('0.5','1','2','5','10')]
        risk=[('risk','Celkové orientační rizikové skóre 0–100; vyšší = větší zhoršení.'),('coverage','Počet datově pokrytých oblastí ze čtyř. Chybějící údaje nesnižují riziko.')]+[(f'risk_{key}',label+' — dílčí skóre 0–100.') for key,label in (('activity','Obchodní aktivita'),('liquidity','Likvidita'),('pressure','Prodejní tlak'),('relative','Relativní výkon vůči BTC'))]
        benchmark=[]
        for period,title in (('24h','24 hodin'),('7d','7 dní'),('30d','30 dní'),('90d','90 dní')):
            benchmark.extend([(f'{period}_token',f'Token za {title} — změna ceny (%).'),(f'{period}_btc',f'BTC za {title} — změna ceny (%).'),(f'{period}_diff',f'Rozdíl token − BTC za {title} (procentní body). Kladně = token je silnější.')])
        benchmark.append(('correlation','Korelace změn cen za 30 dní (−1 až +1). Blíže +1 = ceny se pohybují podobně.'))
        cvd=[(f'cvd_{period}',f'CVD za {title} (USDT): agresivní nákupy minus agresivní prodeje. Záporně = převažují prodeje.') for period,title in (('1h','1 hodinu'),('24h','24 hodin'),('7d','7 dní'),('30d','30 dní'))]
        activity=[('trade_count','Počet obchodů / printů za posledních 15 minut. ≥ označuje dolní mez.'),('trade_volume','Zobchodovaný objem za posledních 15 minut (USDT).'),('median_size','Typická velikost obchodu — medián za 15 minut (USDT).'),('avg_size','Průměrná velikost obchodu za 15 minut (USDT).'),('median_gap','Medián mezery mezi obchody za 15 minut (sekundy).'),('avg_gap','Průměr mezery mezi obchody za 15 minut (sekundy).'),('max_gap','Nejdelší mezera bez obchodu za 15 minut (sekundy).'),('empty15','Podíl 15min intervalů bez obchodů v posledních 24 hodinách (%).'),('max_gap24','Nejdelší mezera bez obchodu v posledních 24 hodinách (minuty).'),('candles','Počet minutových svíček s ověřeným počtem obchodů za 24 hodin.'),('silent','Z ověřených svíček: podíl bez jediného obchodu (%).'),('one','Z ověřených svíček: počet s jedním obchodem.'),('same','Z ověřených svíček: více obchodů za stejnou cenu.'),('moving','Z ověřených svíček: počet s pohybem ceny.'),('flat','Z obchodovaných svíček: podíl bez pohybu ceny (%).'),('silence_run','Nejdelší souvisle bez obchodů — ověřená minuta (minuty).'),('flat_run','Nejdelší souvisle bez cenového pohybu (minuty).')]
        for title,fields,note in [('Likvidita',liquidity,'Poměr 1 znamená stejnou hodnotu nákupních a prodejních objednávek. Hloubka zahrnuje jen viditelné objednávky.'),('Riziko',risk,'Heuristické skóre není pravděpodobnost selhání. Celkový údaj vyžaduje alespoň dvě pokryté oblasti.'),('Token vs. BTC',benchmark,'Srovnávají se odpovídající hodinové ceny. Zastaralá historie zůstává označená; N/A znamená chybějící historii.'),('CVD',cvd,'Počítá se pouze z uzavřených hodin a úplného čerstvého feedu se známou stranou agresora. Kraken tuto stranu zatím nemá ověřenou; MEXC používá agregované printy.'),('Obchodní aktivita',activity,'N/A = chybí údaje nebo spolehlivé pokrytí feedu. MEXC print může sdružovat více jednotlivých plnění. Cena bez pohybu neznamená automaticky nulový počet obchodů.')]:
            self.build_group(title,fields,note)

    def build_group(self,title,fields,note):
        tab=ttk.Frame(self.tabs);self.tabs.add(tab,text=title)
        ttk.Label(tab,text=note,wraplength=1050,justify='left',padding=(6,4)).pack(fill='x')
        area=ttk.Frame(tab);area.pack(fill='both',expand=True)
        canvas=tk.Canvas(area,height=165,highlightthickness=0)
        scroll=ttk.Scrollbar(area,orient='vertical',command=canvas.yview);canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
        body=ttk.Frame(canvas);body._scroll_canvas=canvas
        window=canvas.create_window(0,0,window=body,anchor='nw');rows=[]
        for key,description in fields:
            frame=ttk.Frame(body,padding=(5,4));variable=tk.StringVar(value='N/A');self.values[key]=variable
            box=ttk.Entry(style='Watchdog.TEntry',master=frame,textvariable=variable,width=18,state='readonly',justify='right',font=('Segoe UI',10,'bold'))
            box.pack(side='left',padx=(0,10));label=ttk.Label(frame,text=description,wraplength=330,justify='left');label.pack(side='left',fill='x',expand=True)
            rows.append((frame,label))
        layout={'columns':None,'width':None}
        def resize(event):
            width=max(event.width,260);columns=2 if width>=850 else 1
            canvas.itemconfigure(window,width=width)
            if layout['columns']!=columns:
                for i,(frame,label) in enumerate(rows):frame.grid(row=i//columns,column=i%columns,sticky='nsew')
                body.columnconfigure(0,weight=1);body.columnconfigure(1,weight=1 if columns==2 else 0)
                layout['columns']=columns
            if layout['width']!=width:
                for _,label in rows:label.configure(wraplength=max(110,width//columns-205))
                layout['width']=width
        canvas.bind('<Configure>',resize);body.bind('<Configure>',lambda _:canvas.configure(scrollregion=canvas.bbox('all')))
        self.groups.append((canvas,rows))

    def refresh(self):
        owner=self.owner;now=int(time.time()*1000)
        self.selector.configure(values=tuple(owner.venues))
        if self.venue.get() not in owner.venues:self.venue.set(next(iter(owner.venues),''))
        venue=self.venue.get()
        for variable in self.values.values():variable.set('N/A')
        if not venue:self.status.set('Žádná dostupná burza');return
        latest=owner.latest.get(venue);stale=latest is None or latest[3] is not None or now-latest[2]>max(180000,int(owner.cfg.get('refresh_seconds',60))*3000)
        self.status.set(f'{venue} · '+('aktuální tržní data nedostupná' if stale else 'hodnoty z posledního načtení'))
        def put(key,value,decimals=2,signed=False):
            if value is not None:self.values[key].set(f'{value:+,.{decimals}f}' if signed else f'{value:,.{decimals}f}')
        books=[(name,item[0]) for name,item in owner.latest.items() if item[0] is not None and item[3] is None and now-item[2]<=180000]
        if not stale:
            m=latest[0];total=sum(b.bid_depth.get('1',0) for _,b in books)
            mids=[(b.bid+b.ask)/2 for _,b in books]
            if len(mids)>1 and sum(mids)>0:put('cross',(max(mids)-min(mids))/(sum(mids)/len(mids))*100,3)
            if total>0:put('share',m.bid_depth['1']/total*100,1)
            put('bid',m.bid_depth.get('1'));put('ask',m.ask_depth.get('1'))
            for band in ('0.5','1','2','5','10'):
                bid=m.bid_depth.get(band);ask=m.ask_depth.get(band)
                if bid is not None and ask is not None and ask>0:put('ratio'+band,bid/ask)
            components=owner.risk_components(venue,now);score,domains=combine_risk_score(components)
            if score is not None:self.values['risk'].set(f'{score:.0f} / 100')
            self.values['coverage'].set(f'{domains} / 4')
            for key,value in components.items():put('risk_'+key,value,0)
        relative=relative_performance(owner.store.hourly_range(venue,0),owner.store.hourly_range(venue+':BTC',0),now)
        for period,data in relative['periods'].items():
            if data:
                put(period+'_token',data['token_pct'],1,True);put(period+'_btc',data['btc_pct'],1,True);put(period+'_diff',data['relative_pp'],1,True)
        put('correlation',relative['correlation_30d'])
        if relative['stale'] and relative['points']:self.status.set(self.status.get()+' · pozor: cenová historie BTC porovnání starší než 2 h')
        feed_error=owner.last_trade_errors.get(venue)
        if feed_error:self.status.set(self.status.get()+' · trade feed nedostupný')
        hour=3_600_000;closed=now//hour*hour
        for period,hours in (('1h',1),('24h',24),('7d',168),('30d',720)):
            value=owner.store.trade_window_metrics(venue,closed-hours*hour,closed,asof_ms=now)
            if value and not feed_error:put('cvd_'+period,value.get('cvd'),0,True)
        if stale or owner.last_trade_errors.get(venue):return
        recent=owner.store.trade_metrics(venue,now-900000,now);daily=owner.store.trade_metrics(venue,now-86400000,now)
        self.values['trade_count'].set(('≥' if recent.get('saturated') else '')+str(recent['count']))
        self.values['trade_volume'].set(('≥' if recent.get('saturated') else '')+f"{recent['volume']:,.2f}")
        for key,source in (('median_size','median_quote_size'),('avg_size','avg_quote_size')):put(key,recent.get(source))
        if not recent.get('saturated'):
            for key,source in (('median_gap','median_gap'),('avg_gap','mean_gap'),('max_gap','max_gap')):put(key,recent.get(source),1)
        if not daily.get('saturated'):
            put('empty15',daily.get('empty_15m_pct'),1)
            if daily.get('max_gap') is not None:put('max_gap24',daily['max_gap']/60,1)
        activity=owner.store.candle_activity_metrics(venue,now-86400000,now,asof_ms=now)
        if activity:
            for key,source in (('candles','candles'),('silent','no_trade_pct'),('one','one_trade'),('same','multiple_same_price'),('moving','price_movement'),('flat','flat_price_pct')):put(key,activity.get(source),1 if key in ('silent','flat') else 0)
            put('silence_run',activity['longest_no_trade_seconds']/60,0);put('flat_run',activity['longest_no_price_move_seconds']/60,0)
