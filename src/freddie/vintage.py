"""Stage 02: cumulative and marginal default/prepay rates by vintage x MOB, fixed-MOB table.

Credit-risk logic only: every function takes the stage 01 loan table (one row per loan) or a
rate grid built from it, and returns a new frame. No file reading or writing happens here;
that lives in ``freddie.stages``.

The core measure is the cumulative incidence of an event for a vintage (notebook 02, eq. 1.1)::

    F(m) = (1 / N) * sum_i 1[first_event_i == event and event_mob_i <= m]

- ``N`` counts EVERY loan originated in the vintage: defaulted, prepaid, censored and open.
- A loan only counts toward its FIRST event. A loan that prepaid can never default afterwards,
  so prepayment is a competing risk that stays in the denominator, not a reason to drop the loan.
- Each vintage's curve stops at the last MOB the vintage has been observed for (right truncation).

Grid layout used throughout: rows = MOB (0, 1, 2, ...), columns = vintage (``"2007Q1"``, ...).
"""

import numpy as np

LOAN_TABLE_COLUMNS = ["vintage", "last_mob", "first_event", "event_mob"]
EVENTS = ["default", "prepaid", "censored"]


def loans_per_vintage(loan_table):
    """Denominator N: number of loans originated in each vintage.

    Counts every loan, whatever happened to it (default, prepaid, censored or still open).
    Keeping prepaid and open loans in N is what makes the rate a share of the ORIGINAL
    cohort ("what % of the loans we wrote in 2007Q1 had defaulted by month 36?").

    Returns
    -------
    pandas.Series
        Loan count indexed by vintage.
    """
    return loan_table.groupby("vintage").size()


def observed_mob_per_vintage(loan_table):
    """Truncation horizon: the last MOB each vintage has been observed for.

    Taken as the highest ``last_mob`` of any loan in the vintage, i.e. the age of the
    longest-surviving loan at the data cut-off. Young vintages (2016) have short horizons,
    which is why vintages must be compared at fixed MOBs, not at their end points.

    Returns
    -------
    pandas.Series
        Max observed MOB indexed by vintage.
    """
    return loan_table.groupby("vintage")["last_mob"].max()


def event_counts_by_mob(loan_table, event, max_mob=None):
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
        Grid of counts, MOB 0..max_mob as rows, every vintage in the table as columns,
        zero where nothing happened.
    """
    if max_mob is None:
        max_mob = int(loan_table["last_mob"].max())
    vintages = sorted(loan_table["vintage"].unique())

    hits = loan_table[loan_table["first_event"] == event]
    counts = (
        hits.groupby(["vintage", hits["event_mob"].astype(int)])  # event_mob is float (NaN for open)
        .size()
        .unstack(level="vintage", fill_value=0)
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


def cumulative_rate(loan_table, event="default"):
    """Cumulative incidence F(m) of ``event`` by vintage and MOB (notebook 02, eq. 1.1).

    Steps (as worked out in notebook 02, "count, fill, accumulate, divide"):

    1. Denominator: loans per vintage, ALL loans.
    2. Max observed MOB per vintage, from ``last_mob``.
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
    n_loans = loans_per_vintage(loan_table)
    horizon = observed_mob_per_vintage(loan_table)
    counts = event_counts_by_mob(loan_table, event)
    counts = truncate_to_observed(counts, horizon)
    return counts.cumsum().div(n_loans, axis=1)


def marginal_rate(cum_rate):
    """Unconditional marginal rate: share of the ORIGINAL vintage with the event in month m.

    PROPOSED, NOT YET IN THE NOTEBOOK (plan.md lists "marginal default rate" for stage 02).
    Defined as F(m) - F(m-1), so the monthly values add back up to the cumulative curve and
    the peak shows the MOB when defaults are most frequent.

    The alternative is the hazard rate: events in month m / loans still at risk at the start
    of month m (not yet defaulted, prepaid or censored). The hazard answers "how risky is a
    surviving loan at this age" and rises when many loans have prepaid; this measure answers
    "how much of the book defaults in this month". Pick one and write the decision down.
    """
    marginal = cum_rate.diff()
    marginal.iloc[0] = cum_rate.iloc[0]  # first MOB: nothing before it to subtract
    return marginal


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
