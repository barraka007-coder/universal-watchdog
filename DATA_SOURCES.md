# Veřejné zdroje

Veškerá tržní data pocházejí z veřejných spotových API, bez klíčů.

| Burza | Katalog | Tržní údaje |
|---|---|---|
| MEXC | /api/v3/exchangeInfo | /api/v3/depth, /api/v3/klines (1m a 60m), /api/v3/aggTrades |
| Bitget | /api/v2/spot/public/symbols | /api/v2/spot/market/orderbook, candles, fills-history; /api/v3/market/history-candles |
| Gate.io | /api/v4/spot/currency_pairs | /api/v4/spot/order_book, candlesticks, trades |

- MEXC dokumentace: https://mexcdevelop.github.io/apidocs/spot_v3_en/
- Bitget dokumentace: https://www.bitget.com/legacy-docs/classic/spot/market/Get-Symbols
- Gate dokumentace: https://www.gate.com/docs/developers/apiv4/en/spot/

Katalog přijímá aktivní USDT spot páry. Burzovní symboly samy nepotvrzují on-chain identitu. Data se ukládají do oddělených SQLite databází. OHLCV ceny nejsou zdrojem přesného počtu obchodů. MEXC veřejný feed obsahuje agregované printy; Gate nemá ověřenou stranu agresora pro CVD. U dosaženého limitu 1000 záznamů nelze prokázat úplné pokrytí. Skutečná nula se použije pouze při doloženém pokrytí feedu. Barva počtu obchodů vyžaduje dva celé uzavřené UTC 4h intervaly; chybějící data jsou šedá.

Živá kontrola 10. 12. 2026 mimo síťový sandbox potvrdila všechny katalogy a krátké dotazy na knihy, obchody a svíčky ETH/SOL i BTC benchmark. Nebyl tím ověřen celý 90denní backfill. V sandboxu může přímé DNS selhávat.

## Nové burzy a živá kontrola

| Burza | Katalog | Data | Omezení |
|---|---|---|---|
| Binance | https://data-api.binance.vision/api/v3/exchangeInfo | /api/v3/depth, /trades, /klines; klines 1m/1h/4h a skutečný count | Pouze TRADING, spot a USDT; veřejné raw fills místo agregovaného countu |
| Kraken | https://api.kraken.com/0/public/AssetPairs | /Depth, /Trades, /OHLC interval=1/60/240 | OHLC max 720 uzavřených svíček; aktuální svíčka se pro barvy vyřazuje; XBT se mapuje na BTC |
| Coinbase | https://api.exchange.coinbase.com/products | /products/{TOKEN-USDT}/book?level=2, /trades?limit=1000, /candles | Pouze online bez trading_disabled; OHLC neposkytuje quote objem ani počet obchodů; history po max 300 svíčkách |

- Binance veřejná market data: https://developers.binance.com/en/docs/products/spot/rest-api
- Kraken OHLC: https://docs.kraken.com/api-reference/market-data/get-ohlc-data
- Kraken trades: https://docs.kraken.com/api-reference/market-data/get-recent-trades
- Coinbase trades a maker side: https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-trades
- Coinbase candles: https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles

10. 12. 2026: sjednocený živý katalog měl při kontrole 5662 symbolů. Nové zdroje nabízely 537 aktivních USDT párů Binance, 44 Kraken a 18 Coinbase; počty nejsou pevné. Pro ETH a SOL na všech třech nových burzách ověřeny knihy, minutové svíčky, obchody, krátká hodinová historie a BTC benchmark. Binance a Kraken skutečně vrátily uzavřené 4h svíčky s count; ty byly ověřeny i přes lokální SQLite výpočet barev. Kompletní 90denní backfill nebyl tímto testem ověřen.
