# Contributing

The first public snapshot is an early preview. Keep changes small, reproducible and focused on public spot-market monitoring.

## Development setup

Use Python 3.12 or newer with Tkinter available for GUI work.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

On Linux/macOS, substitute `.venv/bin/python`. Run `python -m universal_watchdog` from the checkout for the desktop app. No exchange credentials are required.

## Changes and pull requests

Describe the problem and resulting behavior, include your test results, and update the documentation when behavior changes. Bug reports should include operating system, Python/app version, exchange and market symbol, steps to reproduce, and the error text with personal information removed.

Keep missing data distinct from true zero. Do not mix quote currencies or symbols with conflicting identities. State coverage and truncation limits, keep API requests bounded, and use documented public endpoints. Exchange-side maker/taker semantics must be checked before supplying CVD. Validate new parsers with offline fixtures and document any live checks separately.

Never commit local settings, databases, exports, credentials or copied personal logs. UI changes should be checked at more than one window width. Automated offline checks are configured in `.github/workflows/tests.yml`; running GUI checks or live API checks is separate.
