# Stage 03 walkthrough: vintage curves by segment

Study notes for notebook `03_segment_analysis` and its pipeline version (`src/freddie/segments.py`,
`src/freddie/stages.py`, `pipeline/run_all_years.py --stages 03`). Each rule below has a test in
`tests/test_segments.py` that shows it on a handful of made-up loans. This stage also settles the
four open items from the stage 02 walkthrough (section 6).

## 1. What we are doing

Stage 02 answered: *of every loan written in 2007Q1, what share had defaulted by month 36?* It
treats a vintage as one pool.

Stage 03 opens the pool up. Each loan goes into a band by **who it was written to and what kind of
loan it was**, and the same cumulative default and prepay curves are drawn for every band:

| Cut | Bands |
|---|---|
| Credit score | <620, 620-679, 680-739, 740+ |
| LTV | <=60, 60-80, 80-90, >90 |
| CLTV | same bands as LTV |
| DTI | <=36, 36-43, >43 |
| Loan purpose | Purchase, Cash-out refi, No cash-out refi |
| Occupancy | Owner occupied, Investor, Second home |
| First home buyer | yes / no |
| Channel | Retail, Broker, Correspondent |
| State | top 10 by loan count, the rest "Other" |
| Score x LTV | both bands together, e.g. `<620 \| >90` (risk layering) |

Every cut also has an "Unknown" band for loans where the trait is not available.

The output changes shape from *vintage x MOB* to *year x segment x MOB*.

## 2. Why: three questions a credit committee asks

1. **What drives risk?** A useful driver **rank-orders**: 740+ beats 680-739 beats <620, in every
   year. If a cut does not rank-order it is no use for policy.
2. **Was 2007 bad because of *who* we lent to or *when* we lent?** A year's overall rate is its
   segment rates weighted by its mix (section 3). More weak loans in the mix raises the year's rate
   with no change in any segment (**mix effect**). Every segment getting worse is a **performance
   effect**: the environment (US house prices fell 30%+) or looser underwriting within the bands.
   This tells you whether a clean new book is clean because of good underwriting or good times.
3. **Does risk layer?** With loose underwriting the weak segments get *much* worse and the strong
   ones only a bit worse. A high-LTV, high-DTI, low-score loan is not three small risks added up;
   they compound. That is the argument for hard limits, not just pricing. The score x LTV cut tests
   it, and it is the same idea as correlated risk in stress testing.

What this feeds in practice: underwriting cut-offs (minimum score, maximum LVR, DTI caps),
risk-based pricing, portfolio limits (e.g. a cap on the share of new lending above 90% LVR), and
the first candidate features for the parked PD model.

**Two easy interview traps.**
- *Credit scores vs credit ratings.* FICO scores are calculated by the credit bureaus (Equifax,
  Experian, TransUnion) from repayment history. The agencies criticised after 2008 were the
  *rating* agencies (Moody's, S&P, Fitch), which rated the mortgage bonds. The weakness in 2006-07
  was less inflated scores than unverified income (no-doc, "stated income" loans), so DTI often
  was not real.
- *DTI is not the same measure in the US and Australia.* US DTI is monthly debt payments divided by
  monthly income (43% is a common cap). APRA's DTI is total debt divided by annual income (6x is
  the "high" mark).

## 3. How

**Step 1: join traits onto outcomes** (`join_traits`). The stage 01 loan table holds each loan's
outcome (`vintage`, `first_event`, `event_mob`, `last_mob`, `cutoff_mob`). The origination file
holds its traits. They are joined one to one on `loan_id`. The join refuses to run if any loan has
no origination row, because a silent left join would turn those loans into "Unknown" and quietly
change the denominators.

**Step 2: clean the "not available" codes** (`mask_missing_codes`). Freddie writes them as
numbers: 9999 for credit score, 999 for LTV, CLTV and DTI (the user guide also uses 999 for DTI
above 65%). Left as numbers, a missing score of 9999 lands in the 740+ band and looks like the best
borrower in the book.

