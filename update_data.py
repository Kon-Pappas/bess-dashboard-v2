import os
import json
import math
import numbers
import time
import requests
import pandas as pd
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from io import BytesIO
from zoneinfo import ZoneInfo

# --- ΡΥΘΜΙΣΕΙΣ ---
DATA_FILE = "data/historical.json"
ADMIE_URL = "https://www.admie.gr/getOperationMarketFile"
ENTSOE_TOKEN = os.environ.get("ENTSOE_TOKEN")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"}
DAYS_TO_FETCH = 5

# Εφεδρική πηγή τιμών MCP όταν το ENTSO-E δεν έχει (ή έχει ελλιπή) δεδομένα: το ίδιο endpoint του ΑΔΜΗΕ
# με το live-greekpower (iptoanalytics, dayaheadmarket). Δεκτό μόνο όταν υπάρχουν ΟΛΕΣ οι ώρες της ημέρας (D100).
IPTO_DAM = ("https://iptoanalytics-api.admie.gr/iptoanalytics/api/ipto?endpoint=https:%2F%2Fmarket-public-api.admie.gr"
            "%2Frestws%2Fportal%2Fdayaheadmarket%2F{d}")
MCP_SRC_KEY = "Πηγή"        # στη γραμμή mcpHourly: λείπει όταν η πηγή είναι το ENTSO-E
MCP_SRC_ADMIE = "ΑΔΜΗΕ"

# Η ημέρα παράδοσης της Αγοράς Επόμενης Ημέρας (EnEx / market coupling) ορίζεται σε ώρα CET/CEST (Βρυξέλλες)
MARKET_TZ = ZoneInfo("Europe/Brussels")
UTC = timezone.utc

# Η ενημέρωση ξεκινά ΜΟΝΟ από το εξωτερικό cron-job.org, κάθε μέρα στις 07:04 ώρα Ελλάδος (D05).
# Το data/meta.json (D06) γράφεται αποκλειστικά από αυτό το script, αφού γραφτούν επιτυχώς τα δεδομένα.
ATHENS = ZoneInfo("Europe/Athens")
UPDATE_TIME_ATHENS = (7, 4)
META_PATH = "data/meta.json"

DB_KEYS = ["isp", "scada", "surplus", "pump", "bessHourly", "mcpHourly", "surplusHourly", "pumpHourly"]

# Πριν από αυτή την ημερομηνία τα αρχεία SCADA δεν περιέχουν μονάδες BESS (η καταγραφή BESS ξεκινά 18/6).
# Το TOTAL PUMPING υπάρχει όμως και πριν. Αν δεν βρεθεί γραμμή TOTAL PUMPING πριν αυτή την ημερομηνία,
# αφαιρούμε τυχόν παλιά «ψεύτικα» μηδενικά που γράφτηκαν όταν διαβαζόταν λάθος φύλλο (XDO_METADATA).
SCADA_FIRST_VALID_DATE = "2026-06-18"


# ---------------------------------------------------------------------------
# Βοηθητικά
# ---------------------------------------------------------------------------
def load_existing_data():
    db = {k: [] for k in DB_KEYS}
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            try:
                db.update(json.load(f))
            except json.JSONDecodeError:
                print("⚠ Το historical.json δεν διαβάστηκε (JSON error) - ξεκινάμε από κενό.")
    for k in DB_KEYS:
        db.setdefault(k, [])
    return db


def save_data(db):
    """Γράφει το JSON με μία εγγραφή ανά γραμμή (μικρότερο αρχείο, καθαρά git diffs).
    Ταξινόμηση μόνο κατά ημερομηνία (stable sort, η σειρά εντός ημέρας διατηρείται).
    allow_nan=False: αν κάποτε μπει NaN στα δεδομένα, αποτυγχάνει αντί να γράψει άκυρο JSON."""
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    parts = []
    for key, val in db.items():
        if isinstance(val, list):
            rows = sorted(val, key=lambda r: r.get("Ημερομηνία", "")) if val and isinstance(val[0], dict) else val
            if rows:
                body = ",\n".join("    " + json.dumps(r, ensure_ascii=False, allow_nan=False) for r in rows)
                parts.append(f'  {json.dumps(key)}: [\n{body}\n  ]')
            else:
                parts.append(f'  {json.dumps(key)}: []')
        else:
            parts.append(f'  {json.dumps(key)}: {json.dumps(val, ensure_ascii=False, allow_nan=False)}')
    text = "{\n" + ",\n".join(parts) + "\n}\n"
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, DATA_FILE)


def http_get(url, retries=3, timeout=60):
    """GET με timeout και retry (5xx / 429 / δικτυακά σφάλματα). Δεν τυπώνει ποτέ το URL (περιέχει το token)."""
    last = None
    for attempt in range(retries):
        try:
            res = requests.get(url, headers=HEADERS, timeout=timeout)
            if res.status_code < 500 and res.status_code != 429:
                return res
            last = f"HTTP {res.status_code}"
        except requests.RequestException as e:
            last = type(e).__name__
        time.sleep(3 * (attempt + 1))
    print(f"   ⚠ Αποτυχία αιτήματος μετά από {retries} προσπάθειες ({last})")
    return None


def to_num(v):
    """Μετατροπή κελιού σε float. Κενά/NaN/κείμενο -> None."""
    try:
        f = float(str(v).replace(" ", "").replace(",", "."))
    except (ValueError, TypeError):
        return None
    return None if math.isnan(f) else f


