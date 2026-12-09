"""Stage 01 tests on a tiny hand-made panel (no real Freddie Mac data in the repo)."""

import pandas as pd
import pytest

from freddie.panel import build_panel, default_flagger, vintage_quarter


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
