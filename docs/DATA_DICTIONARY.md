# Data dictionary

Every field of the three data files, as written by the pipeline (`update_data.py`, `capacity.py`) and read by the page.
Checked against the real files by `scripts/check_docs.py`: the field tables below must list exactly the keys that exist.
How the values are used is in `METHODS.md`; where they come from and who writes them is in `ARCHITECTURE.md`.

## 1. Conventions

- **Dates** are text `YYYY-MM-DD`. The field is `Ημερομηνία` in `historical.json` (the Greek name is the real key).
- **Two clocks.** ISP results, ENTSO-E prices and the IPTO backup follow the **market day** (CET/CEST, Europe/Brussels).
  SCADA follows **Greek local time**, one hour ahead of the market clock. The files store each source on its own clock; the
  page aligns them with the ⏱ switch (D10, K07). `capacity.json` uses SCADA only.
- **Hour keys.** Hour *h* is the interval that **ends** at *h*:00. `bessHourly`, `surplusHourly`, `pumpHourly` use `01:00` … `24:00`
  (two digits); `mcpHourly` uses `1:00` … `24:00` (**no leading zero**). A 25-hour day has a key `25:00` in every hourly
  table (it exists for 25 Oct 2026). A 23-hour day has not yet happened in the data (March 2027, ROADMAP); the code is
  written for it (the market window is built in UTC) but it is untested on real files.
- **Units.** Energy in MWh, power in MW, prices in €/MWh. Hourly SCADA values are MWh in the hour, so numerically equal to
  the average MW. **Sign:** positive = discharging (or generating), negative = charging (or absorbing).
- **Rounding.** Charge and discharge are rounded to 3 decimals, hourly ISP surplus to 2, prices to 2, `RTE (%)` is text with
  2 decimals and a `%` sign (for example `"88.95%"`; `"0.00%"` when the charge is 0).
- **Unit names.** SCADA: `ENE_01SB`. ISP: `ENE_BZ1_01_SB` (the same unit; `capacity.py` converts with `isp_name`). A name ending in `SB` or `SP`
  is a BESS row for the parser; the row `TOTAL BESS` is a total.
- **Missing.** A day with no file has no row (no `null`). There are no `null` or `NaN` values in the file (`allow_nan=False`).
- **Format of the file.** One JSON object; each key is a list of records; **one record per line**, sorted by date, so that a
  daily change is a small diff.

## 2. `data/historical.json`

The keys, in the order of `DB_KEYS` in `update_data.py`. State on 24 Dec 2026 (rows, first and last day):

<!-- keys: historical -->
| Key | Rows | Days |
|---|---|---|
| `isp` | 2894 | 2026-06-01 … 2026-12-24 (207 days) |
| `scada` | 2691 | 2026-06-18 … 2026-12-23 (189 days) |
| `surplus` | 207 | 2026-06-01 … 2026-12-24 |
| `pump` | 206 | 2026-06-01 … 2026-12-23 |
| `bessHourly` | 2502 | 2026-06-18 … 2026-12-23 |
| `mcpHourly` | 207 | 2026-06-01 … 2026-12-24 |
| `surplusHourly` | 207 | 2026-06-01 … 2026-12-24 |
| `pumpHourly` | 206 | 2026-06-01 … 2026-12-23 |

ISP is a schedule and is published for the day itself, so it is one day ahead of SCADA (actual, published after the day).
The SCADA files are marked by IPTO as uncertified. Only BESS units on the transmission system are present.

### `isp`

One row per unit per day, plus a `TOTAL BESS` row. Source: ADMIE file `ISP2ISPResults` (96 quarter-hours per unit, MW).

<!-- keys: historical.isp -->
| Field | Meaning |
|---|---|
| `Ημερομηνία` | market day |
| `Μονάδα BESS` | unit in ISP naming, or `TOTAL BESS` |
| `Φόρτιση (MWh)` | scheduled charge: sum of negative quarter-hours ÷ 4 |
| `Αποφόρτιση (MWh)` | scheduled discharge: sum of positive quarter-hours ÷ 4 |
| `RTE (%)` | discharge ÷ charge as text, `"0.00%"` when there is no charge |

`TOTAL BESS` is the **sum of the unit rows** (physical charge and discharge). The `TOTAL` column of the file, which nets
units hour by hour, is only used for a warning in the log.

### `scada`

Same fields and meaning as `isp`, from the ADMIE file `SystemRealizationSCADA` (hourly MWh), unit names in SCADA naming.
The days before 2026-06-18 (`SCADA_FIRST_VALID_DATE`) are not in the file.

<!-- keys: historical.scada -->
| Field | Meaning |
|---|---|
| `Ημερομηνία` | Greek calendar day of the file |
| `Μονάδα BESS` | unit, or `TOTAL BESS` |
| `Φόρτιση (MWh)` | sum of the negative hours (as a positive number) |
| `Αποφόρτιση (MWh)` | sum of the positive hours |
| `RTE (%)` | discharge ÷ charge as text |