**Step 3: band each loan** (`band_numeric`, `label_category`, `add_segments`). Bands include their
**top** edge: LTV exactly 80 goes in "60-80", exactly 90 in "80-90", the way "lend up to 80%"
policies are written. Many loans sit exactly on 80 (the US mortgage insurance threshold), so this
moves real volume.

**Step 4: the same curves, one level down** (`segment_curves`). The cohort becomes origination
**year + band** instead of vintage quarter, and the stage 02 functions run unchanged on it
(they now take a `cohort` argument). Numerator: loans in the cohort whose first event was default
by MOB m. Denominator: every loan in the cohort, prepaid and open ones included. Each cohort's
curve stops at its youngest loan's age at the data cut-off.

### Worked example

Eight 2007 loans (the `tests/test_segments.py` fixture):

| Loan | FICO | Outcome |
|---|---|---|
| A | 760 | default at MOB 30 |
| B | 780 | prepaid at 15 |
| C | 745 | default at 40 |
| D | 800 | still open |
| E | 600 | default at 18 |
| F | 610 | default at 25 |
| G | 590 | prepaid at 20 |
| H | 615 | still open |

At MOB 36:

- 740+ band: 1 default (A) / 4 loans = **25%**
- <620 band: 2 defaults (E, F) / 4 loans = **50%**
- all loans: 3 / 8 = **37.5%**

and 37.5% = (4/8 x 25%) + (4/8 x 50%). **The year's rate is the segment rates weighted by the
mix.** That identity is the arithmetic behind the who-vs-when question
(`test_year_rate_is_the_mix_weighted_average_of_segment_rates`).

Loan A also shows why CLTV is cut: its first mortgage is LTV 80 (looks fine), but with a 20% second
loan its CLTV is 100. The 80/20 "piggyback" was common in 2006-07 and is invisible in LTV alone.

### Thin cohorts

Some cohorts are small (2010 lent very little below 620). With 200 loans, 3 defaults vs 5 moves the
rate from 1.5% to 2.5%: noise. Every row carries `n_loans`, and cohorts under 300 loans are flagged
`small_cohort` (dashed lines in the notebook charts). Flagged, never hidden.

### COVID

2016 loans are roughly MOB 50 to 60 during 2020-21. Borrowers on COVID payment holidays were
reported as delinquent, so the 90+ DPD rule counts many of them as defaults although most resumed
paying. The rule is unchanged; every curve row carries `covid_period`, True for MOBs where some of
that year's loans were in March 2020 to December 2021 (`config.COVID_START` / `COVID_END`), and the
charts hatch that span. 2006/07 loans are past MOB 150 by then, so it barely touches them.

## 4. What comes out

- `data/processed/segment_curves.parquet`: one row per year x segment type x band x observed MOB
  with `n_loans`, `cum_default_rate`, `cum_prepay_rate`, `marginal_default_rate`,
  `default_hazard_rate`, `small_cohort`, `covid_period`. Segment type `all` is the whole year.
- `outputs/tables/segment_fixed_mob_cum_default.csv`: one row per year x band: loan count, share
  of the year, cumulative default at MOB 12/24/36/60, small-cohort flag.
- `outputs/tables/segment_mix.csv`: loans, original balance and share of the year per band.
- `outputs/tables/loss_code_check_<year>.csv` (written by stage 01): for each loss-type zero
  balance code, loans that exited with it and how many were never 90+ DPD first.

Run: `uv run python pipeline/run_all_years.py` (all stages), or `--stages 03` once the loan tables
exist. **Loan tables saved before this change have no `cutoff_mob` column: re-run stage 01 first.**

## 5. What it means for stage 04 and the dashboard

- plan.md's `vintage_curves` table has `segment_type` and `segment_value` columns: this stage
  fills them. The dashboard's segment filters and segment comparison panel read straight from it.
