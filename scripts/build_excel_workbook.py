"""Build excel/vintage_analysis_practice.xlsx: the vintage method in plain Excel formulas.

Run from the project root (openpyxl is not a project dependency, so ask uv for it just this once):

    uv run --with openpyxl python scripts/build_excel_workbook.py

Two kinds of data go in, and no real loan row is ever one of them (Freddie Mac's terms do not allow
sharing them, and this repo is public):

- MADE-UP loans and loan-months, simulated below with a fixed seed, for practising the whole method;
- REAL aggregate rates already committed in dashboard/data and outputs/tables.

openpyxl writes formulas without results. Excel works them out when the file is opened; to store the
results in the file as well, open it once in Excel (or LibreOffice) and save.
"""

from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import Reference, ScatterChart, Series
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as L

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "excel" / "vintage_analysis_practice.xlsx"

SEED = 11
VINTAGES = ["2021", "2022"]
N_LOANS = 300                    # per vintage
CUTOFF = 202512                  # last month of the made-up data
MAX_MOB = 60
FICO_LABELS = ["Below 620", "620 to 679", "680 to 739", "740 plus"]
LTV_LABELS = ["60 and under", "60 to 80", "80 to 90", "Above 90"]
UNKNOWN = "Unknown"


# ---------------------------------------------------------------- made-up data


def add_months(yyyymm, n):
    k = yyyymm // 100 * 12 + yyyymm % 100 - 1 + n
    return k // 12 * 100 + k % 12 + 1


