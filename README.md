# Universal Watchdog

[English](README.md) | [Česky](README.cs.md)

A lightweight desktop monitor for **public cryptocurrency spot markets**. Track liquidity and trading activity across exchanges, compare a token with BTC, and inspect how a position might sell through the visible order book.

**Windows first · Python 3.12+ · Tkinter + SQLite · No runtime Python dependencies · No API keys · No order execution**

> Early preview **0.2.0**. The interface is currently in Czech. This repository contains source code, not a standalone Windows executable.

## What it does

- Monitor multiple token tabs at once; start with one empty tab, search by symbol prefix, and add or close tabs.
- Discover active **USDT spot pairs** from MEXC, Bitget, Gate.io, Binance, Kraken and Coinbase.
- Display bid/ask prices, spread, visible depth at 0.5%, 1%, 2%, 5% and 10%, depth ratios and cross-exchange concentration.
- Simulate selling a chosen token amount through current bids, including configurable fees and unfilled quantity.
- Track public trades, volume, trade sizes, gaps, inactivity and CVD where reliable aggressor-side data is available.
- Compare price history with BTC; select separate chart views for price, spread, bid depth, sell slippage or token/BTC ratio.
- Explain detailed values in separate fields with units and adjacent descriptions.
- Keep per-token SQLite history, restore tabs on restart, deduplicate alerts, and export CSV plus a text report.

## Quick start on Windows

1. Install **Python 3.12 or newer** with Tcl/Tk support and make it available as `python`.
2. Download this repository as a ZIP and extract it, or clone it with GitHub Desktop.
3. Open the extracted folder and run **`Start_Universal_Watchdog.bat`**. The Czech launcher **`Spustit_Universal_Watchdog.bat`** does the same.
4. In the first empty tab, type a symbol prefix or use the dropdown, then select **Sledovat**. Use **+ Přidat token** for another tab.

From a terminal in the project folder:

```powershell
python --version
python -m universal_watchdog
```

Running directly from source needs no `pip install`. A writable folder and internet access to the exchanges are required. If the Python command fails, check your installation and PATH. `python -m tkinter` should open a small test window.

You can also install the package in a virtual environment with `python -m pip install .` and launch `universal-watchdog`. The package does not install Tcl/Tk; it must already be provided by your Python installation.

## Understanding the activity colors

Each exchange row compares the trade count of the **last completed 4-hour UTC candle** with the preceding completed 4-hour candle. The unfinished candle and the 15-minute figures do not change the row color.

| Color | Trade-count change |
|---|---|
| Green | More than +50% |
| Yellow | From −50% to +50%, inclusive |
| Orange | Below −50%, down to −80% inclusive |
| Red | Below −80% |
| Gray | Missing, stale or insufficiently covered data |

UTC boundaries are 00:00, 04:00, 08:00, 12:00, 16:00 and 20:00. A verified 0 → positive count is green with an undefined percentage; 0 → 0 is yellow. Binance and Kraken supply counts directly in their 4h candles. Other feeds need continuous local coverage of both windows and may initially stay gray. Capped responses or gaps must not be interpreted as zero trading.

## Reading the chart

The default view, **Cena tokenu a BTC (index 100)**, starts both prices at 100 at their common first observation in the visible range. **110 means +10%; 90 means −10%.** A solid line is the token, a dashed line is BTC. Chart colors identify exchanges, independently of table activity colors.

The **Zobrazit** dropdown switches to a single measure with its own units: token price in USDT, spread in %, bid depth in USDT, sell slippage in %, or token/BTC ratio. Hover for values, use the mouse wheel to zoom, and drag to pan. Zooming or changing the visible range rebases an indexed comparison.

Below the chart, select an exchange and a detail tab: **Likvidita**, **Riziko**, **Token vs. BTC**, **CVD** or **Obchodní aktivita**. Each field includes an explanation and unit; N/A indicates unavailable or insufficiently covered data.

## Settings, storage and privacy

On first launch, `config.example.json` is copied to local `config.json`. Change the refresh interval, fee, simulated position size, history and retention settings there. The default order-book refresh interval is 60 seconds.

| Location when running from source | Contents |
|---|---|
| `config.json` | Local settings and selected token tabs |
| `data/token_catalog.json` | Cached public market catalogue |
| `data/tokens/<symbol>_watchdog.sqlite3` | Per-token data and alert history |
| `exports/<symbol>/` | CSV files and `report.txt` |

A package installation stores these files under `%LOCALAPPDATA%\UniversalWatchdog` on Windows (or `~/.local/share/UniversalWatchdog` elsewhere). Source runs keep using the project folder. Closing a tab stops its monitoring and removes it from the saved tab list, while preserving historical files.

The app calls exchange APIs directly; requests include the queried market symbols. It has no application telemetry or cloud database. Local settings, data, exports, logs and environment files are excluded from Git.

## Data limits

- Only active USDT spot markets are included. USD/EUR pairs are not silently converted or mixed into USDT totals.
- Symbols do not uniquely identify blockchain contracts. No TVL, staking, holders, token unlocks or web research are currently collected.
- Historical order books start when the app collects them. Candle backfill targets 90 days where available; Kraken returns at most about 30 days of hourly candles through its public OHLC endpoint.
- MEXC trades are aggregated prints. Kraken aggressor-side data is not used for CVD. Coinbase candle quote volume is unavailable; Coinbase maker side is inverted when calculating aggressor-side CVD.
- CVD, inactivity and 4h alerts require adequate data coverage. Failed or capped feeds may produce N/A or a lower-bound marker.
- The risk score is an explanatory heuristic; a sell simulation uses visible orders and cannot guarantee execution. Neither is a prediction or a trading recommendation.

Endpoint references and validation scope: [DATA_SOURCES.md](DATA_SOURCES.md).

## Development and checks

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m build
```

Tests use synthetic fixtures and mocked API responses, not live exchange traffic. GitHub Actions is configured to run offline tests on Windows and Linux with Python 3.12 and 3.13. Local test results do not prove continuous exchange availability or full historical coverage.

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CHANGELOG.md](CHANGELOG.md) and [docs/RELEASING.md](docs/RELEASING.md).

## License

Released under the [MIT License](LICENSE). Copyright (c) 2026 Barraquiel.
