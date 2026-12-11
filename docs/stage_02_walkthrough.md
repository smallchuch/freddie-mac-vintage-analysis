# Stage 02 walkthrough: from loan table to vintage curves

Study notes for notebook `02_vintage_curves` and its pipeline version (`src/freddie/vintage.py`,
`src/freddie/stages.py`, `pipeline/run_all_years.py`). Each rule below has a test in
`tests/test_vintage.py` that shows it on a handful of made-up loans.

## 1. What goes in: the stage 01 loan table

Stage 01 turns roughly 3 million monthly rows per year into one row per loan. Stage 02 only
needs four columns from it: `vintage`, `first_event`, `event_mob` and `last_mob`.

**Vintage.** The quarter the loan was written, read from the loan ID: `F07Q1...` is 2007Q1.
Four years times four quarters gives 16 vintages. The vintage is the "cohort" in a cohort
analysis: loans written under the same underwriting standards and the same economy.

**Months on book (MOB).** The loan's age in a given month: months from the first payment date
to the reporting month, plus one. The Freddie Mac `loan_age` field is not used as the clock,
because the user guide restarts it from the modification date when a loan is modified. Sorting
by `loan_age` made 142 loans in 2006 look as if they defaulted after paying off (notebook 01,
section 5).

**Delinquency buckets.** `current_dlq_status` counts missed payments: `00` current or less
than 30 days late, `01` 30 to 59 days, `02` 60 to 89 days, `03` 90 to 119 days, and so on (capped
at 99). `RA` means the lender has taken the house (REO acquisition). `XX` means not available.

**Default.** A month is a default trigger if any of these holds:

- 90 or more days past due (status `03` or higher). This is the Basel / APRA "90 days past due"
  backstop: three missed payments is treated as "unlikely to pay".
- `RA`: the property has been repossessed.
- The loan closed with a loss-type zero balance code: `02` third party sale (foreclosure
  auction), `03` short sale or charge off, `09` REO disposition (sold after repossession),
  `15` whole loan sale.

Default is **absorbing**: once a loan defaults it stays defaulted even if the borrower catches
up. Without that, a cumulative curve could fall, and a cure would hide the credit event.

**Prepayment.** Zero balance code `01`, "prepaid or matured": the borrower paid the loan off,
usually by refinancing or selling the house. It only counts if the loan had not already defaulted.

**Censored.** Codes `16` (sold into a re-performing loan securitisation) and `96` (removed
for an underwriting or servicing defect). The loan leaves the data for a reason that is
neither default nor payoff, so we stop watching it.

**First event.** Each loan gets one outcome, in priority order default, prepaid, censored,
otherwise `open` (still running at the data cut-off), and `event_mob` is when it happened.
`last_mob` is the last month the loan appears in the data.

## 2. The measure: cumulative default rate

For a vintage and a month on book m:

    F(m) = (loans whose first event was default at or before MOB m) / (all loans in the vintage)

In words: of every loan we wrote in 2007Q1, what share had defaulted by month m?

The code builds it in four moves, "count, fill, accumulate, divide":

1. **Count** (`event_counts_by_mob`): defaults by vintage and the MOB they happened in.
2. **Fill**: lay those counts on a full MOB x vintage grid, zero where nothing happened.
3. **Truncate** (`truncate_to_observed`): blank out every MOB a vintage has not reached yet.
4. **Accumulate and divide** (`cumulative_rate`): running total down the months, divided by
   the number of loans in the vintage.

The same function with `event="prepaid"` gives the cumulative prepayment curve.

### Why every loan stays in the denominator

The denominator is all loans originated in the vintage, including ones that prepaid or are
still open. That keeps the rate tied to the original book: "3% of what we lent in 2007Q1
defaulted", which is what a lender, an investor or a regulator wants to know.

### Competing risks

A loan that paid off at month 20 can never default at month 40. Prepayment and default
**compete**: each loan can only have one of them first. We count the prepaid loan in the
denominator but never in the default numerator. This makes `F(m)` the cumulative incidence of
default in the presence of prepayment (Bellini 5.4). The alternative, dropping prepaid loans
as if they were "censored", answers a hypothetical question (what if nobody could prepay?) and
overstates default for high-prepayment books like US 30-year fixed mortgages.

A quick check of this: cumulative default + cumulative prepay + cumulative censored can never
pass 100%.

### Right truncation

