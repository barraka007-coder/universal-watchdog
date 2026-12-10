# Changelog

## [0.2.0] - 2026-12-10

Initial standalone Universal Watchdog snapshot.

### Added

- MIT license with SPDX package metadata and license text included in source/wheel distributions.

- Empty initial tab; concurrent monitoring tabs, symbol-prefix filtering and safe tab removal while retaining local history.
- Public USDT spot catalogues and adapters for MEXC, Bitget, Gate.io, Binance, Kraken and Coinbase.
- Liquidity and trade metrics, sell simulation, BTC benchmark, SQLite history, alerts and CSV/text exports.
- Four-hour activity colors based on two completed UTC candles, with native trade counts on Binance and Kraken and coverage-aware fallback elsewhere.
- Separate chart measures with dynamic units, index-100 token/BTC comparison and readable legends.
- Detailed value fields with descriptions, responsive layouts, scrolling and visible 2px tab/section borders.
- English/Czech documentation, source/package launchers, development setup and offline CI workflow.

### Known limits

- The GUI is currently Czech and Windows is the primary tested desktop platform.
- Public API availability, historical coverage and rate limits depend on each exchange. Full 90-day backfill and extended unattended operation are not certified by the offline suite.
- No fundamental/on-chain metrics, automatic web research or trading functionality are included.