- `portfolio_mix` is `segment_mix.csv` in all but name: the "mix" half of the story.
- `vintage_summary` needs average score, LTV and DTI; build those from `mask_missing_codes`
  output so 9999/999 never enter an average.
- `n_loans`, `small_cohort` and `covid_period` travel with every rate so the dashboard can grey out
  thin segments and hatch the COVID period.
- Comparisons: headline at MOB 36 (the last clean point for 2016 before COVID) and 60. The full
  curves stay in the data, because lifetime losses (IFRS 9, pricing, capital) need the whole tail.

## 6. Decisions (agreed with Chuch, 2026-12-10)

Stage 03:

1. **Cohorts by origination year**, not quarter: bigger cohorts. Quarter granularity can be added later.
2. **Bands include their top edge** (80 -> 60-80).
3. **Not-available codes go to "Unknown"** and never into averages.
4. **Cohorts under 300 loans are flagged**, kept visible (`config.MIN_COHORT_SIZE`).
5. **Both LTV and CLTV are cut**, to catch piggyback seconds.
6. **One two-way cut, score x LTV**, for risk layering.
7. **Top 10 states** by loan count across all years, the rest "Other".
8. **COVID**: keep the 90+ DPD rule; flag and hatch the forbearance period on charts.

Stage 02 open items (from `docs/stage_02_walkthrough.md`, section 4):

9. **Marginal rate**: the unconditional rate (share of the original book defaulting in month m)
   stays the baseline; the **hazard rate** (defaults in month m / loans still at risk at its start)
   is saved alongside it as `default_hazard_rate`. Example: 1,000 loans, 350 still alive at MOB 40,
   7 default: unconditional 0.7%, hazard 2.0%. The hazard is what a PD model estimates and chains
   into lifetime PD.
10. **Truncation horizon = the youngest loan's age at the data cut-off** (smallest `cutoff_mob`),
    not the oldest loan's. Past that age some loans in the denominator have not been watched yet,
    so the tail would be understated; with year cohorts the blind zone is about 12 months. Applies
    to stage 02 and stage 03. Fixed-MOB tables (12-60) do not change.
    **Refined 2026-12-11:** the horizon is the 1st percentile of `cutoff_mob` (the age by which
    99% of the cohort has been observed), not the strict minimum. About 30 loans in the 2007
    sample have first payment dates from 2009 to 2012; one of them cut the whole 2007 620-679
    curve off around MOB 170 instead of ~215 (`config.HORIZON_QUANTILE`).
11. **Code 15 (note sale) stays a default**, following the Basel / APS 220 trigger "sold at a
    material credit-related economic loss". `loss_code_check_<year>.csv` sizes how many code 15
    loans were never 90+ first.
12. **`loan_id` is kept** in the saved loan table (notebook 01 now saves it too); stage 03 joins on it.

### Still open / worth checking on real data

- **Spread of first payment dates within a year.** Found on real data (2026-12-11) and handled
  with the 1st-percentile horizon (decision 10).
- **COVID window end.** December 2021 is a judgement; some forbearance plans ran into 2022.
- **Hazard noise.** Late in a cohort's life few loans are at risk and the hazard jumps around;
  read it with the at-risk count.

## 7. Questions to be ready for

- Which separates good and bad loans better in 2007, credit score or LTV? Why? (Your guess was LTV:
  in a house price crash, equity is what stops a borrower in trouble from defaulting.)
- Is the 2007 vs 2016 gap mostly mix or performance? How would you show it?
- What is the difference between LTV and CLTV, and why did it matter in 2006-07?
- Why flag small cohorts rather than drop them?
- Why do US and Australian DTI limits look so different (43% vs 6x)?
- What is the difference between the unconditional marginal default rate and the hazard rate, and
  which one would a PD model estimate?
- How did COVID forbearance distort delinquency-based default definitions?
