#!/usr/bin/env python3
"""Checks that the documentation still matches the repository (D116). No network, no packages beyond the standard library.
Run by hand from the repository root, like the tests:   python3 scripts/check_docs.py

  1. every decision (D), known issue (K) and housekeeping item (H) mentioned in the docs exists;
  2. every file path written in backticks exists;
  3. the tables of DATA_DICTIONARY.md (marked with <!-- keys: ... -->) list exactly the keys of the real JSON files;
  4. the constants quoted in the docs are the constants of the code;
  5. every script in scripts/ is listed in README.md and ARCHITECTURE.md.
Exit code 0 = all good, 1 = something to fix (every problem is printed)."""
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ["README.md", "docs/ARCHITECTURE.md", "docs/DATA_DICTIONARY.md", "docs/METHODS.md"]
HOUR = re.compile(r"^\d{1,2}:00$")
problems, n_checks = [], 0


def check(ok, msg):
    global n_checks
    n_checks += 1
    if not ok:
        problems.append(msg)


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def constants(rel):
    """Module-level NAME = literal (and NAME1, NAME2 = a, b) of a Python file, without importing it."""
    out = {}
    for node in ast.parse(read(rel)).body:
        if not isinstance(node, ast.Assign):
            continue
        try:
            val = ast.literal_eval(node.value)
        except Exception:
            continue
        t = node.targets[0]
        if isinstance(t, ast.Name):
            out[t.id] = val
        elif isinstance(t, ast.Tuple) and isinstance(val, tuple) and len(t.elts) == len(val):
            for e, v in zip(t.elts, val):
                if isinstance(e, ast.Name):
                    out[e.id] = v
    return out


docs = {d: read(d) for d in DOCS if (ROOT / d).exists()}

# 1. references D / K / H ------------------------------------------------------------------------------------------
dec = set(re.findall(r"^\| (D\d+) \|", read("docs/DECISIONS.md"), re.M))
issues = set(re.findall(r"^\| ([KH]\d+) \|", read("docs/KNOWN_ISSUES.md"), re.M))
known = dec | issues
for d, text in docs.items():
    for letter, num in sorted(set(re.findall(r"\b([DKH])(\d{2,3})\b", text))):
        ref = letter + num
        check(ref in known, f"{d}: {ref} is not in DECISIONS.md / KNOWN_ISSUES.md")

# 2. file paths in backticks ---------------------------------------------------------------------------------------
EXT = (".py", ".md", ".json", ".js", ".html", ".css", ".yml", ".txt")
for d, text in docs.items():
    for tok in sorted(set(re.findall(r"`([^`\s]+)`", text))):
        if not (("/" in tok or tok.endswith(EXT)) and not re.search(r"[<>*…\[\]{}=:]|YYYY", tok)):
            continue
        if tok.startswith(("http", "//")) or tok.endswith("/"):
            continue
        cands = [ROOT / tok] + [ROOT / sub / tok for sub in ("data", "docs", "scripts", "css")]
        check(any(c.exists() for c in cands), f"{d}: the file `{tok}` does not exist")

# 3. field tables ----------------------------------------------------------------------------------------------------
hist = json.loads(read("data/historical.json"))
cap = json.loads(read("data/capacity.json"))
meta = json.loads(read("data/meta.json"))


def keys_of(rows):
    """Keys of the records, without the hour columns (01:00 … 25:00), which the tables describe in one row."""
    return {k for r in rows for k in r if not HOUR.match(k)}


events = [c for u in cap["units"] for c in u["changes"]]
EXPECTED = {
    "historical": set(hist),
    "meta": set(meta),
    "capacity": set(cap),
    "capacity.params": set(cap["params"]),
    "capacity.units": {k for u in cap["units"] for k in u},
    "capacity.suspect_days": {k for u in cap["units"] for s in u["suspect_days"] for k in s},
    "capacity.fleet_weekly": {k for w in cap["fleet"]["weekly"] for k in w},
    "capacity.changes": set(cap["changes"]),
    "capacity.event": {k for e in events for k in e},
}
for k, rows in hist.items():
    EXPECTED["historical." + k] = keys_of(rows)
check(all("unit" in e and set(e) - {"unit"} <= EXPECTED["capacity.event"] for e in cap["changes"]["latest"]),
      "capacity.json: an item of changes.latest has fields that are not in the event table")

dd = docs.get("docs/DATA_DICTIONARY.md", "")
seen_marks = set()
for m in re.finditer(r"<!-- keys: ([\w.]+) -->\n((?:\|.*\n)+)", dd):
    name, table = m.group(1), m.group(2)
    seen_marks.add(name)
    rows = [ln for ln in table.splitlines()[2:]]           # skip header and separator
    documented = set()
    for ln in rows:
        cell = ln.split("|")[1].strip()
        if "…" in cell:
            continue
        documented |= set(re.findall(r"`([^`]+)`", cell))
    if name not in EXPECTED:
        problems.append(f"DATA_DICTIONARY.md: unknown table marker '{name}'")
        continue
    real = EXPECTED[name]
    check(documented == real, f"DATA_DICTIONARY.md [{name}]: not documented {sorted(real - documented)}; documented but not in the file {sorted(documented - real)}")
