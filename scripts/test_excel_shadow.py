#!/usr/bin/env python3
"""Έλεγχοι του κύριου κινητήρα calamine με δίχτυ ασφαλείας xlrd/openpyxl (D108, D114). Χωρίς δίκτυο.
Τρέξε:  python3 scripts/test_excel_shadow.py   (από τη ρίζα του repo)
Χρειάζεται:  pip install xlwt python-calamine xlrd openpyxl  (το xlwt μόνο για τη δοκιμή, φτιάχνει δοκιμαστικό .xls)"""
import io, sys, datetime as dt
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd
import update_data as U

ok = 0


def check(name, cond, info=""):
    global ok
    print(("✔" if cond else "✘"), name, info)
    if not cond:
        raise SystemExit(1)
    ok += 1


def reset():
    U.SHADOW.update({"files": 0, "same": 0, "diff": 0, "err": 0, "engines": {}, "missing": False, "used": {"calamine": 0, "legacy": 0}})


ROWS = [["System Production", None, None], ["TOTAL PUMPING", 12.5, 3], ["MYT_BZ1_02_SB", 0, -4.25], ["date", dt.datetime(2026, 12, 7), "κείμενο  "]]


def make_xls():
    import xlwt
    wb = xlwt.Workbook()
    wb.add_sheet("XDO_METADATA").write(0, 0, "meta")
    ws = wb.add_sheet("System_Production")
    fmt = xlwt.easyxf(num_format_str="YYYY-MM-DD")
    for r, row in enumerate(ROWS):
        for c, v in enumerate(row):
            if v is None:
                continue
            ws.write(r, c, v, fmt) if isinstance(v, dt.datetime) else ws.write(r, c, v)
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()


def make_xlsx():
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        pd.DataFrame([["meta"]]).to_excel(w, sheet_name="XDO_METADATA", header=False, index=False)
        pd.DataFrame(ROWS).to_excel(w, sheet_name="System_Production", header=False, index=False)
    return buf.getvalue()


for label, content in (("xls (xlrd)", make_xls()), ("xlsx (openpyxl)", make_xlsx())):
    reset()
    df = U.read_excel_smart(content, markers=("TOTAL PUMPING",), prefer_sheets=("System_Production",))
    base, _e = U._read_excel_smart(content, markers=("TOTAL PUMPING",), prefer_sheets=("System_Production",))
    check(f"{label}: διαβάζεται το φύλλο System_Production (όχι το XDO_METADATA)", df is not None and df.shape == (4, 3) and df.iloc[1, 0] == "TOTAL PUMPING", df.shape)
    check(f"{label}: ο πίνακας ισοδυναμεί με του παλιού κινητήρα (τιμές και είδη κελιών)", U._frames_diff(df, base)[0] == 0)
    check(f"{label}: χρησιμοποιήθηκε ο calamine", U.SHADOW["used"] == {"calamine": 1, "legacy": 0}, U.SHADOW["used"])
    check(f"{label}: ο έλεγχος σκιάς βρίσκει τους δύο κινητήρες ίδιους", U.SHADOW["files"] == 1 and U.SHADOW["same"] == 1 and U.SHADOW["diff"] == 0 and U.SHADOW["err"] == 0, dict(U.SHADOW))

# διαφορά: ο calamine δίνει διαφορετική τιμή → καταγράφεται, ΑΛΛΑ το αποτέλεσμα μένει του προεπιλεγμένου
content = make_xlsx()
real = U._read_excel_smart
def altered(c, m=(), p=(), engine=None):
    d, e = real(c, m, p, engine)
    if engine == "calamine":
        d = d.copy(); d.iloc[1, 1] = 999
    return d, e
reset()
with mock.patch.object(U, "_read_excel_smart", altered):
    df = U.read_excel_smart(content, markers=("TOTAL PUMPING",))
check("διαφορά κελιού: καταγράφεται (diff=1)", U.SHADOW["diff"] == 1 and U.SHADOW["same"] == 0, dict(U.SHADOW))
check("διαφορά κελιού: το αποτέλεσμα που επιστρέφεται μένει αυτό του προεπιλεγμένου κινητήρα (12.5)", df.iloc[1, 1] == 12.5, df.iloc[1, 1])

# άλλο σχήμα
def reshaped(c, m=(), p=(), engine=None):
    d, e = real(c, m, p, engine)
    return (d.iloc[:-1] if engine == "calamine" else d), e
reset()
with mock.patch.object(U, "_read_excel_smart", reshaped):
    df = U.read_excel_smart(content, markers=("TOTAL PUMPING",))
check("διαφορετικό σχήμα: καταγράφεται και η ανάγνωση δεν αλλάζει", U.SHADOW["diff"] == 1 and df.shape == (4, 3), dict(U.SHADOW))

