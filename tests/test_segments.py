"""Stage 03 tests. Each test is one rule of the segment analysis, on a handful of made-up loans.

The toy book (``loan_table`` + ``orig`` fixtures) is the worked example from the walkthrough:
eight 2007Q1 loans, data observed to MOB 48 for all of them.

    loan  FICO  LTV  CLTV  DTI  outcome
    A     760   80   100   36   default at MOB 30   (80/20 piggyback: LTV 80, CLTV 100)
    B     780   75   75    30   prepaid at 15
    C     745   95   95    45   default at 40
    D     800   60   60    999  still open          (DTI not available)
    E     600   80   80    43   default at 18
    F     610   95   95    50   default at 25
    G     590   70   70    20   prepaid at 20
    H     615   90   90    40   still open

At MOB 36: 740+ band 1 default of 4 = 25%, under 620 band 2 of 4 = 50%, all loans 3 of 8 = 37.5%.
"""

import numpy as np
import pandas as pd
import pytest

from freddie import config, segments
from freddie.stages import build_segment_tables, join_traits, run_stage_03


@pytest.fixture
def loan_table():
    rows = [
        ("A", "default", 30),
        ("B", "prepaid", 15),
        ("C", "default", 40),
        ("D", "open", np.nan),
        ("E", "default", 18),
        ("F", "default", 25),
        ("G", "prepaid", 20),
        ("H", "open", np.nan),
    ]
    t = pd.DataFrame(rows, columns=["loan_id", "first_event", "event_mob"])
    return t.assign(vintage="2007Q1", last_mob=t["event_mob"].fillna(48), cutoff_mob=48)


@pytest.fixture
def orig():
    return pd.DataFrame(
        {
            "loan_id": list("ABCDEFGH"),
            "first_payment_date": "200703",
            "orig_upb": [100, 100, 100, 100, 100, 100, 100, 100],
            "credit_score": pd.array([760, 780, 745, 800, 600, 610, 590, 615], dtype="Int64"),
            "orig_ltv": pd.array([80, 75, 95, 60, 80, 95, 70, 90], dtype="Int64"),
            "orig_cltv": pd.array([100, 75, 95, 60, 80, 95, 70, 90], dtype="Int64"),
            "orig_dti": pd.array([36, 30, 45, 999, 43, 50, 20, 40], dtype="Int64"),
            "loan_purpose": ["P", "P", "C", "N", "P", "C", "P", "R"],
            "occupancy_status": ["P", "P", "I", "P", "P", "S", "P", "9"],
            "first_time_homebuyer": ["Y", "N", "N", "9", "Y", "N", "N", "N"],
            "channel": ["R", "B", "B", "C", "R", "B", "T", "9"],
            "property_state": ["CA", "CA", "FL", "TX", "CA", "FL", "NY", "OH"],
        }
    )


@pytest.fixture
def tables(loan_table, orig):
    return build_segment_tables(loan_table, orig)


def at(curves, segment_type, value, mob, column="cum_default_rate"):
    row = curves[
        (curves["segment_type"] == segment_type) & (curves["segment_value"] == value) & (curves["mob"] == mob)
    ]
    assert len(row) == 1
    return row[column].iloc[0]


# --- banding ---------------------------------------------------------------------------------


def test_ltv_bands_include_their_top_edge():
    ltv = pd.Series([60, 61, 80, 81, 90, 91])
    assert segments.band_numeric(ltv, config.LTV_BANDS).tolist() == [
        "<=60", "60-80", "60-80", "80-90", "80-90", ">90",
    ]


def test_score_bands_match_the_plan():
    score = pd.Series([300, 619, 620, 679, 680, 739, 740, 850])
    assert segments.band_numeric(score, config.SCORE_BANDS).tolist() == [
        "<620", "<620", "620-679", "620-679", "680-739", "680-739", "740+", "740+",
    ]


def test_missing_code_9999_is_unknown_not_a_great_borrower():
    orig = pd.DataFrame({"credit_score": pd.array([9999, 760, None], dtype="Int64")})
    # Without masking, 9999 is just a big number and lands in the best band.
    assert segments.band_numeric(orig["credit_score"], config.SCORE_BANDS)[0] == "740+"
    masked = segments.mask_missing_codes(orig)
    assert segments.band_numeric(masked["credit_score"], config.SCORE_BANDS).tolist() == [
        "Unknown", "740+", "Unknown",
    ]


def test_dti_999_is_unknown(tables):
    mix = tables["mix"]
    dti = mix[mix["segment_type"] == "dti"].set_index("segment_value")["n_loans"]
    assert dti.to_dict() == {"36-43": 2, "<=36": 3, ">43": 2, "Unknown": 1}  # D is the Unknown


def test_categories_get_readable_labels_and_9_is_unknown():
    codes = pd.Series(["P", "I", "S", "9", None], dtype="category")
    assert segments.label_category(codes, config.CATEGORY_LABELS["occupancy_status"]).tolist() == [
        "Owner occupied", "Investor", "Second home", "Unknown", "Unknown",
    ]


def test_top_states_kept_and_the_rest_are_other(loan_table, orig):
    loans = join_traits(loan_table, segments.mask_missing_codes(orig))
    states = segments.top_states(orig, n=2)
    assert states == ["CA", "FL"]
    seg = segments.add_segments(loans, states).set_index("loan_id")["seg_state"]
    assert seg[["A", "C", "D", "G"]].tolist() == ["CA", "FL", "Other", "Other"]