for name in EXPECTED:
    if dd:
        check(name in seen_marks, f"DATA_DICTIONARY.md: no table marked for {name}")

# 4. constants -------------------------------------------------------------------------------------------------------
C = constants("capacity.py")
U = constants("update_data.py")


def nums(s):
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", s)]


def doc_row(text, key):
    m = re.search(r"^\| `%s` \|(.*)\|\s*$" % re.escape(key), text, re.M)
    return m.group(1) if m else None


PARAM_ROWS = {   # row of the params table -> value in capacity.py (the last number of the row)
    "tau_mwh": C["TAU"], "commissioning_days": C["COMMISSIONING_DAYS"], "baseline_days": C["BASELINE_DAYS"],
    "baseline_cycles": C["BASELINE_CYCLES"], "assured_n": C["ASSURED_N"], "upgrade_pct": C["UPGRADE"] * 100,
    "class_tolerance_h": C["CLASS_TOL"], "meaningful_share": C["MEANINGFUL_SHARE"], "pause_min_days": C["PAUSE_MIN_DAYS"],
    "watch_exit_days": C["WATCH_EXIT_DAYS"],
}
for key, val in PARAM_ROWS.items():
    row = doc_row(dd, key)
    check(row is not None and nums(row) and abs(nums(row)[-1] - val) < 1e-9, f"DATA_DICTIONARY.md: row `{key}` does not say {val}")
row = doc_row(dd, "rte_valid")
check(row is not None and nums(row)[-2:] == [C["RTE_MIN"], C["RTE_MAX"]], "DATA_DICTIONARY.md: rte_valid is not [RTE_MIN, RTE_MAX]")

# (document, regex with the number in group 1, real value, text for the message)
arch = docs.get("docs/ARCHITECTURE.md", "")
TEXT_CHECKS = [
    (arch, r"`DAYS_TO_FETCH = (\d+)`", U["DAYS_TO_FETCH"], "DAYS_TO_FETCH"),
    (arch, r"`SCADA_FIRST_VALID_DATE` \((\d{4}-\d\d-\d\d)\)", U["SCADA_FIRST_VALID_DATE"], "SCADA_FIRST_VALID_DATE"),
    (dd, r"same value for (\d+) hours or more", C["FROZEN_HOURS"], "FROZEN_HOURS"),
    (dd, r"above ([\d.]+) times the unit's own", C["SPIKE_RATIO"], "SPIKE_RATIO"),
    (dd, r"larger of ([\d.]+) and [\d.]+ %", C["TAU"], "TAU (idle threshold)"),
    (dd, r"larger of [\d.]+ and ([\d.]+) %", C["TAU_SHARE"] * 100, "TAU_SHARE"),
    (dd, r"rise of at least ([\d.]+) %", C["UPGRADE"] * 100, "UPGRADE"),
    (dd, r"first day after the (\d+)th \*\*active\*\* day", C["COMMISSIONING_DAYS"], "COMMISSIONING_DAYS"),
]
meth = docs.get("docs/METHODS.md", "")


def js_constants(rel):
    return {k: float(v) for k, v in re.findall(r"^const ([A-Z_]+) = (-?[\d.]+);", read(rel), re.M)}