# σφάλμα του calamine: δεν σταματά τίποτα
def broken(c, m=(), p=(), engine=None):
    if engine == "calamine":
        raise RuntimeError("calamine χάλασε")
    return real(c, m, p, engine)
reset()
with mock.patch.object(U, "_read_excel_smart", broken):
    df = U.read_excel_smart(content, markers=("TOTAL PUMPING",))
check("σφάλμα calamine: μετριέται (err=1) και το αρχείο διαβάζεται κανονικά", U.SHADOW["err"] == 1 and df is not None and df.shape == (4, 3), dict(U.SHADOW))

# χωρίς εγκατεστημένο calamine
reset()
with mock.patch.dict(sys.modules, {"python_calamine": None}):
    df = U.read_excel_smart(content, markers=("TOTAL PUMPING",))
check("χωρίς python-calamine: σιωπηλά, το αρχείο διαβάζεται, σημειώνεται στη σύνοψη", df is not None and U.SHADOW["missing"] is True and U.SHADOW["same"] == 0)

# απενεργοποίηση με SHADOW_EXCEL=0
reset()
with mock.patch.dict("os.environ", {"SHADOW_EXCEL": "0"}):
    U.read_excel_smart(content, markers=("TOTAL PUMPING",))
check("SHADOW_EXCEL=0: δεν γίνεται κανένας έλεγχος", U.SHADOW["files"] == 0)

# κανονικοποίηση κελιών
n = U._norm_cell
check("5 και 5.0 είναι το ίδιο κελί, NaN και κενό ίδια, ημερομηνία ISO", n(5) == n(5.0) and n(float("nan")) == n(None) == n("") and n(dt.datetime(2026, 12, 7)) == n(dt.date(2026, 12, 7)) == "2026-12-07")

# D114: είδος κελιού — το «5» ως κείμενο ≠ το 5 ως αριθμός, το κείμενο από κενά = κενό
k = U._cell_kind
check("είδη κελιών: 5 αριθμός, «5» κείμενο, «  » και NaN κενό, ημερομηνία d", k(5) == "n" and k("5") == "s" and k("  ") == "e" and k(float("nan")) == "e" and k(dt.datetime(2026, 12, 7)) == "d")
a = pd.DataFrame([["x", 5]], dtype=object); b = pd.DataFrame([["x", "5"]], dtype=object)
check("πίνακες με το ίδιο κείμενο αλλά άλλο είδος κελιού διαφέρουν", U._frames_diff(a, b)[0] == 1)

# D114: διαφωνία ή σφάλμα → χρησιμοποιείται ο παλιός κινητήρας
content = make_xlsx()
for name, patch in (("διαφορά κελιού", altered), ("διαφορετικό σχήμα", reshaped), ("σφάλμα calamine", broken)):
    reset()
    with mock.patch.object(U, "_read_excel_smart", patch):
        df = U.read_excel_smart(content, markers=("TOTAL PUMPING",))
    check(f"{name}: επιστρέφεται ο πίνακας του παλιού κινητήρα και μετριέται", df.shape == (4, 3) and df.iloc[1, 1] == 12.5 and U.SHADOW["used"] == {"calamine": 0, "legacy": 1}, U.SHADOW["used"])
reset()
with mock.patch.dict(sys.modules, {"python_calamine": None}):
    df = U.read_excel_smart(content, markers=("TOTAL PUMPING",))
check("χωρίς python-calamine: χρησιμοποιείται ο παλιός κινητήρας", df is not None and U.SHADOW["used"] == {"calamine": 0, "legacy": 1})
reset()
with mock.patch.dict("os.environ", {"EXCEL_ENGINE": "legacy"}):
    df = U.read_excel_smart(content, markers=("TOTAL PUMPING",))
check("EXCEL_ENGINE=legacy: επιστρέφεται πάντα ο παλιός κινητήρας (ο calamine μόνο ελέγχεται)", df is not None and U.SHADOW["same"] == 1 and U.SHADOW["used"] == {"calamine": 0, "legacy": 0})
reset()
with mock.patch.dict("os.environ", {"SHADOW_EXCEL": "0"}):
    df = U.read_excel_smart(content, markers=("TOTAL PUMPING",))
check("SHADOW_EXCEL=0: χωρίς έλεγχο διαβάζει ο παλιός κινητήρας, τίποτα δεν χαλάει", df is not None and df.shape == (4, 3) and U.SHADOW["files"] == 0 and U.SHADOW["used"]["legacy"] == 1)

# η σύνοψη δεν σπάει
reset(); U.SHADOW.update({"files": 3, "same": 3, "engines": {"xlrd": 1, "openpyxl": 2}, "used": {"calamine": 3, "legacy": 0}})
U.print_shadow_summary()
print(f"\nΟΚ: {ok} έλεγχοι")