def test_cltv_catches_the_piggyback_second_loan(loan_table, orig):
    loans = segments.add_segments(join_traits(loan_table, orig), ["CA"]).set_index("loan_id")
    # Loan A: first mortgage at 80% LTV looks fine; with the second loan it is 100% CLTV.
    assert loans.loc["A", "seg_ltv"] == "60-80"
    assert loans.loc["A", "seg_cltv"] == ">90"


def test_two_way_cut_combines_both_bands(loan_table, orig):
    loans = segments.add_segments(join_traits(loan_table, orig), ["CA"]).set_index("loan_id")
    assert loans.loc["F", "seg_score_x_ltv"] == "<620 | >90"


# --- the curves: the worked example ----------------------------------------------------------


def test_worked_example_rates_at_mob_36(tables):
    curves = tables["curves"]
    assert at(curves, "credit_score", "740+", 36) == pytest.approx(0.25)
    assert at(curves, "credit_score", "<620", 36) == pytest.approx(0.50)
    assert at(curves, "all", "All loans", 36) == pytest.approx(0.375)


def test_year_rate_is_the_mix_weighted_average_of_segment_rates(tables):
    # 37.5% = (4/8 x 25%) + (4/8 x 50%): the mix identity behind "who vs when".
    curves, mix = tables["curves"], tables["mix"]
    score = mix[mix["segment_type"] == "credit_score"].set_index("segment_value")["share_of_year"]
    weighted = sum(share * at(curves, "credit_score", band, 36) for band, share in score.items())
    assert weighted == pytest.approx(at(curves, "all", "All loans", 36))


def test_prepaid_loans_stay_in_the_segment_denominator(tables):
    # 740+ has B (prepaid at 15). At MOB 30 A defaults: 1 of 4, not 1 of 3.
    assert at(tables["curves"], "credit_score", "740+", 30) == pytest.approx(0.25)
    assert at(tables["curves"], "credit_score", "740+", 30, "n_loans") == 4


def test_hazard_by_segment(tables):
    # 740+ at MOB 40: C defaults. B prepaid, A defaulted, so C and D are at risk: 1 / 2.
    assert at(tables["curves"], "credit_score", "740+", 40, "default_hazard_rate") == pytest.approx(0.5)
    assert at(tables["curves"], "credit_score", "740+", 40, "marginal_default_rate") == pytest.approx(0.25)


def test_curves_stop_at_the_horizon(tables):
    assert tables["curves"]["mob"].max() == 48


# --- flags -----------------------------------------------------------------------------------


def test_small_cohorts_are_flagged_not_dropped(tables):
    curves = tables["curves"]
    assert curves["small_cohort"].all()  # 8 toy loans, far below 300
    flagged = segments.flag_small_cohorts(curves, min_size=4)
    assert not flagged.loc[flagged["segment_value"] == "740+", "small_cohort"].any()  # 4 loans
    assert flagged.loc[flagged["segment_value"] == "Investor", "small_cohort"].all()  # 1 loan


def test_covid_window_in_mob_terms():
    # 2016 loans first pay between Feb 2016 and Feb 2017. The earliest is MOB 50 in Mar 2020;
    # the latest is MOB 59 in Dec 2021. 2007 loans are MOB 157+ by then.
    loans = pd.DataFrame({"year": [2016, 2016], "first_payment_date": ["201602", "201702"]})
    window = segments.covid_mob_window(loans)
    assert window.loc[2016].tolist() == [50, 59]
    curves = pd.DataFrame({"year": 2016, "mob": [49, 50, 59, 60]})
    assert segments.flag_covid(curves, window)["covid_period"].tolist() == [False, True, True, False]


# --- plumbing --------------------------------------------------------------------------------


def test_fixed_mob_table_has_counts_shares_and_rates(tables):
    fixed = tables["fixed_mob"].set_index(["segment_type", "segment_value"])
    row = fixed.loc[("credit_score", "<620")]
    assert row["n_loans"] == 4 and row["share_of_year"] == pytest.approx(0.5)
    assert row["mob_36"] == pytest.approx(0.5)
    assert np.isnan(row["mob_60"])  # not observed that far


def test_join_refuses_a_loan_table_without_loan_id(loan_table, orig):
    with pytest.raises(ValueError, match="no loan_id"):
        join_traits(loan_table.drop(columns="loan_id"), orig)


def test_join_refuses_loans_with_no_origination_row(loan_table, orig):
    with pytest.raises(ValueError, match="1 loans .* no origination row"):
        join_traits(loan_table, orig[orig["loan_id"] != "H"])


def test_run_stage_03_writes_curves_and_tables(loan_table, orig, tmp_path):
    processed, out = tmp_path / "processed", tmp_path / "tables"
    processed.mkdir()
    loan_table.to_parquet(processed / "loan_table_2007.parquet", index=False)

    run_stage_03([2007], processed_dir=processed, tables_dir=out, orig=orig)

    curves = pd.read_parquet(processed / "segment_curves.parquet")
    assert set(curves["segment_type"]) == set(segments.SEGMENT_TYPES)
    assert (out / "segment_fixed_mob_cum_default.csv").is_file()
    assert (out / "segment_mix.csv").is_file()
