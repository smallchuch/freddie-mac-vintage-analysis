# Learning guide: answers

Companion to [LEARNING_GUIDE.md](LEARNING_GUIDE.md). Try each question first. For judgement questions
these are strong answers, not the only ones.

Numbers come from the committed tables (`dashboard/data/*.parquet`, `outputs/tables/*.csv`) as of
December 2026. Re-running the pipeline on new data can move them.

Jump to: [1](#1-vintage-mechanics) · [2](#2-mortgage-and-credit-concepts) ·
[3](#3-pipeline-stage-by-stage) · [4](#4-dashboard-and-deck) ·
[5](#5-architecture-tests-and-tooling) · [6](#6-challenges) · [7](#7-interview-questions)

---

## 1. Vintage mechanics

### 1.2 Loan-months to loan table

| Loan | first_event | event_mob | last_mob | cutoff_mob |
|---|---|---|---|---|
| P1 | default | 4 | 6 | 6 |
| P2 | prepaid | 2 | 2 | 5 |
| P3 | default | 3 | 3 | 5 |
| P4 | open | - | 4 | 4 |

- **1.2a** See the table.
- **1.2b** Default is absorbing and came first (MOB 4). The later payoff is not a second event.
- **1.2c** It closed with code 03 (short sale or charge off), a loss code. The code alone is a trigger. The
  `XX` month (status not available) counts as not delinquent.
- **1.2d** `cutoff_mob` is the age the loan *would* be at the last month of data (200708), whether or not it
  is still there. It measures how long we could have watched, not how long the loan lasted.

### 1.3 Event definitions

- **1.3a** The curve could fall when borrowers catch up, so it would no longer be "share that ever
  defaulted", and a cure would hide a real credit event.
- **1.3b** 60+ is easier to hit: higher and earlier. 180+ is harder: lower and later. Loss events only is
  much lower and much later, because foreclosure takes a long time and many defaults never end in a loss.
- **1.3c** *Ever* 90+ only rises and suits a vintage curve. *Currently* 90+ goes up and down, and suits
  monitoring today's arrears stock.

### 1.4 Loan table to curve

| MOB | New defaults | Cumulative | Marginal | At risk | Hazard |
|---|---|---|---|---|---|
| 1 | 0 | 0% | 0% | 10 | 0% |
| 2 | 0 | 0% | 0% | 10 | 0% |
| 3 | 1 | 10% | 10% | 9 | 11.1% |
| 4 | 0 | 10% | 0% | 8 | 0% |
| 5 | 1 | 20% | 10% | 6 | 16.7% |
| 6 | 0 | 20% | 0% | 4 | 0% |
| 7 | 0 | 20% | 0% | 3 | 0% |
| 8 | - | blank | blank | (2) | blank |

- **1.4a** 20%.
- **1.4b** Same one default, smaller denominator: 6 loans still at risk instead of the original 10.
- **1.4c** MOB 7, because of L10, the youngest loan. With fewer than 100 loans the 1st percentile is just
  the minimum.
- **1.4d** `1 - (8/9)(5/6)` = 25.9%, against a real 20%. The shortcut treats loans that prepaid as if they
  would have gone on to default at the same rate as the rest. They cannot.

The correct chain: at the start of MOB 3, 90% are active, so 0.9 x 1/9 = 10%. At the start of MOB 5, 60%
are active, so 0.6 x 1/6 = 10%. Total 20%.

### 1.5 The clock

- **1.5a** `loan_age` restarts when a loan is modified, so months go out of order. In 2006 this made 142
  loans look as if they defaulted after paying off, and moved the default month for 15% of defaults.
- **1.5b** It makes the first payment month MOB 1, matching `loan_age` on unmodified loans. MOB 0 holds
  months reported before the first payment.
- **1.5c** Both land around January 2010, taking origination as mid-year. Different ages, same date: that
  points to a calendar shock, not only seasoning.
- **1.5d** Reaching 90+ DPD needs about three missed payments, so even a borrower who never pays needs a
  few months. Loans were also just underwritten, so early trouble is rare.

### 1.6 The denominator

- **1.6a** Vintages with the most prepayment, and it pushes their rate **up**. It gets worse with age. By
  the end of the 2010 curve about 91% had prepaid, so the real 3.3% would be divided by about 9% of the
  loans: roughly 35%.
- **1.6b** When larger loans default more often than smaller ones. Do not assume it: check it.

### 1.7 Cumulative, marginal, hazard

- **1.7a** Marginal 7 / 1,000 = 0.7%. Hazard 7 / 350 = 2.0%.
- **1.7b** Either the remaining loans became safer, or few loans remain. If the hazard also falls, risk per
  loan fell. If the hazard is flat, the book just shrank.
- **1.7c** Monthly hazards are jumpy. Averaging blurs the exact peak month and softens sharp shocks such
  as spring 2020.
- **1.7d** The number of loans at risk, the raw default count, and the calendar date. A couple of defaults
  among few loans can look like a spike.

### 1.8 Competing risks

- **1.8a** Each loan has one first event, so the three groups do not overlap, and all are divided by the
  same N.
- **1.8b** The error builds up as loans prepay. At MOB 36, 37% had prepaid (11.7% wrong vs 9.1% real). By MOB
  221, 81% had, so late hazards from a small remaining group were being applied to the entire book.
- **1.8c** The default curve flattens because fewer loans are left to default. The strongest borrowers find
  it easiest to refinance, so those left may be weaker on average ("burnout" or adverse selection). The
  hazard can then rise while the cumulative curve flattens.

### 1.9 Censoring and the horizon

- **1.9a** Oldest loan: the last months include loans not yet watched, so the tail is understated. Youngest
  loan: one odd loan decides for everyone. About 30 loans in the 2007 sample first paid in 2009 to 2012,
  and one cut a curve at MOB 170 instead of about 215.
- **1.9b** `last_mob` is short for a loan that prepaid early. That says nothing about how far the data runs.
- **1.9c** Ends differ: 233 months for 2006 and 113 for 2016. A longer window always has more defaults.
- **1.9d** Down, because they can no longer show a default. In 2006 it was 90 of 50,000 loans, so the effect
  is tiny.

### 1.10 Mix adjustment

- **1.10a** 2007 rates x 2007 shares = 9.07%. 2007 rates x 2016 shares = 6.53%.
- **1.10b** (9.07 - 6.53) / (9.07 - 0.98) = **31%**.
- **1.10c** 2016 rates x 2007 shares = 1.59%. (1.59 - 0.98) / 8.09 = **8%**. Mix matters more when band rates
  are far apart. In 2016 even weak bands did well, so a weaker mix would have cost little. There is an
  interaction: weak borrowers *and* a bad period together. The first method gives all of it to mix, the
  second gives none.
- **1.10d** House prices, unemployment, interest rates; underwriting that FICO does not capture (LTV, DTI,
  documentation quality, appraisal quality); servicing and foreclosure practice; differences *within* each
  band; other traits that moved between the years.
- **1.10e** 2016 wrote more high-LTV loans than 2007 (14.7% above 90% LTV, against 9.8%). Giving 2007 that mix
  raises it from 9.07% to 9.75%. On LTV alone, 2016 lent to *riskier* borrowers.

---

## 2. Mortgage and credit concepts

- **2.1** Loans with adjustable rates, interest-only periods or low documentation. Freddie Mac publishes
  such loans separately in its Non-Standard Dataset. So this repo shows how fairly ordinary conforming
  loans did in the crisis, not subprime or "liar loans". That makes a 9.1% rate more striking, but the
  claim must stay narrow. (Source: [user guide](https://www.freddiemac.com/fmac-resources/research/pdf/general_user_guide_july_2026.pdf).)
- **2.2** Real lending volumes differed by year, so equal samples give each year the wrong weight. Rates
  *within* a year are fine.
- **2.3** Score ranks borrowers inside a period, but the level of risk moves with conditions. A fixed cut-off
  does not mean fixed risk, so policy also needs leverage limits, serviceability and stress testing.
- **2.4** Unchanged: MOB alignment, first event, denominator, horizon, competing risks, mix adjustment. New:
  data fields and closing codes, score scale, DTI definition, LMI, hardship treatment, and prepayment
  behaviour on mostly variable-rate loans.

---

## 3. Pipeline, stage by stage

- **3.1** From pandas 3, all-numeric categories are parsed as numbers. `"01"` becomes `1`, and
  `isin(["01"])` matches nothing. No loan is flagged prepaid, nothing crashes, and the default curve still
  looks plausible.
- **3.2** `sample_YYYY/` folder, then loose `.txt`, then the zip. A context manager closes the file (and
  the zip) even if reading fails.
- **3.3** Perf has about 3 million rows a year and 35 columns; orig has 50,000 rows.
- **3.4** Months go out of order after a modification, so "once defaulted, always defaulted" runs forward
  from the wrong month, and loans can show a default after payoff.
- **3.5** P1: it closes with code 01 after defaulting.
- **3.6** Codes are zero-padded two-character strings, so text order matches number order, and `isdigit`
  removes `XX` and `RA`. Unpadded codes break it: `"2" >= "03"` is true as text.
- **3.7** It counts loss-code exits that were never 90+ first, where the code alone made the default. For code
  15 the count is **zero in all four years**, so treating it as a default changed no loan's outcome. The few
  cases are all code 03 (49 in 2006, 21 in 2007, 8 in 2010).
- **3.8** Count and fill: `event_counts_by_mob` (`groupby.size`, then `unstack` and `reindex`). Truncate:
  `truncate_to_observed`. Accumulate: `.cumsum()`. Divide: `.div(n_loans, axis=1)`.
- **3.9** (months, 1) against (1, vintages) broadcasts to a full months x vintages grid of True/False.
- **3.10** Exits per month, summed from the last month backwards, give "loans leaving at m or later", which
  is everyone still at risk at the start of m. At MOB 5 in exercise 1.4: L2, L6, L7, L8, L9, L10 = 6.
- **3.11** The same maths on "year + segment band" with no copied code, so the two stages cannot drift apart.
- **3.12** 9999 would join the 740+ band and look like a perfect borrower. 999 would join the DTI >43 band.
  Both also wreck averages.
- **3.13** Probably 80-90: it is a small band (4,889 loans in 2007, against 28,536 in 60-80) and would take in
  a large group of LTV 80 loans. They likely default less than true 80-90 loans, so its rate should fall.
- **3.14** Fill the traits with missing values, drop those loans into "Unknown", and quietly shrink every
  other band's denominator.
- **3.15** So each year shows the same ten states and can be compared like for like.
- **3.16** Roughly 28% to 40% (Wilson interval). Clearly high risk, but the exact level is uncertain. It
  supports a limit on the *combination*, backed by neighbouring cells, not fine-tuned pricing.
- **3.17** `scripts/export_dashboard_data.py` copies the curve tables and `outputs/tables` holds the mix.
  `export.py` is only a docstring. `vintage_summary` is missing (challenge C11), and so is the UPB-weighted
  rate (C10).
- **3.18** It keeps a fixed list of columns and stops if the file has any column it does not expect, such as
  a loan ID.

---

## 4. Dashboard and deck

- **4.1** `data._load_real` reads the parquet and keeps `segment_type == "all"`; `data.load` wraps it in
  `DashboardData`; `app.get_data` caches it; `charts.curves_figure` builds the trace; `smooth.smooth_plot`
  sends it to the browser, where Plotly draws it.
- **4.2** `data/processed/`, then `dashboard/data/`, then fixed-MOB tables in `outputs/tables` with
  interpolation. In the last case `is_sample` is true and a "preview" badge shows.
- **4.3** It is part of the cache key. New files give a new size or timestamp, so a new key and a reload.
  Without it, the hosted app kept showing old tables.
- **4.4** An ordinary spline can overshoot, so a cumulative curve could fall or go below zero. PCHIP keeps
  rising data rising. Do not read timing or peaks between the real points: that shape is invented.
- **4.5** At the tail only some bands are still observed. Re-weighting over those few would make the curve
  jump because the group changed, not the risk.
- **4.6** It keeps one chart alive across Streamlit reruns and animates only what changed, instead of
  redrawing.
- **4.7** About six months either way. "Around January 2010" is fair; "in January 2010" is not.
- **4.8** Any with a fixed claim. Examples: the title ("when mattered more than who"), "about a third",
  "roughly two thirds", "credit score is the only mix shift that matters much", and "about the same share"
  on prepayment. The numbers update; the words do not.

---

## 5. Architecture, tests and tooling

- **5.1** Logic takes a table and returns a table, so a rule can be tested on eight made-up loans. Mixed with
  file reading, each test would need files on disk.
- **5.2** Examples. Duplicate `loan_id`: loans counted twice in N and in events. Event after `last_mob`:
  defaults outside the observed window. `cutoff_mob` below `last_mob`: curve stops too early.
- **5.3** The `"01"` parsing bug (3.1).
- **5.4** Loan-level data cannot be shared, and small cases can be checked by hand. They miss what nobody
  imagined: messy dates, odd codes, outliers, size. C14 is a real example.
- **5.5** Lock file is current, `requirements.txt` matches, lint, notebooks have no outputs, tests. The
  notebook check protects licensing, because outputs can print loan rows.
- **5.6** What we ask for; the exact versions that resolved; a generated copy for pip users.
- **5.7** `.gitignore` on data, zips, text files and parquet (except the dashboard's); the nbstripout filter;
  the CI notebook check; the export column check; made-up test loans; a dashboard that reads aggregates.
- **5.8** Memory, first in the perf load and the big sort. Options: process by quarter, push the grouping into
  DuckDB or Polars, or cut the panel to needed columns earlier. The curve code itself can stay, since it
  works on one row per loan.

---

## 6. Challenges

- **C1** Compare with the dashboard. MOB 36: 5.07%, 9.07%, 1.19%, 0.98% for 2006, 2007, 2010, 2016.
- **C2** The four average to 9.07%, matching. It works because the quarters have equal loan counts (12,500).
  With unequal counts, weight by loans.
- **C3** Raw peaks: MOB 34 for 2006 and MOB 22 for 2007. Both are around May 2009. The hazard peaks later
  (January 2010) because it is smoothed and its denominator shrinks.
- **C4** Two tests fail: `test_default_flagger_thresholds` and `test_stage_01_output_feeds_stage_02`.
- **C5** `1 - product(1 - h)` against the real curve:

  | Year | MOB 36 | MOB 60 | Last month |
  |---|---|---|---|
  | 2006 | 6.4% vs 5.1% | 16.5% vs 10.5% | 40.5% vs 14.4% |
  | 2007 | 11.7% vs 9.1% | 20.3% vs 13.4% | 42.3% vs 16.5% |
  | 2010 | 1.5% vs 1.2% | 2.6% vs 1.8% | 9.5% vs 3.3% |
  | 2016 | 1.1% vs 1.0% | 6.1% vs 4.3% | 7.4% vs 4.7% |

- **C6** At 2016's mix, 2007 at MOB 36 is 6.53% on FICO, 9.75% on LTV and 7.05% on FICO x LTV. The two-way cut
  explains *less* than FICO alone because the LTV shift pushes the other way.
- **C7** The gap is 8.09 points.

  | Method | Mix | Share of gap |
  |---|---|---|
  | Mix valued at 2007 rates (used in the deck) | 2.54 points | 31% |
  | Mix valued at 2016 rates | 0.62 points | 8% |
  | Midpoint (Kitagawa decomposition) | 1.58 points | 20% |

  A sentence that survives all three: "FICO mix explains a minority of the gap, between 8% and 31% depending
  on how it is measured; most of it is something other than score."
- **C8** For example, <620 at 80-90 LTV (30.6%, 235 loans: 25% to 37%) overlaps <620 at >90 (33.8%, 281 loans:
  28% to 40%). In the 740+ row, 80-90 (6.7%) and >90 (7.6%) also overlap.
- **C9** Test all three thresholds on one made-up loan that passes through 02, 03 and 06. Check that loss codes
  and `RA` still count whatever the threshold.
- **C10** Numerator: original balance of loans that defaulted by m. Denominator: original balance of the
  vintage. With balances 100, 100, 100 and 300, and only the 300 defaulting, count gives 25%, balance 50%.
- **C11** Run `mask_missing_codes` before averaging, or 9999 enters the average score.
- **C12** The market's SMM uses *balance*, leaves out scheduled principal, and includes partial prepayments.
  This version counts loans fully paid off. Call it a loan-count proxy. Note too that defaulted loans leave
  this at-risk pool.
- **C13** `S(m) = product of (1 - h_all(k))`, then `F(m) = sum of S(k-1) x h_default(k)`. It equals the simple
  count when every loan is watched up to m or has already had an event. Censored loans (16 or 96) or loans
  past their own cut-off make them differ. This version is the Aalen-Johansen estimator.
- **C14** **Zero rows are True, out of 47,625.** The walkthrough promises a flagged COVID period. In
  `covid_mob_window` the end is the age of the *latest* loan in December 2021. A few loans first paid years
  after origination, so the end lands before the start and nothing is inside. For example, a 2007 vintage
  with one loan first paying in May 2012 gives a window from 158 to 116. The test uses two tidy loans, so
  it passes.

  There is a second question. The docstring says "some of its loans were in COVID", but earliest-loan start to
  latest-loan end is when *all* of them were. `charts.event_mob_window` uses the wider "any loan" version: MOB
  39 to 71 for 2016, against 50 to 60.

  Impact: `plots.plot_segment_curves` never draws its hatching. The dashboard and deck are **not** affected,
  because they compute their own window. Possible fix: use 1st and 99th percentiles of first payment
  date, as the horizon does; choose "any" or "all" on purpose; add a test with an outlier loan.
- **C15** Both stages build tables from only the years passed in, then **overwrite** the all-year curve files.
  They also overwrite the CSVs in `outputs/tables`. The dashboard then keeps only years listed in
  `config.YEARS`, so a 2012-only run leaves it with no years. Safer: add the year to `YEARS`, run stage 01 for
  that year, then stages 02 and 03 for all years. Possible fixes: merge with existing output, or refuse a
  partial run.
- **C16** `2099Q1`, because the pattern always adds "20". Map two-digit years above a pivot to 19xx.
- **C17** Some examples:
  - `segments.segment_curves` and `panel.add_cutoff_mob` say curves stop at the *youngest* loan; the code uses
    the 1st percentile.
  - Notebook 02 truncates at the *oldest* loan's `last_mob`, and its counts chart uses `default_rate` before
    it is defined.
  - The stage 03 walkthrough says COVID months are flagged (C14).
  - plan.md leans to a static Plotly page and lists stage 04 tables; the app is Streamlit and stage 04 is a stub.
  - The stage 03 walkthrough links weak 2006-07 lending to no-doc loans, but this dataset covers
    full-documentation loans (2.1).
- **C18** Simple version: new defaults from MOB 37 to 48, over loans still active after MOB 36 =
  `(2.90% - 0.98%) / (1 - 0.98% - 20.3%)` = about **2.4%**. (Censored loans are ignored: tiny.) Prepayment
  enters twice: it shrinks the base, and it removes loans during the year. MOB 39 to 71 overlaps COVID
  forbearance for this vintage, so the number reflects a one-off event and a reporting rule, not normal risk.
- **C19** Check yourself: is there one decision, does each number support it, and would the caveats change it?
  A reasonable line: limit *combinations* (low score with high LTV) instead of tightening each trait alone.

---

## 7. Interview questions

- **7.1** Share of loans written in one period that have defaulted by each age. It compares lending quality
  across periods at the same stage of life.
- **7.2** It is the usual regulatory backstop, late enough to filter out short-lived arrears and early enough
  to act on. It is a convention, so know how results move at 60 or 180.
- **7.3** Same numerator. Marginal divides by the original loans, hazard by those still at risk.
- **7.4** An event that stops the one you care about from happening. A loan that refinances cannot default.
- **7.5** At the same MOB, never at the end of each curve, and mix-adjusted if borrowers differ. Say which
  calendar periods each passed through.
- **7.6** CLTV as the leverage limit, since it sees second loans. In 2007, 4,887 loans had LTV above 90% but
  8,801 had CLTV above 90%.
- **7.7** Structure: question, data and its limits, one definition you had to defend, the finding with its range,
  what you would do next.
- **7.8** Mostly not score mix: that explains 8% to 31%, depending on method. Every band did 4 to 10 times worse
  than in 2016. "When" is a remainder, so it still includes unmeasured underwriting.
- **7.9** The `"01"` bug. Cover how it hid, how it was found, and the three guards added: text dtypes, a
  regression test, and an error when a year has no prepayments.
- **7.10** Model monthly default and prepayment hazards by age, borrower and macro variables; chain them with
  survival; run weighted scenarios; add staging, LGD, EAD and discounting. Then validate out of time.
- **7.11** Not enough evidence. MOB 12 is early and few loans have defaulted. Check mix, early arrears (30+ and
  60+), prepayment, the economy, and policy changes.
- **7.12** No. The share depends on the method, and the rest is a remainder, not a measured economic effect. You
  would need house prices and unemployment by region to support that claim.
- **7.13** The rise from 1.0% to 4.3% is real under the 90+ rule, but it lands in COVID forbearance. About 72% of
  2016's defaults came in that window, and only 95 of about 2,360 left through a loss event so far.
- **7.14** That changes the question to "of those who stayed, how many defaulted?" and makes high-prepayment
  vintages look worse for reasons unrelated to credit.
- **7.15** The level is uncertain (28% to 40%), the direction is not: neighbouring cells tell the same story.
  Use it as support for a limit on combinations, not as a price.
- **7.16** The method transfers: definitions, competing risks, mix. The rates do not. Prepayment, insurance,
  recourse and rate type all differ.
- **7.17** Strong candidates: "when" is never tested against house prices or unemployment; default ignores
  cures and severity; one-way mix adjustment depends on method; the sample excludes the riskiest products.
