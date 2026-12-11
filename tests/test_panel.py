"""Stage 01 tests on a tiny hand-made panel (no real Freddie Mac data in the repo)."""

import pandas as pd
import pytest

from freddie.panel import build_panel, default_flagger, loss_code_exits_without_90dpd, vintage_quarter


@pytest.fixture
def orig():
    return pd.DataFrame(
        {
            "loan_id": ["F07Q10000001", "F07Q10000002", "F07Q20000003", "F07Q30000004"],
            "first_payment_date": ["200703", "200703", "200706", "200709"],
        }
    )


@pytest.fixture
def perf():
    rows = [
        # loan 1: 90+ DPD in month 3, then cures -> still a default (absorbing)
        ("F07Q10000001", "200703", "00", None),
        ("F07Q10000001", "200704", "01", None),
        ("F07Q10000001", "200705", "03", None),
        ("F07Q10000001", "200706", "00", None),
        # loan 2: prepaid (ZBC 01) in month 2
        ("F07Q10000002", "200703", "00", None),
        ("F07Q10000002", "200704", "00", "01"),
        # loan 3: still open, never delinquent
        ("F07Q20000003", "200706", "00", None),
        ("F07Q20000003", "200707", "00", None),
        # loan 4: REO acquisition (RA) in month 2
        ("F07Q30000004", "200709", "00", None),
        ("F07Q30000004", "200710", "RA", None),
    ]
    return pd.DataFrame(rows, columns=["loan_id", "period", "current_dlq_status", "zero_balance_code"])


def test_vintage_quarter():
    df = vintage_quarter(pd.DataFrame({"loan_id": ["F06Q10000059", "F16Q4ABC"]}))
    assert df["vintage"].tolist() == ["2006Q1", "2016Q4"]


def test_default_flagger_thresholds():
    df = pd.DataFrame(
        {
            "current_dlq_status": ["00", "02", "03", "12", "RA", "00"],
            "zero_balance_code": [None, None, None, None, None, "03"],
        }
    )
    assert default_flagger(df)["default_flag"].tolist() == [0, 0, 1, 1, 1, 1]


def test_build_panel_first_events(perf, orig):
    panel, loans = build_panel(perf, orig)

    assert panel.groupby("loan_id")["mob"].min().eq(1).all()

    # absorbing: loan 1 stays defaulted after curing
    l1 = panel[panel["loan_id"] == "F07Q10000001"]
    assert l1["default_flag_absorbing"].tolist() == [0, 0, 1, 1]

    assert loans.loc["F07Q10000001", "first_event"] == "default"
    assert loans.loc["F07Q10000001", "event_mob"] == 3
    assert loans.loc["F07Q10000002", "first_event"] == "prepaid"
    assert loans.loc["F07Q10000002", "event_mob"] == 2
    assert loans.loc["F07Q20000003", "first_event"] == "open"
    assert loans.loc["F07Q30000004", "first_event"] == "default"
    assert loans.loc["F07Q30000004", "vintage"] == "2007Q3"


def test_cutoff_mob_is_age_at_the_end_of_the_data_even_after_payoff(perf, orig):
    # The data ends 200710. Loan 2 paid off at MOB 2 (200704) but would be 8 months old at the
    # cut-off; loan 3 (first payment 200706) stops appearing at 200707 but would be 5.
    _, loans = build_panel(perf, orig)
    assert loans["cutoff_mob"].to_dict() == {
        "F07Q10000001": 8,
        "F07Q10000002": 8,
        "F07Q20000003": 5,
        "F07Q30000004": 2,
    }
    assert (loans["cutoff_mob"] >= loans["last_mob"]).all()


def test_loss_code_check_counts_exits_that_were_never_90dpd():
    rows = [
        # loan 1: 90+ first, then sold (code 15): already a default before the sale
        ("L1", "200701", "03", None),
        ("L1", "200702", "04", "15"),
        # loan 2: only 60 days late, then sold (code 15): the code alone makes it a default
        ("L2", "200701", "02", None),
        ("L2", "200702", "02", "15"),
        # loan 3: short sale (code 03) without ever being 90+
        ("L3", "200701", "00", "03"),
        # loan 4: prepaid, not a loss code
        ("L4", "200701", "00", "01"),
    ]
    df = pd.DataFrame(rows, columns=["loan_id", "period", "current_dlq_status", "zero_balance_code"])
    check = loss_code_exits_without_90dpd(df)
    assert check.loc["15"].tolist() == [2, 1]
    assert check.loc["03"].tolist() == [1, 1]
    assert check.loc["09"].tolist() == [0, 0]


def test_mob_never_negative_for_loans_paid_off_before_their_first_payment():
    # Real case from 2010: first payment due 201010, paid off (code 01) in 201008 -> MOB -1.
    orig = pd.DataFrame({"loan_id": ["F10Q30018307"], "first_payment_date": ["201010"]})
    perf = pd.DataFrame(
        [("F10Q30018307", "201008", "00", "01")],
        columns=["loan_id", "period", "current_dlq_status", "zero_balance_code"],
    )
    _, loans = build_panel(perf, orig)
    assert loans.loc["F10Q30018307", "first_event"] == "prepaid"
    assert loans.loc["F10Q30018307", "event_mob"] == 0
