# Roadmap

Order of work for aligning this dashboard with the hub house style (live-greekpower, Flows) while keeping its own analyses. One batch at a time; each batch is recorded in `DECISIONS.md`.

## Phase 1: loading overlay and basics (batch 1, 21 Oct 2026) — done

- Loading overlay paced as in live-greekpower D47, with real progress in step 1 (D03)
- Language remembered with `kp_lang` (D04)
- Update only through cron-job.org at 07:04; workflow `schedule:` removed; Actions updated (D05, D08)
- Real *Last / Next update* from `data/meta.json` (D06); short labels on mobile (D09)
- Emerald accent defined in one place (D02); Tailwind pinned (D07)
- README and `docs/`

## Phase 2: data colours (batch 4, 21 Oct 2026) — done

- One colour per entity across all tabs; no data colour equal to the accent, red or yellow (D18, D19)
- Unit colours by site, with a switch to one column per site beyond 20 units (D20)
- Green means "complete / positive" and is lime (D21); status colours left for Phase 3 (K12)

## Phase 3: house shell and accent (batches 5 and 6, 21 Oct 2026) — done

- Accent wherever it is decoration; tabs painted as in Flows (D25)
- One picker box with shared day and month, dates in the visitor's language (D22); pill inside the box (D23); Methodology and GR | EN on one row on mobile (D24); pending pill stays orange (D26)
- Language switch repaired (D27)
- Methodology modal as in live: boxed X, focus handling (D28); "Methodology →" in every tab (D29); footer (D30)

## Phase 4: texts (batch 8, 21 Oct 2026) — done

- No all-caps; casing rule for Greek and English (D32)
- Greek page fully Greek, with the glossary and the Greek title (D33)
- Legends, axis texts, mobile captions and tab title translated (D34); the (GWh) title corrected (D35)

## Phase 5: charts (batch 10, 21 Oct 2026) — done

- Chart.js 4.5.1 pinned, shared defaults, no plugins (D38)
- Hours 00 … 23 on the axes and 12–13 in the tooltips (D39)
- Own HTML tooltips on all 8 charts (D40); Arbitrage tooltip by site or one unit alone (D41)
- Follow-up (batch 11): repeated title removed, inactive units faded with "–" for zeros, shorter price legend, "5k" ticks on phones (D42–D45)

## Phase 6: mobile (batch 12, 21 Oct 2026) — done

The four tabs were opened in a real Chromium at 360 px (Greek and English) and measured: no horizontal overflow, one divider line under the header (H01), and these fixes:

- Arbitrage: legend per site on a phone, fitted table, same hour-alignment chip as the other tabs (D46–D48)
- Daily: every unit name on the axis (D49); "–" when the SCADA file is missing (D50); shorter red tile (D51)
- Follow-up (batch 13): the phone legend follows the chosen unit (D52)

## Phase 7: data files (batch 14, 25 Oct 2026) — measured, one file kept

- Measured in a real browser (D54): 106 KB gzip today, first chart after 3.7 s on Slow 4G; the network is the limit
- Revisits cost 183 bytes instead of 104 KB (D53)
- `scripts/data_size.py` measures the file and tells how far the limit is

**Trigger:** gzip above 250 KB, or more than 5 s to the first chart on Slow 4G. Measured on 2 Dec 2026: about 138 days away at today's pace (mid-April 2027), sooner if the number of units grows; plan the split for March 2027.

**Plan when the trigger is reached** (not started): every view of the page is one day or one month, so the history can be cut by month.
1. `data/index.json`: the list of days with their completeness flag, the units and the last update (a few KB).
2. `data/2026-10.json`, `data/2026-11.json`, …: the rows of one month each, written by `update_data.py` with the same atomic write.
3. The page loads the index and the month it shows (the latest at first); other months are fetched when the visitor picks them and kept in memory.
4. The one-hour alignment needs the last hour of the previous day: each month file also carries that one day from the month before.
5. Old files never change, so the browser caches them for good; only the current month is revalidated.

