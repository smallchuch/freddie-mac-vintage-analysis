"""Stage 01: label each loan-month (vintage, MOB, default, prepay, censor) and collapse to one row per loan."""

import numpy as np
import pandas as pd

from freddie.config import DEFAULT_ZBC, PREPAY_ZBC, CENSOR_ZBC


def add_mob(df, orig_df):
    """Add months on book (``mob``) to the loan-month panel.

    MOB counts months from the loan's first payment date to the reporting
    period, plus one, so it matches ``loan_age`` on unmodified loans. Rows
    reported before the first payment month get MOB 0 (never negative).
    ``loan_age`` is not used as the clock because Freddie Mac restarts it
    after a loan modification (User Guide, LOAN AGE), which puts a modified
    loan's months out of time order.

    Parameters
    ----------
    df : pandas.DataFrame
        Loan-month panel with ``loan_id`` and ``period`` (YYYYMM).
    orig_df : pandas.DataFrame
        Origination frame with ``loan_id`` and ``first_payment_date`` (YYYYMM).

    Returns
    -------
    pandas.DataFrame
        ``df`` with an integer ``mob`` column.
    """
    
    first_payment = df['loan_id'].map(orig_df.set_index('loan_id')['first_payment_date'])

    period = pd.to_datetime(df['period'], format='%Y%m')
    first_payment = pd.to_datetime(first_payment, format='%Y%m')

    df['mob'] = (period.dt.year - first_payment.dt.year) * 12 + (period.dt.month - first_payment.dt.month) + 1

    # Floor at 0 (added 2026-12-11): a few loans are reported, and even paid off, two months before
    # their first payment date (2 loans in 2010, refinanced almost at once), which gives MOB -1.
    # MOB 0 is already "reported before the first payment" for ~45,000 rows a year, so those
    # months join it rather than becoming a negative age.
    df['mob'] = df['mob'].clip(lower=0)

    return df

def vintage_quarter(df):
    """Add the origination quarter (``vintage``) from the loan ID.

    Freddie Mac encodes the origination quarter in the loan sequence number,
    so ``F06Q10000059`` becomes ``2006Q1``.

    Parameters
    ----------
    df : pandas.DataFrame
        Any frame with a ``loan_id`` column.

    Returns
    -------
    pandas.DataFrame
        ``df`` with a ``vintage`` column, e.g. ``"2006Q1"``.
    """
    
    df['vintage'] = df['loan_id'].str.replace(r'^F(\d{2})(Q[1-4]).*', r'20\1\2', regex=True)
    
    return df


def default_flagger(df):
    """Flag each loan-month in which a default trigger fires.

    A month is flagged when any of these holds:

    - delinquency status is ``"03"`` or higher (90+ days past due)
    - delinquency status is ``"RA"`` (REO acquisition)
    - the zero balance code is a loss code (02, 03, 09, 15)

    This marks the trigger month only. A loan that cures drops back to 0;
    ``default_flag_absorbing`` makes the flag permanent.

    Parameters
    ----------
    df : pandas.DataFrame
        Loan-month panel with ``current_dlq_status`` and ``zero_balance_code``.

    Returns
    -------
    pandas.DataFrame
        ``df`` with a 0/1 ``default_flag`` column.
    """
    
    status_str = df["current_dlq_status"].astype(str)
    
    is_numeric_gte_03 = status_str.str.isdigit() & (
    status_str >= "03"
)
    is_ra = status_str == "RA"

    is_zbc_loss = df['zero_balance_code'].isin(DEFAULT_ZBC)

    
    df['default_flag'] = np.select(condlist=[is_numeric_gte_03 | is_ra | is_zbc_loss], choicelist=[1], default=0)
    
    return df


def default_flag_absorbing(df):
    """Make default an absorbing state: once defaulted, always defaulted.

    Sorts each loan's months by ``mob`` and carries the first default
    trigger forward with a running maximum, so later months stay flagged
    even if the borrower catches up. This keeps cumulative default curves
    from falling.

    Parameters
    ----------
    df : pandas.DataFrame
        Loan-month panel with ``loan_id``, ``mob`` and ``default_flag``.

    Returns
    -------
    pandas.DataFrame
        A sorted copy of ``df`` with a 0/1 ``default_flag_absorbing`` column.
    """
    
    df = df.sort_values(['loan_id', 'mob'])   # mob, not loan_age (Edited by AI)
    
    df['default_flag_absorbing'] = df.groupby('loan_id')['default_flag'].cummax()
    
    return df


