# Greek BESS Market Analytics

Public dashboard of battery energy storage (BESS) in the Greek electricity market: what the batteries were scheduled to do (ISP) against what they did (SCADA), their monthly impact, how much of the system surplus they and pumped hydro absorb, and the day-ahead arbitrage result of each unit.

**Live page:** https://kon-pappas.github.io/bess-dashboard-v2/
**Part of:** [Konstantinos Pappas Hub](https://kon-pappas.github.io/), with Gas-Power, Power Flows, BigHydro and Live Greek Power.

## What the page shows

| Tab | Content |
|---|---|
| Daily Analytics | Per unit and for the whole fleet: scheduled (ISP) against actual (SCADA) charge, discharge and round-trip efficiency for the selected day. |
| Monthly Impact | Cumulative month: thermal displacement as an upper bound (all discharge) and a net estimate (only the energy of the core charging, times the efficiency of the month), and potential avoided RES curtailment: the **core** (charging at a price ≤ €5/MWh) is the figure that is counted; the ISP residual surplus at a price above €5 is shown apart as information, in three price bands, and is not counted (D107). |
| Surplus & Flexibility | Hourly profile of the ISP residual surplus against BESS and pumped-hydro charging; daily and cumulative absorption, with charging outside the surplus hours shown apart as arbitrage. |
| Arbitrage P&L | Hourly day-ahead result per unit (volume × price), with an optional one-hour alignment between SCADA and market clocks. At the end of the tab, the *available market spread*: a theoretical ceiling for a 2-hour and a 4-hour battery from the day's prices alone (cheapest N hours to charge, dearest N hours after them to discharge, one cycle a day, 87.5% efficiency, in € per MWh charged), by day and for the month. It is a ceiling set by the market, not a unit result (D109). Below it, a monthly table per unit: mean daily potential P&L per MWh of capacity next to the one-cycle spread for the unit's own duration (2h blue, 3h purple, 4h yellow), on the days the unit moved (D113). |
| Capacity & duration | The maximum power (MW) and the maximum energy of one cycle (MWh) of every ADMIE unit code from the hourly SCADA, **never decreasing** (using less is a choice), without the first 40 days of each unit (commissioning), and the class 2h / 3h / 4h: five KPIs, the fleet progression, and one card per unit (maxima with the date since, its own chart, its upgrades, its suspect data days, which are ignored); an accordion on a phone, a list with a side panel from 1024 px. |
| Changes & monitoring | The timeline of the upgrades of the units (a new maximum on 3 different days, or to be confirmed after 1–2 days), the counters and a short guide to the categories and the time margins. There are no decreases. Two boxes follow the units that are not working normally: those in a **pause** (no meaningful activity for longer than is usual for the unit, at least 3 days; D104) and those **under watch** after a pause (D105). |

The *Methodology & Assumptions* button opens a short and a detailed version of the assumptions behind every tab.

**Mobile layout (below 768 px).** One secondary box (date or month with the completeness badge; methodology and language) with a darker background, above the main tabs, which are lighter and sit in a 3 + 3 grid; no horizontal scroll; an up-arrow button returns to the top. The desktop layout is separate and unchanged. Rules and measurements: `docs/DECISIONS.md` D71–D74.

**Suspect readings.** When a day or a month has a flagged SCADA reading (for example a frozen value) a ⚠ bar appears with the switch "Without them" (off by default: the official figures). Rules: `docs/DECISIONS.md` D86–D91.

**Pipeline.** `update_data.py` runs from the workflow (started only from cron-job.org at 07:04); the Python packages are pinned in `requirements.txt` (D92). Checks (run from the repository root): `python3 scripts/test_capacity.py`, `python3 scripts/test_update_dates.py`, `python3 scripts/test_mcp_fallback.py` and `python3 scripts/test_excel_shadow.py`. `python3 scripts/check_docs.py` checks that the documentation still matches the code and the data files (D116).

## Data sources

- **IPTO / ADMIE**: ISP results (scheduled) and System Realization SCADA (actual operation, files marked by IPTO as uncertified), daily files. Only BESS units on the Transmission System; units on the Distribution Network (HEDNO) are not included.
- **ENTSO-E Transparency Platform**: day-ahead prices (MCP) of Greece. If ENTSO-E has no complete day, the **IPTO day-ahead market results** are the backup (D100–D101): such a day is stored only when all its hours exist, is marked `"Πηγή": "ΑΔΜΗΕ"` in `historical.json`, is replaced when ENTSO-E later publishes the day, and the page says so on that day.

## How it updates

`update_data.py` runs once a day at **07:04 Athens time**, started by an external cron-job.org call to the GitHub Actions workflow `Daily BESS Data Update` (the workflow has no schedule of its own). Each run re-fetches the last five days and writes:

- `data/historical.json`: all days;
- `data/meta.json`: time of the run and of the next scheduled run, shown in the page header; a tab left open reloads the data by itself when this file is newer (D103);
- `data/capacity.json`: the capacity, duration and state estimates of each unit, written by `capacity.py` after every update.

A run for a date range can be started by hand: *Actions → Daily BESS Data Update → Run workflow*, with a start and end date. The workflow needs the repository secret `ENTSOE_TOKEN`.

## Rebuilding the styles

After any change that adds or changes a Tailwind class (in `index.html`, `dashboard.js` or `data.js`), rebuild the file from the repository root and upload it with the change:

```
npx tailwindcss@3.4.17 -c tailwind.config.js -i css/tailwind.in.css -o css/tailwind.css --minify
```

A class built from pieces in the code (such as `'text-' + colour`) is not seen by the build and must be written whole.

## Repository layout

```
index.html               page (Tailwind + Chart.js)
css/tailwind.css         the Tailwind styles, prebuilt (never edited by hand; D111)
css/tailwind.in.css      input of the build
tailwind.config.js       settings of the build (reads the accent from index.html)
dashboard.js             page logic, charts, loading sequence
data.js                  texts in English and Greek, methodology, data loading
update_data.py           data pipeline (Python)
capacity.py              estimates power, energy per cycle and duration of each unit (SCADA only), runs after every update
scripts/data_size.py      measures data/historical.json (size, gzip, growth) and warns at the limit
scripts/test_capacity.py  self-test of capacity.py with synthetic units
scripts/test_update_dates.py   self-test of the date handling of update_data.py
scripts/test_mcp_fallback.py   self-test of the IPTO backup for the MCP prices
scripts/test_excel_shadow.py   self-test of the Excel reader (calamine only; the file name is historical, D115)
scripts/check_docs.py    checks that the docs match the code and the data files (references, paths, fields, constants; D116)
scripts/check_curtailment_rule.py  compares the price rule with the ISP surplus hour by hour and gives the monthly layers (the page must give the same numbers)
data/                    data files written by the pipeline: historical.json, meta.json, capacity.json
docs/                    architecture, data dictionary, methods, decisions, known issues, roadmap
.github/workflows/       the update workflow
```

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how the pieces fit, who writes which file, what to do when a source fails
- [docs/DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md): every field of the three data files
- [docs/METHODS.md](docs/METHODS.md): every calculation, with the numbers of the code (a reference; the methodology window of the page is in `data.js`)
- [docs/DECISIONS.md](docs/DECISIONS.md): what was decided and why
- [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md): open problems
- [docs/ROADMAP.md](docs/ROADMAP.md): next steps

---
Konstantinos Pappas · Energy Market Analyst