def day_window_utc(date_str):
    """Επιστρέφει (start_utc, end_utc, n_hours) της ημέρας παράδοσης σε CET/CEST.
    Χειρίζεται σωστά τις ημέρες αλλαγής ώρας (23 ή 25 ώρες)."""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    nxt = d + timedelta(days=1)
    start = datetime(d.year, d.month, d.day, tzinfo=MARKET_TZ).astimezone(UTC).replace(tzinfo=None)
    end = datetime(nxt.year, nxt.month, nxt.day, tzinfo=MARKET_TZ).astimezone(UTC).replace(tzinfo=None)
    n_hours = int(round((end - start).total_seconds() / 3600))
    return start, end, n_hours


# ---------------------------------------------------------------------------
# ADMIE
# ---------------------------------------------------------------------------
def _sheet_has_marker(df, markers):
    """True αν κάποιο κελί στις πρώτες 4 στήλες περιέχει κάποιο από τα markers (case-insensitive)."""
    if not markers:
        return True
    head = df.iloc[:, :4].astype(str)
    for m in markers:
        if head.apply(lambda c: c.str.upper().str.contains(m.upper(), regex=False)).any().any():
            return True
    return False


def _read_excel_smart(content, markers=(), prefer_sheets=(), engine=None):
    """Διαβάζει το σωστό φύλλο του αρχείου. Επιστρέφει (πίνακας, κινητήρας).

    ΣΗΜΑΝΤΙΚΟ: η σειρά των φύλλων ΔΕΝ είναι σταθερή. Σε αρχεία πριν τις 18/6 το πρώτο φύλλο είναι το
    «XDO_METADATA» (μεταδεδομένα του Oracle BI Publisher, χωρίς δεδομένα) και τα δεδομένα βρίσκονται στο
    «System_Production». Γι' αυτό δεν διαβάζουμε ποτέ «το πρώτο φύλλο»: παραλείπουμε το XDO_METADATA και
    διαλέγουμε το φύλλο που περιέχει τα markers."""
    xl = pd.ExcelFile(BytesIO(content), engine=engine) if engine else pd.ExcelFile(BytesIO(content))
    names = [n for n in xl.sheet_names if not str(n).upper().startswith("XDO_METADATA")]
    ordered = [n for n in prefer_sheets if n in names] + [n for n in names if n not in prefer_sheets]
    first_df = None
    for name in ordered:
        df = pd.read_excel(xl, sheet_name=name, header=None)
        if first_df is None:
            first_df = df
        if _sheet_has_marker(df, markers):
            return df, xl.engine
    return first_df, xl.engine


def read_excel_smart(content, markers=(), prefer_sheets=()):
    """D114: κύριος κινητήρας ο calamine, με τον παλιό κινητήρα (xlrd για .xls, openpyxl για .xlsx) ως δίχτυ ασφαλείας.
    Το αρχείο διαβάζεται και με τους δύο και οι πίνακες συγκρίνονται κελί προς κελί (τιμή ΚΑΙ είδος κελιού). Αν συμφωνούν,
    επιστρέφεται ο πίνακας του calamine· αν διαφέρουν, αν ο calamine αποτύχει ή λείπει το πακέτο, επιστρέφεται ο πίνακας
    του παλιού κινητήρα (όπως πριν την αλλαγή) και το log το γράφει. Έτσι η αλλαγή δεν μπορεί να αλλάξει δεδομένα.
    EXCEL_ENGINE=legacy επαναφέρει την παλιά λειτουργία (επιστρέφει πάντα τον παλιό κινητήρα, ο calamine μόνο ελέγχεται)."""
    df_ref, engine = _read_excel_smart(content, markers, prefer_sheets)
    status, df_cal = _shadow_check(content, markers, prefer_sheets, df_ref, engine)
    if os.environ.get("EXCEL_ENGINE", "calamine").strip().lower() == "legacy":
        return df_ref
    if status == "same":
        SHADOW["used"]["calamine"] += 1
        return df_cal
    if df_ref is not None:
        SHADOW["used"]["legacy"] += 1
    return df_ref


# ---------------------------------------------------------------------
# D108/D114: έλεγχος xlrd/openpyxl ↔ calamine. Το pandas θα αφαιρέσει τον κινητήρα xlrd (προειδοποίηση «Pandas4Warning»).
# Από το D114 κύριος κινητήρας είναι ο calamine· ο παλιός κινητήρας διαβάζει το ίδιο αρχείο ως δίχτυ ασφαλείας και το log λέει
# αν οι δύο πίνακες συμφωνούν. Αν δεν συμφωνούν (ή ο calamine αποτύχει), χρησιμοποιείται ο πίνακας του παλιού κινητήρα·
# ο έλεγχος δεν μπορεί να αλλάξει δεδομένα ούτε να σταματήσει την ενημέρωση.
# ---------------------------------------------------------------------
SHADOW = {"files": 0, "same": 0, "diff": 0, "err": 0, "engines": {}, "missing": False, "used": {"calamine": 0, "legacy": 0}}


def _norm_cell(x):
    """Κείμενο σύγκρισης ενός κελιού: κενά/NaN → '', αριθμοί (και ακέραιοι/δεκαδικοί) με 9 σημαντικά ψηφία, ημερομηνίες ISO."""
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


def _cell_kind(x):
    """Είδος κελιού: e κενό (και κείμενο μόνο από κενά), n αριθμός, d ημερομηνία/ώρα, s κείμενο, b λογική τιμή.
    Το «5» ως κείμενο και το 5 ως αριθμός έχουν ίδιο κείμενο σύγκρισης αλλά διαφορετικό είδος· το πιάνουμε εδώ."""
    if _norm_cell(x) == "":
        return "e"
    if isinstance(x, bool):
        return "b"
    if isinstance(x, numbers.Number):
        return "n"
    if hasattr(x, "isoformat"):
        return "d"
    return "s"