J = js_constants("dashboard.js")
TEXT_CHECKS += [
    (meth, r"η = ([\d.]+) % \(`SPREAD_ETA`", J["SPREAD_ETA"] * 100, "SPREAD_ETA"),
    (meth, r"\*\*≤ (\d+) €/MWh\*\*", J["CURTAILMENT_PRICE_THRESHOLD"], "CURTAILMENT_PRICE_THRESHOLD"),
    (meth, r"at least (\d+) MWh \(`SURPLUS_HOUR_MIN_MWH`\)", J["SURPLUS_HOUR_MIN_MWH"], "SURPLUS_HOUR_MIN_MWH"),
    (meth, r"(\d+)th percentile \(`SURPLUS_HIGH_DAY_PERCENTILE`\)", J["SURPLUS_HIGH_DAY_PERCENTILE"] * 100, "SURPLUS_HIGH_DAY_PERCENTILE"),
    (meth, r"`max\(([\d.]+), [\d.]+ % × P99\)`", C["TAU"], "TAU"),
    (meth, r"`max\([\d.]+, ([\d.]+) % × P99\)`", C["TAU_SHARE"] * 100, "TAU_SHARE"),
    (meth, r"up to (\d+) idle hours \(`GAP`\)", C["GAP"], "GAP"),
    (meth, r"between ([\d.]+) and [\d.]+\.", C["RTE_MIN"], "RTE_MIN"),
    (meth, r"between [\d.]+ and ([\d.]+)\.", C["RTE_MAX"], "RTE_MAX"),
    (meth, r"the (\d+)(?:st|nd|rd|th) highest value from three", C["ASSURED_N"], "ASSURED_N"),
    (meth, r"first (\d+) \*\*active\*\* days", C["COMMISSIONING_DAYS"], "COMMISSIONING_DAYS"),
    (meth, r"a baseline of (\d+) days", C["BASELINE_DAYS"], "BASELINE_DAYS"),
    (meth, r"days and (\d+) valid cycles", C["BASELINE_CYCLES"], "BASELINE_CYCLES"),
    (meth, r"`int\(d \+ ([\d.]+)\)`", C["CLASS_TOL"], "CLASS_TOL"),
    (meth, r"none below ([\d.]+) h", C["MIN_CLASS_H"], "MIN_CLASS_H"),
    (meth, r"at least (\d+) % above the previous level \(`UPGRADE`\)", C["UPGRADE"] * 100, "UPGRADE"),
    (meth, r"within (\d+) days are merged into one \(`MERGE_DAYS`\)", C["MERGE_DAYS"], "MERGE_DAYS"),
    (meth, r"in (\d+) or more units within", C["SHARED_MIN_UNITS"], "SHARED_MIN_UNITS"),
    (meth, r"units within (\d+) days is flagged", C["SHARED_DAYS"], "SHARED_DAYS"),
    (meth, r"\*frozen\* \((\d+) or more consecutive hours", C["FROZEN_HOURS"], "FROZEN_HOURS"),
    (meth, r"at least (\d+) % of the unit's P99", C["FROZEN_SHARE"] * 100, "FROZEN_SHARE"),
    (meth, r"above ([\d.]+) times the unit's P99", C["SPIKE_RATIO"], "SPIKE_RATIO"),
    (meth, r"and (\d+) active hours\.", C["SPIKE_MIN_HOURS"], "SPIKE_MIN_HOURS"),
    (meth, r"moves at least (\d+) % of the unit's cycle energy", C["MEANINGFUL_SHARE"] * 100, "MEANINGFUL_SHARE"),
    (meth, r"`max\((\d+), longest earlier pause", C["PAUSE_MIN_DAYS"], "PAUSE_MIN_DAYS"),
    (meth, r"earlier pause in the last (\d+) days", C["PAUSE_HISTORY_DAYS"], "PAUSE_HISTORY_DAYS"),
    (meth, r"at least (\d+) meaningful days in the 14 before", C["PAUSE_MIN_ACTIVE"], "PAUSE_MIN_ACTIVE"),
    (meth, r"shared by (\d+) or more working units", C["SHARED_WEAK_UNITS"], "SHARED_WEAK_UNITS"),
    (meth, r"until it has (\d+) meaningful days in a row", C["WATCH_EXIT_DAYS"], "WATCH_EXIT_DAYS"),
    (meth, r"re-reads the last (\d+) days only", U["DAYS_TO_FETCH"], "DAYS_TO_FETCH"),
    (meth, r"began \(([\d]+ \w+ \d{4})\)", "18 Jun 2026", "SCADA start text"),
]
for text, rx, real, label in TEXT_CHECKS:
    m = re.search(rx, text)
    if not m:
        check(False, f"docs: the sentence for {label} was not found (pattern {rx})")
        continue
    got = m.group(1)
    ok = got == real if isinstance(real, str) else abs(float(got) - real) < 1e-9
    check(ok, f"docs: {label} is {got} in the text but {real} in the code")
src = read("update_data.py")
m = re.search(r'DAY_DELAY_SECONDS", "(\d+)"', src)
m2 = re.search(r"`DAY_DELAY_SECONDS` \(default (\d+)\)", arch)
check(bool(m and m2 and m.group(1) == m2.group(1)), "ARCHITECTURE.md: the default of DAY_DELAY_SECONDS does not match update_data.py")
wf = read(".github/workflows/update.yml")
check("schedule:" not in re.sub(r"#.*", "", wf), "update.yml has a schedule: block (D05 says there is none)")
check(re.search(r"timeout-minutes: 30", wf) is not None and "30 minutes" in arch, "ARCHITECTURE.md: the timeout (30 minutes) does not match update.yml")
check("update-bess-data" in wf and "update-bess-data" in arch, "ARCHITECTURE.md: the concurrency group does not match update.yml")

# 5. every script is listed -------------------------------------------------------------------------------------------
for f in sorted((ROOT / "scripts").glob("*.py")):
    for d in ("README.md", "docs/ARCHITECTURE.md"):
        check(f.name in docs.get(d, ""), f"{d}: scripts/{f.name} is not listed")

if problems:
    print(f"✗ {len([p for p in problems if p])} problem(s) in {n_checks} checks:")
    for p in problems:
        if p:
            print("  -", p)
    sys.exit(1)
print(f"✔ docs match the repository ({n_checks} checks)")
