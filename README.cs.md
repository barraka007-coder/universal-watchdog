# Universal Watchdog

[English](README.md) | [Česky](README.cs.md)

Lehký desktopový monitor **veřejných kryptoměnových spotových trhů**. Sleduje aktivitu a likviditu na více burzách, porovnává token s BTC a simuluje prodej přes viditelnou knihu objednávek.

**Primárně Windows · Python 3.12+ · Tkinter + SQLite · Bez dalších běhových Python závislostí · Bez API klíčů · Bez zadávání obchodů**

> Vývojová verze **0.2.0**. Rozhraní je v češtině. Repozitář obsahuje zdrojové soubory, nikoli samostatný Windows EXE instalátor.

## Funkce

- Více souběžně sledovaných tokenových karet; první je prázdná. Výběr symbolu se filtruje podle začátku: B → BT → BTC.
- Veřejné aktivní **USDT spot páry** z MEXC, Bitget, Gate.io, Binance, Kraken a Coinbase.
- Cena bid/ask, spread, hloubka knihy do 0,5/1/2/5/10 %, poměry a koncentrace viditelné likvidity.
- Simulace prodeje vlastního množství tokenů včetně nastavitelného poplatku a nevyplněného množství.
- Počty obchodů, objem, velikosti obchodů, mezery, neaktivní intervaly a CVD při známé straně agresora.
- Cenová historie a porovnání s BTC; oddělené grafy ceny, spreadu, hloubky, skluzu a poměru token/BTC.
- Samostatná hodnotová políčka s popisy a jednotkami, srozumitelné legendy a výrazné oddělovače.
- Lokální SQLite pro každý token, obnova karet po restartu, historie upozornění a export CSV / textového reportu.

## Spuštění na Windows

1. Nainstaluj **Python 3.12 nebo novější** včetně Tcl/Tk a zpřístupni příkaz `python`.
2. Stáhni ZIP repozitáře a rozbal jej, případně repozitář naklonuj přes GitHub Desktop.
3. Spusť **`Spustit_Universal_Watchdog.bat`** nebo **`Start_Universal_Watchdog.bat`**.
4. Na první prázdné kartě napiš začátek symbolu nebo otevři nabídku a potvrď **Sledovat**. Další kartu vytvoří **+ Přidat token**.

Případně z terminálu ve složce projektu:

```powershell
python --version
python -m universal_watchdog
```

Pro běh ze zdrojů není potřeba `pip install`. Projekt musí být ve zapisovatelné složce a potřebuje internetové spojení s burzami. Když příkaz Python nefunguje, zkontroluj instalaci a PATH. `python -m tkinter` má otevřít zkušební okno.

Volitelně lze do virtuálního prostředí nainstalovat balíček příkazem `python -m pip install .` a spouštět jej příkazem `universal-watchdog`. Tcl/Tk musí být součástí použité instalace Pythonu.

## Barvy obchodní aktivity

Barva řádku každé burzy porovnává počet obchodů **poslední uzavřené 4h UTC svíčky** s předchozí uzavřenou 4h svíčkou. Rozpracovaná svíčka ani 15minutové hodnoty barvu nemění.

| Barva | Změna počtu obchodů |
|---|---|
| Zelená | Růst o více než 50 % |
| Žlutá | Od −50 % do +50 % včetně |
| Oranžová | Pokles pod −50 %, až do −80 % včetně |
| Červená | Pokles pod −80 % |
| Šedá | Chybějící, zastaralé nebo neúplně pokryté údaje |

Hranice UTC svíček: 00:00, 04:00, 08:00, 12:00, 16:00 a 20:00. Ověřená změna 0 → kladný počet je zelená, procento není definované; 0 → 0 je žlutá. Binance a Kraken poskytují skutečné počty přímo ve 4h svíčkách. Ostatní zdroje potřebují souvislé pokrytí obou intervalů místním sběrem, takže mohou zpočátku zůstat šedé. Chybějící nebo oříznutá data se nepovažují za nulové obchodování.

## Jak číst graf a podrobnosti