### `surplus`

<!-- keys: historical.surplus -->
| Field | Meaning |
|---|---|
| `Ημερομηνία` | market day |
| `Daily Surplus (MWh)` | the `Energy Surplus` row of the ISP file, daily total; **zero or negative** (the lowest value so far is about −44,700 MWh; 32 days are 0) |

### `pump`

<!-- keys: historical.pump -->
| Field | Meaning |
|---|---|
| `Ημερομηνία` | Greek calendar day |
| `Daily Pumping (MWh)` | `TOTAL PUMPING` row of the SCADA file, absolute value, ≥ 0. A zero is a valid measurement |

### `bessHourly`

SCADA hourly net energy of each unit (no `TOTAL BESS` row). Source of all unit-level analysis and of `capacity.json`.

<!-- keys: historical.bessHourly -->
| Field | Meaning |
|---|---|
| `Ημερομηνία` | Greek calendar day |
| `Μονάδα BESS` | unit in SCADA naming |
| `01:00` … `24:00` | MWh in the hour ending at that time (negative = charging); `25:00` on the 25-hour day |

The values seen so far run from −333 to +332 MWh.

### `mcpHourly`

Day-ahead market clearing price (MCP) of Greece, one row per market day.

<!-- keys: historical.mcpHourly -->
| Field | Meaning |
|---|---|
| `Ημερομηνία` | market day (CET/CEST) |
| `1:00` … `24:00` | price in €/MWh for the hour ending at that time (`25:00` on a 25-hour day). ENTSO-E may give 15-minute or hourly values; the hour is the **mean of its quarters** (a quarter missing from the XML repeats the previous price, as the format says) |
| `Πηγή` | **optional**. Present only with the value `ΑΔΜΗΕ` when the prices come from the IPTO backup (D100); absent when they come from ENTSO-E. It is not an hourly value. On 24 Dec 2026 two days carry it (2026-11-21, 2026-12-19) |

A day is stored only when **all** hours exist. When ENTSO-E later has the day it replaces an ADMIE row.

### `surplusHourly`

<!-- keys: historical.surplusHourly -->
| Field | Meaning |
|---|---|
| `Ημερομηνία` | market day |
| `01:00` … `24:00` | hourly ISP energy surplus in MWh, ≥ 0 (sum of the four quarters of the `Energy Surplus` row ÷ 4, absolute value) |

### `pumpHourly`

<!-- keys: historical.pumpHourly -->
| Field | Meaning |
|---|---|
| `Ημερομηνία` | Greek calendar day |
| `01:00` … `24:00` | hourly pumping in MWh, ≥ 0 (the `TOTAL PUMPING` row of the SCADA file) |

## 3. `data/meta.json`

<!-- keys: meta -->
| Field | Meaning |
|---|---|
| `fetched` | UTC time of the end of the run that wrote the data, `YYYY-MM-DDTHH:MM:SSZ` |
| `next_update` | next 07:04 Athens time, in UTC (computed with the time zone, so correct across clock changes) |

The page shows both in Athens time. A tab compares `fetched` to decide whether to reload (D103).

## 4. `data/capacity.json`

Compact JSON on one line. Computed from the hourly SCADA only; `as_of` is the last SCADA day, so on a normal morning it is the day before.

### Top level

<!-- keys: capacity -->
| Field | Meaning |
|---|---|
| `generated` | UTC time of the computation |
| `as_of` | last day of SCADA data used |
| `data_from` | first day of SCADA data |
| `params` | the constants used (below) |
| `units` | one object per unit that has ever been active (section 4.1) |
| `fleet` | `{ "weekly": [...] }` (section 4.3) |
| `changes` | summary of all upgrades (section 4.4) |

### `params`

<!-- keys: capacity.params -->
| Field | Meaning |
|---|---|
| `tau_mwh` | `TAU`: general idle threshold in MWh per hour (2.5) |
| `commissioning_days` | active days excluded from the estimate at the start of a unit (40) |
| `baseline_days` | days after commissioning before upgrades are compared (14) |
| `baseline_cycles` | valid cycles after commissioning before upgrades are compared (8) |
| `assured_n` | the "assured" value is the n-th highest on n different days (3) |
| `rte_valid` | range of efficiency that makes a cycle valid, `[0.7, 1.0]` |
| `upgrade_pct` | rise of the assured value that counts as an upgrade, in percent (12.0) |
| `class_tolerance_h` | tolerance for the duration class, in hours (0.1) |
| `meaningful_share` | a "meaningful" day moves at least this share of the unit's cycle energy (0.25) |
| `pause_min_days` | least length of a pause that is shown (3) |
| `watch_exit_days` | meaningful days in a row that end the "watch" state (3) |

### 4.1 `units[]`