The data stops at a fixed date, so a 2016 vintage has been watched for far fewer months than a
2006 vintage. Each vintage's curve stops at the last MOB at which every loan in it has been
observed: the age by which 99% of its loans have been observed at the data cut-off (1st
percentile of `cutoff_mob`; see decision 1 below, settled in stage 03). Beyond that the curve is blank, not flat, because "not observed yet" is different
from "no more defaults". This is also why vintages are compared at **fixed ages** (MOB 12, 24,
36, 60), never at the end of their curves (`rates_at_fixed_mobs`).

### Marginal rate and hazard rate

`marginal_rate` gives the month-by-month increase in the cumulative curve: the share of the
original vintage that defaults in month m. The peak shows the age at which defaults are most
frequent. `hazard_rate` divides the same month's defaults by the loans still at risk at the start
of the month instead (decision 4 below).

## 3. What comes out

- `data/processed/vintage_curves.parquet`: one row per vintage x observed MOB with
  `n_loans`, `cum_default_rate`, `cum_prepay_rate`, `marginal_default_rate`, `default_hazard_rate`.
- `outputs/tables/fixed_mob_cum_default.csv` and `fixed_mob_cum_prepay.csv`: one row per
  vintage, columns `mob_12` ... `mob_60`.

Run it with `uv run python pipeline/run_all_years.py` (stages 01 and 02), or `--stages 02` to
rebuild the curves from loan tables already saved.

## 4. Doubtful points and decisions to make

These are not changed in the code unless noted. Each is a choice you should be able to defend.
Items 1, 3, 4 and 7 were settled on 2026-12-10; the reasoning is in `docs/stage_03_walkthrough.md`,
section 6.

1. **Truncation horizon uses the oldest loan in the vintage.** Loans in one quarter have first
   payment dates a few months apart, so in a vintage's last one or two MOBs only part of the
   vintage has actually been observed, and the curve's final points are slightly understated.
   A stricter horizon is the age at the data cut-off of the youngest loan in the vintage. Small
   effect; matters only at the tail of young vintages.
   **Settled: switched to the youngest loan's age (`cutoff_mob`, added in stage 01).**
2. **Censored loans stay in the denominator.** A loan removed by code 16 or 96 can no longer
   default in our data, so it slightly lowers later rates. About 90 loans a year, so immaterial,
   but it is the difference between this simple count-based estimate and a formal
   Aalen-Johansen / Kaplan-Meier estimator.
3. **Code 15 (whole loan sale) counts as default.** Such sales are usually of non-performing
   loans, but not always. Worth checking how many code 15 loans were never 90+ DPD first.
   Code 16 loans (re-performing) were usually seriously late before, so they are mostly already
   defaults under the 90+ rule; the censor flag only applies if they were not.
   **Settled: code 15 stays a default (Basel / APS 220 "sold at a material credit-related loss");
   stage 01 writes `loss_code_check_<year>.csv` to size it.**
4. **Marginal rate definition.** The proposed version is unconditional (share of the original
   book). The hazard rate instead divides by loans still at risk at the start of the month. The
   hazard rises as the book prepays away even if risk per borrower is flat; pick one and say why.
   **Settled: unconditional stays the baseline, hazard saved alongside as `default_hazard_rate`.**
5. **Status `XX` (not available) is treated as not delinquent.**
6. **Count-weighted only.** A UPB-weighted curve (default by balance, not by loan) is in
   plan.md as a second view and is not built yet.
7. **Notebook 01 saves the loan table without `loan_id`** (`summarise_loans` puts it in the
   index and the save uses `index=False`). The pipeline keeps it (`reset_index` before saving).
   Stage 02 does not need it, but later joins to origination traits (stage 03) will.
   **Settled: kept; notebook 01 now saves it too.**
8. **Notebook 02 housekeeping.** Cell 18 uses `default_rate` before cell 19 defines it (runs
   only out of order); cells 15 and 16 are duplicates; `sys.path` points at the retired
   `C:\Dev\CreditRiskLearning` folder (use `Path.cwd().parent / "src"` as notebook 01 does);
   `seaborn` and `plotly` are imported but not in `pyproject.toml`. MOB was hardcoded to 0-242;
   the pipeline derives it from the data.

## 5. Questions to be ready for

- Why 90 days past due as the default definition, and what would 60+ change?
- Why is default absorbing? What would cures do to the curve?
- Why keep prepaid loans in the denominator? What is a competing risk?
- How do you compare a 2016 vintage with a 2007 vintage when 2016 has fewer months of data?
- Why use months on book rather than calendar time? What does each one show (vintage effect vs
  economic cycle)?
- Where does the default curve of a crisis vintage bend, and why around that age?
