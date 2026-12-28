# Interview guide: the concepts, the project, and what to say

For explaining this project to someone who knows credit risk. Everything here can be read without
running any code.

| If you want | Go to |
|---|---|
| The pitch and the numbers to memorise | [1](#1-the-project-in-two-minutes) |
| Every financial concept behind the project | [2](#2-the-concepts) |
| The caveats an interviewer will probe | [3](#3-the-caveats-to-raise-before-they-do) |
| How the project is built | [4](#4-how-the-project-is-set-up) |
| Likely questions with spoken answers | [5](#5-likely-questions-with-model-answers) |
| How to do the same analysis in Excel | [EXCEL_RECIPE.md](EXCEL_RECIPE.md) and [the workbook](../excel/vintage_analysis_practice.xlsx) |

`LEARNING_GUIDE.md` (added by pull request 20) is the drill book: hand exercises, code questions and
challenges. This guide is what you say out loud. Where the two overlap, the numbers are the same.

---

## 1. The project in two minutes

**One sentence.** I tracked 200,000 US mortgages month by month to see how default builds up as loans
age, and how much of a bad year is down to who was lent to and how much to when.

**Two minutes.**

> I used Freddie Mac's public loan-level sample: 50,000 loans from each of 2006, 2007, 2010 and 2016.
> I grouped loans by the year they were written, lined them up by age instead of by date, and measured
> what share of the original loans had gone 90 days past due by each month.
>
> By month 36, 9.1% of the 2007 loans had defaulted, against 1.0% of the 2016 loans. The obvious question
> is whether 2007 simply lent to weaker borrowers. So I re-weighted 2007 to 2016's credit score mix. That
> brings 9.1% down to 6.5%. Borrower scores explain a minority of the gap, somewhere between 8% and 31%
> depending on how you measure it. Most of it is something else: falling house prices, unemployment, and
> underwriting that a credit score doesn't capture.
>
> The practical lesson is that a score cut-off does not fix the level of risk. The same score band
> defaulted four to ten times as often in 2007 as in 2016. So I'd want limits on combinations, such as
> low score with high LTV, and stress tests alongside the scorecard.

**Numbers worth memorising**

| | 2006 | 2007 | 2010 | 2016 |
|---|---|---|---|---|
| Default by month 36 | 5.1% | **9.1%** | 1.2% | **1.0%** |
| Default by month 60 | 10.5% | 13.4% | 1.8% | 4.3% (COVID) |
| Prepaid by month 60 | 55% | 56% | 55% | 54% |
| Share of loans at FICO 740+ | 45% | 46% | 72% | 62% |

- 2007 at the 2016 score mix: **6.5%**.
- Worst corner of 2007, FICO under 620 with LTV above 90%: **33.8%**, on only 281 loans.
- 2006 and 2007 defaults both peak around **January 2010**, at different loan ages. Same date, different
  age: that points at the economy.

---

## 2. The concepts

Each entry has the idea, how this project uses it, and the trap to avoid.

### 2.1 Vintage analysis

**Vintage (or cohort).** Loans written in the same period, followed as one group. Here it is the
origination year, or quarter for the finer view.
*Trap:* a portfolio-wide default rate mixes old and new loans. If lending grows fast, new loans have not
had time to go bad, so the total rate looks healthy while quality falls. Vintages remove that illusion.

**Months on book (MOB).** The loan's age. The month the first payment is due is MOB 1.
*In the project:* worked out from dates. Freddie Mac's own `loan_age` field restarts when a loan is
modified, which would put a troubled loan's history out of order.

**Vintage curve.** For each age, the share of the *original* loans that have defaulted so far. It only
goes up. A steeper curve means faster losses, and a higher curve means more of them.

**Seasoning.** Default is rare early on, because borrowers were just checked and must miss several
payments first. It climbs over the first few years, then eases.
*Trap:* a young vintage always looks good. Compare vintages at the same MOB, never at their latest point.

**Age, period and cohort.** Three things move default: the loan's age, the date on the calendar, and
the quality of the lending. Date = origination + age, so the three are locked together and curves alone
cannot fully separate them. *This is the honest limit of any vintage analysis.*

**Right truncation (young vintages are only part observed).** The data stops on one date. Past the age
a vintage could have reached, the curve must stop, not run flat. A flat line says "no more defaults"; a
blank says "we don't know yet".
*In the project:* a curve stops once fewer than 99% of its loans could have reached that age. An
earlier "youngest loan" rule let one odd loan cut a whole curve short.

### 2.2 Default and delinquency

**Days past due (DPD) and buckets.** Status 0 is current or under 30 days, 1 is 30 to 59, 2 is 60 to 89,
3 is 90 to 119. "Roll rate" is the share that moves from one bucket to the next.

**Default.** In this project: the first time a loan reaches 90+ DPD, or the lender takes the property,
or the loan closes through a loss event. 90 days matches the backstop used by Basel and by APRA's
APS 220. The other half of the regulatory definition is **unlikely to pay**: you believe the borrower
won't repay in full, even if they aren't yet 90 days late.
*Trap:* default is a *definition*, not a fact of nature. At 60 days the curve is higher and earlier; at
180 it is lower and later. Try it on the workbook's Settings sheet.

**Absorbing default.** Once defaulted, always counted as defaulted, even if the borrower catches up.
That keeps the curve meaning "share that ever defaulted".

**Cure.** A defaulted loan that recovers. Ignoring cures is fine for a default curve, but it matters for
losses, because a cured loan may cost little. APS 220 asks for at least 90 days of on-time payments
before an exposure can return to performing, and six months if it was restructured.

**Ways a bad loan ends.** *Short sale:* sold for less than the debt, with the lender's agreement.
*Third-party sale:* someone else buys it at the foreclosure auction. *REO:* nobody does, so the lender
owns the property and sells it later. *Note sale:* the lender sells the loan itself. *Charge-off:* the
balance is written off.

**Forbearance and hardship.** An agreed pause or cut in payments. The loan may still be reported as
delinquent, so arrears can jump without the same jump in losses.

**Modification.** Permanently changed terms, such as a lower rate or longer term, to keep the loan alive.

### 2.3 Prepayment and competing risks

**Prepayment.** The loan is paid off early, usually by selling or refinancing. US loans are mostly
30-year fixed with little or no exit cost, so when rates fall, people refinance in waves.

**Refinance incentive.** The gap between the borrower's rate and today's rate. Whether they can act on
it depends on equity and credit score: strong borrowers leave first and weaker ones stay ("burnout").

**Competing risk.** A loan that prepays can never default. Prepayment does not just hide the default, it
prevents it. So prepaid loans stay in the denominator.
*Trap:* if you treat prepaid loans as merely "lost from view" and chain the monthly rates together, you
overstate default. For 2007 at month 60 that shortcut gives 20.3%; the true share is 13.4%.

**Censoring.** We stop watching a loan for a reason that tells us nothing about credit. Here: loans moved
into reperforming loan securities (code 16) and loans removed for an underwriting or servicing defect
(code 96). Both are rare.

**SMM and CPR.** The market's prepayment measures: the share of the balance prepaying in a month, and
the same thing annualised, `CPR = 1 - (1 - SMM)^12`. The project counts loans, not balance, so its
prepayment rate is a relative of these, not the same thing.

### 2.4 Three ways to state a default rate

Take 1,000 loans. By month 40 only 350 are still active, and 7 of them default that month.

| Measure | Sum | Answer | Question it answers |
|---|---|---|---|
| Cumulative | all defaults so far / 1,000 | e.g. 9% | How much of what we wrote has gone bad? |
| Marginal | 7 / 1,000 | 0.7% | How much of the book went bad this month? |
| Hazard | 7 / 350 | 2.0% | How risky is a loan that got this far? |

*Trap:* a falling marginal rate can mean loans got safer, or just that few are left. The hazard tells you
which. The hazard is also what a PD model estimates.

### 2.5 Who gets the loan: underwriting measures

**FICO score.** A US credit score from 300 to 850, built from repayment history, use of credit and
similar. It *ranks* borrowers. It is not a probability of default.

**LTV and CLTV.** Loan over property value; CLTV adds any second loan. Equity is the buffer that lets a
borrower in trouble sell instead of default. In 2006-07 many borrowers took an 80% first loan with a
second loan on top (a "piggyback"): LTV says 80, CLTV says 90 or 100.

**DTI.** In the US: monthly debt payments over monthly income, where 43% was long a common line. APRA's
DTI is *total debt over yearly income*, where 6 times or more counts as high. Same name, different thing.

**The Cs of credit.** Character (score), capacity (DTI), collateral (LTV), capital, conditions. The project
measures the first three. "Conditions" is what the vintage effect is about.

**Rank-ordering.** A useful risk driver sorts risk the same way every year. FICO does: within every
vintage, each lower band defaults more. What moves is the *level*.

**Risk layering.** Weak features on one loan compound. In 2007, FICO under 620 with LTV above 90%
defaulted at 33.8% by month 36.

**Double trigger.** People mostly default when two things happen together: they can't pay (job loss,
illness, divorce) *and* they can't sell their way out (the house is worth less than the loan). That is why
falling house prices turn ordinary hardship into default.

**Mortgage insurance.** Above 80% LTV, US borrowers usually need it (PMI); in Australia the
equivalent is LMI. It protects the *lender*, not the borrower. It explains why so many loans sit at exactly 80.

### 2.6 Who versus when: mix adjustment

A year's default rate is each band's rate weighted by its share of loans:

`rate = share in band 1 x rate in band 1 + share in band 2 x rate in band 2 + ...`

So a year can look bad because it held more weak borrowers (**mix effect**, "who") or because every band
did worse (**performance effect**, "when"). To separate them, keep one year's band rates and swap in the
other year's shares. Actuaries call this direct standardisation; the split into two effects is a
Kitagawa (or Oaxaca-Blinder) decomposition.

| | 2007 rates | 2016 rates |
|---|---|---|
| **2007 borrowers** | 9.07% | 1.59% |
| **2016 borrowers** | 6.53% | 0.98% |

Read down the first column: changing only the borrowers moves 9.07% to 6.53%. Read down the second:
changing only the borrowers moves 1.59% to 0.98%. Same swap, very different size.
[Caveat 1](#3-the-caveats-to-raise-before-they-do) covers why.

### 2.7 From default curves to money

The project stops at default. Expect to be asked what comes next.

**Expected loss = PD x LGD x EAD.** Chance of default, times the share of the balance lost if it happens,
times the balance owed at the time. *Example:* 2% x 25% x $400,000 = $2,000.

**LGD in a mortgage.** Driven by LTV at default, sale costs, time to sell, and insurance recoveries. High
LTV hits twice, raising both PD and LGD.

**Expected versus unexpected loss.** Expected loss is a cost of business, covered by pricing and
provisions. Unexpected loss is the bad year, covered by capital.

**IFRS 9 (AASB 9 in Australia).** *Stage 1:* performing, provide for the next 12 months of expected
default. *Stage 2:* credit risk has risen significantly since the loan was written, provide for the whole
life; more than 30 days late is the presumed trigger. *Stage 3:* credit-impaired, whole-life provision, with
interest recognised on the net balance.
*Link to the project:* a vintage curve is the raw material for a lifetime PD. The hazards give the monthly
default chance, and prepayment shortens the life.

**Point-in-time and through-the-cycle.** A point-in-time PD moves with the economy (IFRS 9). A
through-the-cycle PD averages over good and bad years (bank capital). 2007 and 2016 show how far apart
these can be for the *same* score band.

**Risk-based pricing.** Charge more where expected loss and capital are higher. The 2007 curves show its
limit: loans priced off good years were badly underpriced.

**Portfolio limits and early warning.** Lenders cap riskier combinations and watch new vintages at MOB 6
and 12, often on 30+ or 60+ DPD, because 90+ arrives too late to act on.

### 2.8 The market behind the data

**Freddie Mac.** A US government-sponsored company that buys mortgages from lenders, bundles them into
securities and guarantees investors against borrower default. Loans that meet its rules are "conforming".

**Why it publishes this data.** It now shares credit risk with private investors, who want loan-level
history to price it.

**The 2008 crisis in four steps.** Rising prices hid weak lending, because anyone in trouble could sell or
refinance. Prices then fell sharply across the country. Refinancing stopped and negative
equity spread. Unemployment reached 10% in October 2009 and set off the second trigger.

**Reading the four vintages.** 2006 and 2007 bought near the top and met the crash young. 2010 was written
after standards tightened, with prices low, and then refinanced away through a decade of falling rates.
2016 was ordinary until COVID.

### 2.9 Taking it to Australia

| | US (this data) | Australia |
|---|---|---|
| Rate type | Mostly 30-year fixed | Mostly variable or short fixed terms |
| When rates rise | Existing borrowers are protected | Repayments rise for most borrowers |
| Capacity test | DTI on monthly payments | Serviceability at the loan rate plus a 3-point buffer |
| High-DTI rule | No direct match | From February 2026, banks may write up to 20% of new loans at DTI 6 or more, counted separately for investors and owner-occupiers (new builds and owner-occupier bridging loans are exempt) |
| Leverage name | LTV | LVR |
| Insurance above 80% | PMI | LMI |
| Lender's claim | Limited to the house in some states | Generally the borrower's other assets too |

The buffer and the 20% limit were current at APRA's November 2026 update. Check for changes before an interview.
**The method travels. The numbers do not.**

---

## 3. The caveats to raise before they do

Naming a weakness first is the strongest thing you can do in an interview. The first three matter most.

**1. "Mix explains a third" depends on the method.**
Valued at 2007's band rates, the score mix explains 31% of the gap. Valued at 2016's rates, 8%. The
midpoint is 20%. The reason is that weak borrowers *and* a bad economy together do more damage than
either alone, and the first method gives all of that joint effect to mix. The slides quote only the first.
> **Say:** "Score mix explains a minority of the gap, between 8% and 31% depending on how you value it."

Also: "when" is a *remainder*. It holds house prices and unemployment, but also any underwriting that FICO
misses. The project does not test it against economic data. And the direction varies by driver: on LTV
alone, 2016 lent to *riskier* borrowers, so that adjustment moves 2007 up to 9.75%.

**2. COVID inflates 2016.**
Its default rate jumps from 1.0% at month 38 to 4.4% at month 71, and about 72% of all its defaults
arrive in that window. Borrowers on payment pauses were reported as delinquent, so the 90-day rule counts them. Only
95 of about 2,360 defaulted loans have so far left through a loss event.
> **Say:** "That is real under a 90-day rule, but it is mostly forbearance, not credit loss. I compare at
> month 36, before COVID, and I flag anything later."

There is a known bug here too. The pipeline's `covid_period` column in the segment table is `False` on
every row, because a few loans with very late first payments break the window calculation. The dashboard
and slides are not affected, as they work out their own window. It is recorded and not yet fixed.

**3. Code 15 (note sales) counts as default, and that is a choice.**
Freddie Mac's guide calls it a "whole loan sale". These are typically troubled loans, and APS 220 lists selling an
obligation at a material credit-related loss as a sign of default. The data does not show on its own that
each sale was at a loss, so it is a judgement.
> **Say:** "I treated it as default, then tested whether it mattered. Of 516 such loans across the four years,
> none reached code 15 without already being 90 days late. The choice changed nothing."

**4. It is a sample of one kind of loan.** Fixed-rate, fully amortising loans that Freddie Mac bought and
classes as full documentation. No subprime, no adjustable-rate, no low-doc loans, which sit in a separate
file. So the claim is about ordinary conforming loans, not "the crisis".

**5. Equal samples are not real volumes.** Every year has 50,000 loans whatever was really lent. Never add
the four years into one portfolio rate.

**6. Small groups are noisy.** 281 loans at 33.8% means roughly 28% to 40%. Groups under 300 are flagged.

**7. It counts loans, not dollars, and defaults, not losses.** No balance weighting, LGD or cures.

---

## 4. How the project is set up

### The flow

```
Freddie Mac files (two per year)
  origination: 1 row per loan             performance: 1 row per loan per month (about 3 million)
        |                                          |
        +------------- stage 00: load and trim ----+
                               |
                     stage 01: build the panel
        age every row, flag default / prepaid / censored, keep each loan's FIRST event
                               |
                        one row per loan (50,000 a year)
                               |
              +----------------+------------------+
     stage 02: vintage curves            stage 03: segment curves
     by origination quarter              by year and FICO, LTV, CLTV, DTI,
                                         purpose, occupancy, channel, state...
              +----------------+------------------+
                               |
                 small summary tables, no loan rows
                               |
              stage 05: dashboard  and  findings slides
```

The key move is stage 01: millions of monthly rows collapse to **one row per loan** saying what happened
first and at what age. Everything after that is counting and dividing, which is why it also works in Excel.

### What is where

| Folder or file | Job | Say it as |
|---|---|---|
| `src/freddie/config.py` | Every rule: years, closing codes, bands | "One place to change a definition" |
| `src/freddie/load.py` | Reads the raw files (stage 00) | "Keeps codes as text" |
| `src/freddie/panel.py` | Age, flags, first event (stage 01) | "Where default is defined" |
| `src/freddie/vintage.py` | Cumulative, marginal, hazard (stage 02) | "The maths" |
| `src/freddie/segments.py` | Bands and segment curves (stage 03) | "The same maths, smaller groups" |
| `src/freddie/stages.py`, `pipeline/` | Reads, checks and saves files; runs all years | "The plumbing, kept apart from the logic" |
| `notebooks/` | Each stage worked through on 2007 first | "Where I worked it out" |
| `tests/` | Checks on small made-up loans | "Rules I can prove by hand" |
| `dashboard/`, `presentation/` | Streamlit app and Quarto slides | "Read summary tables only" |
| `outputs/tables/`, `dashboard/data/` | Published summary tables | "Safe to share" |

Stage 04, a separate export step, was planned but is mostly a stub. A small script does that job.

### Four design choices worth explaining

- **Raw data never leaves the machine.** Freddie Mac's terms do not allow sharing loan rows. The repo holds
  code and summary tables only, and automatic checks reject notebooks that contain output.
- **Definitions live in one file**, so a change of rule is one edit and is visible in the history.
- **Logic is separate from file handling**, so each rule can be tested on a handful of made-up loans.
- **Tables are checked before use:** duplicate loans, events after a loan has gone, a year with no prepayments.

### Known open items

Three are recorded and not fixed. Know them, and don't claim otherwise:

- the COVID flag bug in caveat 2;
- running the pipeline for a single year overwrites the saved curves for the others;
- the vintage label assumes 20xx, so a 1999 loan would become 2099.

---

## 5. Likely questions, with model answers

Practise these out loud and swap in your own words. Aim for 30 to 60 seconds.

### The project

**Why did you choose this project?**
> Every lender asks whether the new book is better than the old one, and raw arrears rates answer it badly.
> Freddie Mac's data is public, long enough to include 2008, and detailed enough to test it properly.

**What is a vintage curve? Explain it to a non-specialist.**
> Think of school year groups. You wouldn't compare this year's first-graders with last year's graduates.
> You compare each group at the same age. I do that with loans: of everything we wrote in 2007, what share
> had gone bad by month 12, 24, 36?

**What did you find?**
> 2007 loans defaulted nine times as often as 2016 loans by month 36. Weaker credit scores explain a
> minority of that. The same score band did four to ten times worse in 2007, so timing and conditions
> matter more than the score mix.

**What was the hardest problem?**
> A silent bug. Closing codes such as "01" were being read as the number 1, so no loan was ever marked as
> prepaid. Nothing crashed and the default curve still looked sensible. The tell is a mortgage book with zero
> prepayments, which can't be right. I now read codes as text, there's a test for it, and
> the pipeline stops if a year has no prepayments.

*The same thing happens in Excel if you open the file by double-clicking.*

**Did you write all of it yourself?**
> Answer this one truthfully and specifically: which parts you worked out, which definitions you decided and
> why, and where you used AI help. The project history is public and shows AI-assisted commits. Being able
> to defend each decision matters more than who typed it.

### Definitions

**Why 90 days?**
> It's the regulatory backstop, so results compare with bank PDs. It's late enough to skip people who forgot
> a payment and early enough to come before the loss. It's still a convention, so I'd show 60 as a check.

**Why keep prepaid loans in the denominator?**
> Because the question is "of what we wrote, how much went bad?" A loan that paid off is a good outcome.
> Take them out and vintages with heavy refinancing look worse for reasons unrelated to credit. By the end of its
> curve, 91% of 2010 had prepaid, so its 3.3% default rate would appear as roughly 35%.

**What's the difference between marginal default and hazard?**
> Same defaults on top, different loans underneath. Marginal divides by everyone we started with, hazard
> by those still here. For a loan that has survived three years, the hazard is the relevant risk.

**Is a 90-day default a loss?**
> No. Some cure, some sell with enough equity, and some are insured. Loss needs LGD. 2016 shows it: about 2,360
> defaults, but only 95 loss exits so far.

### Judgement

**So was 2007 bad because of who, or when?**
> Mostly not because of credit score mix: that's 8% to 31% of the gap. I'd be careful calling the rest "the
> economy". It's a remainder, and it includes underwriting I can't see. To prove it was conditions I'd bring in
> house prices and unemployment by state.

**Why does the answer run from 8% to 31%?**
> It depends which year's default rates I hold fixed. In 2007 a weak borrower was very risky, so having more of
> them mattered. In 2016 even weak borrowers did fine, so it barely mattered. The gap between the two is the
> interaction: weak borrowers meeting a bad year.

**Your newest vintage looks better at month 12. Is underwriting improving?**
> Maybe, but month 12 is early for 90-day defaults. I'd look at 30 and 60 day arrears, check whether the mix
> changed, compare within bands, and check whether conditions or collections changed. Then I'd wait for
> month 18 or 24 before changing policy.

**2016 defaults quadrupled after month 36. Bad vintage?**
> No, that's COVID. Pauses were reported as delinquency. At month 36, before COVID, 2016 was the best of
> the four. All four vintages spike in 2020, at very different ages, which is how you know it's the calendar.

**What would you recommend to a credit committee?**
> Three things. Limit combinations, not just single measures: low score with high LTV was the worst corner.
> Don't treat a score cut-off as a fixed level of risk. And track each new vintage at 6, 12 and 24 months
> against a benchmark, with a set trigger for action.

**How would you turn this into an IFRS 9 provision?**
> Model the monthly default and prepayment hazards by age, borrower and economy. Chain them into a lifetime PD,
> with prepayment shortening the life. Add LGD and balance, discount, and weight several scenarios. Stage 1 uses
> the next 12 months, stages 2 and 3 the full life. Then test it on years it hasn't seen.

**What's the weakest part?**
> "When" is never tested directly. I show that score mix doesn't explain the gap, not that house prices do.
> Next would be adding state house prices and unemployment, then weighting by balance.

**Why should an Australian lender care about US data?**
> For the method, not the rates. Loan age, competing risks and mix adjustment work on any book. Prepayment,
> insurance, rate type and recourse differ, so I'd rebuild every number on local data.

**Could you do this without Python?**
> Yes. Once each loan has one row with its first event and age, it's COUNTIFS and division. I have a workbook that does
> it, and its results match the Python code on the same loans. Python helps with three million rows a
> year and with repeating it reliably.

### Traps

| They say | Don't agree. Say |
|---|---|
| "So two thirds of defaults were caused by the economy." | "Two thirds is what the score mix *doesn't* explain, by one method. It isn't a measured cause." |
| "FICO failed in 2007." | "It still ranked borrowers correctly. The level of risk moved for everyone." |
| "This shows what subprime did." | "There's no subprime here. These are ordinary conforming loans, which makes 9% more striking." |
| "Average the four years for a portfolio rate." | "The samples are equal, but real volumes weren't. Rates within a year are fine." |
| "33.8% on 281 loans proves the limit." | "The direction is solid, the level isn't. It's roughly 28% to 40%." |

---

## Sources

- Definitions, closing codes and scope of the data: [Freddie Mac General User Guide, July 2026](https://www.freddiemac.com/fmac-resources/research/pdf/general_user_guide_july_2026.pdf)
- 90 days, unlikely to pay, return to performing: [APRA APS 220](https://handbook.apra.gov.au/node/66684)
- Buffer and DTI limits: [APRA macroprudential update, November 2026](https://apra.gov.au/news-and-publications/update-apras-macroprudential-settings-november-2026) and [APRA's paper on activating DTI limits](https://www.apra.gov.au/news-and-publications/activating-debt-income-limits-macroprudential-policy-tool)
- IFRS 9 stages and presumptions: [IFRS Community summary](https://ifrscommunity.com/knowledge-base/ifrs-9-impairment/)
- Every project number: `outputs/tables/*.csv` and `dashboard/data/*.parquet`, December 2026
- General market background (US recourse, the 2008 sequence, insurance) is common knowledge written from
  memory, not looked up. Check anything you plan to lean on.