<!-- keys: capacity.units -->
| Field | Meaning |
|---|---|
| `unit` | unit name in SCADA naming |
| `site` | part of the name before the first `_` |
| `first_seen` | first day with activity (any hour with at least `tau` MWh) |
| `age_days` | days from `first_seen` to `as_of`, both included |
| `commissioning_end` | first day after the 40th **active** day; `null` while the unit is still in commissioning |
| `commissioning_day` | active days counted so far, at most 40 |
| `active_days` | all active days so far |
| `power_mw` | assured power: the 3rd highest daily peak on 3 different days (after commissioning; during it, the value seen so far) |
| `energy_mwh` | assured energy of one cycle: the 3rd highest discharge of a valid cycle on 3 different days |
| `duration_h` | `energy_mwh` ÷ `power_mw` computed before rounding, 2 decimals |
| `class_h` | whole hours of the duration, with 0.1 tolerance (2, 3, 4 …); `null` while in commissioning or when the duration is below 1.9 h |
| `provisional` | `true` when `status` is not `stable` |
| `power_since` | day the current assured power was first reached; `null` in commissioning |
| `energy_since` | the same for the energy |
| `valid_cycles` | valid cycles after commissioning |
| `status` | `commissioning`, `few_data` (after commissioning but less than 14 days or 8 valid cycles) or `stable` |
| `pending` | `{ "power": …, "energy": … }`: a rise of at least 12 % seen on only 1–2 of the last 14 days; each is `null` or `{ "value", "days", "since" }` |
| `tau_mwh` | idle threshold of this unit: the larger of 2.5 and 1.5 % of its usual top hourly value |
| `suspect_days` | list of suspect days (section 4.2) |
| `suspect_30` | how many of them fall in the last 30 days |
| `changes` | list of upgrade events of this unit (section 4.4) |
| `series` | history of the assured values, for the charts (below) |
| `idle_days` | length of the current idle pause in days; 0 if none |
| `idle_from` | first day of the pause |
| `last_active` | last day with meaningful movement before the pause |
| `idle_moves` | small movements inside the pause: list of `{ "date", "ch", "di", "nc" }` (charge MWh, discharge MWh, and whether it is a discharge with no charge in the 7 days before) |
| `idle_isp_zero` | consecutive days up to `as_of` on which the ISP scheduled 0 charge and 0 discharge for the unit |
| `idle_isp_all` | `true` if the ISP scheduled 0 on every day of the pause |
| `watch_from` | first day of the pause or short pause that put the unit "on watch" |
| `watch_days` | length of that pause |
| `watch_good` | meaningful days since it ended |
| `watch_why` | `return` (a pause long enough to count was followed by a return) or `short` (a pause of 2 days or more, shorter than the unit's limit) |

`series`: `start` (first active day), `cutoff` (number of days from `start` to the end of commissioning, or the number of days so far when it has not ended),
`p_obs` and `e_obs` (assured power and energy seen each day, commissioning included) and `p` and `e` (the same after commissioning, `null` before). Every list has one value per day from `start` to `as_of`.

### 4.2 `suspect_days[]`

<!-- keys: capacity.suspect_days -->
| Field | Meaning |
|---|---|
| `date` | day that is ignored in all estimates |
| `reason` | `frozen` (same value for 6 hours or more), `cycles` (more than 2.2 times the usual daily energy) or `spike` (an hour above 1.25 times the unit's own 99th percentile) |
| `value` | for `frozen` the repeated MWh value, for `cycles` the ratio, for `spike` the peak MWh |
| `hours` | `frozen` only: length of the run in hours |
| `run_from` | `frozen` only: first day of the run |
| `run_to` | `frozen` only: last day of the run |

### 4.3 `fleet.weekly[]`

<!-- keys: capacity.fleet_weekly -->
| Field | Meaning |
|---|---|
| `w` | Monday of the week |
| `mw` | sum of the units' assured power seen by the end of the week (commissioning units included, as "seen so far") |
| `mwh` | the same for energy |
| `h` | `mwh` ÷ `mw`, hours |
| `units` | how many units are counted |

### 4.4 `changes` and the upgrade events

`changes` (top level):

<!-- keys: capacity.changes -->
| Field | Meaning |
|---|---|
| `latest` | the newest 60 events of all units, each with the extra field `unit` |
| `total` | number of events |
| `pending` | how many are not yet confirmed |
| `shared` | how many are flagged as shared |

Event (in `units[].changes[]` and in `changes.latest[]`):

<!-- keys: capacity.event -->
| Field | Meaning |
|---|---|
| `date` | day of the event |
| `since` | earliest of the three days that made the new value |
| `confirmed` | `false` when it is only 1–2 days above the limit (see `pending`) |
| `kind` | always `up`: there are no "decrease" events, the assured values never fall |
| `power` | `{ "from", "to", "pct" }` or `null` if power did not change by 1 % or more |
| `energy` | the same for energy |
| `class_from` | duration class before; `null` if unknown |
| `class_to` | class after |
| `duration_from` | duration before, hours |
| `duration_to` | duration after, hours |
| `shared` | `true` when 3 or more units show an upgrade within 2 days: probably a file error, not upgrades |
