"""Stage 02 tests. Each test is one rule of the vintage curve, shown on a handful of made-up loans.

The toy book used by most tests (``loan_table`` fixture):

    vintage  loan  what happened                         first_event  event_mob  last_mob
    2007Q1   A     90+ DPD at MOB 3, observed to MOB 5   default      3          5
    2007Q1   B     paid off in full at MOB 2             prepaid      2          2
    2007Q1   C     never late, still running             open         -          6
    2007Q1   D     90+ DPD at MOB 5                      default      5          5
    2016Q1   E     never late, still running             open         -          3
    2016Q1   F     90+ DPD at MOB 2                      default      2          3

2007Q1 is observed to MOB 6 (loan C), 2016Q1 only to MOB 3 (a young vintage).
"""

import numpy as np
import pandas as pd
import pytest

from freddie.panel import build_panel
from freddie.stages import run_stage_02, validate_loan_table, vintage_curves_long
from freddie.vintage import (
    cumulative_rate,
    event_counts_by_mob,
    loans_per_vintage,
    marginal_rate,
    observed_mob_per_vintage,
    rates_at_fixed_mobs,
)


@pytest.fixture
def loan_table():
    rows = [
        ("A", "2007Q1", "default", 3, 5),
        ("B", "2007Q1", "prepaid", 2, 2),
        ("C", "2007Q1", "open", np.nan, 6),
        ("D", "2007Q1", "default", 5, 5),
        ("E", "2016Q1", "open", np.nan, 3),
        ("F", "2016Q1", "default", 2, 3),
    ]
    return pd.DataFrame(rows, columns=["loan_id", "vintage", "first_event", "event_mob", "last_mob"])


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


def test_young_vintage_stops_at_its_observed_age(loan_table):
    assert observed_mob_per_vintage(loan_table).to_dict() == {"2007Q1": 6, "2016Q1": 3}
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

    cum = cumulative_rate(loans, "default")["2007Q1"]
    assert cum.loc[1] == 0 and cum.loc[2] == pytest.approx(0.5) and cum.loc[3] == pytest.approx(0.5)
