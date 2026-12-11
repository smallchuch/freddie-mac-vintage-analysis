"""Plumbing for the pipeline: read and write stage files, validate inputs, call the stage logic.

The credit-risk rules live in ``freddie.panel`` (stage 01), ``freddie.vintage`` (stage 02) and
``freddie.segments`` (stage 03).
This module only moves data between them and the data folders, and checks that what it reads
makes sense before any rate is computed. Every path is a parameter with a config default, so
tests can point it at a temporary folder.
"""

import pandas as pd

from freddie import config
from freddie.load import load_orig, load_perf
from freddie import segments
from freddie.panel import build_panel, loss_code_exits_without_90dpd
from freddie.vintage import (
    EVENTS,
    LOAN_TABLE_COLUMNS,
    cumulative_rate,
    hazard_rate,
    loans_per_vintage,
    marginal_rate,
    rates_at_fixed_mobs,
)


def loan_table_path(year, processed_dir=None):
    return (processed_dir or config.PROCESSED_DIR) / f"loan_table_{year}.parquet"


# ---------------------------------------------------------------- validation


def validate_loan_table(loan_table, name="loan table"):
    """Raise ``ValueError`` if a stage 01 loan table breaks the rules stage 02 relies on.

    Checks: required columns exist; ``first_event`` only holds known values; open loans have
    no ``event_mob`` and every other loan has one; no event happens before MOB 0 or after the
    loan's last observed month; ``loan_id`` (when present) is unique.
    """
    problems = []

    missing = [c for c in LOAN_TABLE_COLUMNS if c not in loan_table.columns]
    if missing:
        hint = " (saved before cutoff_mob was added: re-run stage 01)" if missing == ["cutoff_mob"] else ""
        raise ValueError(f"{name}: missing columns {missing}{hint}")

    unknown = set(loan_table["first_event"].unique()) - set(EVENTS) - {"open"}
    if unknown:
        problems.append(f"unknown first_event values {sorted(unknown)}")

    is_open = loan_table["first_event"] == "open"
    has_mob = loan_table["event_mob"].notna()
    if (is_open & has_mob).any():
        problems.append(f"{(is_open & has_mob).sum()} open loans have an event_mob")
    if (~is_open & ~has_mob).any():
        problems.append(f"{(~is_open & ~has_mob).sum()} loans with an event have no event_mob")

    if (loan_table["event_mob"] < 0).any():
        problems.append(f"{(loan_table['event_mob'] < 0).sum()} events before MOB 0")
    if (loan_table["event_mob"] > loan_table["last_mob"]).any():
        problems.append("some events happen after the loan's last observed month")
    if (loan_table["cutoff_mob"] < loan_table["last_mob"]).any():
        problems.append("some loans are observed past the data cut-off (cutoff_mob < last_mob)")

    if "loan_id" in loan_table.columns and loan_table["loan_id"].duplicated().any():
        problems.append("duplicate loan_id rows")

    if problems:
        raise ValueError(f"{name}: " + "; ".join(problems))


# ---------------------------------------------------------------- stage 00 + 01


def run_stage_01(year, processed_dir=None, tables_dir=None):
    """Load raw orig + perf for one year, build the panel, save the loan table.

    The loan table is saved with ``loan_id`` as a column (``summarise_loans`` returns it as
    the index, and notebook 01 saved with ``index=False``, which dropped it). Stage 03 needs
    it to join each loan's outcome to its origination traits.
    The loan-month panel itself is not saved, as in notebook 01.

    Also writes ``loss_code_check_<year>.csv``: per loss-type zero balance code, how many loans
    exited with it without ever being 90+ DPD (sizes the code 15 decision).
    """
    tables_dir = tables_dir or config.TABLES_DIR
    orig = load_orig(year)
    perf = load_perf(year)
    panel, loan_table = build_panel(perf, orig)

    check = loss_code_exits_without_90dpd(panel)
    del panel, perf
    tables_dir.mkdir(parents=True, exist_ok=True)
    check.to_csv(tables_dir / f"loss_code_check_{year}.csv")
    print(f"{year} loss-code exits never 90+ DPD first:")
    print(check.to_string())

    loan_table = loan_table.reset_index()  # keep loan_id
    validate_loan_table(loan_table, name=f"loan_table_{year}")
    if not (loan_table["first_event"] == "prepaid").any():
        # Every real vintage has thousands of payoffs; none means the zero balance codes were
        # misread (e.g. "01" parsed as the number 1), not that nobody prepaid.
        raise ValueError(f"loan_table_{year}: no prepaid loans at all, check zero_balance_code parsing")

    path = loan_table_path(year, processed_dir)
    loan_table.to_parquet(path, index=False)
    print(f"{year} stage 01: {len(loan_table):,} loans -> {path.name}")
    print(loan_table["first_event"].value_counts().to_string())
    return loan_table


