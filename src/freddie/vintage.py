"""Stage 02: cumulative and marginal default/prepay rates by vintage x MOB, fixed-MOB table.

Credit-risk logic only: every function takes the stage 01 loan table (one row per loan) or a
rate grid built from it, and returns a new frame. No file reading or writing happens here;
that lives in ``freddie.stages``.

The core measure is the cumulative incidence of an event for a vintage (notebook 02, eq. 1.1)::

    F(m) = (1 / N) * sum_i 1[first_event_i == event and event_mob_i <= m]

- ``N`` counts EVERY loan originated in the vintage: defaulted, prepaid, censored and open.
- A loan only counts toward its FIRST event. A loan that prepaid can never default afterwards,
  so prepayment is a competing risk that stays in the denominator, not a reason to drop the loan.
- Each vintage's curve stops at the age by which 99% of its loans have been observed at the
  data cut-off (right truncation; decided 2026-12-10, refined 2026-12-11).

Grid layout used throughout: rows = MOB (0, 1, 2, ...), columns = vintage (``"2007Q1"``, ...).

Every function takes a ``cohort`` argument, ``"vintage"`` by default. Stage 03 passes another
column (origination year + segment band) and gets exactly the same maths one level down.
"""

import numpy as np

from freddie.config import HORIZON_QUANTILE

LOAN_TABLE_COLUMNS = ["vintage", "last_mob", "cutoff_mob", "first_event", "event_mob"]
EVENTS = ["default", "prepaid", "censored"]


def loans_per_vintage(loan_table, cohort="vintage"):
    """Denominator N: number of loans originated in each vintage.

    Counts every loan, whatever happened to it (default, prepaid, censored or still open).
    Keeping prepaid and open loans in N is what makes the rate a share of the ORIGINAL
    cohort ("what % of the loans we wrote in 2007Q1 had defaulted by month 36?").

    Returns
    -------
    pandas.Series
        Loan count indexed by vintage.
    """
    return loan_table.groupby(cohort).size()


def observed_mob_per_vintage(loan_table, cohort="vintage", quantile=HORIZON_QUANTILE):
    """Truncation horizon: the MOB by which (almost) every loan in the vintage has been observed.

    DECISIONS: 2026-12-10 (stage 02 open item 2) moved the horizon from the OLDEST loan's age to
    the YOUNGEST loan's age at the data cut-off (smallest ``cutoff_mob``). Past that age some
    loans in the denominator have not been watched yet and cannot have defaulted, so the tail of
    the curve would be understated. With year cohorts that blind zone is about 12 months wide.

    2026-12-11: the strict minimum let a handful of odd loans drive it. In the 2007 sample about
    30 loans have first payment dates from 2009 to 2012, and one of them cut the whole 620-679
    curve off around MOB 170 instead of ~215. So the horizon is now the 1st percentile of
    ``cutoff_mob`` (``quantile``): the age by which 99% of the cohort has been observed. Beyond
    the true minimum the tail can be understated by at most ~1%, and no single loan can move it.
    For cohorts under 100 loans this is still the minimum.

    ``cutoff_mob`` is the age the loan would be at the last reporting month in the data, even if
    it paid off long before (stage 01, ``add_cutoff_mob``). ``last_mob`` can't be used for this:
    a loan that prepaid early stops appearing, which says nothing about how far the data runs.

    Returns
    -------
    pandas.Series
        Horizon MOB indexed by vintage.
    """
    return loan_table.groupby(cohort)["cutoff_mob"].quantile(quantile, interpolation="lower").astype(int)


def event_counts_by_mob(loan_table, event, max_mob=None, cohort="vintage"):
    """Numerator: how many loans had ``event`` as their first event, in each vintage x MOB.

    Parameters
    ----------
    loan_table : pandas.DataFrame
        Stage 01 loan table with ``vintage``, ``first_event`` and ``event_mob``.
    event : {"default", "prepaid", "censored"}
        Which first event to count.
    max_mob : int, optional
        Last MOB row of the grid. Defaults to the largest ``last_mob`` in the table
        (the notebook hardcoded 242; deriving it means a later data cut-off just works).

    Returns
    -------
    pandas.DataFrame
        Grid of counts, MOB 0..max_mob as rows, every vintage (cohort) as columns,
        zero where nothing happened.
    """
    if max_mob is None:
        max_mob = int(loan_table["last_mob"].max())
    vintages = sorted(loan_table[cohort].unique())

    hits = loan_table[loan_table["first_event"] == event]
    counts = (
        hits.groupby([cohort, hits["event_mob"].astype(int)])  # event_mob is float (NaN for open)
        .size()
        .unstack(level=cohort, fill_value=0)
    )
    return counts.reindex(index=range(0, max_mob + 1), columns=vintages, fill_value=0)


def truncate_to_observed(grid, horizon):
    """Blank out (NaN) every MOB beyond each vintage's observed horizon.

    Without this a young vintage would show a flat line after its last observed month,
    which reads as "no more defaults" when the truth is "not observed yet".

    Parameters
    ----------
    grid : pandas.DataFrame
        MOB x vintage grid.
    horizon : pandas.Series
        Max observed MOB per vintage, from ``observed_mob_per_vintage``.
    """
    mob = grid.index.to_numpy()[:, None]                         # column vector, one row per MOB
    max_mob = horizon.reindex(grid.columns).to_numpy()[None, :]  # row vector, one per vintage
    return grid.where(mob <= max_mob, other=np.nan)