def _frames_diff(a, b):
    """(αριθμός κελιών που διαφέρουν, σύνολο κελιών, παράδειγμα) ή (None, ..) όταν τα σχήματα διαφέρουν."""
    if a.shape != b.shape:
        return None, a.size, f"σχήμα {a.shape} ≠ {b.shape}"
    na, nb = a.map(_norm_cell).values, b.map(_norm_cell).values
    ka, kb = a.map(_cell_kind).values, b.map(_cell_kind).values
    bad = (na != nb) | (ka != kb)
    n = int(bad.sum())
    ex = ""
    if n:
        rows, cols = bad.nonzero()
        r, c = int(rows[0]), int(cols[0])
        ex = f"π.χ. γραμμή {r}, στήλη {c}: '{na[r][c]}' ({ka[r][c]}) ≠ '{nb[r][c]}' ({kb[r][c]})"
    return n, a.size, ex


def _shadow_check(content, markers, prefer_sheets, df, engine):
    """Διαβάζει το αρχείο και με τον calamine και τον συγκρίνει με τον πίνακα του παλιού κινητήρα.
    Επιστρέφει (κατάσταση, πίνακας calamine): 'same' (ίδιοι), 'diff', 'err', 'missing' ή 'skip'· ο πίνακας μόνο όταν 'same'."""
    if os.environ.get("SHADOW_EXCEL", "1") == "0" or df is None:
        return "skip", None
    try:
        SHADOW["files"] += 1
        SHADOW["engines"][engine] = SHADOW["engines"].get(engine, 0) + 1
        try:
            import python_calamine  # noqa: F401
        except ImportError:
            SHADOW["missing"] = True
            return "missing", None
        try:
            df2, _e = _read_excel_smart(content, markers, prefer_sheets, engine="calamine")
        except Exception as exc:
            SHADOW["err"] += 1
            print(f"   ⚠ Έλεγχος calamine: δεν διαβάστηκε το αρχείο ({type(exc).__name__}: {str(exc)[:80]})")
            return "err", None
        if df2 is None:
            SHADOW["err"] += 1
            print("   ⚠ Έλεγχος calamine: δεν βρέθηκε πίνακας")
            return "err", None
        n, total, ex = _frames_diff(df, df2)
        if n == 0:
            SHADOW["same"] += 1
            return "same", df2
        SHADOW["diff"] += 1
        print(f"   ⚠ Έλεγχος calamine: διαφορά με τον {engine}: {'διαφορετικό σχήμα' if n is None else str(n) + ' κελιά από ' + str(total)} ({ex}) — χρησιμοποιείται ο {engine}")
        return "diff", None
    except Exception as exc:   # ο έλεγχος δεν πρέπει ποτέ να σταματήσει την ενημέρωση
        print(f"   ⚠ Έλεγχος calamine: απρόσμενο σφάλμα ({type(exc).__name__})")
        return "err", None


def print_shadow_summary():
    if SHADOW["files"] == 0:
        return
    eng = ", ".join(f"{k} {v}" for k, v in sorted(SHADOW["engines"].items()))
    if SHADOW["missing"]:
        print(f"ℹ Έλεγχος calamine: το πακέτο python-calamine δεν είναι εγκατεστημένο ({SHADOW['files']} αρχεία, {eng}).")
        return
    u = SHADOW["used"]
    print(f"ℹ Έλεγχος calamine: {SHADOW['files']} αρχεία ({eng}) · ίδια {SHADOW['same']} · με διαφορές {SHADOW['diff']} · σφάλμα calamine {SHADOW['err']}"
          f" · χρησιμοποιήθηκε: calamine {u['calamine']}, παλιός κινητήρας {u['legacy']}")


def fetch_admie_excel(date_str, category, markers=(), prefer_sheets=()):
    url = f"{ADMIE_URL}?dateStart={date_str}&dateEnd={date_str}&FileCategory={category}"
    res = http_get(url)
    if res is None or not res.ok:
        return None
    try:
        data = res.json()
        if not data:
            return None
        if len(data) > 1:
            # Πολλαπλές εκδόσεις αρχείου: παίρνουμε αυτή με το "μεγαλύτερο" όνομα (π.χ. _02 > _01)
            data = sorted(data, key=lambda x: x.get("file_path", ""))
            print(f"   ℹ {category}: {len(data)} αρχεία, επιλέχθηκε το {data[-1].get('file_path', '')}")
        file_path = data[-1].get("file_path", "")
        file_url = f"https://www.admie.gr{file_path}" if file_path.startswith("/") else file_path

        excel_res = http_get(file_url, timeout=120)
        if excel_res is None or not excel_res.ok:
            return None
        return read_excel_smart(excel_res.content, markers=markers, prefer_sheets=prefer_sheets)
    except Exception as e:
        print(f"   ⚠ {category}: αποτυχία ανάγνωσης αρχείου ({type(e).__name__})")
        return None


def _unit_name_in_row(row_list):
    """Επιστρέφει (όνομα μονάδας, index στήλης) αν η γραμμή είναι μονάδα BESS ή TOTAL BESS."""
    for c in range(min(len(row_list), 4)):
        val = str(row_list[c]).strip().upper()
        if val.endswith("SB") or val.endswith("SP") or val == "TOTAL BESS":
            return str(row_list[c]).strip(), c
    return "", -1


def _bess_row(date_str, unit, charge, discharge):
    charge, discharge = round(charge, 3), round(discharge, 3)
    rte = (discharge / charge * 100) if charge > 0 else 0
    return {
        "Ημερομηνία": date_str,
        "Μονάδα BESS": unit,
        "Φόρτιση (MWh)": charge,
        "Αποφόρτιση (MWh)": discharge,
        "RTE (%)": f"{rte:.2f}%",
    }


