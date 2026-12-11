"""Stage 02 tests. Each test is one rule of the vintage curve, shown on a handful of made-up loans.

The toy book used by most tests (``loan_table`` fixture):

    vintage  loan  what happened                         first_event  event_mob  last_mob  cutoff_mob
    2007Q1   A     90+ DPD at MOB 3, observed to MOB 5   default      3          5         7
    2007Q1   B     paid off in full at MOB 2             prepaid      2          2         7
    2007Q1   C     never late, still running             open         -          6         6
    2007Q1   D     90+ DPD at MOB 5                      default      5          5         6
    2016Q1   E     never late, still running             open         -          3         3
    2016Q1   F     90+ DPD at MOB 2, observed to MOB 4   default      2          4         4

``cutoff_mob`` is the age the loan would be at the data cut-off. Loans A and B started paying a
month before C and D, so they would be 7 months old at the cut-off, C and D 6.
2007Q1 is fully observed to MOB 6 (its youngest loans, C and D), 2016Q1 only to MOB 3 (loan E):
a young vintage. Under the old rule (oldest loan) 2016Q1 would have run to MOB 4.
"""

import numpy as np
import pandas as pd
import pytest

from freddie.panel import build_panel
from freddie.stages import run_stage_02, validate_loan_table, vintage_curves_long
from freddie.vintage import (
    cumulative_rate,
    event_counts_by_mob,
    hazard_rate,
    loans_at_risk,
    loans_per_vintage,
    marginal_rate,
    observed_mob_per_vintage,
    rates_at_fixed_mobs,
)


@pytest.fixture
def loan_table():
    rows = [
        ("A", "2007Q1", "default", 3, 5, 7),
        ("B", "2007Q1", "prepaid", 2, 2, 7),
        ("C", "2007Q1", "open", np.nan, 6, 6),
        ("D", "2007Q1", "default", 5, 5, 6),
        ("E", "2016Q1", "open", np.nan, 3, 3),
        ("F", "2016Q1", "default", 2, 4, 4),
    ]
    cols = ["loan_id", "vintage", "first_event", "event_mob", "last_mob", "cutoff_mob"]
    return pd.DataFrame(rows, columns=cols)


# --- the denominator -------------------------------------------------------------------------


def test_denominator_counts_every_loan_originated(loan_table):
    # Prepaid (B) and still-open (C) loans are part of the cohort we lent to, so they count.
    assert loans_per_vintage(loan_table).to_dict() == {"2007Q1": 4, "2016Q1": 2}


# --- the numerator ---------------------------------------------------------------------------


def test_defaults_counted_in_the_month_they_first_happen(loan_table):
    counts = event_counts_by_mob(loan_table, "default")
    assert counts.loc[3, "2007Q1"] == 1  # loan A
    assert counts.loc[5, "2007Q1"] == 1  # loan D
    assert counts.loc[2, "2016Q1"] == 1  # loan F
    assert counts.to_numpy().sum() == 3


def test_prepaid_loan_is_a_competing_risk_not_a_default(loan_table):
    # B left by paying off at MOB 2; it can never default afterwards, but it stays in N.
    cum = cumulative_rate(loan_table, "default")
    assert cum.loc[2, "2007Q1"] == 0
    assert cumulative_rate(loan_table, "prepaid").loc[2, "2007Q1"] == pytest.approx(1 / 4)


# --- the cumulative curve --------------------------------------------------------------------


def test_cumulative_default_curve_for_2007q1(loan_table):
    cum = cumulative_rate(loan_table, "default")["2007Q1"]
    # MOB:                        0    1    2    3     4     5    6
    assert cum.tolist() == pytest.approx([0, 0, 0, 0.25, 0.25, 0.5, 0.5])


def test_curve_never_goes_down(loan_table):
    # Default is absorbing and we only count first events, so the curve can only rise or stay flat.
    cum = cumulative_rate(loan_table, "default")
    assert (cum.diff().fillna(0) >= 0).all().all()


