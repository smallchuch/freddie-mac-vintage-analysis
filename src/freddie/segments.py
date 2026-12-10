"""Stage 03: put each loan in a segment band and build vintage curves by segment.

Credit-risk logic only, no file reading or writing (that lives in ``freddie.stages``).
Decisions agreed 2026-12-10 are in ``docs/stage_03_walkthrough.md`` and in the docstrings below.

The idea in one line: stage 02 asked "what share of the loans written in 2007 had defaulted by
month 36?". Stage 03 asks the same question for each slice of 2007 (740+ scores, LTV over 90,
broker loans, ...). The maths is identical; only the cohort changes, from vintage quarter to
**origination year + segment band**. ``segment_curves_long`` reuses the stage 02 functions with
that cohort.

A useful identity for reading the results: a year's overall default rate is the average of its
segment rates weighted by how many loans each segment has (its mix). So a year can look worse
because it lent MORE to weak segments (mix effect) or because every segment did worse
(performance effect).
"""

import numpy as np
import pandas as pd

from freddie import config
from freddie.vintage import (
    cumulative_rate,
    hazard_rate,
    loans_per_vintage,
    marginal_rate,
)

# segment_type -> origination column it is built from (bands) or a rule below
NUMERIC_SEGMENTS = {
    "credit_score": ("credit_score", config.SCORE_BANDS),
    "ltv": ("orig_ltv", config.LTV_BANDS),
    "cltv": ("orig_cltv", config.LTV_BANDS),
    "dti": ("orig_dti", config.DTI_BANDS),
}
CATEGORY_SEGMENTS = {
    "loan_purpose": "loan_purpose",
    "occupancy": "occupancy_status",
    "first_time_homebuyer": "first_time_homebuyer",
    "channel": "channel",
}
SEGMENT_TYPES = ["all", *NUMERIC_SEGMENTS, *CATEGORY_SEGMENTS, "state", "score_x_ltv"]

TRAIT_COLUMNS = [
    "loan_id",
    "first_payment_date",
    "orig_upb",
    *[col for col, _ in NUMERIC_SEGMENTS.values()],
    *CATEGORY_SEGMENTS.values(),
    "property_state",
]


# ---------------------------------------------------------------- step 1: clean the traits


def mask_missing_codes(orig):
    """Turn Freddie Mac's "not available" codes into real missing values (NA).

    DECISION 3 (2026-12-10). The origination file writes "not available" as a number: 9999 for
    credit score, 999 for LTV, CLTV and DTI (the user guide also uses 999 for DTI above 65%).
    Treated as numbers they do real damage: a missing score of 9999 would land in the 740+ band
    and look like the best borrower in the book, and averages (stage 04) would be inflated.

    Returns
    -------
    pandas.DataFrame
        A copy of ``orig`` with those codes replaced by NA.
    """
    orig = orig.copy()
    for col, code in config.MISSING_CODES.items():
        if col in orig.columns:
            orig[col] = orig[col].mask(orig[col] == code)
    return orig


# ---------------------------------------------------------------- step 2: band each loan


def band_numeric(values, bands):
    """Put each value in a band whose TOP edge is included; missing values go to "Unknown".

    DECISION 2 (2026-12-10). With LTV bands (<=60, 60-80, 80-90, >90): exactly 80 goes in
    "60-80" and exactly 90 in "80-90", the way "lend up to 80%" policies are written. Lots of
    loans sit exactly on 80 (the mortgage insurance threshold), so this choice moves real volume.

    Parameters
    ----------
    values : pandas.Series
        Numbers, already through ``mask_missing_codes``.
    bands : tuple of (list, list)
        Upper edges and labels from config, e.g. ``([60, 80, 90], ["<=60", "60-80", "80-90", ">90"])``.
        There is one more label than edges: the last band has no upper limit.

    Returns
    -------
    pandas.Series
        Band labels as strings.
    """
    edges, labels = bands
    banded = pd.cut(
        values.astype("float64"),
        bins=[-np.inf, *edges, np.inf],
        labels=labels,
        right=True,  # (60, 80] -> 80 is in "60-80"
    )
    return banded.astype("object").fillna(config.UNKNOWN).astype(str)