def _find_header_cols(df, marker):
    """Βρίσκει τη γραμμή επικεφαλίδας που περιέχει το marker ('SUM' / 'TOTAL') και επιστρέφει (row, marker_col)."""
    for idx in range(len(df)):
        cells = [str(c).strip().upper() for c in df.iloc[idx].tolist()]
        if marker in cells:
            return df.iloc[idx].tolist(), cells.index(marker)
    return None, None


def _last_value(row):
    vals = row.dropna().values
    if len(vals) == 0:
        return None
    return to_num(vals[-1])


def parse_isp(df, date_str):
    """ISP: 96 τέταρτα (MW) ανά μονάδα + στήλη TOTAL (MWh) που ΔΕΝ πρέπει να προστεθεί.
    Επιστρέφει (aggregate_rows, surplus_value, surplus_hourly)."""
    surplus_val = 0.0
    surplus_hourly = None  # {ώρα: MWh} (θετικές τιμές), από τα τέταρτα της γραμμής Energy Surplus
    _, total_col = _find_header_cols(df, "TOTAL")
    surplus_row = df[df.apply(lambda r: r.astype(str).str.contains("Energy Surplus").any(), axis=1)]
    for _, srow in surplus_row.iterrows():
        v = _last_value(srow)
        srow_list = srow.tolist()
        # Η γραμμή «Energy Surplus» εμφανίζεται πολλές φορές· κρατάμε την πρώτη που έχει αριθμητικά τέταρτα
        name_idx = next((c for c in range(min(len(srow_list), 4)) if "ENERGY SURPLUS" in str(srow_list[c]).upper()), None)
        if name_idx is None or total_col is None or total_col <= name_idx:
            if v is not None and surplus_val == 0.0:
                surplus_val = v
            continue
        q = [to_num(x) for x in srow_list[name_idx + 1: total_col]]
        if sum(1 for x in q if x is not None) == 0:
            continue  # γραμμή τίτλου χωρίς δεδομένα
        q = [x or 0.0 for x in q]
        if v is not None:
            surplus_val = v
        n_h = len(q) // 4
        surplus_hourly = {h + 1: round(abs(sum(q[h * 4: h * 4 + 4])) / 4, 2) for h in range(n_h)}
        break
    units = []
    total_row_net = None
    for _, row in df.iterrows():
        row_list = row.tolist()
        unit, name_idx = _unit_name_in_row(row_list)
        if not unit:
            continue
        if total_col is not None and total_col > name_idx:
            cols = row_list[name_idx + 1: total_col]
            file_total = to_num(row_list[total_col])
        else:  # fallback: χωρίς επικεφαλίδα
            nums = [to_num(v) for v in row_list[name_idx + 1:]]
            nums = [n for n in nums if n is not None]
            cols = nums[:96] if len(nums) in (96, 97) else nums
            file_total = None
        q = [to_num(v) or 0.0 for v in cols]
        charge = sum(-v for v in q if v < 0) / 4
        discharge = sum(v for v in q if v > 0) / 4
        if unit == "TOTAL BESS":
            total_row_net = file_total if file_total is not None else (discharge - charge)
            continue
        if file_total is not None and abs((discharge - charge) - file_total) > 0.5:
            print(f"   ⚠ ISP {unit}: καθαρό ενέργειας {discharge - charge:.2f} ≠ TOTAL αρχείου {file_total:.2f}")
        units.append(_bess_row(date_str, unit, charge, discharge))

    rows = list(units)
    if units:
        sum_net = sum(u["Αποφόρτιση (MWh)"] - u["Φόρτιση (MWh)"] for u in units)
        if total_row_net is not None and abs(sum_net - total_row_net) > 1.0:
            print(f"   ⚠ ISP: άθροισμα μονάδων (net {sum_net:.1f}) ≠ γραμμή TOTAL BESS ({total_row_net:.1f}) - νέα/άγνωστη μονάδα;")
        rows.append(_bess_row(date_str, "TOTAL BESS",
                              sum(u["Φόρτιση (MWh)"] for u in units),
                              sum(u["Αποφόρτιση (MWh)"] for u in units)))
    return rows, surplus_val, surplus_hourly


