"""Load the dashboard's tables. Aggregates only: the dashboard never reads loan-level data.

Two sources, best first:

1. REAL month-by-month curves from the pipeline (``data/processed/vintage_curves.parquet`` from
   stage 02 and ``segment_curves.parquet`` from stage 03). These are aggregate tables, but they
   live in the gitignored data folder, so they exist only on a machine that has run the pipeline.
2. SAMPLE curves, used when (1) is missing (e.g. a fresh clone or the cloud): the committed
   fixed-MOB tables in ``outputs/tables`` give the real cumulative rates at MOB 12/24/36/60, and
   the months in between are filled by a smooth monotone curve through those points. The shape
   between the points is therefore illustrative; the dashboard says so on every page.

Years shown are ``config.YEARS`` that appear in the data, so adding a vintage to config and
re-running the pipeline is all the dashboard needs.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from freddie import config

SEGMENT_LABELS = {
    "credit_score": "Credit score",
    "ltv": "Loan-to-value (loan as % of home value)",
    "cltv": "Loan-to-value incl. second mortgages",
    "dti": "Debt-to-income (repayments as % of income)",
    "loan_purpose": "Loan purpose",
    "occupancy": "Property use",
    "first_time_homebuyer": "First home buyer",
    "channel": "How the loan was arranged",
    "state": "State (top 10)",
}

_PCT_TYPES = {"ltv", "cltv", "dti"}
_VALUE_TEXT = {"Retail": "Direct (retail)", "Broker": "Mortgage broker", "Correspondent": "Via another lender",
               "TPO (unspecified)": "Third party (unspecified)", "Cash-out refi": "Refinance, cash out",
               "No cash-out refi": "Refinance, no cash out", "Refi (unspecified)": "Refinance (unspecified)",
               "Owner occupied": "Owner-occupier", "Investor": "Investment property"}


def value_label(value, segment_type=None):
    """Plain-language band names: '<=60' -> 'Up to 60%', '60-80' -> '60–80%', 'Broker' -> 'Mortgage broker'."""
    v = str(value)
    if segment_type in _PCT_TYPES and v != config.UNKNOWN:
        if v.startswith("<="):
            return f"Up to {v[2:]}%"
        if v.startswith(">"):
            return f"Over {v[1:]}%"
        return v.replace("-", "–") + "%"
    if segment_type == "credit_score" and v != config.UNKNOWN:
        return v.replace("<", "Under ").replace("-", "–")
    return _VALUE_TEXT.get(v, v)

# Display order for banded segments (worst to best credit, Unknown last)
BAND_ORDER = {
    "credit_score": [*config.SCORE_BANDS[1], config.UNKNOWN],
    "ltv": [*config.LTV_BANDS[1], config.UNKNOWN],
    "cltv": [*config.LTV_BANDS[1], config.UNKNOWN],
    "dti": [*config.DTI_BANDS[1], config.UNKNOWN],
}


@dataclass
class DashboardData:
    year_curves: pd.DataFrame      # year, mob, n_loans, cum_default_rate, cum_prepay_rate, covid_period
    vintage_fixed: pd.DataFrame    # vintage (quarter), year, mob, cum_default_rate, cum_prepay_rate
    segment_fixed: pd.DataFrame    # year, segment_type, segment_value, n_loans, share_of_year, mob, cum_default_rate, small_cohort
    years: list
    is_sample: bool
    source_note: str


# ---------------------------------------------------------------- helpers


def pchip(x, y, x_new):
    """Monotone cubic interpolation (Fritsch-Carlson). Never overshoots, so a cumulative curve
    drawn through real points stays non-decreasing and never dips below zero."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    h = np.diff(x)
    d = np.diff(y) / h
    m = np.zeros_like(y)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(y) - 1):
        if d[i - 1] * d[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    idx = np.clip(np.searchsorted(x, x_new) - 1, 0, len(h) - 1)
    t = (x_new - x[idx]) / h[idx]
    h00, h10 = 2 * t**3 - 3 * t**2 + 1, t**3 - 2 * t**2 + t
    h01, h11 = -2 * t**3 + 3 * t**2, t**3 - t**2
    return h00 * y[idx] + h10 * h[idx] * m[idx] + h01 * y[idx + 1] + h11 * h[idx] * m[idx + 1]


def covid_window_approx(year):
    """MOB range a vintage of ``year`` spent in the COVID forbearance window, assuming first
    payments spread over the year (sample mode only; real mode reads the pipeline's flag)."""
    start, end = pd.Period(config.COVID_START, "M"), pd.Period(config.COVID_END, "M")
    first_earliest, first_latest = pd.Period(f"{year}-02", "M"), pd.Period(f"{year + 1}-01", "M")
    return (start - first_earliest).n + 1, (end - first_latest).n + 1


def _fixed_long(wide, id_cols):
    cols = [c for c in wide.columns if c.startswith("mob_")]
    long = wide.melt(id_vars=id_cols, value_vars=cols, var_name="mob", value_name="rate")
    long["mob"] = long["mob"].str[4:].astype(int)
    return long


# ---------------------------------------------------------------- loaders


def _load_real():
    vc_path = config.PROCESSED_DIR / "vintage_curves.parquet"
    sc_path = config.PROCESSED_DIR / "segment_curves.parquet"
    if not (vc_path.is_file() and sc_path.is_file()):
        return None
    vc = pd.read_parquet(vc_path)
    sc = pd.read_parquet(sc_path)
    year_curves = sc[sc["segment_type"] == "all"][
        ["year", "mob", "n_loans", "cum_default_rate", "cum_prepay_rate", "covid_period"]
    ]
    seg = sc[sc["mob"].isin(config.FIXED_MOBS) & (sc["segment_type"] != "all")]
    seg = seg[["year", "segment_type", "segment_value", "n_loans", "mob", "cum_default_rate", "small_cohort"]]
    totals = year_curves.groupby("year")["n_loans"].first()
    seg = seg.assign(share_of_year=seg["n_loans"] / seg["year"].map(totals))
    vfix = vc[vc["mob"].isin(config.FIXED_MOBS)][["vintage", "year", "mob", "cum_default_rate", "cum_prepay_rate"]]
    return year_curves, vfix, seg


def _load_sample():
    tables = config.TABLES_DIR
    seg_wide = pd.read_csv(tables / "segment_fixed_mob_cum_default.csv")
    d_wide = pd.read_csv(tables / "fixed_mob_cum_default.csv")
    p_wide = pd.read_csv(tables / "fixed_mob_cum_prepay.csv")

    # Year-level curves: real points at the fixed MOBs, monotone fill between them.
    seg_long = _fixed_long(seg_wide, ["year", "segment_type", "segment_value", "n_loans", "share_of_year", "small_cohort"])
    seg_long = seg_long.rename(columns={"rate": "cum_default_rate"})
    p_long = _fixed_long(p_wide, ["vintage"]).assign(year=lambda d: d["vintage"].str[:4].astype(int))
    prepay_year = p_long.groupby(["year", "mob"])["rate"].mean()  # 4 equal-sized quarters ~ year

    rows = []
    for year, g in seg_long[seg_long["segment_type"] == "all"].groupby("year"):
        g = g.dropna(subset=["cum_default_rate"]).sort_values("mob")
        knots = [0, *g["mob"]]
        mobs = np.arange(1, max(knots) + 1)
        cd = pchip(knots, [0, *g["cum_default_rate"]], mobs)
        pp = prepay_year.loc[year].reindex(g["mob"])
        cp = pchip(knots, [0, *pp.to_numpy()], mobs)
        lo, hi = covid_window_approx(year)
        rows.append(pd.DataFrame({
            "year": year, "mob": mobs, "n_loans": int(g["n_loans"].iloc[0]),
            "cum_default_rate": cd, "cum_prepay_rate": cp,
            "covid_period": (mobs >= lo) & (mobs <= hi),
        }))
    year_curves = pd.concat(rows, ignore_index=True)

    d_long = _fixed_long(d_wide, ["vintage"]).rename(columns={"rate": "cum_default_rate"})
    vfix = d_long.merge(p_long.rename(columns={"rate": "cum_prepay_rate"}), on=["vintage", "mob"])
    seg = seg_long[seg_long["segment_type"] != "all"]
    return year_curves, vfix, seg


def load():
    real = _load_real()
    if real is not None:
        is_sample = False
        note = "Month-by-month results from the full pipeline run."
        year_curves, vfix, seg = real
    else:
        is_sample = True
        note = (
            "Preview: the figures at 1, 2, 3 and 5 years are real results; the months in between are smoothed "
            "for this preview. Run the pipeline to load the full month-by-month results."
        )
        year_curves, vfix, seg = _load_sample()
    years = [y for y in config.YEARS if y in set(year_curves["year"])]
    return DashboardData(
        year_curves=year_curves[year_curves["year"].isin(years)],
        vintage_fixed=vfix[vfix["year"].isin(years)],
        segment_fixed=seg[seg["year"].isin(years)],
        years=years,
        is_sample=is_sample,
        source_note=note,
    )
