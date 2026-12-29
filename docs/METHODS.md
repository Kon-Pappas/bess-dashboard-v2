# Methods

Every calculation of the dashboard, with the numbers that are in the code. The reasons behind each choice are in
`DECISIONS.md` (the D numbers); the fields are in `DATA_DICTIONARY.md`; the files and the run are in `ARCHITECTURE.md`.

**This file is a reference, not the source of the methodology window of the page** (D116). That window is written in
`data.js` (Greek and English, a short and a detailed version). When a calculation changes, this file and `data.js` are
changed together. `scripts/check_docs.py` checks the constants quoted here against the code.

Where something is a **hypothesis or an estimate** it is said so. Nothing here is an official figure: the SCADA files are
marked by IPTO as uncertified and the ISP is a schedule.

## 1. Inputs and clocks (D10, D55)

- **ISP** (scheduled), **SCADA** (actual), **MCP** (day-ahead price). Details in `DATA_DICTIONARY.md`.
- The market (MCP, ISP) follows the CET market day; SCADA follows Greek local time, one hour ahead. Hour *h* ends at *h*:00 on each clock.
- **⏱ alignment** (on by default, `mcpShiftEnabled`): SCADA hour *h* is matched with market hour *h*−1. Hour 1 of a day takes hour 24
  of the previous day (`getPrevDayLastPrice`; on a 23-hour day hour 23). With the switch off, hour *h* is matched with hour *h*.
  The ISP surplus follows the market clock, so it is shifted in the same way (`localHourValue`).
- **Why a shift** (K07): it is a statistical assumption, not IPTO documentation. Measured on 1 Jun–30 Sep 2026: ISP surplus hours
  against hours with MCP ≤ 5 €/MWh correlate best with no shift (0.773, against 0.746 and 0.711 one hour either way); pumping
  against price correlates 0.505 with the one-hour shift (0.474 without) and BESS charging 0.397 (0.363) (D10). The text above the Arbitrage chart quotes a correlation of 0.63 with the shift against 0.58 without, "in every month".
  The effect of the switch on the June–September P&L is about 10 %.
- **25-hour day** (25 Oct 2026): the rows of that day have a `25:00` column and the page uses 25 hours when it exists. The 23-hour day (March 2027) is written for but untested (see ROADMAP).
- **Missing data are shown as "–", never as 0** (D49): a day without a file has no row.

## 2. Daily analysis tab

- **Charge and discharge** of a unit for a day = sum of its hourly SCADA values (ISP: sum of the quarter-hours ÷ 4), by sign.
- **TOTAL BESS** = sum of the units, i.e. real physical charge and discharge. The `TOTAL` line of the IPTO file nets one unit against
  another hour by hour and gives lower figures; it is used only for a warning in the log.
- **RTE** (round-trip efficiency, AC to AC) = discharge ÷ charge. A daily value is distorted when a charge belongs to the next day
  (inter-day state-of-charge carryover) or a reading is frozen; read it over longer periods. On the page the monthly value of the
  fleet is used where an efficiency is needed (section 3). Our values (about 89–90 %) are 1–3 points above the 87.3 % that
  appears in an official report (an observation, not a correction).

## 3. Monthly impact tab (D67, D107)

All from SCADA charge and discharge and the aligned MCP.

- **Gross displacement (upper bound):** total discharge of the month, as if every MWh replaced thermal generation. It is an upper bound
  because energy charged in an expensive hour is only moved to another hour.
- **Avoided curtailment, core:** charging (MWh, hours with SCADA < 0) in hours where the aligned MCP is **≤ 5 €/MWh**
  (`CURTAILMENT_PRICE_THRESHOLD`). In the data of Jun–Nov 2026 (to 11 Nov) the ISP shows a surplus in 99 % of these hours. The 5 € limit is fixed.
- **Information layer (not counted):** charging in hours with an ISP residual surplus of at least 1 MWh (`SURPLUS_HOUR_MIN_MWH`) but a price above 5 €. Split by price into 5–50, 50–100 and above 100 €/MWh for the tooltip. It is not counted because the price does not show renewable pressure there (D107).
  **Second figure on the card (D119):** the total of this layer is shown under the core, with its share of the month's charging (`ext` ÷ the month's charge, rounded), and a link to the Surplus tab. It is never added to the core, to the net displacement or to the gross figure. In December 2026 (to 28 Dec) there were 0 hours with a price ≤ 5 € and 158 hours with an ISP surplus (118 above 100 €/MWh, 47 overnight), so the core is 0 and the second figure is 26,892 MWh (45 % of the charging). The reason for a surplus at a high price is open (K17), and these hours are often also the cheapest of the day, so the figure does not prove that the charging reduced the surplus.