def parse_scada(df, date_str, n_hours):
    """SCADA: στήλες ωρών 01..24 (+ '25' για ημέρα 25 ωρών) και στήλη SUM (καθαρό σύνολο) που ΔΕΝ προστίθεται.
    Επιστρέφει (aggregate_rows, hourly_rows, pump_value, pump_hourly)."""
    header, sum_col = _find_header_cols(df, "SUM")
    hour_cols = []  # (στήλη, ώρα)
    if header is not None:
        for c, v in enumerate(header[:sum_col]):
            n = to_num(v)
            if n is not None and float(n).is_integer() and 1 <= n <= 25:
                hour_cols.append((c, int(n)))

    pump_val = None  # None = δεν βρέθηκε γραμμή TOTAL PUMPING (άγνωστο, ΟΧΙ μηδέν)
    pump_hourly = None  # {ώρα: MWh}
    pump_row = df[df.apply(lambda r: r.astype(str).str.upper().str.contains("TOTAL PUMPING").any(), axis=1)]
    if not pump_row.empty:
        prow = pump_row.iloc[0].tolist()
        v = _last_value(pump_row.iloc[0])
        if v is not None:
            pump_val = abs(v)
        if hour_cols:
            pump_hourly = {h: abs(to_num(prow[c]) or 0.0) for c, h in hour_cols}
            if pump_val is not None and sum_col is not None:
                s_file = to_num(prow[sum_col])
                if s_file is not None and abs(sum(pump_hourly.values()) - abs(s_file)) > 2:
                    print(f"   ⚠ SCADA {date_str}: pump ωριαίο άθροισμα {sum(pump_hourly.values()):.0f} ≠ SUM αρχείου {abs(s_file):.0f}")

    units, hourly = [], []
    total_row_net = None
    for _, row in df.iterrows():
        row_list = row.tolist()
        unit, name_idx = _unit_name_in_row(row_list)
        if not unit:
            continue
        if hour_cols:
            hours = {h: (to_num(row_list[c]) or 0.0) for c, h in hour_cols}
            file_sum = to_num(row_list[sum_col])
        else:  # fallback: πρώτες 24 αριθμητικές τιμές μετά το όνομα
            nums = [to_num(v) for v in row_list[name_idx + 1:]]
            hours = {i + 1: (n or 0.0) for i, n in enumerate(nums[:24])}
            file_sum = None
        net = sum(hours.values())
        if unit == "TOTAL BESS":
            total_row_net = file_sum if file_sum is not None else net
            continue
        if file_sum is not None and abs(net - file_sum) > 2:
            print(f"   ⚠ SCADA {unit}: άθροισμα ωρών {net:.0f} ≠ SUM αρχείου {file_sum:.0f}")
        charge = sum(-v for v in hours.values() if v < 0)
        discharge = sum(v for v in hours.values() if v > 0)
        units.append(_bess_row(date_str, unit, charge, discharge))

        entry = {"Ημερομηνία": date_str, "Μονάδα BESS": unit}
        for h in range(1, max(24, n_hours) + 1):
            entry[f"{h:02d}:00"] = hours.get(h, 0.0)
        hourly.append(entry)

    rows = list(units)
    if units:
        sum_net = sum(u["Αποφόρτιση (MWh)"] - u["Φόρτιση (MWh)"] for u in units)
        if total_row_net is not None and abs(sum_net - total_row_net) > 3:
            print(f"   ⚠ SCADA: άθροισμα μονάδων (net {sum_net:.0f}) ≠ γραμμή TOTAL BESS ({total_row_net:.0f}) - νέα/άγνωστη μονάδα;")
        # TOTAL BESS = άθροισμα μονάδων (φυσική φόρτιση/αποφόρτιση). Η γραμμή TOTAL του αρχείου
        # συμψηφίζει τις μονάδες ανά ώρα και δίνει χαμηλότερες τιμές φόρτισης/αποφόρτισης.
        rows.append(_bess_row(date_str, "TOTAL BESS",
                              sum(u["Φόρτιση (MWh)"] for u in units),
                              sum(u["Αποφόρτιση (MWh)"] for u in units)))
    return rows, hourly, pump_val, pump_hourly


def _replace_date(lst, date_str):
    return [d for d in lst if d.get("Ημερομηνία") != date_str]


def process_isp(df, date_str, db):
    if df is None or df.empty:
        return
    rows, surplus_val, surplus_hourly = parse_isp(df, date_str)
    if surplus_hourly is not None:
        _, _, n_hours = day_window_utc(date_str)
        entry = {"Ημερομηνία": date_str}
        for h in range(1, max(24, n_hours) + 1):
            entry[f"{h:02d}:00"] = surplus_hourly.get(h, 0.0)
        db["surplusHourly"] = _replace_date(db["surplusHourly"], date_str) + [entry]
    # Το surplus αποθηκεύεται πάντα (ανεξάρτητο από το αν υπάρχουν μονάδες BESS, π.χ. πριν την έναρξη καταγραφής)
    db["surplus"] = _replace_date(db["surplus"], date_str) + [{"Ημερομηνία": date_str, "Daily Surplus (MWh)": surplus_val}]
    if not rows:
        print(f"   ℹ ISP {date_str}: δεν βρέθηκαν μονάδες BESS - διατηρούνται τα παλιά δεδομένα BESS (αν υπάρχουν).")
        return
    db["isp"] = _replace_date(db["isp"], date_str) + rows


def process_scada(df, date_str, db):
    if df is None or df.empty:
        return
    _, _, n_hours = day_window_utc(date_str)
    rows, hourly, pump_val, pump_hourly = parse_scada(df, date_str, n_hours)
    if pump_hourly is not None:
        entry = {"Ημερομηνία": date_str}
        for h in range(1, max(24, n_hours) + 1):
            entry[f"{h:02d}:00"] = pump_hourly.get(h, 0.0)
        db["pumpHourly"] = _replace_date(db["pumpHourly"], date_str) + [entry]
    # Το pumping αποθηκεύεται όποτε βρέθηκε η γραμμή TOTAL PUMPING (και η τιμή 0 είναι έγκυρη μέτρηση).
    if pump_val is not None:
        db["pump"] = _replace_date(db["pump"], date_str) + [{"Ημερομηνία": date_str, "Daily Pumping (MWh)": pump_val}]
    elif date_str < SCADA_FIRST_VALID_DATE:
        # Κενό πρότυπο: αφαιρούμε τυχόν ψεύτικα μηδενικά που είχαν γραφτεί παλιότερα
        db["pump"] = _replace_date(db["pump"], date_str)
    else:
        print(f"   ⚠ SCADA {date_str}: δεν βρέθηκε γραμμή TOTAL PUMPING - διατηρείται η προηγούμενη τιμή (αν υπάρχει).")
    if not rows:
        print(f"   ℹ SCADA {date_str}: δεν βρέθηκαν μονάδες BESS - διατηρούνται τα παλιά δεδομένα BESS (αν υπάρχουν).")
        return
    db["scada"] = _replace_date(db["scada"], date_str) + rows
    db["bessHourly"] = _replace_date(db["bessHourly"], date_str) + hourly