Výchozí **Cena tokenu a BTC (index 100)** začíná obě ceny na hodnotě 100 v prvním společném bodu viditelného období. **110 znamená +10 %, 90 znamená −10 %.** Plná čára představuje token, čárkovaná BTC. Barvy v grafu odlišují burzy a nesouvisejí s barvami aktivity v tabulce.

Nabídka **Zobrazit** přepíná samostatné ukazatele s vlastními jednotkami: skutečnou cenu v USDT, spread v %, nákupní hloubku v USDT, skluz prodeje v % a poměr token/BTC. Najetím se zobrazí hodnota, kolečkem lze přiblížit čas a tažením posouvat období. Při změně viditelného období se index přepočítá z nového společného počátku.

Pod grafem vyber burzu a oddíl **Likvidita**, **Riziko**, **Token vs. BTC**, **CVD** nebo **Obchodní aktivita**. Každé políčko má vedle popis včetně jednotky. N/A znamená chybějící či nedostatečně pokrytá data. Celou stránku i delší skupiny polí lze posouvat svisle.

## Nastavení, úložiště a soukromí

Při prvním spuštění vznikne z `config.example.json` soubor `config.json`. Obsahuje intervaly, nastavení poplatku, pozice, historie, retence a tokenových karet. Výchozí interval order booku je 60 sekund.

| Umístění při běhu ze zdrojů | Obsah |
|---|---|
| `config.json` | Místní nastavení a vybrané tokeny |
| `data/token_catalog.json` | Uložený veřejný katalog trhů |
| `data/tokens/<symbol>_watchdog.sqlite3` | Historie tokenu a upozornění |
| `exports/<symbol>/` | CSV a `report.txt` |

Nainstalovaný balíček používá na Windows `%LOCALAPPDATA%\UniversalWatchdog`, na jiných systémech `~/.local/share/UniversalWatchdog`. Běh ze zdrojů používá složku projektu. **Smazat záložku** ukončí její sledování a odstraní ji z uloženého seznamu; historii a exporty zachová. Po smazání poslední karty zůstane jedna prázdná.

Aplikace se připojuje přímo k veřejným API burz a posílá jim dotazované tržní symboly. Nemá vlastní telemetrii ani cloudovou databázi. Místní nastavení, historie, exporty, logy a prostředí s případnými přístupovými údaji jsou z Gitu vyloučené.

## Omezení dat

- Zahrnuty jsou pouze aktivní USDT spot trhy. USD/EUR se automaticky nepřepočítávají a nepřimíchávají do souhrnů USDT.
- Ticker sám neověřuje blockchainovou identitu tokenu. TVL, staking, držitelé, unlocky a webová rešerše nejsou součástí sběru.
- Historie order booků vzniká od spuštění. OHLCV backfill cílí na 90 dní podle zdroje; Kraken veřejně poskytuje přibližně 30 dní hodinových svíček.
- MEXC počítá agregované printy. Kraken strana agresora není použita pro CVD. Coinbase OHLC nemá skutečný quote objem; jeho maker side se pro CVD převrací.
- CVD, neaktivita a 4h upozornění vyžadují odpovídající pokrytí. Výpadky či limity API vedou k N/A nebo k označení dolní meze.
- Skóre je heuristika, ne pravděpodobnost selhání. Simulace používá viditelné objednávky a nezaručuje realizaci. Nejde o predikci ani obchodní doporučení.

Zdroje a rozsah ověření: [DATA_SOURCES.md](DATA_SOURCES.md).

## Vývoj a kontroly

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m build
```

Testy používají syntetická data a simulované odpovědi API. GitHub Actions je připraven pro offline testy Windows/Linux na Pythonu 3.12/3.13. Lokální testy nedokazují stálou dostupnost burz ani kompletní historické pokrytí.

Další dokumentace: [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CHANGELOG.md](CHANGELOG.md), [docs/RELEASING.md](docs/RELEASING.md).

## Licence

Projekt je vydáván pod [licencí MIT](LICENSE). Copyright (c) 2026 Barraquiel.