def cumulative_rate(loan_table, event="default", cohort="vintage"):
    """Cumulative incidence F(m) of ``event`` by vintage and MOB (notebook 02, eq. 1.1).

    Steps (as worked out in notebook 02, "count, fill, accumulate, divide"):

    1. Denominator: loans per vintage, ALL loans.
    2. Horizon per vintage: youngest loan's age at the data cut-off (``cutoff_mob``).
    3. Numerator: loans whose ``first_event == event``, counted by vintage and ``event_mob``.
    4. Unstack vintages to columns (fill 0), reindex MOB 0..max (fill 0).
    5. Mask MOBs beyond each vintage's horizon.
    6. Cumulative sum down the MOBs, then divide each column by its denominator.

    Use ``event="prepaid"`` for the cumulative prepayment curve.

    Returns
    -------
    pandas.DataFrame
        MOB x vintage grid of rates between 0 and 1, NaN beyond the observed horizon.
    """
    n_loans = loans_per_vintage(loan_table, cohort)
    horizon = observed_mob_per_vintage(loan_table, cohort)
    counts = event_counts_by_mob(loan_table, event, cohort=cohort)
    counts = truncate_to_observed(counts, horizon)
    return counts.cumsum().div(n_loans, axis=1)


def marginal_rate(cum_rate):
    """Unconditional marginal rate: share of the ORIGINAL vintage with the event in month m.

    DECISION (2026-12-10, stage 02 open item 1): this is the dashboard's baseline marginal rate,
    with ``hazard_rate`` saved alongside it.

    Defined as F(m) - F(m-1), so the monthly values add back up to the cumulative curve and the
    peak shows the MOB when the book's defaults arrive. Answers "how much of what we lent
    defaulted in this month?". It falls late in life partly because the book has prepaid away,
    even if each remaining borrower is just as risky; ``hazard_rate`` separates that out.
    """
    marginal = cum_rate.diff()
    marginal.iloc[0] = cum_rate.iloc[0]  # first MOB: nothing before it to subtract
    return marginal


def loans_at_risk(loan_table, max_mob=None, cohort="vintage"):
    """Hazard denominator: loans still at risk at the START of each month, by vintage x MOB.

    A loan is at risk in month m if nothing has happened to it before m and we are still
    watching it at m:

    - loans with an event (default, prepaid, censored) are at risk up to and INCLUDING their
      event month (``event_mob >= m``): they can still default in the month they leave;
    - open loans are at risk while observed (``last_mob >= m``).

    Prepaid and censored loans drop out after they leave. That is the difference from the
    unconditional rate, whose denominator never shrinks.

    Returns
    -------
    pandas.DataFrame
        MOB x vintage grid of counts.
    """
    if max_mob is None:
        max_mob = int(loan_table["last_mob"].max())
    vintages = sorted(loan_table[cohort].unique())

    # Last month each loan is at risk: its event month, or its last observed month if open.
    exit_mob = loan_table["event_mob"].fillna(loan_table["last_mob"]).astype(int)
    exits = (
        loan_table.assign(exit_mob=exit_mob)
        .groupby([cohort, "exit_mob"])
        .size()
        .unstack(level=cohort, fill_value=0)
        .reindex(index=range(0, max_mob + 1), columns=vintages, fill_value=0)
    )
    # At risk at m = loans whose exit month is m or later: a reverse running total of exits.
    return exits[::-1].cumsum()[::-1]


def hazard_rate(loan_table, event="default", cohort="vintage"):
    """Hazard rate h(m): events in month m / loans still at risk at the start of month m.

    DECISION (2026-12-10, stage 02 open item 1): saved alongside the unconditional marginal rate.

    Example: 1,000 loans, 350 still alive at the start of MOB 40, 7 default in MOB 40.
    Unconditional marginal = 7 / 1,000 = 0.7%. Hazard = 7 / 350 = 2.0%.

    Answers "how risky is a borrower who has made it to this age?". This is what a PD model
    estimates, and chaining hazards gives lifetime PD (the parked IFRS 9 work):
    survival S(m) = product of (1 - h_all(k)) for k <= m. With few loans left at risk the hazard
    gets noisy, so read it together with the at-risk count.

    Returns
    -------
    pandas.DataFrame
        MOB x vintage grid, NaN beyond the horizon or where no loans are at risk.
    """
    horizon = observed_mob_per_vintage(loan_table, cohort)
    counts = event_counts_by_mob(loan_table, event, cohort=cohort)
    at_risk = loans_at_risk(loan_table, max_mob=counts.index.max(), cohort=cohort)
    hazard = counts.div(at_risk.where(at_risk > 0))
    return truncate_to_observed(hazard, horizon)


def rates_at_fixed_mobs(cum_rate, mobs=(12, 24, 36, 60)):
    """Read the cumulative curve at fixed MOBs, one row per vintage.

    Comparing at fixed ages is the fair way to compare old and young vintages under right
    truncation. A vintage not yet observed to a given MOB gets NaN, never a guess.

    Returns
    -------
    pandas.DataFrame
        Index vintage, one column per MOB named ``mob_12``, ``mob_24``, ...
    """
    table = cum_rate.reindex(list(mobs)).T
    table.columns = [f"mob_{m}" for m in mobs]
    table.index.name = "vintage"
    return table