# ---------------------------------------------------------------------------
# ENTSO-E (τιμές Αγοράς Επόμενης Ημέρας, EnEx)
# ---------------------------------------------------------------------------
def _parse_iso(s):
    return datetime.fromisoformat(s.replace("Z", "")[:19])


def parse_entsoe_xml(xml_text, start_utc, n_hours):
    """Επιστρέφει λίστα n_hours ωριαίων τιμών (ή None όπου λείπουν).

    ΣΗΜΑΝΤΙΚΟ: το ENTSO-E (curveType A03) ΠΑΡΑΛΕΙΠΕΙ τα σημεία που έχουν την ίδια τιμή με το προηγούμενο.
    Κάθε θέση που λείπει μέσα σε μια Period σημαίνει «ίδια τιμή με την προηγούμενη», άρα γίνεται
    forward-fill μέχρι το τέλος της Period (όχι πέρα από αυτό)."""
    root = ET.fromstring(xml_text)
    ns = {"ns": root.tag.split("}")[0].strip("{")}
    n_q = n_hours * 4
    quarters = [None] * n_q

    periods = []  # (βήμα σε λεπτά, αρχή, πλήθος θέσεων, {θέση: τιμή})
    for ts in root.findall("ns:TimeSeries", ns):
        # ΦΙΛΤΡΟ 1: Μόνο Day-Ahead (A62)
        business_type = ts.find("ns:businessType", ns)
        if business_type is not None and business_type.text != "A62":
            continue
        # ΦΙΛΤΡΟ 2: Μόνο τιμές σε Ευρώ
        currency = ts.find("ns:currency_Unit.name", ns)
        if currency is not None and currency.text != "EUR":
            continue

        for period in ts.findall("ns:Period", ns):
            resolution = period.find("ns:resolution", ns).text
            step = {"PT15M": 15, "PT60M": 60}.get(resolution)
            if step is None:
                continue
            p_start = _parse_iso(period.find("ns:timeInterval/ns:start", ns).text)
            p_end = _parse_iso(period.find("ns:timeInterval/ns:end", ns).text)
            n_pts = int((p_end - p_start).total_seconds() // 60 // step)
            prices = {}
            for point in period.findall("ns:Point", ns):
                prices[int(point.find("ns:position", ns).text)] = float(point.find("ns:price.amount", ns).text)
            periods.append((step, p_start, n_pts, prices))

    # Πρώτα τα 15λεπτα, μετά τα ωριαία (τα ωριαία γεμίζουν μόνο ό,τι έμεινε κενό)
    for step, p_start, n_pts, prices in sorted(periods, key=lambda p: p[0]):
        last = None
        for pos in range(1, n_pts + 1):
            if pos in prices:
                last = prices[pos]
            if last is None:
                continue
            t = p_start + timedelta(minutes=step * (pos - 1))
            if step == 15:
                idx = int((t - start_utc).total_seconds() // 900)
                if 0 <= idx < n_q:
                    quarters[idx] = last
            else:
                h = int((t - start_utc).total_seconds() // 3600)
                if 0 <= h < n_hours:
                    for i in range(4):
                        if quarters[h * 4 + i] is None:
                            quarters[h * 4 + i] = last

    hourly = []
    for h in range(n_hours):
        qs = [q for q in quarters[h * 4: h * 4 + 4] if q is not None]
        hourly.append(round(sum(qs) / len(qs), 2) if qs else None)
    return hourly


def fetch_entsoe(date_str, db):
    """Επιστρέφει True μόνο όταν αποθηκεύτηκε πλήρης ημέρα από το ENTSO-E."""
    print(f"[{date_str}] Ξεκινάει η λήψη ENTSO-E...")

    if not ENTSOE_TOKEN:
        print(f"[{date_str}] ❌ ΔΕΝ βρέθηκε το ENTSOE_TOKEN!")
        return False

    start_utc, end_utc, n_hours = day_window_utc(date_str)
    url = (
        f"https://web-api.tp.entsoe.eu/api?securityToken={ENTSOE_TOKEN}"
        f"&documentType=A44&in_Domain=10YGR-HTSO-----Y&out_Domain=10YGR-HTSO-----Y"
        f"&periodStart={start_utc.strftime('%Y%m%d%H%M')}&periodEnd={end_utc.strftime('%Y%m%d%H%M')}"
    )

    res = http_get(url, timeout=90)
    if res is None or not res.ok:
        print(f"[{date_str}] ❌ Αποτυχία λήψης ENTSO-E.")
        return False
    if "<Reason>" in res.text:
        print(f"[{date_str}] ⚠ Το ENTSO-E δεν έχει (ακόμα) δεδομένα για αυτή την ημέρα.")
        return False

    try:
        hourly = parse_entsoe_xml(res.text, start_utc, n_hours)
    except Exception as e:
        print(f"[{date_str}] ❌ Σφάλμα parsing ENTSO-E ({type(e).__name__}): {e}")
        return False

    missing = [h + 1 for h, v in enumerate(hourly) if v is None]
    if missing:
        # Δεν αντικαθιστούμε καλά δεδομένα με ελλιπή. Το επόμενο τρέξιμο θα ξαναδοκιμάσει.
        print(f"[{date_str}] ⚠ Ελλιπείς ώρες {missing} - δεν αποθηκεύτηκε.")
        return False

    # Το ENTSO-E υπερισχύει: η γραμμή δεν έχει πεδίο πηγής και αντικαθιστά τυχόν παλιά γραμμή ΑΔΜΗΕ.
    db["mcpHourly"] = _replace_date(db["mcpHourly"], date_str) + [_mcp_entry(date_str, hourly, n_hours)]
    print(f"[{date_str}] ✔ Επιτυχία ENTSO-E! Αποθηκεύτηκαν {n_hours}/{n_hours} ωριαίες τιμές.")
    return True


def _mcp_entry(date_str, hourly, n_hours, source=None):
    entry = {"Ημερομηνία": date_str}
    for h in range(1, max(24, n_hours) + 1):
        entry[f"{h}:00"] = hourly[h - 1] if h <= n_hours else None
    if source:
        entry[MCP_SRC_KEY] = source
    return entry


# ---------------------------------------------------------------------------
# Εφεδρική πηγή MCP: ΑΔΜΗΕ (D100)
# ---------------------------------------------------------------------------
def greek_slot(t_utc):
    """(ημέρα Ελλάδας YYYYMMDD, ώρα 1…25) για τη στιγμή t_utc (naive UTC): η ώρα h της ημέρας Ελλάδας είναι
    το διάστημα που ΛΗΓΕΙ στις h:00. Όπως στο live-greekpower."""
    t = t_utc.replace(tzinfo=UTC).astimezone(ATHENS)
    midnight = datetime(t.year, t.month, t.day, tzinfo=ATHENS).astimezone(UTC)
    return t.strftime("%Y%m%d"), int((t.astimezone(UTC) - midnight).total_seconds() // 3600) + 1


def admie_day_prices(date8, cache):
    """{ώρα Ελλάδας: τιμή} για την ημέρα Ελλάδας date8 από τον ΑΔΜΗΕ. Κενό dict όταν δεν υπάρχει/αποτύχει."""
    if date8 in cache:
        return cache[date8]
    out = {}
    res = http_get(IPTO_DAM.format(d=date8), retries=2, timeout=30)
    if res is not None and res.ok:
        try:
            for it in res.json().get("items", []):
                v = to_num(it.get("value"))
                if it.get("country") == "GR" and it.get("hr") is not None and v is not None:
                    out.setdefault(int(it["hr"]), v)
        except (ValueError, TypeError, AttributeError) as e:
            print(f"   ⚠ ΑΔΜΗΕ dayaheadmarket {date8}: μη αναγνώσιμη απάντηση ({type(e).__name__})")
    cache[date8] = out
    return out


def admie_market_day_hourly(date_str, cache):
    """Ωριαίες τιμές της ΗΜΕΡΑΣ ΑΓΟΡΑΣ date_str (CET/CEST 00–24 = 01:00–01:00 ώρα Ελλάδας) από τον ΑΔΜΗΕ.
    Επιστρέφει (λίστα n_hours, n_hours) ή (None, n_hours) αν λείπει έστω και μία ώρα."""
    start_utc, _end, n_hours = day_window_utc(date_str)
    hourly = []
    for k in range(n_hours):
        gd, hr = greek_slot(start_utc + timedelta(hours=k))
        hourly.append(admie_day_prices(gd, cache).get(hr))
    if any(v is None for v in hourly):
        return None, n_hours
    return hourly, n_hours


def fetch_admie_mcp(date_str, db, cache):
    """Εφεδρική λήψη MCP από ΑΔΜΗΕ. Δεν πειράζει ημέρα που έχει ήδη τιμές ENTSO-E. Μόνο πλήρης ημέρα (D100)."""
    existing = next((r for r in db["mcpHourly"] if str(r.get("Ημερομηνία", ""))[:10] == date_str), None)
    if existing is not None and existing.get(MCP_SRC_KEY) != MCP_SRC_ADMIE:
        return False
    hourly, n_hours = admie_market_day_hourly(date_str, cache)
    if hourly is None:
        print(f"[{date_str}] ⚠ Εφεδρική πηγή ΑΔΜΗΕ: ελλιπείς ώρες - δεν αποθηκεύτηκε.")
        return False
    db["mcpHourly"] = _replace_date(db["mcpHourly"], date_str) + [_mcp_entry(date_str, hourly, n_hours, MCP_SRC_ADMIE)]
    print(f"[{date_str}] ✔ Εφεδρική πηγή ΑΔΜΗΕ: αποθηκεύτηκαν {n_hours}/{n_hours} ωριαίες τιμές (το ENTSO-E δεν είχε πλήρη ημέρα).")
    return True


def compare_admie_entsoe(date_str, db, cache):
    """Μόνο ενημερωτικό (δεν γράφει τίποτα): για ημέρα με τιμές ENTSO-E, πόσο διαφέρει ο ΑΔΜΗΕ την ίδια ημέρα.
    Δείχνει στο log αν οι ώρες ταιριάζουν και πόσο στρογγυλεύει ο ΑΔΜΗΕ. Δεν πρέπει ποτέ να χαλά το τρέξιμο."""
    try:
        row = next((r for r in db["mcpHourly"] if str(r.get("Ημερομηνία", ""))[:10] == date_str), None)
        if row is None or row.get(MCP_SRC_KEY) == MCP_SRC_ADMIE:
            return
        admie, n_hours = admie_market_day_hourly(date_str, cache)
        if admie is None:
            print(f"[{date_str}] ℹ Έλεγχος ΑΔΜΗΕ↔ENTSO-E: ο ΑΔΜΗΕ δεν έχει πλήρη ημέρα.")
            return
        diffs = [abs(admie[h] - float(row[f"{h + 1}:00"])) for h in range(n_hours)]
        print(f"[{date_str}] ℹ Έλεγχος ΑΔΜΗΕ↔ENTSO-E: μέγιστη διαφορά {max(diffs):.2f} €/MWh, μέση {sum(diffs) / n_hours:.2f} ({n_hours} ώρες).")
    except Exception as e:
        print(f"[{date_str}] ℹ Έλεγχος ΑΔΜΗΕ↔ENTSO-E: παραλείφθηκε ({type(e).__name__}).")


# ---------------------------------------------------------------------------
# meta.json: πότε έτρεξε η λήψη και πότε είναι η επόμενη (D06)
# ---------------------------------------------------------------------------
def next_update_utc(now_utc):
    """Η επόμενη προγραμματισμένη εκτέλεση (07:04 Αθήνας) μετά από τώρα, σε UTC.
    Η ώρα Αθήνας λογαριάζεται με τη ζώνη ώρας, άρα σωστά και πριν/μετά την αλλαγή ώρας."""
    now_ath = now_utc.astimezone(ATHENS)
    h, m = UPDATE_TIME_ATHENS
    day = now_ath.date()
    for _ in range(3):
        cand = datetime(day.year, day.month, day.day, h, m, tzinfo=ATHENS)
        if cand > now_ath:
            return cand.astimezone(timezone.utc)
        day = day + timedelta(days=1)
    return None


def write_meta(now_utc):
    """data/meta.json: μοναδικός writer αυτό το script. Η σελίδα το διαβάζει για τα
    «Τελευταία / Επόμενη ενημέρωση». Γράφεται ΜΟΝΟ αφού γραφτούν επιτυχώς τα δεδομένα (ατομική εγγραφή)."""
    nxt = next_update_utc(now_utc)
    meta = {
        "fetched": now_utc.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "next_update": nxt.replace(microsecond=0).isoformat().replace("+00:00", "Z") if nxt else None,
    }
    os.makedirs(os.path.dirname(META_PATH), exist_ok=True)
    tmp = META_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, META_PATH)
    print(f"meta.json: fetched={meta['fetched']} next_update={meta['next_update']}")


# ---------------------------------------------------------------------------
def main():
    db = load_existing_data()

    # Τα κενά στην αρχή/στο τέλος αγνοούνται (το πρώτο χειροκίνητο backfill απέτυχε επειδή το start_date ήταν «2026-08-09 »)
    start_date_env = (os.environ.get("START_DATE") or "").strip()
    end_date_env = (os.environ.get("END_DATE") or "").strip()

    target_dates = []

    # Αν δώσαμε ημερομηνίες από το GitHub UI (Backfill)
    if start_date_env and end_date_env:
        print(f"Εκκίνηση BESS Data Update (Μαζικό Backfill: {start_date_env} έως {end_date_env})...")
        try:
            start_dt = datetime.strptime(start_date_env, "%Y-%m-%d")
            end_dt = datetime.strptime(end_date_env, "%Y-%m-%d")
            delta = end_dt - start_dt
            for i in range(delta.days + 1):
                target_dates.append((start_dt + timedelta(days=i)).strftime("%Y-%m-%d"))
        except ValueError:
            print("❌ Λάθος μορφή ημερομηνίας. Χρησιμοποιήστε YYYY-MM-DD.")
            return
    # Αν τρέχει αυτόματα με cron (Καθημερινό Healing)
    else:
        print(f"Εκκίνηση BESS Data Update (Αυτόματο Healing {DAYS_TO_FETCH} ημερών)...")
        today = datetime.now()
        for i in range(DAYS_TO_FETCH - 1, -1, -1):
            target_dates.append((today - timedelta(days=i)).strftime("%Y-%m-%d"))

    admie_cache = {}   # ημέρα Ελλάδας -> {ώρα: τιμή ΑΔΜΗΕ}, μία αίτηση ανά ημέρα
    for target_date in target_dates:
        print(f"\n--- Επεξεργασία: {target_date} ---")

        df_isp = fetch_admie_excel(target_date, "ISP2ISPResults", markers=("Energy Surplus",))
        if df_isp is None:
            print("   ℹ ISP: δεν βρέθηκε/διαβάστηκε αρχείο.")
        process_isp(df_isp, target_date, db)

        df_scada = fetch_admie_excel(target_date, "SystemRealizationSCADA", markers=("TOTAL PUMPING",), prefer_sheets=("System_Production",))
        if df_scada is None:
            print("   ℹ SCADA: δεν βρέθηκε/διαβάστηκε αρχείο.")
        process_scada(df_scada, target_date, db)
        if fetch_entsoe(target_date, db):
            compare_admie_entsoe(target_date, db, admie_cache)
        else:
            fetch_admie_mcp(target_date, db, admie_cache)   # εφεδρική πηγή (D100)

        # Ευγένεια προς τους servers σε μαζικό backfill (αποφυγή rate limits / ban)
        time.sleep(float(os.environ.get("DAY_DELAY_SECONDS", "2")))

    save_data(db)
    write_meta(datetime.now(timezone.utc))
    print_shadow_summary()

    # Εκτίμηση ισχύος / ενέργειας / διάρκειας ανά μονάδα (μόνο από SCADA). Δεν πρέπει ποτέ να χαλά την ενημέρωση των δεδομένων.
    try:
        import capacity
        res = capacity.write()
        print(f"✔ Εκτίμηση χωρητικότητας: {len(res['units'])} μονάδες (capacity.json).")
    except Exception as exc:
        print(f"   ⚠ capacity.json δεν ενημερώθηκε: {exc}")
    print("\n✔ Η ενημέρωση ολοκληρώθηκε!")


if __name__ == "__main__":
    main()