# ---------------------------------------------------------------- stage 02


def load_loan_tables(years=None, processed_dir=None):
    """Read and stack the saved loan tables for ``years``, validating each one."""
    years = config.YEARS if years is None else years
    frames = []
    for year in years:
        path = loan_table_path(year, processed_dir)
        if not path.is_file():
            raise FileNotFoundError(f"{path} not found: run stage 01 for {year} first")
        table = pd.read_parquet(path)
        validate_loan_table(table, name=path.name)
        frames.append(table)
    return pd.concat(frames, ignore_index=True)


def vintage_curves_long(loan_table):
    """All stage 02 curves in one tidy table: one row per vintage x MOB (observed MOBs only).

    Columns: vintage, year, mob, n_loans, cum_default_rate, cum_prepay_rate,
    marginal_default_rate, default_hazard_rate. This is the shape stage 04 and the dashboard
    will want.
    """
    cum_default = cumulative_rate(loan_table, "default")
    curves = {
        "cum_default_rate": cum_default,
        "cum_prepay_rate": cumulative_rate(loan_table, "prepaid"),
        "marginal_default_rate": marginal_rate(cum_default),
        "default_hazard_rate": hazard_rate(loan_table, "default"),
    }
    long = pd.concat({name: grid.stack() for name, grid in curves.items()}, axis=1)
    long.index.names = ["mob", "vintage"]
    long = long.dropna(subset=["cum_default_rate"]).reset_index()  # drop MOBs beyond the horizon

    long["n_loans"] = long["vintage"].map(loans_per_vintage(loan_table))
    long["year"] = long["vintage"].str[:4].astype(int)
    cols = ["vintage", "year", "mob", "n_loans", *curves]
    return long[cols].sort_values(["vintage", "mob"], ignore_index=True)


def run_stage_02(years=None, processed_dir=None, tables_dir=None, mobs=None):
    """Build the vintage curves and fixed-MOB tables from the saved loan tables and save them.

    Writes ``vintage_curves.parquet`` to the processed folder, and the fixed-MOB cumulative
    default and prepay tables as CSV to ``outputs/tables`` (aggregates only, no loan rows).
    """
    processed_dir = processed_dir or config.PROCESSED_DIR
    tables_dir = tables_dir or config.TABLES_DIR
    mobs = config.FIXED_MOBS if mobs is None else mobs

    loan_table = load_loan_tables(years, processed_dir)

    curves = vintage_curves_long(loan_table)
    curves.to_parquet(processed_dir / "vintage_curves.parquet", index=False)

    tables_dir.mkdir(parents=True, exist_ok=True)
    fixed = {}
    for event, label in [("default", "default"), ("prepaid", "prepay")]:
        fixed[label] = rates_at_fixed_mobs(cumulative_rate(loan_table, event), mobs)
        fixed[label].to_csv(tables_dir / f"fixed_mob_cum_{label}.csv", float_format="%.5f")

    print(f"stage 02: {curves['vintage'].nunique()} vintages, {len(curves):,} vintage-MOB rows")
    print("cumulative default rate at fixed MOBs:")
    print(fixed["default"].map(lambda v: "-" if pd.isna(v) else f"{v:.2%}").to_string())
    return curves, fixed


# ---------------------------------------------------------------- stage 03


def load_traits(years=None):
    """Origination traits stage 03 needs, for ``years``, read from the raw files."""
    years = config.YEARS if years is None else years
    frames = [load_orig(year)[segments.TRAIT_COLUMNS] for year in years]
    return pd.concat(frames, ignore_index=True)


