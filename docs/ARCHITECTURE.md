# Architecture

How the BESS dashboard is built, who writes which file, and what to do when something looks wrong.
The *what and why* of each choice is in `DECISIONS.md`; the meaning of every field is in `DATA_DICTIONARY.md`.
Read together with `README.md`.

## 1. The whole picture

```
 cron-job.org (07:04 Athens) ──► GitHub Actions: workflow "Daily BESS Data Update" (workflow_dispatch)
                                      │
                                      ▼
                              update_data.py ──fetches──► ADMIE: ISP results (Excel), SCADA realisation (Excel)
                                      │                   ENTSO-E: day-ahead prices (XML)
                                      │                   ADMIE day-ahead API: backup prices (JSON, D100)
                                      │ writes
                                      ├──► data/historical.json
                                      ├──► data/meta.json
                                      └──► capacity.py (imported at the end of the run) ──► data/capacity.json
                                      │
                      the workflow commits the three files ("Auto-update BESS data 🤖 [skip ci]")
                                      ▼
                         GitHub Pages serves the repository as it is
                                      ▼
        browser: index.html + css/tailwind.css + data.js + dashboard.js (+ Chart.js from a CDN)
                 reads data/meta.json, data/historical.json, data/capacity.json
```

There is no server and no database. The page does no calculation that the pipeline could do once
(rule inherited from live-greekpower): Python computes, the page shows. The exceptions are the views that
depend on the visitor's choice (day, month, clock alignment, quality switch), which are computed in the browser
from `historical.json`.

## 2. Scheduling

- The run is started **only** by an external call from cron-job.org at **07:04 Athens time** (D05). The workflow has
  no `schedule:` block, so GitHub's own cron cannot start a second run.
- cron-job.org authenticates to GitHub with a token. **Tokens expire**: renew the token before its expiry date
  The expiry date is kept by the owner and is not written in this repository.
- Manual run: *Actions → Daily BESS Data Update → Run workflow*. With empty dates it is a normal run (healing
  window of the last 5 days, `DAYS_TO_FETCH = 5`). With a start and an end date (`YYYY-MM-DD`) it re-fetches that
  range (backfill); a pause of `DAY_DELAY_SECONDS` (default 2) between days keeps the servers friendly.
- Concurrency group `update-bess-data`, `cancel-in-progress: false`: a second run waits for the first; they never
  write the data file together. Timeout 30 minutes (a normal run takes about 2.5 minutes). Python 3.11.
- Secret: `ENTSOE_TOKEN` (repository secret). The URL of an ENTSO-E request contains it, so `http_get` never prints a URL.

## 3. Scripts and the files they write

| Script | Reads | Writes | Notes |
|---|---|---|---|
| `update_data.py` | ADMIE, ENTSO-E, IPTO day-ahead, `data/historical.json` | `data/historical.json`, `data/meta.json` | one record per line, sorted by date; atomic write (temporary file, then `os.replace`); `allow_nan=False` |
| `capacity.py` | `data/historical.json` (`bessHourly`, `isp`) | `data/capacity.json` | recomputes everything from the start on every run; imported by `update_data.py`; a failure here is printed and does **not** stop the data update |
| `scripts/check_docs.py` | the docs, the code, the data files | nothing | manual check that the documentation still matches the repository (see section 4) |
| `scripts/data_size.py` | `data/historical.json` | nothing | size, gzip, growth per key; warns at the limit of K05 |
| `scripts/check_curtailment_rule.py` | `data/historical.json` | nothing | the price rule (≤ 5 €/MWh) against the ISP surplus, by hour, with the monthly layers |
| `scripts/test_capacity.py` | synthetic units | temporary files | self-test of `capacity.py` |
| `scripts/test_update_dates.py` | fake fetchers | nothing | blanks in `START_DATE` / `END_DATE` are ignored |
| `scripts/test_mcp_fallback.py` | fake answers | nothing | the IPTO backup for the MCP prices (D100) |
| `scripts/test_excel_shadow.py` | test workbooks it builds | nothing | the Excel reader (calamine only; the file name is historical, D115). Needs `xlwt`, `xlrd`, `openpyxl` besides `requirements.txt` |

**One writer per file.** `historical.json` and `meta.json` are written only by `update_data.py`;
`capacity.json` only by `capacity.py`. Nothing edits them by hand: a hand edit is overwritten, for the days in the
healing window, at the next run. The page never writes anything.

Order inside one run (`main()`): for each target day (oldest first) ISP file → SCADA file → ENTSO-E prices (if ENTSO-E
has no complete day, the IPTO backup) → after all days `save_data` → `write_meta` → Excel summary line →
`capacity.write()`. `meta.json` is written only after the data file was written successfully.

### What one day needs