## Capacity & duration tab (batches 16, 18 and 22)

Done: `capacity.py` (SCADA only), `data/capacity.json`, the fifth tab and, from batch 22, the redesign: KPIs, fleet chart, unit cards with their own chart (accordion / master-detail), no records (D76), the sixth tab "Changes & monitoring" (D77), maxima that never decrease (D78), commissioning of 40 days and a base of 14 days (D79), three different days, "to be confirmed" and the date "since" (D80), categories, time margins and likely file errors (D81), suspect data days (D82). ADMIE codes only (D63).

Next, when there is a reason:
- Look again at the 40 days of commissioning after a few more units pass it (ENW, PPC, OPT_03SB): if they ramp for longer, change `COMMISSIONING_DAYS`
- Look at STO_02SP (K15) and at the recoveries of use shown as upgrades (K19)
- If the number of units grows to 40–50, add a filter or sort to the unit list (by site, by status)

## Monthly tab review (batch 19, 26 Oct 2026)

Done: the avoided curtailment in two layers (D67), the thermal displacement as upper bound and net (D68), the scope line (D66) and the methodology title (D69).

Next, when there is a reason:
- Read the ISP and Day-Ahead forecast files to find out why the surplus appears at prices above 5 € (K17)
- Re-run `scripts/check_curtailment_rule.py` after a few months: if the share of cheap hours with a surplus falls under 97%, review the core rule

## Mobile header (batch 20, 26 Oct 2026)

Done: the secondary box, the 3 + 2 tabs, the up-arrow, the methodology button at the current section, no scope line in the header (D70–D74).

Next, when there is a reason:
- **Hub standard (H06):** if this pattern works in daily use, propose it for the other dashboards of the hub: one dark secondary box, light main tabs, no horizontal scroll on the tabs, an up-arrow, a text of two lines allowed
- Look again at a bottom navigation bar only if the owner finds it hard to switch tabs on a long page

## Data quality (batches 24 and 25, 1 Nov 2026)

Done: frozen-measurement detector, suspect days ignored in the Capacity tab, idle threshold per unit, the ⚠ bar and the switch "Without them" (D86–D91); the dates of the manual run ignore spaces and the package versions are pinned (D92). The re-run of 9–10 Aug gave identical data (D90).

Next, when there is a reason:
- Watch how `FROZEN_HOURS = 6` behaves for a few weeks (the owner finds it "many"); lower it only if the data show shorter freezes
- When a package version is raised: test it first, change `requirements.txt`, and the Excel engine is already `calamine` (D114); after one week of the safety net with no difference, remove the old engine (`xlrd`, deprecated in pandas 3.1) and the comparison

## Decided on 12 Nov 2026

- The commissioning clock counts active days (D97); the order of the list and of the timeline (D99); the capacity data cannot stop the dashboard any more (D98)
- **Rule:** a change of the page that reads a new field of `capacity.json` goes up together with a run of the workflow (empty dates), and the page must still work with the old file

## Checks with a date

- 22 Oct 2026: first 07:04 run after batch 1; check that `data/meta.json` appears (K09), that there is one run per day, and that the previous day's SCADA file was already there (K08)
- 26 Oct 2026 (after the 07:04 run): `data/capacity.json` must be committed by the workflow for the first time (the file comes with batch 16 for 24 Oct); then the real SCADA of the 25-hour day (K06). In `data/historical.json` the rows of `bessHourly` for 2026-10-25 must have `25:00`; the log of the run must show no "⚠ SCADA … SUM" lines for that day; the Arbitrage tab for 25 Oct shows 25 columns (00 … 24). Spring 2027 (28 Mar) is the 23-hour day: repeat this check then
- First day with more than 20 units (now 16): check the Arbitrage chart switches to sites and reads well (K14)

## Later

- `ARCHITECTURE.md`, `DATA_DICTIONARY.md`, `METHODS.md` (the source text of the methodology modal)