def join_traits(loan_table, orig):
    """Attach origination traits to each loan's outcome, one to one on ``loan_id``.

    Raises ``ValueError`` if the loan table has no ``loan_id``, if either side has duplicate
    IDs, or if any loan has no origination row (a silent left join would turn those into
    "Unknown" bands and quietly change the denominators).
    """
    if "loan_id" not in loan_table.columns:
        raise ValueError("loan table has no loan_id: re-run stage 01 (notebook 01 used to drop it)")
    if orig["loan_id"].duplicated().any():
        raise ValueError("origination data has duplicate loan_id rows")

    joined = loan_table.merge(orig, on="loan_id", how="left", validate="one_to_one", indicator=True)
    unmatched = (joined.pop("_merge") != "both").sum()
    if unmatched:
        raise ValueError(f"{unmatched} loans in the loan table have no origination row")
    joined["year"] = joined["vintage"].str[:4].astype(int)
    return joined


def build_segment_tables(loan_table, orig, segment_types=None):
    """Everything stage 03 produces, from a loan table and origination traits (no file IO).

    Returns
    -------
    dict of pandas.DataFrame
        ``curves`` (year x segment x MOB, with ``small_cohort`` and ``covid_period`` flags),
        ``fixed_mob`` (cumulative default at the fixed MOBs plus loan count, share of the year
        and the small-cohort flag), and ``mix`` (loans and balance by year x segment).
    """
    segment_types = segments.SEGMENT_TYPES if segment_types is None else segment_types
    orig = segments.mask_missing_codes(orig)
    loans = join_traits(loan_table, orig)
    loans = segments.add_segments(loans, segments.top_states(orig))

    curves = pd.concat([segments.segment_curves(loans, s) for s in segment_types], ignore_index=True)
    curves = segments.flag_small_cohorts(curves)
    curves = segments.flag_covid(curves, segments.covid_mob_window(loans))

    mix = pd.concat([segments.segment_mix(loans, s) for s in segment_types], ignore_index=True)
    keys = ["year", "segment_type", "segment_value"]
    fixed = segments.segment_rates_at_fixed_mobs(curves)
    fixed = mix[[*keys, "n_loans", "share_of_year"]].merge(fixed, on=keys, how="left")
    fixed = segments.flag_small_cohorts(fixed)
    return {"curves": curves, "fixed_mob": fixed, "mix": mix}


def run_stage_03(years=None, processed_dir=None, tables_dir=None, orig=None):
    """Build the segment curves from the saved loan tables plus origination traits, save them.

    Writes ``segment_curves.parquet`` to the processed folder, and ``segment_fixed_mob_cum_default.csv``
    and ``segment_mix.csv`` to ``outputs/tables`` (aggregates only, no loan rows).
    ``orig`` is read from the raw files unless given (tests pass a small frame).
    """
    years = config.YEARS if years is None else years
    processed_dir = processed_dir or config.PROCESSED_DIR
    tables_dir = tables_dir or config.TABLES_DIR

    loan_table = load_loan_tables(years, processed_dir)
    orig = load_traits(years) if orig is None else orig
    out = build_segment_tables(loan_table, orig)

    out["curves"].to_parquet(processed_dir / "segment_curves.parquet", index=False)
    tables_dir.mkdir(parents=True, exist_ok=True)
    out["fixed_mob"].to_csv(tables_dir / "segment_fixed_mob_cum_default.csv", index=False, float_format="%.5f")
    out["mix"].to_csv(tables_dir / "segment_mix.csv", index=False, float_format="%.5f")

    fixed = out["fixed_mob"]
    print(f"stage 03: {len(out['curves']):,} year x segment x MOB rows")
    print("cumulative default at MOB 36 by credit score band (* = under the minimum cohort size):")
    view = fixed[fixed["segment_type"] == "credit_score"].copy()
    view["rate"] = [
        "-" if pd.isna(v) else f"{v:.2%}{'*' if small else ''}"
        for v, small in zip(view["mob_36"], view["small_cohort"])
    ]
    print(view.pivot(index="segment_value", columns="year", values="rate").to_string())
    return out