def test_competing_risks_never_add_to_more_than_100pct(loan_table):
    total = sum(cumulative_rate(loan_table, e) for e in ["default", "prepaid", "censored"])
    assert (total.fillna(0) <= 1).all().all()


# --- right truncation ------------------------------------------------------------------------


def test_horizon_is_the_youngest_loans_age_at_the_cutoff(loan_table):
    # 2016Q1: F has been watched to MOB 4 but E only exists to MOB 3. At MOB 4, E is in the
    # denominator but could not have defaulted yet, so MOB 4 would be understated: stop at 3.
    assert observed_mob_per_vintage(loan_table).to_dict() == {"2007Q1": 6, "2016Q1": 3}
    assert loan_table.groupby("vintage")["last_mob"].max().to_dict()["2016Q1"] == 4  # the old rule


def test_young_vintage_stops_at_its_observed_age(loan_table):
    cum = cumulative_rate(loan_table, "default")["2016Q1"]
    assert cum.loc[3] == pytest.approx(0.5)
    # Not observed yet is NaN, NOT a flat 50%: we don't know what happens to E after MOB 3.
    assert cum.loc[4:].isna().all()


def test_fixed_mob_table_leaves_unobserved_ages_blank(loan_table):
    table = rates_at_fixed_mobs(cumulative_rate(loan_table, "default"), mobs=[3, 6])
    assert table.loc["2007Q1", "mob_3"] == pytest.approx(0.25)
    assert table.loc["2007Q1", "mob_6"] == pytest.approx(0.5)
    assert table.loc["2016Q1", "mob_3"] == pytest.approx(0.5)
    assert np.isnan(table.loc["2016Q1", "mob_6"])


# --- marginal rate ---------------------------------------------------------------------------


def test_marginal_rates_add_back_up_to_the_cumulative_curve(loan_table):
    cum = cumulative_rate(loan_table, "default")
    marg = marginal_rate(cum)
    assert marg.loc[3, "2007Q1"] == pytest.approx(0.25)  # A defaults: 1 of 4 loans
    assert marg.loc[4, "2007Q1"] == 0
    pd.testing.assert_frame_equal(marg.cumsum().where(cum.notna()), cum)


# --- hazard rate -----------------------------------------------------------------------------


def test_at_risk_shrinks_as_loans_leave(loan_table):
    at_risk = loans_at_risk(loan_table)["2007Q1"]
    # MOB:                 0  1  2  3  4  5  6
    assert at_risk.loc[0:6].tolist() == [4, 4, 4, 3, 2, 2, 1]
    # B (prepaid) is still at risk in MOB 2, its exit month, then gone. A leaves after MOB 3.


def test_hazard_divides_by_loans_still_at_risk(loan_table):
    hazard = hazard_rate(loan_table)["2007Q1"]
    unconditional = marginal_rate(cumulative_rate(loan_table))["2007Q1"]
    # MOB 5: D defaults. 2 loans (C, D) still at risk -> hazard 1/2; of the original 4 -> 1/4.
    assert hazard.loc[5] == pytest.approx(1 / 2)
    assert unconditional.loc[5] == pytest.approx(1 / 4)
    assert hazard.loc[3] == pytest.approx(1 / 3)  # A defaults; B already prepaid, 3 left
    assert hazard.loc[7:].isna().all()  # beyond the horizon


def test_hazard_worked_example_from_the_walkthrough():
    # 1,000 loans: 600 prepay and 50 default before MOB 40, so 350 are alive at its start.
    # 7 of them default in MOB 40; the other 343 are still open.
    rows = (
        [("2007Q1", "prepaid", 10)] * 600
        + [("2007Q1", "default", 20)] * 50
        + [("2007Q1", "default", 40)] * 7
        + [("2007Q1", "open", np.nan)] * 343
    )
    table = pd.DataFrame(rows, columns=["vintage", "first_event", "event_mob"])
    table = table.assign(last_mob=table["event_mob"].fillna(50), cutoff_mob=50)
    assert hazard_rate(table).loc[40, "2007Q1"] == pytest.approx(7 / 350)  # 2.0%
    assert marginal_rate(cumulative_rate(table)).loc[40, "2007Q1"] == pytest.approx(7 / 1000)