def label_category(values, labels):
    """Swap one-letter codes for readable labels; "9", blanks and unexpected codes become "Unknown"."""
    return values.astype("object").map(labels).fillna(config.UNKNOWN).astype(str)


def top_states(orig, n=config.TOP_N_STATES):
    """The ``n`` states with the most loans, counted across ALL years together.

    DECISION 7 (2026-12-10). Picking once across all years keeps the same states in every year,
    so the year-by-year comparison is like for like.
    """
    return orig["property_state"].astype(str).value_counts().head(n).index.tolist()


def add_segments(loans, states):
    """Add one band column per segment type (``seg_<type>``) to the joined loan table.

    - credit score, LTV, CLTV, DTI: ``band_numeric`` with the plan.md bands.
      CLTV is cut as well as LTV (DECISION 5): a 2006 "80/20 piggyback" loan shows LTV 80 but
      CLTV 100, because the 20% second loan is only in the combined figure.
    - purpose, occupancy, first home buyer, channel: readable labels.
    - state: the top states by name, the rest "Other".
    - score_x_ltv: both bands together, e.g. "<620 | >90", for the risk layering test
      (DECISION 6). Counts get thin in the corners, so read with the small-cohort flag.
    """
    loans = loans.copy()
    loans["seg_all"] = "All loans"
    for seg, (col, bands) in NUMERIC_SEGMENTS.items():
        loans[f"seg_{seg}"] = band_numeric(loans[col], bands)
    for seg, col in CATEGORY_SEGMENTS.items():
        loans[f"seg_{seg}"] = label_category(loans[col], config.CATEGORY_LABELS[col])
    state = loans["property_state"].astype(str)
    loans["seg_state"] = state.where(state.isin(states), "Other")
    loans["seg_score_x_ltv"] = loans["seg_credit_score"] + " | " + loans["seg_ltv"]
    return loans


# ---------------------------------------------------------------- step 3: curves by segment


def segment_curves(loans, segment_type):
    """Cumulative default and prepay, marginal default and default hazard for one segment type.

    The cohort is origination YEAR + band (DECISION 1: year, not quarter, for bigger cohorts).
    Numerator: loans in the cohort whose first event was default by MOB m. Denominator: every
    loan in the cohort, prepaid and open ones included, exactly as in stage 02. Each cohort's
    curve stops at its youngest loan's age at the data cut-off.

    Returns
    -------
    pandas.DataFrame
        Long table: year, segment_type, segment_value, mob, n_loans, cum_default_rate,
        cum_prepay_rate, marginal_default_rate, default_hazard_rate.
    """
    sep = "|~|"  # joins year and band into one cohort key; never appears in a label
    df = loans.assign(cohort=loans["year"].astype(str) + sep + loans[f"seg_{segment_type}"])

    cum_default = cumulative_rate(df, "default", cohort="cohort")
    grids = {
        "cum_default_rate": cum_default,
        "cum_prepay_rate": cumulative_rate(df, "prepaid", cohort="cohort"),
        "marginal_default_rate": marginal_rate(cum_default),
        "default_hazard_rate": hazard_rate(df, "default", cohort="cohort"),
    }
    long = pd.concat({name: grid.stack() for name, grid in grids.items()}, axis=1)
    long.index.names = ["mob", "cohort"]
    long = long.dropna(subset=["cum_default_rate"]).reset_index()  # drop MOBs beyond the horizon

    long["n_loans"] = long["cohort"].map(loans_per_vintage(df, "cohort"))
    long[["year", "segment_value"]] = long["cohort"].str.split(sep, regex=False, expand=True)
    long["year"] = long["year"].astype(int)
    long["segment_type"] = segment_type
    cols = ["year", "segment_type", "segment_value", "mob", "n_loans", *grids]
    return long[cols].sort_values(["year", "segment_value", "mob"], ignore_index=True)


