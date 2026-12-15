"""Load the dashboard's tables. Aggregates only: the dashboard never reads loan-level data.

Two sources, best first:

1. REAL month-by-month curves from the pipeline (``data/processed/vintage_curves.parquet`` from
   stage 02 and ``segment_curves.parquet`` from stage 03). These are aggregate tables, but they
   live in the gitignored data folder, so they exist only on a machine that has run the pipeline.
   If they are missing, the committed copy in ``dashboard/data/`` (written by
   ``scripts/export_dashboard_data.py``) is used instead: that is what the hosted dashboard reads.
2. SAMPLE curves, used when (1) is missing (e.g. a fresh clone or the cloud): the committed
   fixed-MOB tables in ``outputs/tables`` give the real cumulative rates at MOB 12/24/36/60, and
   the months in between are filled by a smooth monotone curve through those points. The shape
   between the points is therefore illustrative; the dashboard says so on every page.

Years shown are ``config.YEARS`` that appear in the data, so adding a vintage to config and
re-running the pipeline is all the dashboard needs.
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from freddie import config

SEGMENT_LABELS = {
    "credit_score": "Credit score (FICO)",
    "ltv": "LTV",
    "cltv": "CLTV (incl. second liens)",
    "dti": "DTI",
    "loan_purpose": "Loan purpose",
    "occupancy": "Occupancy",
    "first_time_homebuyer": "First-time buyer",
    "channel": "Origination channel",
    "state": "State (top 10)",
}

_PCT_TYPES = {"ltv", "cltv", "dti"}
_VALUE_TEXT = {"TPO (unspecified)": "Third-party (unspecified)", "Cash-out refi": "Cash-out refinance",
               "No cash-out refi": "Rate/term refinance", "Refi (unspecified)": "Refinance (unspecified)",
               "Owner occupied": "Owner-occupied", "Investor": "Investment",
               "First home buyer": "First-time buyer", "Not first home buyer": "Repeat buyer"}


def value_label(value, segment_type=None):
    """Band names in standard credit terms: '<=60' -> '≤60%', '60-80' -> '60–80%'."""
    v = str(value)
    if segment_type in _PCT_TYPES and v != config.UNKNOWN:
        return v.replace("<=", "≤").replace("-", "–") + "%"
    if segment_type == "credit_score":
        return v.replace("-", "–")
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
    year_curves: pd.DataFrame      # year, mob, n_loans, cum_default_rate, cum_prepay_rate, default_hazard_rate, covid_period
    segment_curves: pd.DataFrame   # year, segment_type, segment_value, mob, cum_default_rate (monthly, by band)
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


COMMITTED_DIR = Path(__file__).parent / "data"   # copy for hosting, see scripts/export_dashboard_data.py


def _load_real():
    for folder in (config.PROCESSED_DIR, COMMITTED_DIR):
        vc_path, sc_path = folder / "vintage_curves.parquet", folder / "segment_curves.parquet"
        if vc_path.is_file() and sc_path.is_file():
            break
    else:
        return None
    vc = pd.read_parquet(vc_path)
    sc = pd.read_parquet(sc_path)
    year_curves = sc[sc["segment_type"] == "all"][
        ["year", "mob", "n_loans", "cum_default_rate", "cum_prepay_rate", "default_hazard_rate", "covid_period"]
    ]
    seg_curves = sc[sc["segment_type"] != "all"][["year", "segment_type", "segment_value", "mob", "cum_default_rate"]]
    seg = sc[sc["mob"].isin(config.FIXED_MOBS) & (sc["segment_type"] != "all")]
    seg = seg[["year", "segment_type", "segment_value", "n_loans", "mob", "cum_default_rate", "small_cohort"]]
    totals = year_curves.groupby("year")["n_loans"].first()
    seg = seg.assign(share_of_year=seg["n_loans"] / seg["year"].map(totals))
    vfix = vc[vc["mob"].isin(config.FIXED_MOBS)][["vintage", "year", "mob", "cum_default_rate", "cum_prepay_rate"]]
    return year_curves, vfix, seg, seg_curves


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
        # Approximate hazard from the smoothed curves: new defaults in month m / loans still open at m-1.
        cd_prev, cp_prev = np.r_[0, cd[:-1]], np.r_[0, cp[:-1]]
        hazard = (cd - cd_prev) / np.clip(1 - cd_prev - cp_prev, 1e-9, None)
        rows.append(pd.DataFrame({
            "year": year, "mob": mobs, "n_loans": int(g["n_loans"].iloc[0]),
            "cum_default_rate": cd, "cum_prepay_rate": cp, "default_hazard_rate": hazard,
            "covid_period": (mobs >= lo) & (mobs <= hi),
        }))
    year_curves = pd.concat(rows, ignore_index=True)

    d_long = _fixed_long(d_wide, ["vintage"]).rename(columns={"rate": "cum_default_rate"})
    vfix = d_long.merge(p_long.rename(columns={"rate": "cum_prepay_rate"}), on=["vintage", "mob"])
    seg = seg_long[seg_long["segment_type"] != "all"]

    # Monthly band curves (for mix adjustment): same monotone fill through each band's fixed points.
    band_rows = []
    for (year, stype, band), g in seg.groupby(["year", "segment_type", "segment_value"]):
        g = g.dropna(subset=["cum_default_rate"]).sort_values("mob")
        if g.empty:
            continue
        knots = [0, *g["mob"]]
        mobs = np.arange(1, max(knots) + 1)
        band_rows.append(pd.DataFrame({"year": year, "segment_type": stype, "segment_value": band, "mob": mobs,
                                       "cum_default_rate": pchip(knots, [0, *g["cum_default_rate"]], mobs)}))
    seg_curves = pd.concat(band_rows, ignore_index=True)
    return year_curves, vfix, seg, seg_curves


def source_signature():
    """Size and modification time of every file load() may read. The app passes this to its cached
    loader, so new data (a pipeline re-run, or a refreshed committed copy pulled by the host) is
    picked up without a restart instead of the old cached tables being served."""
    files = [config.PROCESSED_DIR / f"{n}_curves.parquet" for n in ("vintage", "segment")]
    files += [COMMITTED_DIR / f"{n}_curves.parquet" for n in ("vintage", "segment")]
    files += sorted(config.TABLES_DIR.glob("*.csv"))
    return tuple((str(f), f.stat().st_size, f.stat().st_mtime_ns) for f in files if f.is_file())


def load():
    real = _load_real()
    if real is not None:
        is_sample = False
        note = "Month-by-month results from the full pipeline run."
        year_curves, vfix, seg, seg_curves = real
    else:
        is_sample = True
        note = (
            "Preview: actuals at MOB 12/24/36/60 from outputs/tables; months in between are interpolated. "
            "Run the pipeline to load the full monthly curves."
        )
        year_curves, vfix, seg, seg_curves = _load_sample()
    years = [y for y in config.YEARS if y in set(year_curves["year"])]
    return DashboardData(
        year_curves=year_curves[year_curves["year"].isin(years)],
        vintage_fixed=vfix[vfix["year"].isin(years)],
        segment_fixed=seg[seg["year"].isin(years)],
        segment_curves=seg_curves[seg_curves["year"].isin(years)],
        years=years,
        is_sample=is_sample,
        source_note=note,
    )


def mix_adjusted_curve(d, segment_type, year, mix_year):
    """Cumulative default for ``year`` re-weighted to ``mix_year``'s borrower mix.

    For each month on book: sum over bands of (mix_year's share of loans in the band) x (year's
    cumulative default rate in that band). Bands not observed at that month are dropped and the
    weights renormalised. Answers: "what would this vintage have done with that vintage's borrowers?"
    """
    rates = (d.segment_curves[(d.segment_curves["segment_type"] == segment_type) & (d.segment_curves["year"] == year)]
             .pivot_table(index="mob", columns="segment_value", values="cum_default_rate"))
    mix = d.segment_fixed[(d.segment_fixed["segment_type"] == segment_type) & (d.segment_fixed["year"] == mix_year)]
    w = mix.drop_duplicates("segment_value").set_index("segment_value")["share_of_year"].reindex(rates.columns).fillna(0)
    observed = rates.notna()
    coverage = (observed * w).sum(axis=1) / w.sum()
    adj = (rates.fillna(0) * w).sum(axis=1) / (observed * w).sum(axis=1)
    # at the tail only some bands are still observed; re-weighting over those few would spike the curve,
    # so stop the adjusted curve once less than 95% of the target mix is observed
    adj = adj.where(coverage >= 0.95)
    return adj.rename("cum_default_rate").reset_index()


def mix_shares(d, segment_type, mix_year):
    """``mix_year``'s share of loans in each band, as (label, share) pairs in band order."""
    mix = d.segment_fixed[(d.segment_fixed["segment_type"] == segment_type) & (d.segment_fixed["year"] == mix_year)]
    shares = mix.drop_duplicates("segment_value").set_index("segment_value")["share_of_year"]
    order = [b for b in BAND_ORDER.get(segment_type, sorted(shares.index)) if b in shares.index]
    return [(value_label(b, segment_type), float(shares[b])) for b in order]