- **Net displacement:** `min(gross, core × η)` accumulated by day, with η = (discharge ÷ charge of all units in the month, at most 1). It assumes the energy discharges in the same proportion as it was charged.

## 4. Surplus & flexibility tab (D55, D112)

- **Residual surplus:** the `Energy Surplus` row of the ISP, per hour (`surplusHourly`) and per day (`surplus`). It is what is left after
  the schedule; it is a plan, not a measurement; exports are not taken into account.
- **Surplus hour:** an hour with residual surplus of at least 1 MWh (`SURPLUS_HOUR_MIN_MWH`), after the alignment of section 1.
- **Theoretical (initial) surplus** = residual surplus + BESS charging + pumping, both counted in surplus hours only. The residual is already net of both.
- **Absorption shares:** BESS share = BESS charge in surplus hours ÷ theoretical surplus; pumping share the same; the sum is the total absorption (0–100 %).
  Charging outside surplus hours (grey) is treated as arbitrage and does not count. Monthly figures use only days with complete BESS, pumping and ISP data.
- **Hourly profile (D112):** the average day of the month in Greek local time, from days that have all four sources (BESS, pumping, ISP, MCP).
  "High-surplus days" are the days at or above the 75th percentile (`SURPLUS_HIGH_DAY_PERCENTILE`) of the daily residual surplus (needs at least 4 days).
  Tiles: *mean residual surplus* (MWh per day); *surplus absorbed* = (BESS + pumping charge in surplus hours) ÷ (residual + BESS + pumping in surplus hours);
  *BESS in surplus hours* and *pumping in surplus hours* = the share of their **own** charging that fell in surplus hours (synchronisation, not size).
  The two pairs can move in opposite directions.
- **Reading:** indicative. Exports are missing, so absorption is underestimated; arbitrage charging that falls in surplus hours counts as absorption, so it is overestimated.

## 5. Arbitrage P&L tab (D10, D109, D113)

- **P&L is a valuation, not revenue.** For each unit and hour: (discharge − charge) × aligned MCP, summed over the day. Revenue from balancing,
  ancillary services (FCR, aFRR) and capacity mechanisms is not measured, nor are network charges, taxes, operating or degradation cost.
  It values the SCADA volumes at day-ahead prices (price-taker assumption). It is *not* what a unit earned.
- The page also gives the profit per MWh discharged = daily P&L ÷ daily discharge.
- **Available spread (D109), theoretical:** from the day's MCP prices only, for a battery of N hours (N = 2 and 4, `SPREAD_HOURS`):
  charge in the N cheapest hours and discharge in the N dearest hours that come after (hours need not be consecutive, all charging comes before
  discharging), one cycle a day, perfect foresight, efficiency η = 87.5 % (`SPREAD_ETA`, the mean of 85 %, a usual estimate, and 90 %, measured on SCADA).
  Value = η × mean(discharge prices) − mean(charge prices), in € per MWh charged, never below 0. The split point is searched over all positions.
  It is a market limit, not the result of a unit: no cycle over midnight, no ancillary services, charges, wear or effect of the battery on the price; a unit with two cycles a day can exceed it. Only days with complete prices (23 to 25 hours).