def prepay_flag(df):
    """Flag the month a loan was paid off in full (zero balance code 01).

    Prepayment only counts if the loan had not already defaulted, because
    default is absorbing and takes priority. Prepaid loans stay in the
    vintage denominator as a competing risk.

    Parameters
    ----------
    df : pandas.DataFrame
        Loan-month panel with ``zero_balance_code`` and
        ``default_flag_absorbing``.

    Returns
    -------
    pandas.DataFrame
        ``df`` with a 0/1 ``prepay_flag`` column.
    """
    
    
    df['prepay_flag'] = ((df['zero_balance_code'].isin(PREPAY_ZBC)) & (df['default_flag_absorbing'] == 0)).astype(int)

    
    return df



def censor_flag(df):
    """Flag the month a loan left the data for a non-credit reason.

    Zero balance codes 16 (re-performing loan securitisation) and 96
    (repurchase for an underwriting defect) end observation without a
    default or a prepayment, so the loan is censored. Only counts if the
    loan had not already defaulted.

    Parameters
    ----------
    df : pandas.DataFrame
        Loan-month panel with ``zero_balance_code`` and
        ``default_flag_absorbing``.

    Returns
    -------
    pandas.DataFrame
        ``df`` with a 0/1 ``censor_flag`` column.
    """
    
    df['censor_flag'] = ((df['zero_balance_code'].isin(CENSOR_ZBC)) & (df['default_flag_absorbing'] == 0)).astype(int)
    
    return df



def summarise_loans(df):
    """Collapse the loan-month panel into one row per loan.

    For each loan, records when it was written, what happened to it first,
    and when. Priority order is default, then prepaid, then censored;
    a loan with none of these is still open at the data cut-off.

    Parameters
    ----------
    df : pandas.DataFrame
        Flagged loan-month panel with ``loan_id``, ``mob``, ``vintage``,
        ``default_flag``, ``prepay_flag`` and ``censor_flag``.

    Returns
    -------
    pandas.DataFrame
        Indexed by ``loan_id``, with columns:

        - ``vintage``: origination quarter
        - ``last_mob``: last month observed (handles right truncation)
        - ``default_mob``: first default month, NaN if never defaulted
        - ``prepay_mob``: payoff month, NaN if not prepaid
        - ``censor_mob``: censoring month, NaN if not censored
        - ``first_event``: ``"default"``, ``"prepaid"``, ``"censored"`` or ``"open"``
        - ``event_mob``: MOB of ``first_event``, NaN if open
    """

    # Edited by AI: all event months use mob, not loan_age
    
    # last_mob
    
    last_mob = df.groupby('loan_id')['mob'].max()
    
    # default_mob
    
    default_mob = df.query('default_flag == 1').groupby('loan_id')['mob'].min()
    
    # prepay_mob
    
    prepay_mob = df.query('prepay_flag == 1').groupby('loan_id')['mob'].max()
    
    # censor_mob
    
    censor_mob = df.query('censor_flag == 1').groupby('loan_id')['mob'].max()
    
    # vintage
    
    vintage = df.groupby('loan_id')['vintage'].first()
    
    # build_table via concat
    
    loan_table = pd.concat({
    'vintage': vintage,
    'last_mob': last_mob,
    'default_mob': default_mob,
    'prepay_mob': prepay_mob,
    'censor_mob': censor_mob,
                                }, axis=1)
    
    conditions = [loan_table['default_mob'].notna(),
              loan_table['prepay_mob'].notna(),
              loan_table['censor_mob'].notna()]
    
    loan_table['first_event'] = np.select(
        condlist = conditions, 
        choicelist = ['default', 'prepaid', 'censored'], 
        default='open')
    
    loan_table['event_mob'] = np.select(
        condlist = conditions, 
        choicelist = [loan_table['default_mob'], loan_table['prepay_mob'], loan_table['censor_mob']], 
        default=np.nan)
    
    return loan_table


