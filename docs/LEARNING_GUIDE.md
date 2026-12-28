# Learning guide: understand this repo end to end

A working list of concepts, questions and challenges for this project, to go through with GitHub
Copilot. Answers are in [LEARNING_GUIDE_ANSWERS.md](LEARNING_GUIDE_ANSWERS.md): try first, then check.

**You understand the repo when you can do these four things without notes:**

1. Take a handful of raw loan-month rows and work out the vintage curve by hand.
2. Defend every definition: default, denominator, horizon, prepayment, bands.
3. Explain "2007 at 9.1%, or 6.5% at the 2016 FICO mix", and say what that number does *not* prove.
4. Trace any number on the dashboard back to the function that made it.

## Contents

| Part | What it covers |
|---|---|
| [0. How to use this](#0-how-to-use-this) | Route, setup, Copilot prompts |
| [1. Vintage mechanics](#1-vintage-mechanics) | From loan-months to curves, by hand. **Start here** |
| [2. Mortgage and credit concepts](#2-mortgage-and-credit-concepts) | The domain vocabulary |
| [3. Pipeline, stage by stage](#3-pipeline-stage-by-stage) | Stages 00 to 04: code questions |
| [4. Dashboard and deck](#4-dashboard-and-deck) | How results are shown |
| [5. Architecture, tests and tooling](#5-architecture-tests-and-tooling) | Why the repo is built this way |
| [6. Challenges](#6-challenges) | Hands-on, four levels |
| [7. Interview questions](#7-interview-questions) | Short, probing, and "defend it" |
| [8. Final check](#8-final-check) | Prove it to yourself |

---

## 0. How to use this

### If time is short

Do these in order and leave the rest for later.

1. **Mechanics:** all of Part 1, including both hand exercises (1.2 and 1.4).
2. **The finding:** 1.10 (mix adjustment), then challenges C6 and C7.
3. **The definitions:** the Part 2 table, then questions 3.1 to 3.12.
4. **Out loud:** the "defend it" questions in Part 7.

Parts 4 and 5 matter least for credit risk conversations and can wait.

### What you need

- The repo and `uv sync` (see the [README](../README.md)). Check it with `uv run pytest`.
- **No raw loan data is needed**, except where a task is marked **[raw data]**. The monthly curves are
  committed in `dashboard/data/*.parquet`, and the tests carry made-up loans.
- The other study notes: [stage 02 walkthrough](stage_02_walkthrough.md),
  [stage 03 walkthrough](stage_03_walkthrough.md) and [plan.md](../plan.md).

Load the committed curves like this (from the project root, for example in `uv run python`):

```python
import pandas as pd
seg = pd.read_parquet("dashboard/data/segment_curves.parquet")   # year x segment x MOB
vin = pd.read_parquet("dashboard/data/vintage_curves.parquet")   # quarterly vintage x MOB
year = seg[seg["segment_type"] == "all"]                         # whole-year curves
```

### Using Copilot well

- **Attach the files.** In VS Code Copilot Chat, type `#` and the file name, or drag the file into the
  chat. Every prompt below lists the files to attach.
- **Start a new chat per topic**, so old context does not leak in.
- **Make it quiz you.** Reading an explanation feels like learning; producing one is learning.
- **Check its claims** against the code, a test or a number. Ask "which line shows that?"
- **Never paste raw loan rows or notebook outputs containing them.** Freddie Mac's terms do not allow
  redistributing them. Keep employer data and code out too, and follow your employer's Copilot rules.

**Tutor prompt.** Paste this at the start of each chat:

```text
Act as a credit risk tutor. I am learning this repo, a mortgage vintage analysis in Python.
Rules:
- Ask me ONE question at a time and wait for my answer.
- If I am wrong, give a hint first. Give the answer only after my second try.
- Use the attached files as the source of truth. Quote the function or line you rely on.
- If the files do not answer something, say so instead of guessing.
- Use small numeric examples (10 loans or fewer) before any formula.
- Do not edit any files.
End each topic by asking me to explain it back in two sentences, then tell me what I missed.
```

**Marking prompt.** Use after answering a set of questions:

```text
Here are my answers to questions [numbers] in docs/LEARNING_GUIDE.md. Mark each one against
docs/LEARNING_GUIDE_ANSWERS.md and the code. For each: correct / partly / wrong, what is missing,
and one follow-up question an interviewer would ask. Be strict about definitions.
```

---

## 1. Vintage mechanics

This part is the method itself. It applies to any loan book, not just this one.

**Files to attach:** `src/freddie/panel.py`, `src/freddie/vintage.py`, `tests/test_vintage.py`

### 1.1 The whole idea on one page

```
loan-month panel      one row per loan per month       (about 3 million rows a year)
      |  label each month: age (MOB), default?, prepaid?, censored?
      v
loan table            one row per loan: FIRST event and the age it happened   (50,000 rows)
      |  count events by age, for each vintage
      v
event counts          vintage x MOB grid
      |  blank unobserved ages, running total, divide by loans originated
      v
vintage curve         F(m) = share of the ORIGINAL loans that defaulted by age m
```

Two decisions carry most of the meaning:

- **Line loans up by age, not by date.** Then a 2007 loan at month 24 is compared with a 2016 loan at
  month 24.
- **Divide by everyone you lent to.** Then the rate answers "of what we wrote, how much went bad?"

### 1.2 Hand exercise: from loan-months to a loan table

These rows are made up. The data ends in 200708. "ZBC" is the zero balance code, the reason a loan closed.

| Loan | First payment | Month: status (ZBC) |
|---|---|---|
| P1 | 200703 | 200703: 00, 200704: 01, 200705: 02, 200706: 03, 200707: 00, 200708: 00 (01) |
| P2 | 200704 | 200703: 00, 200704: 00, 200705: 00 (01) |
| P3 | 200704 | 200704: 00, 200705: XX, 200706: 02 (03) |
| P4 | 200705 | 200705: 00, 200706: 00, 200707: 00, 200708: 00 |

On paper, fill in one row per loan: `first_event`, `event_mob`, `last_mob`, `cutoff_mob`.
Rules: MOB = months from first payment to reporting month, **plus 1**, never below 0. Default is status
03 or higher, `RA`, or ZBC 02/03/09/15. Prepaid is ZBC 01. Default wins if it came first.

- [ ] **1.2a** What is each loan's outcome and event age?
- [ ] **1.2b** P1 caught up and then paid off in full. Why is it still a default?
- [ ] **1.2c** P3 was never 90 days late. Why is it a default?
- [ ] **1.2d** P2 left the data at MOB 2. Why is its `cutoff_mob` 5?

### 1.3 Event definitions

A curve is only as good as its event definition. This repo gives each loan **one** first event:

| Event | Trigger | What it means for the curve |
|---|---|---|
| Default | 90+ DPD, `RA`, or a loss code | Counts in the numerator from that age onward |
| Prepaid | ZBC 01, not already defaulted | Never a default. Stays in the denominator |
| Censored | ZBC 16 or 96, not already defaulted | We stop watching. Stays in the denominator |
| Open | None of these by the data cut-off | Still running |

- [ ] **1.3a** Default is *absorbing*. Draw what the curve could do if cured loans were taken back out.
- [ ] **1.3b** Which way would the curve move under 60+ DPD? Under 180+ DPD? Under "loss events only"?
- [ ] **1.3c** What is the difference between *ever* 90+ and *currently* 90+? Which would you use for
  portfolio monitoring, and which for a vintage curve?

### 1.4 Hand exercise: from a loan table to a curve

One vintage of 10 loans:

| Loan | First event | Event MOB | Last MOB | Cutoff MOB |
|---|---|---|---|---|
| L1 | default | 3 | 3 | 8 |
| L2 | default | 5 | 8 | 8 |
| L3 | prepaid | 2 | 2 | 8 |
| L4 | prepaid | 4 | 4 | 8 |
| L5 | prepaid | 4 | 4 | 8 |
| L6 | prepaid | 6 | 6 | 8 |
| L7 | censored | 5 | 5 | 8 |
| L8 | open | - | 8 | 8 |
| L9 | open | - | 8 | 8 |
| L10 | open | - | 7 | 7 |

For each MOB from 1 to 8, fill in: new defaults, cumulative default rate, marginal rate, loans at risk
at the start of the month, and hazard. Then:

- [ ] **1.4a** What is F(6), the cumulative default rate at MOB 6?
- [ ] **1.4b** At MOB 5, why is the hazard bigger than the marginal rate?
- [ ] **1.4c** Where does the curve stop, and which loan decides that?
- [ ] **1.4d** Work out `1 - (1 - h3)(1 - h5)`, using the hazards at MOB 3 and 5. Why is it higher than
  F(6)?

Check your table by running the repo's own functions on it:

```text
Attached: src/freddie/vintage.py and docs/LEARNING_GUIDE.md. Write a short throwaway script that builds
the 10-loan table from section 1.4 with a vintage column set to "2007Q1", then prints cumulative_rate,
marginal_rate, loans_at_risk and hazard_rate side by side. Do not change any repo files.
Then ask me to explain each column before you do.
```

### 1.5 The clock: loan-age alignment

- **MOB** is the loan's age. Aligning on MOB lets you compare vintages at the same stage of life.
- **Calendar time** lines loans up by date. It shows shocks that hit every vintage at once.
- **Age, period, cohort.** Three effects are tangled together: seasoning (age), the economy (calendar
  period) and underwriting (vintage). They are linked exactly: calendar date = origination date + age.
  So you cannot fully separate all three from the curves alone, without an extra assumption.

- [ ] **1.5a** Why does the repo compute MOB from dates instead of using Freddie Mac's `loan_age`?
- [ ] **1.5b** What does the "+1" do? What sits at MOB 0?
- [ ] **1.5c** Default hazard for 2006 peaks near MOB 42 and for 2007 near MOB 30 (6-month average). What
  do they have in common, and what does it say about age versus calendar?
- [ ] **1.5d** Why can a default curve barely move in the first three months?

### 1.6 The denominator

`F(m) = defaults by age m / all loans originated`. The denominator is fixed on day one.

| Denominator | Question it answers |
|---|---|
| All loans originated | Of what we wrote, how much has gone bad? (vintage curve) |
| Loans still active at the start of the month | How risky is a loan that got this far? (hazard) |
| Original balance | Of the *dollars* we wrote, how much went bad? (UPB-weighted) |

- [ ] **1.6a** Someone removes prepaid loans from the denominator. Which vintages change most, and in
  which direction?
- [ ] **1.6b** When would a balance-weighted curve sit above the count-weighted one?

### 1.7 Cumulative, marginal and hazard

| Measure | Formula | Shape | Use |
|---|---|---|---|
| Cumulative | F(m) | Only rises | Compare vintages at a fixed age |
| Marginal | F(m) - F(m-1) | Rises then falls | When the book's defaults arrive |
| Hazard | defaults in m / at risk at start of m | Can stay high late in life | Risk of a surviving loan; input to PD |

- [ ] **1.7a** 1,000 loans, 350 still active at the start of MOB 40, 7 default that month. Give the
  marginal rate and the hazard.
- [ ] **1.7b** The marginal rate falls late in life. Give two different reasons, and say which measure
  tells them apart.
- [ ] **1.7c** Why is the dashboard's hazard a 6-month average? What does that hide?
- [ ] **1.7d** A hazard spikes at MOB 200. What do you check before saying risk rose?

### 1.8 Competing risks

A loan that prepays can never default. Each loan leaves by **one** door first. So:

- F(m) here is a **cumulative incidence**: the real-world share that defaults, given that people prepay.
- Treating prepayment as censoring and using `1 - product(1 - h)` answers a different, hypothetical
  question: what if nobody could prepay, and those who left were just as risky as those who stayed?
- To build F from hazards correctly, weight each month's default hazard by the share still active:
  `F(m) = sum over k up to m of S(k-1) x h_default(k)`, where S falls for *every* type of exit.

- [ ] **1.8a** Why can default + prepaid + censored never pass 100%?
- [ ] **1.8b** For the 2007 vintage at MOB 221, the wrong formula gives about 42% and the real curve
  about 16.5%. Why is the gap so large by then, and small at MOB 36?
- [ ] **1.8c** Falling interest rates cause a refinance wave. What happens to the cumulative default
  curve, even if no borrower's risk changed? What might happen to the average quality of who is left?

### 1.9 Censoring and the horizon

The data stops on one date, so young vintages have been watched for less time.

- **Administrative censoring:** an open loan at the cut-off. We know it survived this far, no more. The
  repo calls the resulting short curves "right truncation", the usual vintage-analysis name.
- **Horizon:** where a curve stops. The repo uses the age by which **99%** of the vintage has been
  observed (the 1st percentile of `cutoff_mob`).
- **Blank is not flat.** Beyond the horizon the value is missing, not "no more defaults".

- [ ] **1.9a** Three rules were considered: oldest loan, youngest loan, 1st percentile. What goes wrong
  with each of the first two?
- [ ] **1.9b** Why use `cutoff_mob` rather than `last_mob`?
- [ ] **1.9c** Why compare vintages at MOB 36, not at the end of each curve?
- [ ] **1.9d** Loans censored by code 16 or 96 stay in the denominator. Which way does that push the
  rate? Why is it acceptable here?

### 1.10 Mix adjustment: who versus when

A year's rate is the average of its band rates, weighted by its mix:

`rate = sum over bands of (share of loans in band x default rate in band)`

Keep 2007's band rates, swap in 2016's shares, and you get "2007 with 2016's borrowers".

| FICO band | 2007 share | 2016 share | 2007 default at MOB 36 | 2016 default at MOB 36 |
|---|---|---|---|---|
| <620 | 4.33% | 0.44% | 24.87% | 5.91% |
| 620-679 | 19.07% | 8.31% | 18.17% | 3.92% |
| 680-739 | 30.63% | 29.44% | 10.07% | 1.43% |
| 740+ | 45.90% | 61.81% | 3.14% | 0.33% |

(38 loans from 2007 have no score and are left out, so the 2007 column adds to 99.9%.)

- [ ] **1.10a** With a calculator, get 2007's actual rate (9.07%) and its rate at the 2016 mix (6.53%).
- [ ] **1.10b** What share of the 2007 to 2016 gap does the FICO mix explain?
- [ ] **1.10c** Now go the other way: 2016's rates with 2007's mix. What share does mix explain this time?
  Why is the answer so different?
- [ ] **1.10d** The remainder is labelled "when". List everything hiding in it besides the economy.
- [ ] **1.10e** Re-weighting on LTV moves 2007 *up*. How?

**Section prompts**

```text
Attached: src/freddie/panel.py, src/freddie/vintage.py, tests/test_vintage.py.
Quiz me on vintage mechanics in this order: MOB alignment, first event, denominator, horizon,
cumulative vs marginal vs hazard, competing risks. For each, invent a 5-loan example that differs from
the ones in the tests, ask me to compute the answer by hand, then check me with the repo's logic.
```

```text
Attached: src/freddie/vintage.py. Play a sceptical model validator. Challenge one assumption in
cumulative_rate at a time (denominator, first event only, 1st percentile horizon, censored loans).
I must defend it or concede. After each, tell me how strong my defence was and what evidence would help.
```

---

## 2. Mortgage and credit concepts

Say each one in a sentence, then say where it shows up in the repo. Tick it when you can do both.

| | Concept | Be able to say | Where |
|---|---|---|---|
| [ ] | Vintage / cohort | Loans written in the same period, tracked as a group | `panel.vintage_quarter` |
| [ ] | Conforming loans, Freddie Mac's role | Freddie buys loans that meet its rules, so this is not the whole market | deck "Caveats" |
| [ ] | Delinquency buckets, DPD | 00, 01, 02, 03: how status counts missed payments | `panel.default_flagger` |
| [ ] | Default, 90 DPD backstop | Why Basel and APRA use 90 days; "unlikely to pay" as the other limb | stage 02 walkthrough |
| [ ] | Cure and re-default | Catching up after default, and why curves here ignore it | `default_flag_absorbing` |
| [ ] | Loan modification | Changed terms; restarts `loan_age` | `panel.add_mob` |
| [ ] | REO, short sale, third-party sale, note sale | The different ways a bad loan ends | `config.DEFAULT_ZBC` |
| [ ] | Prepayment | Sale or refinance; driven by rates, equity and credit access | `panel.prepay_flag` |
| [ ] | SMM and CPR | Monthly and annualised prepayment of the balance still active | not built, see C12 |
| [ ] | Seasoning | Default risk rises from near zero, peaks, then eases | the hazard chart |
| [ ] | FICO score | Rank-orders risk; it is a score, not a PD | `config.SCORE_BANDS` |
| [ ] | LTV and CLTV | First loan vs all loans, over property value; equity as the buffer | `config.LTV_BANDS` |
| [ ] | Piggyback second | 80/20 lending: LTV 80 hides CLTV 100 | `segments.add_segments` |
| [ ] | Mortgage insurance at 80% | Why many loans sit exactly on LTV 80 | `segments.band_numeric` |
| [ ] | DTI | US: monthly payments / monthly income. APRA: total debt / annual income | stage 03 walkthrough |
| [ ] | Cash-out vs rate/term refinance | Taking equity out vs changing the terms | `config.CATEGORY_LABELS` |
| [ ] | HARP and relief refinance | Refinancing with little equity; explains many missing DTIs in 2010 | notebook 03 summary |
| [ ] | Channel | Retail, broker, correspondent: who found the borrower | `config.CATEGORY_LABELS` |
| [ ] | Rank-ordering | A useful driver sorts risk the same way in every year | stage 03 walkthrough |
| [ ] | Risk layering | Weak traits stacking on one loan | `score_x_ltv` cut |
| [ ] | Double trigger | Trouble paying *and* no equity: why falling prices matter | your own words |
| [ ] | COVID forbearance | Payment holidays reported as delinquency, so 90+ is not all credit loss | `config.COVID_START` |
| [ ] | PD, LGD, EAD, expected loss | EL = PD x LGD x EAD; this repo covers only the default part | plan.md "Parked" |
| [ ] | 12-month vs lifetime PD, IFRS 9 stages | Which one a stage 1 or stage 2 loan needs | plan.md "Parked" |
| [ ] | Through-the-cycle vs point-in-time | Does the estimate move with the economy? | link to 1.5 |
| [ ] | US vs Australia | 30-year fixed vs mostly variable; MI vs LMI; serviceability buffer | plan.md section 5 |

**Questions**

- [ ] **2.1** The dataset covers fixed-rate, fully amortising, full-documentation loans that Freddie Mac
  bought. Which famous 2006-07 products are missing? What does that do to a claim about "the crisis"?
- [ ] **2.2** The sample has 50,000 loans for every year. Why must you not add the four years together
  and call it "the portfolio default rate"?
- [ ] **2.3** 740+ borrowers from 2007 defaulted (3.1%) about as often as 620-679 borrowers from 2016
  (3.9%). What does that say about setting policy on score alone?
- [ ] **2.4** For an Australian lender, which parts of this method carry over unchanged and which need
  new definitions?

```text
Quiz me on mortgage credit risk, using the table in Part 2 of docs/LEARNING_GUIDE.md (attached).
Pick concepts at random. For each: ask me to define it, then to give an example where getting it wrong
would change a decision at a lender. Mix in US vs Australian differences. Keep score.
Flag anything you are unsure of so I can check it against a primary source.
```

---

## 3. Pipeline, stage by stage

For each stage, know four things: what goes in, what comes out, the riskiest line, and the test that
protects it.

### Stage 00: load and trim

**Files:** `src/freddie/load.py`, `src/freddie/config.py`, `tests/test_load.py`, `notebooks/00_load_and_trim.ipynb`

**Concepts:** pipe-delimited files with no header, dtypes on read, codes vs numbers, `usecols`, Parquet,
context managers, nullable `Int64`.

- [ ] **3.1** Why does reading `"01"` as a category break the whole project without an error?
- [ ] **3.2** Where does `open_raw` look for files, and in what order? Why is it a context manager?
- [ ] **3.3** `load_perf` uses `usecols` but `load_orig` does not. Why does it matter more for perf?

```text
Attached: src/freddie/load.py, src/freddie/config.py, tests/test_load.py.
Walk me through test_codes_keep_their_leading_zeros. Ask me to predict what would happen to
first_event for every prepaid loan if zero_balance_code were read as a number. Then ask me what other
columns could have the same problem, and check my list against config.py.
```

### Stage 01: build the panel

**Files:** `src/freddie/panel.py`, `tests/test_panel.py`, `notebooks/01_build_panel.ipynb`

**Concepts:** `groupby` + `cummax`, `np.select` priority, `map` as a lookup, first event, vectorised dates.

- [ ] **3.4** What breaks if `default_flag_absorbing` sorts by `loan_age` instead of `mob`?
- [ ] **3.5** `prepay_flag` checks `default_flag_absorbing == 0`. Which loan from 1.2 needs that?
- [ ] **3.6** `default_flagger` compares strings: `status >= "03"`. Why is that safe here, and what input
  would break it?
- [ ] **3.7** What does `loss_code_exits_without_90dpd` measure, and what do
  `outputs/tables/loss_code_check_*.csv` say about the code 15 decision?

```text
Attached: src/freddie/panel.py, tests/test_panel.py. Take me through build_panel one function at a
time. Before each function, show me 3 to 5 made-up input rows and ask me to write the output rows.
Then compare my rows with what the code does and explain any difference.
```

### Stage 02: vintage curves

**Files:** `src/freddie/vintage.py`, `src/freddie/stages.py`, `tests/test_vintage.py`, `docs/stage_02_walkthrough.md`

**Concepts:** `unstack`, `reindex`, numpy broadcasting, `cumsum`, reverse running totals, long vs wide.

- [ ] **3.8** In `cumulative_rate`, name the line that does each step: count, fill, truncate,
  accumulate, divide.
- [ ] **3.9** `truncate_to_observed` compares a column vector with a row vector. What shape comes out?
- [ ] **3.10** Explain `exits[::-1].cumsum()[::-1]` in `loans_at_risk` using the 1.4 loans.
- [ ] **3.11** Every function takes a `cohort` argument. What did that make possible in stage 03?

```text
Attached: src/freddie/vintage.py, tests/test_vintage.py. Using the fixture in test_vintage.py, print the
intermediate grid after each step of cumulative_rate for me to study, in a throwaway script. Then hide
the output, ask me to predict one changed cell if loan B had defaulted at MOB 2 instead of prepaying.
```

### Stage 03: segment analysis

**Files:** `src/freddie/segments.py`, `tests/test_segments.py`, `notebooks/03_segment_analysis.ipynb`, `docs/stage_03_walkthrough.md`

**Concepts:** `pd.cut` edges, sentinel values, validated joins, small samples, mix weighting.

- [ ] **3.12** What would a credit score of 9999 do to the 740+ band? And a DTI of 999?
- [ ] **3.13** Move LTV 80 from "60-80" to "80-90". Which band's rate changes most, and why?
- [ ] **3.14** `join_traits` raises an error on unmatched loans. What would a silent left join do instead?
- [ ] **3.15** Why are the top 10 states picked across all years together?
- [ ] **3.16** <620 with LTV >90 in 2007: 33.8% on 281 loans. Give a rough 95% interval. Would you set a
  policy limit on it?

```text
Attached: src/freddie/segments.py, tests/test_segments.py, outputs/tables/segment_fixed_mob_cum_default.csv.
Ask me to read the credit_score and ltv rows for 2007 and 2016 at MOB 36 and answer: does each driver
rank-order in both years, did the gap widen, and is the difference mix or performance?
Push back whenever I claim a cause that the table cannot show.
```

### Stage 04: export for the dashboard

**Files:** `notebooks/04_export_for_dashboard.ipynb`, `src/freddie/export.py`, `scripts/export_dashboard_data.py`, `plan.md` (section 3, stage 04)

- [ ] **3.17** Stage 04 was planned but never built as designed. What does its job today, and which
  planned table is still missing?
- [ ] **3.18** How does `export_dashboard_data.py` stop loan-level data from being published?

```text
Attached: plan.md, src/freddie/export.py, scripts/export_dashboard_data.py, dashboard/data.py.
Compare what plan.md says stage 04 should produce with what the dashboard really reads.
Ask me what I would still build, what I would drop, and why. Do not write code yet.
```

---

## 4. Dashboard and deck

**Files:** `dashboard/app.py`, `dashboard/data.py`, `dashboard/charts.py`, `dashboard/smooth.py`,
`dashboard/theme.py`, `presentation/findings.qmd`, `presentation/deck.py`

**Concepts:** Streamlit reruns, caching and cache keys, fallback data sources, monotone interpolation,
custom components, computed text, one theme for two outputs.

- [ ] **4.1** Trace the 2007 value at MOB 36 from `segment_curves.parquet` to the pixel. Name each function.
- [ ] **4.2** `data.load` has three possible sources. In what order, and how do you know which is in use?
- [ ] **4.3** Why does `get_data` take a `sig` argument it never uses in its body?
- [ ] **4.4** In sample mode, months between MOB 12/24/36/60 are filled by `pchip`. Why not an ordinary
  cubic spline? What must you not read from those months?
- [ ] **4.5** `mix_adjusted_curve` stops once less than 95% of the target mix is observed. Why?
- [ ] **4.6** What does `smooth.py` do that `st.plotly_chart` does not?
- [ ] **4.7** Calendar charts place every loan at mid-year. How wrong can a peak date be?
- [ ] **4.8** The deck computes its numbers in `deck.facts`. Which of its *sentences* could still become
  wrong if the data changed?

```text
Attached: dashboard/app.py, dashboard/data.py, dashboard/charts.py. I click "Mix-adjust to vintage 2016"
with "FICO" selected. Ask me to list, in order, every function that runs and what it returns.
Correct my trace, then ask what changes if I switch the measure to Default hazard.
```

```text
Attached: presentation/findings.qmd, presentation/deck.py. Act as a chief risk officer who has seen
these slides. Ask me five hard questions, one at a time, about the headline claim, the COVID caveat
and the sample. After each answer, tell me which number on the slides supports or weakens it.
```

---

## 5. Architecture, tests and tooling

**Files:** `src/freddie/stages.py`, `pipeline/run_all_years.py`, `.github/workflows/ci.yml`,
`pyproject.toml`, `.gitignore`, `.gitattributes`, `scripts/check_notebooks_clean.py`

- [ ] **5.1** Why is the credit logic (`panel`, `vintage`, `segments`) kept apart from file handling
  (`stages`)? What would be harder to test otherwise?
- [ ] **5.2** `validate_loan_table` checks eight kinds of problem. Pick three and say what wrong number
  each would cause.
- [ ] **5.3** Stage 01 raises an error if a year has no prepaid loans. Which past bug is that guarding against?
- [ ] **5.4** Why are tests built on made-up loans? What kind of bug can they never catch?
- [ ] **5.5** List what CI checks. Which check protects data licensing rather than code quality?
- [ ] **5.6** What are `pyproject.toml`, `uv.lock` and `requirements.txt` each for?
- [ ] **5.7** The repo is public. Name every guard that keeps loan rows out of it.
- [ ] **5.8** How would you run this on the full dataset instead of the 50,000-loan samples? What runs out first?

```text
Attached: src/freddie/stages.py, src/freddie/vintage.py, pipeline/run_all_years.py, .github/workflows/ci.yml.
Act as a senior engineer reviewing this design. Ask me why it is structured this way, one question at a
time: separation of logic and IO, validation, idempotency, testing, failure modes. Then ask me what I
would change first to make it a scheduled production job.
```

---

## 6. Challenges

Work in a branch or a scratch file. For each one: **write down your prediction first**, then build, then
check. Ask Copilot for hints before code.

### Level 1: read and reproduce

- [ ] **C1. Rebuild a curve.** Using only `year` (section 0), plot cumulative default for all four years
  with matplotlib. Add MOB 12/24/36/60 markers.
- [ ] **C2. Reconcile.** Show that the four 2007 quarters in `outputs/tables/fixed_mob_cum_default.csv`
  average to the 2007 yearly rate at MOB 36. When would a plain average be wrong?
- [ ] **C3. Marginal from cumulative.** Get the marginal default rate from the committed cumulative
  curve. At which MOB does it peak for 2006 and 2007? Convert both to calendar dates.
- [ ] **C4. Break it on purpose.** Change `>= "03"` to `>= "02"` in `panel.py`. Predict which tests fail,
  run them, then undo the change.

### Level 2: apply the mechanics

- [ ] **C5. The competing-risk trap.** From `default_hazard_rate`, compute `1 - (1 - h).cumprod()` for
  each year. Compare it with the real curve at MOB 36, 60 and the last month. Explain the pattern.
- [ ] **C6. Mix adjustment from scratch.** Reproduce 6.5% without calling `mix_adjusted_curve`. Then
  repeat with LTV and with score x LTV.
- [ ] **C7. Is it really "a third"?** Split the 2007 to 2016 gap three ways: mix valued at 2007 rates, mix
  valued at 2016 rates, and the midpoint of the two. Rewrite the headline sentence so it stays true
  under all three.
- [ ] **C8. Error bars.** Add 95% Wilson intervals to the 2007 FICO x LTV grid at MOB 36. Which
  neighbouring cells can you not tell apart?

### Level 3: extend the repo

- [ ] **C9. Default definition switch.** Add a parameter for the DPD threshold (60, 90, 180) through
  `default_flagger` and `build_panel`, keeping 90 as the default. Write the tests first.
  **[raw data]** to see the effect on real curves.
- [ ] **C10. Balance-weighted curve.** plan.md asks for a UPB-weighted default rate and it does not
  exist. Write `cumulative_rate_weighted` and test it on made-up loans where a big loan defaults.
- [ ] **C11. The missing table.** Build the planned `vintage_summary`: default at MOB 12/24/36/60, peak
  marginal MOB, average score, LTV and DTI. Keep 9999 and 999 out of the averages. **[raw data]** to run it.
- [ ] **C12. SMM and CPR.** Reuse `hazard_rate` with `event="prepaid"`, then annualise it:
  `CPR = 1 - (1 - SMM)^12`. How does this loan-count version differ from the market's balance version?
- [ ] **C13. Hazards back to a curve.** Write a function that rebuilds F(m) from the default hazard and the
  all-exit hazard. Prove on a toy book that it matches `cumulative_rate`. When would they differ?

### Level 4: investigate and judge

These have real, non-obvious answers. Find the evidence before you look them up.

- [ ] **C14. The COVID flag.** In `segment_curves.parquet`, count how many rows have
  `covid_period == True`. Is that what the stage 03 walkthrough promises? Find the cause in
  `segments.py`, explain why the test passes, and propose a fix.
- [ ] **C15. One year at a time.** The README suggests `run_all_years.py --years 2012`. Read
  `run_stage_02`, `run_stage_03` and `dashboard/data.py`. What happens to the other years' curves, and
  to the dashboard? Do not run it on your real outputs.
- [ ] **C16. A 1999 loan.** What does `vintage_quarter` return for `F99Q10000001`? Fix it with a test.
- [ ] **C17. Docs vs code.** Find three places where a docstring, notebook or walkthrough no longer
  matches the code. Hint: start with where curves stop.
- [ ] **C18. Lifetime PD.** For a 2016 loan that is still active at MOB 36, estimate the probability that
  it defaults in the next 12 months. Say which hazards you need, how prepayment enters, and why the
  COVID window makes this estimate a poor forecast.
- [ ] **C19. One-page memo.** Write to a credit committee: "What the 2007 vintage should change about our
  lending limits." One recommendation, three numbers, two caveats. Notebook 03 still has this
  paragraph marked *to write*.

```text
I am working on challenge [number] in docs/LEARNING_GUIDE.md (attached, with the files it names).
Do not give me the solution. First ask me for my prediction and my plan. Give one hint at a time when I
ask. When I have working code, review it for correctness, edge cases (missing values, unobserved MOBs,
small cohorts) and tests, then ask me what would convince a sceptical reviewer.
```

---

## 7. Interview questions

**Thirty seconds each**

- [ ] **7.1** What is a vintage curve, and what is it for?
- [ ] **7.2** Why 90 days past due?
- [ ] **7.3** Marginal default rate or hazard rate: what is the difference?
- [ ] **7.4** What is a competing risk? Give the mortgage example.
- [ ] **7.5** How do you compare a 2016 vintage with a 2007 vintage?
- [ ] **7.6** LTV or CLTV: which would you put in policy, and why?

**Two minutes each**

- [ ] **7.7** Walk me through your project: question, data, method, finding, limits.
- [ ] **7.8** Was 2007 bad because of who was lent to, or when?
- [ ] **7.9** Tell me about a bug you found that produced believable but wrong numbers.
- [ ] **7.10** How would you turn this into a lifetime PD model for IFRS 9?
- [ ] **7.11** Your newest vintage looks better than last year's at MOB 12. Is underwriting improving?

**Defend it**

- [ ] **7.12** "Mix explains a third. So two thirds is the economy." Do you agree?
- [ ] **7.13** "2016 is a bad vintage: defaults quadrupled between MOB 36 and 60." Respond.
- [ ] **7.14** "Prepaid loans are gone. Take them out of the denominator."
- [ ] **7.15** "Your worst segment is 281 loans. Why should I care?"
- [ ] **7.16** "This is a US dataset from Freddie Mac. Why is it relevant to our book?"
- [ ] **7.17** What is the weakest part of this analysis, and what would you do about it?

```text
Interview me for a senior credit risk role about this project. Attached: README.md,
docs/stage_02_walkthrough.md, docs/stage_03_walkthrough.md, presentation/findings.qmd.
Ask one question at a time, starting with "walk me through your project". Follow up on anything vague.
Interrupt if I go past two minutes of text. At the end, score me on method, judgement and clarity,
quote my weakest answer, and show how to improve it.
```

---

## 8. Final check

- [ ] Redo exercise 1.4 on a blank page, with different numbers that Copilot makes up.
- [ ] Draw the pipeline from memory: files, functions, outputs.
- [ ] Explain the mix-adjusted result to someone outside credit, without the words "vintage" or "cohort".
- [ ] Name three weaknesses of the analysis before anyone asks.
- [ ] Say what you would build next, and which decision it would improve.