| Part | Source | If it is missing |
|---|---|---|
| ISP (scheduled) | ADMIE `ISP2ISPResults`, sheet containing "Energy Surplus" | log `ISP: δεν βρέθηκε/διαβάστηκε αρχείο`; the old rows of that day stay |
| SCADA (actual) | ADMIE `SystemRealizationSCADA`, sheet containing "TOTAL PUMPING" (the sheet `System_Production` is tried first) | log `SCADA: δεν βρέθηκε/διαβάστηκε αρχείο`; the old rows stay |
| MCP price | ENTSO-E (document type A44, Greece); backup IPTO day-ahead | the day has no row in `mcpHourly`; the page shows the day without prices |

A day is stored from ENTSO-E or from the IPTO backup **only if all its hours exist** (23 or 25 on clock-change days).
A gap is preferred to a partial day (D100). ISP and SCADA hold the old rows when a new file has no BESS units.

## 4. Documentation and its check

- `ARCHITECTURE.md` (this file), `DATA_DICTIONARY.md`, `METHODS.md` are references written from the code and the real
  files. They are updated in the same batch as any change they describe (D116).
- `METHODS.md` is **not** the source of the methodology window of the page: that text lives in `data.js` (Greek and
  English). When a calculation changes, both are updated together.
- `scripts/check_docs.py` (run by hand from the repository root, like the tests) checks that every decision, known issue
  and housekeeping number (D/K/H) mentioned in the docs exists, that every file path in backticks exists, that the fields
  listed in `DATA_DICTIONARY.md` are the real keys of the JSON files, and that the constants quoted in the docs match the code.

## 5. When a source fails

| Source | What happens | What to do |
|---|---|---|
| ADMIE file missing for a day (not published yet) | the day keeps its old rows (or none); the healing window retries it for the next 5 runs | nothing; if older than 5 days, run a backfill for that date |
| SCADA file with no `TOTAL PUMPING` row (before 18 Jun 2026 the format was different) | `pump` is not stored for a day before `SCADA_FIRST_VALID_DATE` (2026-06-18); after it a warning is printed and the old value stays | check the file; it can be a format change |
| ENTSO-E timeout or no data | the IPTO backup is tried; if it has all hours, the day is stored with `"Πηγή": "ΑΔΜΗΕ"`; the next run with a full ENTSO-E day replaces it | nothing |
| Both price sources fail | the day has no prices; log lines `Ελλιπείς ώρες` or `Αποτυχία λήψης ENTSO-E` | wait for the next run or run a backfill |
| `capacity.py` raises an error | `capacity.json` keeps the previous version; the log has `⚠ capacity.json δεν ενημερώθηκε` | read the message; the tab shows the old estimates |
| Excel read error | counted in the line `ℹ Excel (calamine): N αρχεία · σφάλματα ανάγνωσης M`; the day is treated as "file not read" | M must be 0; if not, look at the file of that day |
| A whole run fails | the data files stay as they were (the commit step is not reached) | open the log of the run; run again |

## 6. If something looks wrong

| You see | Probably | Check |
|---|---|---|
| "Last update" is old, no commit of the day | the cron-job.org call did not start the workflow (expired token, job disabled) or the run failed | cron-job.org history first, then *Actions* |
| The page says the data could not be loaded | `historical.json` empty or broken | open `data/historical.json` in the browser; restore the previous commit |
| A tab has no data but the others work | `capacity.json` missing or in an old format (D98) | run the workflow once; the page must work with the old file |
| A day has no prices | neither ENTSO-E nor the IPTO backup had all hours | log lines of the run; a later run fills it |
| A unit shows a ⚠ day | a suspect SCADA reading (frozen value, spike, too many cycles) | `suspect_days` of the unit in `capacity.json`; D87–D91 |
| Styles missing after a change | a Tailwind class was added without rebuilding `css/tailwind.css` | rebuild (README, "Rebuilding the styles", D111) |
| The log shows `SCADA … ≠ SUM αρχείου` | a unit or an hour in the file does not add up | usually a new unit; see section 3 of `DATA_DICTIONARY.md` |

## 7. Front end

- `index.html`: structure, six tabs, and the loading of Chart.js (jsDelivr, version 4.5.1) and one visit counter script (GoatCounter).
- `css/tailwind.css`: prebuilt Tailwind styles (D111); input `css/tailwind.in.css`, settings `tailwind.config.js`.
- `data.js`: texts in Greek and English (`i18n`), the methodology window, the language choice (stored in the browser under `kp_lang`, shared with the other dashboards of the hub), `API_URL = data/historical.json`.
- `dashboard.js`: loading sequence (`boot`), charts, tables, the quality switch, the clock-alignment switch.
- Loading: `getJSON(path, true)` uses `cache: 'no-cache'`, so the browser asks the server whether the file changed (ETag) and gets a 183-byte "not modified" when it did not (D53). A tab left open asks `meta.json` again when it becomes visible and every 15 minutes; if `fetched` is newer it downloads the data again (D103).
- `capacity.json` and `meta.json` are not critical: if they fail, only the capacity tabs and the update times are empty (D98).