def add_cutoff_mob(loan_table, df):
    """Add ``cutoff_mob``: the age each loan would be at the data cut-off. (Written by AI)

    The cut-off is the last reporting month in this year's performance file. A loan that paid
    off at MOB 20 has ``last_mob`` 20, but if the data runs for another 70 months its
    ``cutoff_mob`` is 90. Stage 02 uses the SMALLEST ``cutoff_mob`` in a vintage (the youngest
    loan) as the point where the vintage's curve stops (decision 2026-12-10).

    Worked out from each loan's last row: its MOB there plus the months from that row's
    period to the cut-off.

    Parameters
    ----------
    loan_table : pandas.DataFrame
        One row per loan, indexed by ``loan_id`` (from ``summarise_loans``).
    df : pandas.DataFrame
        Loan-month panel with ``loan_id``, ``period`` (YYYYMM) and ``mob``.

    Returns
    -------
    pandas.DataFrame
        ``loan_table`` with an integer ``cutoff_mob`` column.
    """
    cutoff = pd.to_datetime(df["period"].max(), format="%Y%m")
    last_rows = df.sort_values(["loan_id", "mob"]).groupby("loan_id")[["period", "mob"]].last()
    last_period = pd.to_datetime(last_rows["period"], format="%Y%m")
    months_to_cutoff = (cutoff.year - last_period.dt.year) * 12 + (cutoff.month - last_period.dt.month)

    loan_table["cutoff_mob"] = (last_rows["mob"] + months_to_cutoff).astype(int)
    return loan_table


def loss_code_exits_without_90dpd(df):
    """For each loss-type zero balance code, how many loans left with it WITHOUT ever being 90+.

    Check agreed 2026-12-10 (stage 02 open item 3). Code 15 (note sale, mostly non-performing
    loan sales) counts as default, following the Basel / APS 220 trigger "sold at a material
    credit-related economic loss". For most such loans it makes no difference, because they were
    already 90+ DPD (or RA) earlier and defaulted then. This counts the ones where the code ALONE
    made them a default, so the choice can be sized and defended.

    Parameters
    ----------
    df : pandas.DataFrame
        Loan-month panel with ``loan_id``, ``current_dlq_status`` and ``zero_balance_code``.

    Returns
    -------
    pandas.DataFrame
        One row per code in ``DEFAULT_ZBC``: ``n_loans`` that exited with it and
        ``n_never_90dpd``, those never 90+ DPD or RA before.
    """
    status = df["current_dlq_status"].astype(str)
    dlq_trigger = (status.str.isdigit() & (status >= "03")) | (status == "RA")
    ever_90 = set(df.loc[dlq_trigger, "loan_id"])

    exits = df.loc[df["zero_balance_code"].isin(DEFAULT_ZBC), ["loan_id", "zero_balance_code"]]
    exits = exits.drop_duplicates("loan_id").assign(never_90dpd=lambda x: ~x["loan_id"].isin(ever_90))

    out = exits.groupby(exits["zero_balance_code"].astype(str))["never_90dpd"].agg(["size", "sum"])
    out = out.reindex(DEFAULT_ZBC, fill_value=0).astype(int)
    out.columns = ["n_loans", "n_never_90dpd"]
    out.index.name = "zero_balance_code"
    return out


def build_panel(perf_df, orig_df):
    """Run every stage 01 step in order for one year. (Written by AI)

    Labels the monthly history, then collapses it to one row per loan.
    This is the function ``run_all_years.py`` calls.

    Parameters
    ----------
    perf_df : pandas.DataFrame
        Monthly performance panel for one year, from ``load_perf``.
    orig_df : pandas.DataFrame
        Origination frame for the same year, from ``load_orig``.

    Returns
    -------
    tuple of (pandas.DataFrame, pandas.DataFrame)
        The flagged loan-month panel (sorted by ``loan_id``, ``mob``) and the
        one-row-per-loan table from ``summarise_loans``.
    """
    df = vintage_quarter(perf_df)
    df = add_mob(df, orig_df)
    df = default_flagger(df)
    df = default_flag_absorbing(df)
    df = prepay_flag(df)
    df = censor_flag(df)

    loan_table = summarise_loans(df)
    loan_table = add_cutoff_mob(loan_table, df)

    return df, loan_table
