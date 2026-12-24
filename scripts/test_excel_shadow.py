#!/usr/bin/env python3
"""Έλεγχοι της ανάγνωσης Excel με τον calamine (D108, D114, D115). Χωρίς δίκτυο.
Τρέξε:  python3 scripts/test_excel_shadow.py   (από τη ρίζα του repo)
Χρειάζεται:  pip install -r requirements.txt  ΚΑΙ  pip install xlwt xlrd openpyxl
(τα τρία τελευταία μόνο για τη δοκιμή: το xlwt φτιάχνει δοκιμαστικό .xls, ο xlrd και ο openpyxl είναι ο ανεξάρτητος έλεγχος των τιμών· η παραγωγή τα έχει αφαιρέσει)."""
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
    U.EXCEL.update({"files": 0, "err": 0})


def norm(x):
    """Κείμενο σύγκρισης κελιού: κενά/NaN → '', αριθμοί με 9 σημαντικά ψηφία (5 = 5.0), ημερομηνίες ISO."""
    if x is None:
        return ""
    try:
        if pd.isna(x):
            return ""
    except (TypeError, ValueError):
        pass
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, (int, float)):
        return f"{float(x):.9g}"
    if hasattr(x, "isoformat"):
        t = x.isoformat()
        return t[:-9] if t.endswith("T00:00:00") else t
    return str(x).strip()


def same(a, b):
    return a.shape == b.shape and (a.map(norm).values == b.map(norm).values).all()


ROWS = [["System Production", None, None], ["TOTAL PUMPING", 12.5, 3], ["MYT_BZ1_02_SB", 0, -4.25], ["date", dt.datetime(2026, 12, 7), "κείμενο  "]]


def make_xls(sheets=("XDO_METADATA", "System_Production")):
    import xlwt
    wb = xlwt.Workbook()
    for name in sheets:
        ws = wb.add_sheet(name)
        if name.startswith("XDO"):
            ws.write(0, 0, "meta")
            continue
        fmt = xlwt.easyxf(num_format_str="YYYY-MM-DD")
        for r, row in enumerate(ROWS):
            for c, v in enumerate(row):
                if v is None:
                    continue
                ws.write(r, c, v, fmt) if isinstance(v, dt.datetime) else ws.write(r, c, v)
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()


def make_xlsx(sheets=("XDO_METADATA", "System_Production")):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for name in sheets:
            data = [["meta"]] if name.startswith("XDO") else ROWS
            pd.DataFrame(data).to_excel(w, sheet_name=name, header=False, index=False)
    return buf.getvalue()


# 1. διαβάζει σωστά και τα δύο είδη αρχείων, με τον calamine, και συμφωνεί με τον ανεξάρτητο έλεγχο
for label, content, oracle in (("xls", make_xls(), "xlrd"), ("xlsx", make_xlsx(), "openpyxl")):
    reset()
    with mock.patch.object(pd, "ExcelFile", wraps=pd.ExcelFile) as ef:
        df = U.read_excel_smart(content, markers=("TOTAL PUMPING",), prefer_sheets=("System_Production",))
    check(f"{label}: ο κινητήρας που ζητείται είναι ο calamine", ef.call_args.kwargs.get("engine") == "calamine", ef.call_args.kwargs)
    check(f"{label}: διαβάζεται το φύλλο System_Production (όχι το XDO_METADATA)", df is not None and df.shape == (4, 3) and df.iloc[1, 0] == "TOTAL PUMPING", df.shape)
    ref = pd.read_excel(io.BytesIO(content), sheet_name="System_Production", header=None, engine=oracle)
    check(f"{label}: οι τιμές είναι ίδιες με του ανεξάρτητου κινητήρα ({oracle})", same(df, ref))
    check(f"{label}: ο μετρητής αρχείων γράφει 1 αρχείο και 0 σφάλματα", U.EXCEL == {"files": 1, "err": 0}, U.EXCEL)

# 2. η σειρά των φύλλων δεν έχει σημασία (D: «XDO_METADATA» πρώτο ή τελευταίο, ή μόνο ένα φύλλο)
for label, mk in (("xls", make_xls), ("xlsx", make_xlsx)):
    for sheets in (("System_Production", "XDO_METADATA"), ("System_Production",)):
        df = U.read_excel_smart(mk(sheets), markers=("TOTAL PUMPING",), prefer_sheets=("System_Production",))
        check(f"{label} {sheets}: βρίσκεται ο πίνακας με τα δεδομένα", df.shape == (4, 3) and df.iloc[1, 1] == 12.5)

# 3. χωρίς φύλλο με το marker: επιστρέφεται το πρώτο φύλλο δεδομένων (όπως πριν)
df = U.read_excel_smart(make_xlsx(), markers=("ΔΕΝ ΥΠΑΡΧΕΙ",))
check("χωρίς marker: επιστρέφεται το πρώτο φύλλο δεδομένων", df is not None and df.shape == (4, 3))

# 4. σπασμένο αρχείο: μετριέται σφάλμα, η εξαίρεση περνά, η fetch_admie_excel επιστρέφει None χωρίς να σταματά η ενημέρωση
reset()
try:
    U.read_excel_smart(b"not an excel file", markers=("X",))
    raised = False
except Exception:
    raised = True
check("σπασμένο αρχείο: εξαίρεση και err=1", raised and U.EXCEL == {"files": 1, "err": 1}, U.EXCEL)


class FakeResp:
    ok = True
    def __init__(self, js=None, content=b""): self._js, self.content = js, content
    def json(self): return self._js


calls = []
def fake_get(url, timeout=60):
    calls.append(url)
    return FakeResp(js=[{"file_path": "/x.xls"}]) if "FileCategory" in url else FakeResp(content=b"garbage")
reset()
with mock.patch.object(U, "http_get", fake_get):
    res = U.fetch_admie_excel("2026-12-24", "SystemRealizationSCADA", markers=("TOTAL PUMPING",))
check("fetch_admie_excel: σπασμένο αρχείο → None (το αρχείο λογίζεται «δεν βρέθηκε»), η ενημέρωση συνεχίζεται", res is None and U.EXCEL["err"] == 1, U.EXCEL)

# 5. η σύνοψη δεν σπάει
reset(); U.EXCEL.update({"files": 9, "err": 0})
U.print_excel_summary()
reset(); U.print_excel_summary()

# 6. η παραγωγή δεν εξαρτάται πια από τους παλιούς κινητήρες
src = Path(U.__file__).read_text(encoding="utf-8")
check("ο κώδικας παραγωγής δεν αναφέρει xlrd/openpyxl ως κινητήρα", 'engine="xlrd"' not in src and 'engine="openpyxl"' not in src)
req = (Path(U.__file__).parent / "requirements.txt").read_text(encoding="utf-8")
check("το requirements.txt δεν έχει xlrd/openpyxl/et_xmlfile και έχει python-calamine", all(k not in req for k in ("xlrd==", "openpyxl==", "et_xmlfile==")) and "python-calamine==" in req)
print(f"\nΟΚ: {ok} έλεγχοι")