- **Per-unit table (D113):** monthly, for units that are stable and not provisional, with an energy and a class in `capacity.json`.
  Days counted are days with movement (an hour at or above the unit's idle threshold). Columns: days, cycles per day (charge ÷ energy), potential P&L
  in € per MWh of the unit's energy per day (mean of the daily P&L ÷ `energy_mwh`), and the mean available spread computed with N = the unit's own class `class_h` (the same rule as the card, for any class; the colours exist for 2, 3 and 4 hours, other classes are grey).
  Days with a suspect reading stay in (when the quality switch is off) and are marked ⚠.

## 6. Capacity and duration (`capacity.py`; D76–D91, D97, D104)

Estimated from the hourly SCADA only. The ISP is used for one thing: to say that it scheduled 0 MWh in a pause.

- **Active hour:** an hour with at least τ MWh in absolute value. τ is per unit: `max(2.5, 1.5 % × P99)`, where P99 is the 99th percentile of the hours with at least 2.5 MWh in absolute value (the maximum of them when there are fewer than 50). Below τ is idle or self-consumption.
- **Phases and cycles:** consecutive hours of the same sign form a phase; up to 2 idle hours (`GAP`) are bridged; a gap in the days breaks a phase.
  A cycle is a charging phase followed by a discharging phase. It is **valid** when discharge ÷ charge is between 0.70 and 1.00.
- **Assured value** (not a maximum, to survive errors): the 3rd highest value from three **different days**. Power: the 3rd highest daily peak hour; energy: the 3rd highest discharge of a valid cycle. Values never decrease: using less is a choice, not a loss.
- **Commissioning (D97):** the first 40 **active** days of a unit (not calendar days). Their values are shown as "seen so far" with no class and are not used for the assured values after it.
  A unit that was already working when our SCADA began (18 Jun 2026) counts from that day.
- **After commissioning:** a baseline of 14 days and 8 valid cycles is needed (otherwise status `few_data`, provisional); then `stable`.
- **Duration** = assured energy ÷ assured power. **Class** = whole hours with a 0.1 h tolerance (`class_of`: `int(d + 0.1)`), none below 1.9 h. Examples: 2.4 → 2, 3.1 → 3, 4.0 → 4, 2.6 → 2. A unit that has never done a full cycle looks smaller than it is: the estimate is a lower bound.
- **Estimates follow the nameplate, not the usable capacity.** Measured against the ADMIE list of storage in operation (published twice a year): for the units we could match with confidence the estimate is close to the installed (nameplate) energy, not to the usable capacity (usable duration 2 h, estimated 2.35–2.4 h). Other matches are hypotheses and are not used here. The class shows the size of the battery, not the energy it offers to the market.
  Risk: a unit with a large nameplate duration (for example about 4.9 h) can fall in class 5 if the estimate is 2–3 % above the nameplate (class tolerance 0.1 h); class 5 has no colour and no spread.
- **Upgrade:** after the baseline, when the assured value is at least 12 % above the previous level (`UPGRADE`), an event is recorded. A rise seen on only 1–2 days of the last 14 is "pending". Power and energy events within 10 days are merged into one (`MERGE_DAYS`).
  The same upgrade in 3 or more units within 2 days is flagged `shared` (probably a file error). There are no decrease events.
- **Suspect days (D86–D91):** ignored in the estimates (treated as missing days) and marked in the page:
  *frozen* (6 or more consecutive hours with exactly the same value, at least 20 % of the unit's P99), *cycles* (more than 2.2 times the usual daily cycle energy, the 90th percentile of valid cycles) and *spike* (an hour above 1.25 times the unit's P99). The cycle and spike rules need at least 8 valid cycles and 50 active hours.
- **Pauses and watch (D104):** a *meaningful* day moves at least 25 % of the unit's cycle energy in one direction (charge or discharge). A pause is a run of days without a meaningful day that lasts at least `max(3, longest earlier pause in the last 60 days)` days, for a unit that worked before (at least 5 meaningful days in the 14 before).
  Isolated movements inside a pause do not break it and are listed. A weak day shared by 3 or more working units on the same day counts as normal (a system day). A unit is "on watch" after a pause of 2 days or more in the last 14 days until it has 3 meaningful days in a row. A pause is neutral information: it does not separate a fault from a decision and does not change the assured values.
- **Fleet chart:** per week, the sum of what each unit had shown by the end of the week (commissioning units included, as "seen so far").

## 7. Prices: sources and backup (D100)

- ENTSO-E day-ahead (document A44, Greece, EUR, business type A62); 15-minute and hourly series are merged, quarters first, and a position that is missing inside a period repeats the previous price (format rule). The hour is the mean of its quarters.
- If ENTSO-E does not return all hours, the hours come from the IPTO day-ahead endpoint (rows with `country = GR`). Market hour *k* is the Athens hour that ends at *k*+1; 23- and 25-hour days go through the UTC window. Only a complete day is stored, with `"Πηγή": "ΑΔΜΗΕ"`.
  A day from ENTSO-E is never overwritten, and a later ENTSO-E day replaces an ADMIE one.
- When both exist, the log prints the largest and the mean difference (informational, nothing is written). Offline check: the hour mapping reproduces the BESS prices of Oct–Nov 2026 within 0.5 €/MWh (the ADMIE values are rounded).

## 8. What the figures are not

- Not revenue (section 5) and not the usable capacity (section 6).
- Only units on the transmission system; the distribution network and systems behind a meter are absent.
- The SCADA files are uncertified and may be revised; the healing window re-reads the last 5 days only.