# --- plumbing --------------------------------------------------------------------------------


def test_long_table_has_one_row_per_observed_vintage_mob(loan_table):
    long = vintage_curves_long(loan_table)
    assert len(long) == 7 + 4  # 2007Q1: MOB 0-6, 2016Q1: MOB 0-3
    row = long[(long["vintage"] == "2016Q1") & (long["mob"] == 2)].iloc[0]
    assert row["n_loans"] == 2 and row["year"] == 2016
    assert row["cum_default_rate"] == pytest.approx(0.5)


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda t: t.drop(columns="last_mob"), "missing columns"),
        (lambda t: t.replace({"first_event": {"prepaid": "paid"}}), "unknown first_event"),
        (lambda t: t.assign(event_mob=t["event_mob"].fillna(4)), "open loans have an event_mob"),
        (lambda t: t.assign(event_mob=t["event_mob"].replace(3, 9)), "after the loan's last"),
        (lambda t: t.assign(loan_id="A"), "duplicate loan_id"),
        (lambda t: t.drop(columns="cutoff_mob"), "re-run stage 01"),
        (lambda t: t.assign(cutoff_mob=2), "past the data cut-off"),
    ],
)
def test_validation_rejects_broken_loan_tables(loan_table, change, message):
    validate_loan_table(loan_table)  # the good one passes
    with pytest.raises(ValueError, match=message):
        validate_loan_table(change(loan_table))


def test_run_stage_02_writes_curves_and_tables(loan_table, tmp_path):
    processed, tables = tmp_path / "processed", tmp_path / "tables"
    processed.mkdir()
    loan_table.to_parquet(processed / "loan_table_2007.parquet", index=False)

    curves, fixed = run_stage_02([2007], processed_dir=processed, tables_dir=tables, mobs=[3])

    assert (processed / "vintage_curves.parquet").is_file()
    assert (tables / "fixed_mob_cum_default.csv").is_file()
    assert fixed["default"].loc["2016Q1", "mob_3"] == pytest.approx(0.5)


def test_stage_01_output_feeds_stage_02():
    # Two loans through build_panel: one goes 90+ DPD at MOB 2, one prepays at MOB 3.
    orig = pd.DataFrame({"loan_id": ["F07Q10000001", "F07Q10000002"], "first_payment_date": ["200703"] * 2})
    perf = pd.DataFrame(
        [
            ("F07Q10000001", "200703", "02", None),
            ("F07Q10000001", "200704", "03", None),
            ("F07Q10000001", "200705", "00", None),
            ("F07Q10000002", "200703", "00", None),
            ("F07Q10000002", "200704", "00", None),
            ("F07Q10000002", "200705", "00", "01"),
        ],
        columns=["loan_id", "period", "current_dlq_status", "zero_balance_code"],
    )
    _, loans = build_panel(perf, orig)
    loans = loans.reset_index()
    validate_loan_table(loans)
    assert loans["cutoff_mob"].tolist() == [3, 3]  # data ends 200705 = MOB 3 for both loans

    cum = cumulative_rate(loans, "default")["2007Q1"]
    assert cum.loc[1] == 0 and cum.loc[2] == pytest.approx(0.5) and cum.loc[3] == pytest.approx(0.5)


def test_one_late_starting_loan_does_not_cut_the_curve_short():
    # 200 loans watched to MOB 100, plus one odd loan whose first payment came years later,
    # so it would only be 40 at the cut-off. Strict minimum: curve stops at 40. 1st percentile: 100.
    rows = [("2007Q1", "open", np.nan, 100, 100)] * 200 + [("2007Q1", "open", np.nan, 40, 40)]
    table = pd.DataFrame(rows, columns=["vintage", "first_event", "event_mob", "last_mob", "cutoff_mob"])
    assert observed_mob_per_vintage(table).loc["2007Q1"] == 100
    assert observed_mob_per_vintage(table, quantile=0).loc["2007Q1"] == 40  # the old strict rule