def months_apart(a, b):
    return (b // 100 - a // 100) * 12 + b % 100 - a % 100


def simulate(seed=SEED):
    """600 invented loans and their monthly history, shaped so the usual patterns show up.

    2021 is written to weaker borrowers AND does worse in every band, so there is both a mix effect
    and a performance effect to find. A handful of loans are planted to exercise the awkward rules.
    """
    rng = np.random.default_rng(seed)
    fico_mix = {"2021": [0.10, 0.25, 0.30, 0.35], "2022": [0.05, 0.14, 0.29, 0.52]}
    fico_range = [(560, 620), (620, 680), (680, 740), (740, 821)]
    risk = [0.0125, 0.0075, 0.0035, 0.0012]          # monthly chance of heading into default, by band
    level = {"2021": 1.0, "2022": 0.55}
    loans, months = [], []

    for vintage in VINTAGES:
        for i in range(N_LOANS):
            quarter = i * 4 // N_LOANS
            loan_id = f"X{vintage[2:]}Q{quarter + 1}{i + 1:05d}"
            first_pay = add_months(int(vintage) * 100 + 2, quarter * 3 + int(rng.integers(0, 3)))
            band = int(rng.choice(4, p=fico_mix[vintage]))
            fico = int(rng.integers(*fico_range[band]))
            ltv = int(rng.choice([80, rng.integers(35, 61), rng.integers(61, 80), rng.integers(81, 91),
                                  rng.integers(91, 98)], p=[0.35, 0.2, 0.2, 0.12, 0.13]))
            upb = int(rng.integers(90, 620)) * 1000
            special = None
            if i == 7:
                fico = 9999                            # score not available
            if vintage == "2022" and i == 299:
                first_pay = 202406                     # first payment long after origination
            special = {20: "03 early", 60: "15 early", 110: "15 early", 150: "16", 200: "96"}.get(i)
            loans.append((loan_id, first_pay, fico, ltv, upb))

            last = months_apart(first_pay, CUTOFF) + 1
            if rng.random() < 0.15:                    # reported once before the first payment
                months.append((loan_id, add_months(first_pay, -1), "00", None))
            ltv_factor = 0.7 if ltv <= 60 else 1.0 if ltv <= 80 else 1.4
            m = 1
            special_mob = int(rng.integers(12, 24))
            while m <= last:
                period = add_months(first_pay, m - 1)
                if special and m == special_mob:
                    months.append((loan_id, period, "01" if "early" in special else "00", special[:2]))
                    break
                shock = 1.7 if 202306 <= period <= 202406 else 1.0   # a bad year for every loan
                p_default = risk[band] * level[vintage] * ltv_factor * shock * min(m / 18, 1)
                if not special and m >= 2 and rng.random() < p_default:
                    m, gone = default_path(rng, months, loan_id, first_pay, m, last)
                    if gone:
                        break
                    continue
                if not special and rng.random() < 0.011 * min(m / 10, 1):
                    months.append((loan_id, period, "00", "01"))
                    break
                status = "00"
                if m > 2 and rng.random() < 0.012:     # late, then catches up: never reaches 90 days
                    status = "01"
                    if rng.random() < 0.3 and m + 1 <= last:
                        months.append((loan_id, period, "01", None))
                        m += 1
                        period, status = add_months(first_pay, m - 1), "02"
                elif rng.random() < 0.001:
                    status = "XX"
                months.append((loan_id, period, status, None))
                m += 1

    loans = pd.DataFrame(loans, columns=["loan_id", "first_payment_date", "credit_score", "orig_ltv", "orig_upb"])
    months = pd.DataFrame(months, columns=["loan_id", "period", "current_dlq_status", "zero_balance_code"])
    return loans, months


def default_path(rng, months, loan_id, first_pay, m, last):
    """01, 02, 03 ... then a cure or a loss exit. Returns the next MOB and whether the loan has gone."""
    cures = rng.random() < 0.35
    length = int(rng.integers(3, 6)) if cures else int(rng.integers(8, 20))
    code = str(rng.choice(["09", "03", "02", "15"], p=[0.45, 0.3, 0.15, 0.1]))
    for k in range(1, length + 1):
        if m > last:
            return m, True
        status = "RA" if (code == "09" and not cures and k >= length - 1) else f"{k:02d}"
        leaving = not cures and k == length
        months.append((loan_id, add_months(first_pay, m - 1), status, code if leaving else None))
        if leaving:
            return m, True
        m += 1
    return m, False


# ---------------------------------------------------------------- styles

BLUE, BLACK, GREEN, GREY = "0000FF", "000000", "008000", "808080"
HEAD = PatternFill("solid", fgColor="3D2E4F")
CALC = PatternFill("solid", fgColor="E9E3F1")
KEY = PatternFill("solid", fgColor="FFFF00")
OKFILL = PatternFill("solid", fgColor="E2EFDA")
PCT, INT = '0.0%;-0.0%;0.0%', '#,##0'


def put(ws, ref, value, fmt=None, color=BLACK, bold=False, fill=None, wrap=False, size=10, italic=False):
    c = ws[ref]
    c.value = value
    c.font = Font(name="Arial", size=size, color=color, bold=bold, italic=italic)
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill
    if wrap:
        c.alignment = Alignment(wrap_text=True, vertical="top")
    return c


def header(ws, row, labels, col=1, height=None):
    for j, text in enumerate(labels):
        c = put(ws, f"{L(col + j)}{row}", text, color="FFFFFF", bold=True, fill=HEAD)
        c.alignment = Alignment(wrap_text=True, vertical="center")
    if height:
        ws.row_dimensions[row].height = height


def title(ws, text, note=None):
    put(ws, "A1", text, bold=True, size=14)
    if note:
        put(ws, "A2", note, italic=True, color=GREY)


def widths(ws, spec):
    for col, w in spec.items():
        ws.column_dimensions[col].width = w


# ---------------------------------------------------------------- sheets

# Names for the Settings cells other sheets point at
S_DPD, S_CUTOFF, S_OBS, S_MOB, S_SMALL = (f"Settings!$B${r}" for r in (5, 6, 7, 8, 9))
S_CODES = "Settings!$A$14:$C$20"
S_FICO_EDGES, S_FICO_LAB = "Settings!$E$14:$E$16", "Settings!$F$14:$F$17"
S_LTV_EDGES, S_LTV_LAB = "Settings!$H$14:$H$16", "Settings!$I$14:$I$17"


def settings_sheet(wb):
    ws = wb.create_sheet("Settings")
    title(ws, "Settings: every rule in one place", "Blue text on yellow is yours to change. Everything else recalculates.")
    header(ws, 4, ["Setting", "Value", "What it does"])
    rows = [
        ("Default at this many missed payments", 3, INT, "3 = 90+ days past due (the project's rule). Try 2 (60+) or 6 (180+)."),
        ("Last month of data (YYYYMM)", CUTOFF, "0", "The data cut-off. Sets how long each loan could have been watched."),
        ("Share of loans that must be observed", 0.99, "0%", "A curve stops once fewer than this share of its loans could have reached that age."),
        ("Compare vintages at this MOB", 36, INT, "The fixed age used on the Segments and MixAdjust sheets."),
        ("Flag groups smaller than", 30, INT, "Small groups give noisy rates. The project uses 300; this practice book is far smaller."),
    ]
    for r, (a, b, fmt, c) in enumerate(rows, 5):
        put(ws, f"A{r}", a)
        put(ws, f"B{r}", b, fmt, BLUE, fill=KEY)
        put(ws, f"C{r}", c).alignment = Alignment(indent=1)
    put(ws, "A12", "Zero balance codes: why a loan closed", bold=True)
    put(ws, "E12", "Bands: each band includes its top value, so LTV 80 sits in '60 to 80'", bold=True)
    header(ws, 13, ["Code (text)", "Meaning", "Treat as"])
    codes = [
        ("01", "Prepaid or matured", "Prepaid"), ("02", "Third party sale", "Default"),
        ("03", "Short sale or charge off", "Default"), ("09", "REO disposition", "Default"),
        ("15", "Whole loan (note) sale", "Default"), ("16", "Reperforming loan securitisation", "Censored"),
        ("96", "Underwriting or servicing defect", "Censored"),
    ]
    for r, (a, b, c) in enumerate(codes, 14):
        put(ws, f"A{r}", a, "@")
        put(ws, f"B{r}", b)
        put(ws, f"C{r}", c, color=BLUE, fill=KEY)
    put(ws, "A21", "Allowed values in 'Treat as': Default, Prepaid, Censored.", italic=True, color=GREY)
    put(ws, "A22", "Source of codes: Freddie Mac Single-Family Loan-Level Dataset General User Guide, July 2026.",
        italic=True, color=GREY)
    for col, name, edges, labels in (("E", "FICO", [619, 679, 739], FICO_LABELS), ("H", "LTV", [60, 80, 90], LTV_LABELS)):
        lab = L(ws[f"{col}1"].column + 1)
        header(ws, 13, [f"{name} band top", f"{name} band"], ws[f"{col}1"].column)
        for r in range(4):
            if r < 3:
                put(ws, f"{col}{14 + r}", edges[r], "0", BLUE, fill=KEY)
            else:
                put(ws, f"{col}{14 + r}", "no limit", color=GREY)
            put(ws, f"{lab}{14 + r}", labels[r]).alignment = Alignment(indent=1)
    widths(ws, {"A": 38, "B": 32, "C": 14, "D": 3, "E": 15, "F": 15, "G": 3, "H": 15, "I": 15})


def loans_sheet(wb, loans):
    ws = wb.create_sheet("Loans")
    header(ws, 1, [*loans.columns, "vintage", "fico_band", "ltv_band", "cutoff_mob", "first_event", "event_mob",
                   "exit_mob"], height=20)
    lm = "LoanMonths!"
    for r, row in enumerate(loans.itertuples(index=False), 2):
        for j, v in enumerate(row):
            put(ws, f"{L(j + 1)}{r}", v, INT if j == 4 else "0", BLUE)
        def n(flag):
            return f"COUNTIFS({lm}$A:$A,$A{r},{lm}${flag}:${flag},1)"

        def mob(flag):
            return f"SUMIFS({lm}$F:$F,{lm}$A:$A,$A{r},{lm}${flag}:${flag},1)"

        def band(col, missing, edges, labels):
            return (f'=IF(OR({col}{r}="",{col}{r}={missing}),"{UNKNOWN}",'
                    f'INDEX({labels},1+COUNTIF({edges},"<"&{col}{r})))')
        formulas = [
            f'="20"&MID(A{r},2,2)',
            band("C", 9999, S_FICO_EDGES, S_FICO_LAB),
            band("D", 999, S_LTV_EDGES, S_LTV_LAB),
            f"=(INT({S_CUTOFF}/100)-INT(B{r}/100))*12+MOD({S_CUTOFF},100)-MOD(B{r},100)+1",
            f'=IF({n("J")}>0,"default",IF({n("K")}>0,"prepaid",IF({n("L")}>0,"censored","open")))',
            f'=IF(J{r}="open","",IF(J{r}="default",{mob("J")},IF(J{r}="prepaid",{mob("K")},{mob("L")})))',
            f'=IF(J{r}="open",I{r},K{r})',
        ]
        for j, f in enumerate(formulas, 6):
            put(ws, f"{L(j)}{r}", f, "0", fill=CALC)
    ws.freeze_panes = "B2"
    widths(ws, dict(zip("ABCDEFGHIJKL", [14, 19, 13, 10, 12, 9, 13, 14, 12, 12, 11, 10])))


def loan_months_sheet(wb, months):
    ws = wb.create_sheet("LoanMonths")
    header(ws, 1, [*months.columns, "first_payment", "mob", "exit_type", "default_trigger", "ever_default",
                   "first_default", "prepaid", "censored", "new_loan", "out_of_order"], height=20)
    base = Font(name="Arial", size=10)
    blue = Font(name="Arial", size=10, color=BLUE)
    for r, row in enumerate(months.itertuples(index=False), 2):
        p = r - 1
        values = [
            *row,
            f"=INDEX(Loans!$B:$B,MATCH(A{r},Loans!$A:$A,0))",
            f"=MAX(0,(INT(B{r}/100)-INT(E{r}/100))*12+MOD(B{r},100)-MOD(E{r},100)+1)",
            f'=IFERROR(VLOOKUP(D{r}&"",{S_CODES},3,FALSE),"")',
            f'=IF(OR(IFERROR(VALUE(C{r}),0)>={S_DPD},C{r}="RA",G{r}="Default"),1,0)',
            f"=IF(A{r}=A{p},MAX(I{p},H{r}),H{r})",
            f"=IF(AND(I{r}=1,OR(A{r}<>A{p},I{p}=0)),1,0)",
            f'=IF(AND(G{r}="Prepaid",I{r}=0),1,0)',
            f'=IF(AND(G{r}="Censored",I{r}=0),1,0)',
            f"=IF(A{r}<>A{p},1,0)",
            f"=IF(AND(A{r}=A{p},B{r}<=B{p}),1,0)",
        ]
        for j, v in enumerate(values, 1):
            if v is None:
                continue
            c = ws.cell(r, j, v)
            c.font = blue if j <= 4 else base
            if j in (3, 4):
                c.number_format = "@"
            if j > 4:
                c.fill = CALC
    ws.freeze_panes = "B2"
    widths(ws, dict(zip("ABCDEFGHIJKLMN", [14, 10, 19, 19, 14, 7, 11, 15, 13, 13, 9, 10, 10, 13])))


CURVE_COLS = ["Share observed", "New defaults", "New prepaid", "New censored", "At risk at start",
              "Cumulative default", "Cumulative prepaid", "Marginal default", "Default hazard",
              "Hazard, 6-month average", "WRONG: ignores prepayment"]
C0 = 8                                    # first curve row (MOB 0)
C1 = C0 + MAX_MOB


def curves_sheet(wb):
    ws = wb.create_sheet("Curves")
    title(ws, "Vintage curves: count, add up, divide",
          "Purple cells are formulas. A blank means 'not observed yet', which is not the same as zero.")
    put(ws, "A4", "Vintage", bold=True)
    put(ws, "A5", "Loans originated", bold=True)
    put(ws, "A6", "Curve stops at MOB", bold=True)
    header(ws, 7, ["MOB"], height=44)
    for m in range(MAX_MOB + 1):
        put(ws, f"A{C0 + m}", m, "0")
    v_, ev, em, ex, cut = (f"Loans!${c}:${c}" for c in "FJKLI")
    for b, vintage in enumerate(VINTAGES):
        s = 2 + b * (len(CURVE_COLS) + 1)
        obs, dflt, pre, cen, risk, cumd, cump, marg, haz, haz6, wrong = (L(s + j) for j in range(len(CURVE_COLS)))
        vin, n = f"${obs}$4", f"${obs}$5"
        put(ws, f"{obs}4", vintage, "@", BLUE, bold=True, fill=KEY)
        put(ws, f"{obs}5", f"=COUNTIFS({v_},{vin})", INT, bold=True)
        put(ws, f"{obs}6", f"=SUMPRODUCT(MAX(({obs}{C0}:{obs}{C1}>={S_OBS})*$A${C0}:$A${C1}))", "0", bold=True)
        header(ws, 7, CURVE_COLS, s)
        for r in range(C0, C1 + 1):
            seen = f"${obs}{r}>={S_OBS}"
            lo, hi = max(C0, r - 3), min(C1, r + 2)     # same centred 6-month window as the dashboard
            prev = f"N({wrong}{r - 1})" if r > C0 else "0"
            cells = [
                (obs, f'=COUNTIFS({v_},{vin},{cut},">="&$A{r})/{n}', "0.0%"),
                (dflt, f'=COUNTIFS({v_},{vin},{ev},"default",{em},$A{r})', INT),
                (pre, f'=COUNTIFS({v_},{vin},{ev},"prepaid",{em},$A{r})', INT),
                (cen, f'=COUNTIFS({v_},{vin},{ev},"censored",{em},$A{r})', INT),
                (risk, f'=COUNTIFS({v_},{vin},{ex},">="&$A{r})', INT),
                (cumd, f'=IF({seen},SUM({dflt}${C0}:{dflt}{r})/{n},"")', PCT),
                (cump, f'=IF({seen},SUM({pre}${C0}:{pre}{r})/{n},"")', PCT),
                (marg, f'=IF({seen},{dflt}{r}/{n},"")', "0.00%"),
                (haz, f'=IF(AND({seen},{risk}{r}>0),{dflt}{r}/{risk}{r},"")', "0.00%"),
                (haz6, f'=IF({seen},AVERAGE({haz}{lo}:{haz}{hi}),"")', "0.00%"),
                (wrong, f'=IF({haz}{r}="","",1-(1-{prev})*(1-{haz}{r}))', PCT),
            ]
            for col, f, fmt in cells:
                put(ws, f"{col}{r}", f, fmt, GREY if col == wrong else BLACK, fill=CALC)
        ws.column_dimensions[L(s + len(CURVE_COLS))].width = 3
        for j in range(len(CURVE_COLS)):
            ws.column_dimensions[L(s + j)].width = 12
    ws.column_dimensions["A"].width = 20
    ws.freeze_panes = f"B{C0}"


def scatter(ws, anchor, heading, feeds, y_title, fmt="0%", x_max=60, height=8.5, width=17):
    """feeds: list of (sheet, x column, y column, first row (title), last row, colour)."""
    ch = ScatterChart(style=2)
    ch.scatterStyle = "lineMarker"
    ch.title, ch.x_axis.title, ch.y_axis.title = heading, "Months on book", y_title
    for sheet, x, y, r0, r1, color in feeds:
        xs = Reference(sheet, min_col=x, min_row=r0 + 1, max_row=r1)
        se = Series(Reference(sheet, min_col=y, min_row=r0, max_row=r1), xs, title_from_data=True)
        se.marker.symbol = "none"
        se.graphicalProperties.line.solidFill = color
        se.graphicalProperties.line.width = 28000
        se.smooth = False
        ch.series.append(se)
    ch.x_axis.scaling.min, ch.x_axis.scaling.max, ch.x_axis.majorUnit = 0, x_max, 12
    ch.y_axis.scaling.min = 0
    ch.y_axis.number_format, ch.y_axis.numFmt.sourceLinked = fmt, False
    ch.x_axis.majorGridlines = None
    ch.roundedCorners = False
    ch.x_axis.delete = ch.y_axis.delete = False
    ch.legend.position = "b"
    ch.legend.overlay = ch.title.overlay = ch.x_axis.title.overlay = ch.y_axis.title.overlay = False
    ch.height, ch.width = height, width
    ws.add_chart(ch, anchor)


def charts_sheet(wb):
    ws = wb.create_sheet("Charts")
    title(ws, "Charts of the practice data (made-up loans)",
          "The feed table is on the right (column W on). #N/A there is deliberate: it tells Excel to draw nothing "
          "past the point where a curve stops.")
    measures = [("Cumulative default", 5), ("Hazard, 6-month average", 9), ("Cumulative prepaid", 6)]
    col0, colors = 23, ["7B5EA7", "D98E32"]
    put(ws, f"{L(col0)}4", "MOB", bold=True)
    for m in range(MAX_MOB + 1):
        put(ws, f"{L(col0)}{5 + m}", f"=Curves!A{C0 + m}", "0", GREY)
    feeds = {}
    for k, (name, offset) in enumerate(measures):
        for b, vintage in enumerate(VINTAGES):
            col = col0 + 1 + k * 2 + b
            src = L(2 + b * (len(CURVE_COLS) + 1) + offset)
            put(ws, f"{L(col)}3", name, color=GREY)
            put(ws, f"{L(col)}4", f'=Curves!{L(2 + b * (len(CURVE_COLS) + 1))}4&" vintage"', bold=True)
            for r in range(C0, C1 + 1):
                put(ws, f"{L(col)}{r - C0 + 5}", f'=IF(Curves!{src}{r}="",NA(),Curves!{src}{r})', "0.0%", GREY)
            feeds.setdefault(name, []).append((ws, col0, col, 4, 5 + MAX_MOB, colors[b]))
    scatter(ws, "A4", "Cumulative default by months on book", feeds["Cumulative default"], "Share of original loans")
    scatter(ws, "K4", "Default hazard (6-month average)", feeds["Hazard, 6-month average"], "Defaults / loans at risk", "0.0%")
    scatter(ws, "A23", "Cumulative prepayment by months on book", feeds["Cumulative prepaid"], "Share of original loans")


SEG_BLOCKS = [("FICO", FICO_LABELS, "G", 6), ("LTV", LTV_LABELS, "H", 15)]


def segments_sheet(wb):
    ws = wb.create_sheet("Segments")
    title(ws, "Default rate by borrower band, at the MOB chosen in Settings",
          "Same COUNTIFS as the Curves sheet with one more condition: the band.")
    put(ws, "A3", "Compared at MOB", bold=True)
    put(ws, "B3", f"={S_MOB}", "0", GREEN, bold=True)
    for name, labels, col, top in SEG_BLOCKS:
        for b, vintage in enumerate(VINTAGES):
            put(ws, f"{L(2 + b * 6)}{top - 1}", f"=Curves!{L(2 + b * (len(CURVE_COLS) + 1))}4", "@", GREEN, bold=True)
            header(ws, top, ["Loans", "Share of vintage", "Defaults by MOB", "Default rate", "Small group?"], 2 + b * 6)
        header(ws, top, [f"{name} band"], height=32)
        rows = [*labels, UNKNOWN]
        for i, lab in enumerate([*rows, "All loans"]):
            r = top + 1 + i
            total = lab == "All loans"
            put(ws, f"A{r}", lab, bold=total)
            for b in range(2):
                n, sh, d, rate, small = (L(2 + b * 6 + j) for j in range(5))
                vin = f"{n}${top - 1}"
                if total:
                    f_n, f_d = (f"=SUM({c}{top + 1}:{c}{r - 1})" for c in (n, d))
                else:
                    cond = f"Loans!$F:$F,{vin},Loans!${col}:${col},$A{r}"
                    f_n = f"=COUNTIFS({cond})"
                    f_d = f'=COUNTIFS({cond},Loans!$J:$J,"default",Loans!$K:$K,"<="&$B$3)'
                put(ws, f"{n}{r}", f_n, INT, bold=total, fill=CALC)
                put(ws, f"{sh}{r}", f"={n}{r}/{n}${top + 6}", PCT, bold=total, fill=CALC)
                put(ws, f"{d}{r}", f_d, INT, bold=total, fill=CALC)
                put(ws, f"{rate}{r}", f'=IF({n}{r}=0,"",{d}{r}/{n}{r})', PCT, bold=total, fill=CALC)
                put(ws, f"{small}{r}", f'=IF({n}{r}<{S_SMALL},"yes","")', fill=CALC)
    put(ws, "A24", "If the chosen MOB is past where a vintage's curve stops (see Curves row 6), its rates here are too low.",
        italic=True, color=GREY)
    widths(ws, {"A": 18, **{c: 12 for c in "BCDEFHIJKL"}, "G": 3})


def mix_block(ws, top, heading, names, labels, inputs, input_color):
    """One mix adjustment. ``inputs[i]`` = (share A, rate A, share B, rate B).

    ``names`` are the cells holding the two vintage labels, so the headings follow them.
    """
    a, b = names

    def text(*parts):
        return "=" + "&".join(p if p in names else f'"{p}"' for p in parts)

    put(ws, f"A{top}", heading, bold=True, size=12)
    header(ws, top + 1, ["Band", text(a, " share"), text(a, " default rate"), text(b, " share"),
                         text(b, " default rate"), text(a, " share x ", a, " rate"), text(b, " share x ", a, " rate"),
                         text(a, " share x ", b, " rate"), text(b, " share x ", b, " rate")], height=44)
    r0, r1 = top + 2, top + 1 + len(labels)
    for r, lab, vals in zip(range(r0, r1 + 1), labels, inputs):
        put(ws, f"A{r}", lab)
        for c, v, fmt in zip("BCDE", vals, ["0.00%", "0.00%"] * 2):
            put(ws, f"{c}{r}", v, fmt, input_color)
        for c, s, q in (("F", "B", "C"), ("G", "D", "C"), ("H", "B", "E"), ("I", "D", "E")):
            put(ws, f"{c}{r}", f"={s}{r}*N({q}{r})", "0.00%", fill=CALC)
    t = r1 + 1
    put(ws, f"A{t}", "Total", bold=True)
    for c in "BD":
        put(ws, f"{c}{t}", f"=SUM({c}{r0}:{c}{r1})", "0.00%", bold=True, fill=CALC)
    for c, s, q in (("F", "B", "C"), ("G", "D", "C"), ("H", "B", "E"), ("I", "D", "E")):
        # divide by the weight that has a rate, so a band missing in one year does not count as 0%
        put(ws, f"{c}{t}", f"=SUM({c}{r0}:{c}{r1})/SUMPRODUCT({s}{r0}:{s}{r1}*ISNUMBER({q}{r0}:{q}{r1}))", "0.00%",
            bold=True, fill=CALC)
    k = t + 2
    lines = [
        (text(a, " actual"), f"=F{t}", "0.00%"),
        (text(b, " actual"), f"=I{t}", "0.00%"),
        ("Gap to explain", f"=B{k}-B{k + 1}", "0.00%"),
        (text(a, " with ", b, "'s borrowers"), f"=G{t}", "0.00%"),
        (text(b, " with ", a, "'s borrowers"), f"=H{t}", "0.00%"),
        (text("Mix share, valued at ", a, " rates"), f'=IF(B{k + 2}=0,"",(B{k}-B{k + 3})/B{k + 2})', "0%"),
        (text("Mix share, valued at ", b, " rates"), f'=IF(B{k + 2}=0,"",(B{k + 4}-B{k + 1})/B{k + 2})', "0%"),
        ("Mix share, midpoint", f'=IF(B{k + 2}=0,"",AVERAGE(B{k + 5}:B{k + 6}))', "0%"),
    ]
    for i, (lab, f, fmt) in enumerate(lines):
        put(ws, f"A{k + i}", lab, bold=i >= 5)
        put(ws, f"B{k + i}", f, fmt, bold=i >= 5, fill=OKFILL if i >= 5 else CALC)


def mix_sheet(wb):
    ws = wb.create_sheet("MixAdjust")
    title(ws, "Who or when? Mix adjustment on the practice data (made-up loans)",
          "Keep one vintage's default rate in each band and swap in the other vintage's borrowers.")
    top = 4
    for name, labels, _, seg_top in SEG_BLOCKS:
        rows = [*labels, UNKNOWN]
        inputs = [tuple(f"=Segments!{c}{seg_top + 1 + i}" for c in "CEIK") for i in range(len(rows))]
        mix_block(ws, top, f"By {name} band", ["Segments!$B$5", "Segments!$H$5"], rows, inputs, GREEN)
        top += 20
    widths(ws, {"A": 34, **{c: 13 for c in "BCDEFGHI"}})


def real_sheet(wb):
    ws = wb.create_sheet("RealProject")
    title(ws, "The project's REAL results, as published aggregates (no loan-level data)",
          "Source: outputs/tables/segment_fixed_mob_cum_default.csv and dashboard/data/segment_curves.parquet, "
          "50,000 Freddie Mac sample loans a year.")
    put(ws, "K2", "2007")
    put(ws, "L2", "2016")
    put(ws, "M2", "(labels used in the headings)", color=GREY)
    seg = pd.read_csv(ROOT / "outputs" / "tables" / "segment_fixed_mob_cum_default.csv")
    top = 4
    for heading, kind, bands, labels in (
        ("By FICO band, default by MOB 36: the headline '9.1% to 6.5%'", "credit_score",
         ["<620", "620-679", "680-739", "740+", "Unknown"], [*FICO_LABELS, UNKNOWN]),
        ("By LTV band, default by MOB 36: mix pushes the other way", "ltv",
         ["<=60", "60-80", "80-90", ">90", "Unknown"], [*LTV_LABELS, UNKNOWN]),
    ):
        t = seg[seg["segment_type"] == kind].set_index(["year", "segment_value"])

        def pair(year, band):
            return tuple(t.loc[(year, band), ["share_of_year", "mob_36"]]) if (year, band) in t.index else (0, None)

        mix_block(ws, top, heading, ["$K$2", "$L$2"], labels, [(*pair(2007, b), *pair(2016, b)) for b in bands], BLUE)
        top += 20
    curves = pd.read_parquet(ROOT / "dashboard" / "data" / "segment_curves.parquet")
    curves = curves[curves["segment_type"] == "all"].pivot(index="mob", columns="year", values="cum_default_rate")
    curves = curves.loc[:120]
    col0, r0 = 24, 4
    put(ws, f"{L(col0)}3", "Real cumulative default rate by MOB (first 120 months)", bold=True)
    header(ws, r0, ["MOB", *[f"{y} vintage" for y in curves.columns]], col0)
    for r, (mob, row) in enumerate(curves.iterrows(), r0 + 1):
        put(ws, f"{L(col0)}{r}", int(mob), "0")
        for j, v in enumerate(row, 1):
            if pd.notna(v):
                put(ws, f"{L(col0 + j)}{r}", round(float(v), 5), "0.00%", BLUE)
    colors = ["B79AD6", "5C4577", "4F9D8F", "D98E32"]
    last = r0 + len(curves)
    feeds = [(ws, col0, col0 + 1 + j, r0, last, colors[j]) for j in range(len(curves.columns))]
    scatter(ws, "K4", "Real vintage curves: cumulative default", feeds, "Share of original loans", x_max=120, height=10,
            width=19)
    widths(ws, {"A": 34, **{c: 13 for c in "BCDEFGHI"}, **{L(col0 + j): 13 for j in range(5)}})


def checks_sheet(wb):
    ws = wb.create_sheet("Checks")
    title(ws, "Checks: all of these should say OK before you trust a curve")
    header(ws, 3, ["Check", "This", "Should equal", "Result", "If it fails"])
    c2 = 2 + len(CURVE_COLS) + 1
    cols = [L(2), L(c2)]
    lm = "LoanMonths!"
    rows = [
        ("Every loan-month finds its loan", f"=COUNT({lm}E:E)", f"=COUNTA({lm}A:A)-1",
         "A loan ID in LoanMonths is missing from Loans."),
        ("Rows are grouped by loan", f"=SUM({lm}M:M)", "=COUNTA(Loans!A:A)-1",
         "Sort LoanMonths by loan_id then period. The running 'ever default' flag relies on it."),
        ("Months are in order within each loan", f"=SUM({lm}N:N)", 0, "Sort LoanMonths by loan_id then period."),
        ("Every closing code was recognised", f'=COUNTIF({lm}G:G,"?*")-1', f"=COUNTA({lm}D:D)-1",
         "Codes probably lost their leading zero (01 became 1). Import the column as Text."),
        ("Each loan has exactly one outcome",
         '=COUNTIF(Loans!J:J,"default")+COUNTIF(Loans!J:J,"prepaid")+COUNTIF(Loans!J:J,"censored")+COUNTIF(Loans!J:J,"open")',
         "=COUNTA(Loans!A:A)-1", "A formula in Loans column J was not filled down."),
        ("Both vintages add up to all loans", f"=Curves!{cols[0]}5+Curves!{cols[1]}5", "=COUNTA(Loans!A:A)-1",
         "The vintage labels in Curves row 4 do not match Loans column F."),
        *[(f"FICO bands rebuild the curve ({'first' if b == 0 else 'second'} vintage)",
           f"=Segments!{'EK'[b]}12", f"=INDEX(Curves!{L((2, c2)[b] + 5)}{C0}:{L((2, c2)[b] + 5)}{C1},{S_MOB}+1)",
           "The chosen MOB is past where the curve stops, or a band label is wrong.") for b in range(2)],
        ("Real 2007 rate rebuilt from its bands", "=ROUND(RealProject!F11,4)", 0.0907,
         "A typed-in number on RealProject was changed."),
    ]
    for r, (name, this, should, fix) in enumerate(rows, 4):
        put(ws, f"A{r}", name)
        fmt = "0.00%" if "FICO" in name or "Real" in name else INT
        put(ws, f"B{r}", this, fmt)
        put(ws, f"C{r}", should, fmt)
        put(ws, f"D{r}", f'=IF(ISNUMBER(C{r}),IF(ABS(B{r}-C{r})<0.000001,"OK","CHECK"),"CHECK")', bold=True, fill=OKFILL)
        put(ws, f"E{r}", fix, color=GREY)
    r = 4 + len(rows)
    put(ws, f"A{r}", "Both vintages have some prepaid loans")
    put(ws, f"B{r}", f"=MIN(SUM(Curves!{L(4)}{C0}:{L(4)}{C1}),SUM(Curves!{L(c2 + 2)}{C0}:{L(c2 + 2)}{C1}))", INT)
    put(ws, f"C{r}", "more than 0")
    put(ws, f"D{r}", f'=IF(B{r}>0,"OK","CHECK")', bold=True, fill=OKFILL)
    put(ws, f"E{r}", "Zero prepayment is not believable for mortgages: look at the closing codes.", color=GREY)
    put(ws, f"A{r + 2}", "Overall", bold=True)
    put(ws, f"D{r + 2}", f'=IF(COUNTIF(D4:D{r},"OK")=ROWS(D4:D{r}),"ALL OK","LOOK ABOVE")', bold=True, fill=OKFILL)
    widths(ws, {"A": 44, "B": 14, "C": 14, "D": 14, "E": 80})
    return f"D{r + 2}"


def start_sheet(ws, overall):
    ws.title = "Start"
    title(ws, "Vintage analysis in Excel: practice workbook")
    put(ws, "A2", "Companion to docs/EXCEL_RECIPE.md and docs/INTERVIEW_GUIDE.md in the freddie-mac-vintage-analysis project.",
        italic=True, color=GREY)
    put(ws, "A4", "The loans in this file are MADE UP. Never quote their numbers as findings. The only real numbers are on RealProject.",
        bold=True, color="C00000")
    put(ws, "A5", "Workbook checks:", bold=True)
    put(ws, "B5", f"=Checks!{overall}", color=GREEN, bold=True, fill=OKFILL)
    header(ws, 7, ["Sheet", "What it does", "Same step in the Python project"])
    rows = [
        ("Settings", "The rules: default definition, closing codes, bands, where curves stop", "config.py"),
        ("Loans", "One row per loan. Blue: raw traits. Purple: bands, first event and the age it happened",
         "panel.py (summarise_loans), segments.py (bands)"),
        ("LoanMonths", "One row per loan per month. Blue: raw. Purple: age, default flag, first default", "panel.py"),
        ("Curves", "Vintage by months on book: cumulative default, prepayment, marginal rate, hazard", "vintage.py"),
        ("Charts", "The vintage curve, the hazard and the prepayment curve", "dashboard/charts.py"),
        ("Segments", "Default rate by FICO and LTV band at a fixed age", "segments.py"),
        ("MixAdjust", "Splits the gap between two vintages into who (mix) and when (everything else)",
         "dashboard/data.py (mix_adjusted_curve)"),
        ("RealProject", "The project's real published rates, with the same mix adjustment", "outputs/tables, presentation"),
        ("Checks", "Ten tests to pass before trusting a curve", "stages.py (validate_loan_table), tests/"),
    ]
    for r, row in enumerate(rows, 8):
        for c, v in zip("ABC", row):
            put(ws, f"{c}{r}", v, bold=c == "A")
    put(ws, "A19", "Colours", bold=True)
    put(ws, "A20", "Blue text", color=BLUE)
    put(ws, "B20", "Typed-in data. Yellow behind it means: change this to experiment.")
    put(ws, "A21", "Purple fill", fill=CALC)
    put(ws, "B21", "Formula. Do not type over it.")
    put(ws, "A22", "Green text", color=GREEN)
    put(ws, "B22", "Value pulled from another sheet.")
    put(ws, "A24", "Using your own data", bold=True)
    for i, text in enumerate([
        "1. Paste your loans over the blue columns of Loans, and your loan-months over the blue columns of LoanMonths (same column order).",
        "2. Keep dlq_status and zero_balance_code as Text, and sort LoanMonths by loan_id then period.",
        "3. Fill the purple formulas down to your last row, and delete any left-over rows underneath.",
        "4. Vintage is read from characters 2 and 3 of the loan ID. If your IDs differ, change Loans column F.",
        "5. Set the last month of data on Settings and the two vintage labels in Curves row 4. Then read Checks.",
    ], 25):
        put(ws, f"A{i}", text)
    widths(ws, {"A": 18, "B": 84, "C": 48})


def build():
    loans, months = simulate()
    wb = Workbook()
    settings_sheet(wb)
    loans_sheet(wb, loans)
    loan_months_sheet(wb, months)
    curves_sheet(wb)
    charts_sheet(wb)
    segments_sheet(wb)
    mix_sheet(wb)
    real_sheet(wb)
    overall = checks_sheet(wb)
    start_sheet(wb.worksheets[0], overall)
    for ws in wb.worksheets:
        ws.sheet_view.showGridLines = ws.title in ("Loans", "LoanMonths")
        ws.sheet_view.tabSelected = ws.title == "Start"
    OUT.parent.mkdir(exist_ok=True)
    wb.save(OUT)
    print(f"{len(loans):,} made-up loans, {len(months):,} loan-months -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    build()