# ---------------------------------------------------------------- step 4: context flags


def flag_small_cohorts(curves, min_size=config.MIN_COHORT_SIZE):
    """Add ``small_cohort``: True where the cohort has fewer than ``min_size`` loans.

    DECISION 4 (2026-12-10): flag, don't hide. With 200 loans, 3 defaults vs 5 moves the rate
    from 1.5% to 2.5%; that is noise, and any finding drawn from it should say so.
    """
    return curves.assign(small_cohort=curves["n_loans"] < min_size)


def covid_mob_window(loans, start=config.COVID_START, end=config.COVID_END):
    """For each origination year, the MOB range during which some of its loans were in COVID.

    DECISION 8 (2026-12-10): keep the 90+ DPD rule, but mark the forbearance period so the
    dashboard can shade it. A loan with first payment month f is ``m`` months old in calendar
    month f + (m - 1). The year's window runs from the MOB at which its EARLIEST loan reaches
    ``start`` to the MOB at which its LATEST loan reaches ``end``.

    Returns
    -------
    pandas.DataFrame
        Index year, columns ``covid_mob_from`` and ``covid_mob_to``.
    """
    first_pay = pd.to_datetime(loans["first_payment_date"], format="%Y%m")
    by_year = first_pay.groupby(loans["year"]).agg(["min", "max"])
    start, end = pd.Period(start, "M"), pd.Period(end, "M")

    def months_between(a, b):  # whole months from timestamp a to period b
        return (b.year - a.year) * 12 + (b.month - a.month)

    return pd.DataFrame(
        {
            "covid_mob_from": [months_between(t, start) + 1 for t in by_year["min"]],
            "covid_mob_to": [months_between(t, end) + 1 for t in by_year["max"]],
        },
        index=by_year.index,
    )


def flag_covid(curves, window):
    """Add ``covid_period``: True for MOBs inside the year's COVID window (``covid_mob_window``)."""
    w = window.reindex(curves["year"].to_numpy())
    inside = (curves["mob"].to_numpy() >= w["covid_mob_from"].to_numpy()) & (
        curves["mob"].to_numpy() <= w["covid_mob_to"].to_numpy()
    )
    return curves.assign(covid_period=inside)


# ---------------------------------------------------------------- step 5: summary tables


def segment_mix(loans, segment_type):
    """Who we lent to: loans, share of the year and original balance by year x band.

    This is the "mix" half of the mix-vs-performance question. If 2007 put a bigger share of
    its book in weak bands than 2016 did, part of its higher default rate is mix alone.
    """
    seg = f"seg_{segment_type}"
    mix = loans.groupby(["year", seg]).agg(n_loans=("loan_id", "size"), orig_upb=("orig_upb", "sum"))
    mix["share_of_year"] = mix["n_loans"] / mix.groupby(level="year")["n_loans"].transform("sum")
    mix = mix.reset_index().rename(columns={seg: "segment_value"})
    mix.insert(1, "segment_type", segment_type)
    return mix


def segment_rates_at_fixed_mobs(curves, mobs=config.FIXED_MOBS, column="cum_default_rate"):
    """One row per year x segment band, the cumulative rate at each fixed MOB as columns.

    A cohort not yet observed to a MOB gets NaN, never a guess.
    """
    wide = curves[curves["mob"].isin(mobs)].pivot_table(
        index=["year", "segment_type", "segment_value"], columns="mob", values=column
    )
    wide = wide.reindex(columns=list(mobs))
    wide.columns = [f"mob_{m}" for m in mobs]
    return wide.reset_index()


__all__ = [
    "SEGMENT_TYPES",
    "TRAIT_COLUMNS",
    "add_segments",
    "band_numeric",
    "covid_mob_window",
    "flag_covid",
    "flag_small_cohorts",
    "label_category",
    "mask_missing_codes",
    "segment_curves",
    "segment_mix",
    "segment_rates_at_fixed_mobs",
    "top_states",
]
