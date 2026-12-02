#!/usr/bin/env python3
"""Έλεγχοι της εφεδρικής πηγής MCP (ΑΔΜΗΕ) στο update_data.py (D100). Χωρίς δίκτυο: οι απαντήσεις είναι ψεύτικες.
Τρέξε:  python3 scripts/test_mcp_fallback.py   (από τη ρίζα του repo)"""
import sys
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import update_data as U

ok = 0
U.http_get = lambda *a, **k: None   # κανένα πραγματικό αίτημα· τα τεστ που το χρειάζονται το αντικαθιστούν


def check(name, cond, info=""):
    global ok
    print(("✔" if cond else "✘"), name, info)
    if not cond:
        raise SystemExit(1)
    ok += 1


def admie_cache(days):
    """days: {YYYYMMDD: {ώρα Ελλάδας: τιμή}} (έτοιμη cache, χωρίς αιτήματα)"""
    return {d: dict(v) for d, v in days.items()}


full = lambda base: {h: base + h for h in range(1, 25)}

# 1. Στοίχιση: η ώρα 1 της ημέρας αγοράς D είναι η ώρα 2 της ελληνικής ημέρας D· η ώρα 24 είναι η ώρα 1 της D+1
st, _e, n = U.day_window_utc("2026-11-20")
from datetime import timedelta
check("ημέρα αγοράς 20/11: 24 ώρες", n == 24)
check("ώρα αγοράς 1 → ελληνική 20/11, ώρα 2", U.greek_slot(st) == ("20261120", 2), U.greek_slot(st))
check("ώρα αγοράς 24 → ελληνική 21/11, ώρα 1", U.greek_slot(st + timedelta(hours=23)) == ("20261121", 1))

# 2. Πλήρης ΑΔΜΗΕ → αποθηκεύεται με πεδίο πηγής
cache = admie_cache({"20261120": full(100), "20261121": {1: 7.0}})
db = {"mcpHourly": []}
check("πλήρης ημέρα ΑΔΜΗΕ: αποθηκεύεται", U.fetch_admie_mcp("2026-11-20", db, cache))
row = db["mcpHourly"][0]
check("η γραμμή έχει πεδίο πηγής ΑΔΜΗΕ", row.get(U.MCP_SRC_KEY) == U.MCP_SRC_ADMIE)
check("ώρα 1 = ελληνική ώρα 2 (102)", row["1:00"] == 102)
check("ώρα 23 = ελληνική ώρα 24 (124)", row["23:00"] == 124)
check("ώρα 24 = ώρα 1 της επόμενης ημέρας (7.0)", row["24:00"] == 7.0)

# 3. Ελλιπής ΑΔΜΗΕ → τίποτα δεν αποθηκεύεται (κενό αντί για λάθος)
part = full(100); del part[13]
db = {"mcpHourly": []}
check("λείπει μία ώρα: δεν αποθηκεύεται", not U.fetch_admie_mcp("2026-11-20", db, admie_cache({"20261120": part, "20261121": {1: 7.0}})) and db["mcpHourly"] == [])
db = {"mcpHourly": []}
check("λείπει η επόμενη ημέρα (ώρα 24): δεν αποθηκεύεται", not U.fetch_admie_mcp("2026-11-20", db, admie_cache({"20261120": full(100)})) and db["mcpHourly"] == [])

# 4. Ημέρα με τιμές ENTSO-E δεν αντικαθίσταται από τον ΑΔΜΗΕ
good = {"Ημερομηνία": "2026-11-20", **{f"{h}:00": 50.0 for h in range(1, 25)}}
db = {"mcpHourly": [dict(good)]}
check("υπάρχει ENTSO-E: ο ΑΔΜΗΕ δεν το πειράζει", not U.fetch_admie_mcp("2026-11-20", db, cache) and db["mcpHourly"] == [good])

# 5. Ημέρα από ΑΔΜΗΕ ξανατρέχει χωρίς διπλή γραμμή
db = {"mcpHourly": []}
U.fetch_admie_mcp("2026-11-20", db, cache); U.fetch_admie_mcp("2026-11-20", db, cache)
check("δεύτερο τρέξιμο ΑΔΜΗΕ: μία γραμμή", len(db["mcpHourly"]) == 1)

# 6. Όταν το ENTSO-E γίνει διαθέσιμο, αντικαθιστά τη γραμμή ΑΔΜΗΕ και χάνει το πεδίο πηγής
class R:
    ok = True
    text = "<xml/>"
db = {"mcpHourly": []}
U.fetch_admie_mcp("2026-11-20", db, cache)
with mock.patch.object(U, "ENTSOE_TOKEN", "x"), mock.patch.object(U, "http_get", lambda *a, **k: R()), \
     mock.patch.object(U, "parse_entsoe_xml", lambda *a, **k: [60.0 + h for h in range(24)]):
    check("fetch_entsoe επιτυχές", U.fetch_entsoe("2026-11-20", db) is True)
check("η γραμμή ΑΔΜΗΕ αντικαταστάθηκε από ENTSO-E (χωρίς πεδίο πηγής)", len(db["mcpHourly"]) == 1 and U.MCP_SRC_KEY not in db["mcpHourly"][0] and db["mcpHourly"][0]["1:00"] == 60.0)

# 7. Ενημέρωση ENTSO-E που αποτυγχάνει επιστρέφει False
with mock.patch.object(U, "ENTSOE_TOKEN", "x"), mock.patch.object(U, "http_get", lambda *a, **k: None):
    check("ENTSO-E χωρίς απάντηση → False", U.fetch_entsoe("2026-11-20", {"mcpHourly": []}) is False)

# 8. Ημέρα 25 ωρών (25/10/2026): όλες οι ώρες βρίσκουν θέση ≤ 25
st, _e, n = U.day_window_utc("2026-10-25")
slots = [U.greek_slot(st + timedelta(hours=k)) for k in range(n)]
check("25/10 έχει 25 ώρες αγοράς και όλες με θέση 1…25", n == 25 and all(1 <= hr <= 25 for _d, hr in slots), slots[:3])

# 9. Απάντηση ΑΔΜΗΕ: διαβάζονται μόνο GR, με ώρα και τιμή· λάθος απάντηση = κενό
class J:
    ok = True
    def json(self):
        return {"items": [{"country": "GR", "hr": 1, "value": "12.5"}, {"country": "BG", "hr": 1, "value": 99},
                          {"country": "GR", "hr": 2, "value": None}, {"country": "GR", "hr": 3, "value": 4}]}
with mock.patch.object(U, "http_get", lambda *a, **k: J()):
    got = U.admie_day_prices("20261120", {})
check("μόνο GR και έγκυρες τιμές", got == {1: 12.5, 3: 4.0}, got)
class Bad:
    ok = True
    def json(self):
        raise ValueError("όχι json")
with mock.patch.object(U, "http_get", lambda *a, **k: Bad()):
    check("μη αναγνώσιμη απάντηση → κενό, χωρίς σφάλμα", U.admie_day_prices("20261120", {}) == {})

print(f"\nΟΚ: {ok} έλεγχοι")
