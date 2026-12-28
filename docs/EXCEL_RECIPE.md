# Vintage analysis in Excel: step by step

How to go from raw monthly loan records to a vintage curve, a hazard and a mix adjustment, using only
Excel. Works in any version from 2007 on; no macros.

**Open [`excel/vintage_analysis_practice.xlsx`](../excel/vintage_analysis_practice.xlsx) next to this
page.** On GitHub, click the file, then the download button. If Excel shows "Protected View", choose
*Enable Editing*.

- The 600 loans in it are **made up**. Don't quote them. Real project numbers are on `RealProject` only.
- Its results were compared with the project's Python code on the same 600 loans, under five
  different settings. Every curve value, loan outcome and band matched.

## The idea in five lines

1. Give every monthly row an **age**.
2. Flag the months that count as **default**.
3. Shrink to **one row per loan**: what happened first, and at what age.
4. For each vintage and age, **count** defaults, **add them up**, **divide by all loans written**.
5. Repeat by band, then swap the bands' shares to separate *who* from *when*.

---

## Part A. Learn it on the practice workbook (about an hour)

### Step 1. Age every row: `LoanMonths` column F

```
=MAX(0,(INT(B2/100)-INT(E2/100))*12+MOD(B2,100)-MOD(E2,100)+1)
```

Dates are written like 202103. `INT(/100)` gives the year and `MOD(,100)` the month. The `+1` makes the
first payment month MOB 1. Column E looks up the loan's first payment month from `Loans`.

### Step 2. Flag default: columns G to J

| Column | Formula idea | Meaning |
|---|---|---|
| G `exit_type` | `VLOOKUP` the closing code in `Settings` | Default, Prepaid, Censored or blank |
| H `default_trigger` | status 3 or more, or `RA`, or exit type is Default | Default happens *in this month* |
| I `ever_default` | `=IF(A3=A2,MAX(I2,H3),H3)` | Once 1, stays 1 for that loan |
| J `first_default` | 1 only where `ever_default` turns from 0 to 1 | The one row we count |

Column I compares each row with the row above, so **the sheet must be sorted by loan, then month**.
Columns K and L mark prepaid and censored exits, but only if the loan hadn't already defaulted.

### Step 3. One row per loan: `Loans` columns F to L

`first_event` checks default first, then prepaid, then censored, otherwise "open". Its age comes from a
`SUMIFS` on the single flagged row:

```
=SUMIFS(LoanMonths!$F:$F,LoanMonths!$A:$A,$A2,LoanMonths!$J:$J,1)
```

`cutoff_mob` is the age the loan *would* be at the last month of data, even if it left long ago.

### Step 4. The vintage curve: `Curves`

| Column | Formula idea |
|---|---|
| Share observed | loans whose `cutoff_mob` is at least this age / all loans |
| New defaults | `COUNTIFS` on vintage, "default" and this age |
| Cumulative default | running `SUM` of new defaults / **all** loans; blank once under 99% are observed |
| At risk at start | loans whose exit age is this age or later |
| Marginal | new defaults / all loans |
| Hazard | new defaults / at risk |
| WRONG | chains the hazards as if nobody prepaid. Compare it with the real curve |

**Check yourself.** 2021 at MOB 36 should read 13.7% (41 of 300) and 2022 should read 4.7% (14 of 300).
The 2021 curve stops at MOB 48, the 2022 curve at 36.

### Step 5. Draw it

*Insert > Scatter > Straight lines*, MOB across the bottom, one line per vintage. Feed the chart from a
helper column, `=IF(x="",NA(),x)`: a blank text cell plots as zero, while `#N/A` draws nothing. The
`Charts` sheet does this.

### Step 6. Cut by band: `Segments`

The same `COUNTIFS` with one more condition. To add another cut, such as loan purpose, add a column to `Loans`
and copy a block.

Notice that 2021 "Below 620" looks *safer* than "620 to 679". It has only 27 loans, so that is noise, and
the sheet flags it.

### Step 7. Who or when: `MixAdjust`

Multiply one vintage's band rates by the other's band shares and add up:

```
=SUMPRODUCT(shares_2022, rates_2021)
```

**Check yourself.** 2021 with 2022's borrowers gives 12.0% by FICO. Mix explains 18%, 8% or 13% of the gap
depending on the method. Then open `RealProject` and find 6.53%, 31%, 8% and 20% for the real loans.

### Step 8. Change a rule and predict first

Write down your guess, change `Settings`, look at `Curves`, then change it back.

| Change | 2021 at MOB 36 | 2022 at MOB 36 | Lesson |
|---|---|---|---|
| Nothing | 13.7% | 4.7% | |
| Default at 2 missed payments (60+) | 23.3% | 14.7% | A looser rule finds more defaults, earlier |
| Default at 6 missed payments (180+) | 9.0% | 3.3% | A stricter rule finds fewer, later |
| Code 15 treated as Censored | 13.0% | 4.0% | Two loans per vintage here were sold before 90 days. In the real data there were none |
| 100% of loans must be observed | 13.7% | blank | One late-starting loan cuts the whole 2022 curve at MOB 19. `Checks` complains, correctly |

### Step 9. Rebuild it with a PivotTable

The quick way, once `Loans` exists, and good evidence that you understand it:

1. Click inside `Loans`, then *Insert > PivotTable*.
2. Rows: `event_mob`. Columns: `vintage`. Filter: `first_event` = default. Values: count of `loan_id`.
3. Right-click a value, *Show Values As > Running Total In > event_mob*.
4. Divide by 300 in cells beside the pivot.

The running total at MOB 36 should be 41 and 14. A pivot misses two things: it skips ages with no defaults,
and it doesn't know where a curve should stop.

---

## Part B. Use it on real data

### Before you start

- **Excel holds 1,048,576 rows.** One year of Freddie Mac's monthly file is about 3 million, so it
  won't open whole. Use Power Query (*Data > Get Data*, Excel 2016 or later) to cut it down on the way in.
- **Never open the file by double-clicking.** Excel turns `01` into `1`, the closing codes stop matching, and
  every prepayment vanishes without an error. The project hit this same bug in Python.
- **Don't share the file.** Freddie Mac's terms do not allow passing on loan rows. Share the curves only.
- The same care applies to an employer's loan data: keep it on their systems.

### Route 1: a small sample, using the workbook as it is

1. *Data > Get Data > From File > From Text/CSV*, pick `sample_perf_2007.txt`, delimiter `|`, and
   **Data type detection: Do not detect data types**. Then *Transform Data*.
2. Keep columns 1, 2, 4 and 9 and name them `loan_id`, `period`, `current_dlq_status`,
   `zero_balance_code`.
3. Filter `loan_id`: *Text Filters > Ends With* `07`. The digits are randomly assigned, so this keeps
   about 1 loan in 100: roughly 500 loans and 30,000 rows a year.
4. Set `period` to Whole Number. **Leave the other three as Text.** Sort by `loan_id`, then `period`. Load.
5. Do the same with `sample_orig_2007.txt`: columns 20, 2, 1, 12 and 11, in that order, become `loan_id`,
   `first_payment_date`, `credit_score`, `orig_ltv`, `orig_upb`. Set all but `loan_id` to Whole Number.
6. Repeat for a second year. Paste both years, one under the other, over the blue columns of `Loans` and
   `LoanMonths`.
7. Fill the purple formulas down to the last row and delete any practice rows left underneath.
8. In `Settings`, set the last month of data (the largest `period`). In `Curves` row 4, type the two
   vintages, such as 2007 and 2016.
9. The grid stops at MOB 60. To go further, copy the last row of `Curves` down, stretch the
   ranges in its row 6 formula, and extend the chart feed.
10. **Read `Checks` before you read any curve.**

Expect noise. With 500 loans, a true 9% default rate can easily come out anywhere from 7% to 12%.

### Route 2: all 50,000 loans, letting Power Query do steps 1 to 3

Load the monthly file as above but skip the "ends with" filter. Then, still in Power Query:

1. *Merge Queries* with the origination query on `loan_id`, and expand `first_payment_date`.
2. *Add Column > Custom Column*, named `mob` (both dates as Whole Number):

   ```
   List.Max({0, (Number.IntegerDivide([period],100) - Number.IntegerDivide([first_payment_date],100))*12
     + Number.Mod([period],100) - Number.Mod([first_payment_date],100) + 1})
   ```

3. Custom column `default_mob`: the age if this row is a default, otherwise null.

   ```
   if [current_dlq_status] = "RA"
      or List.Contains({"02","03","09","15"}, [zero_balance_code])
      or (try Number.From([current_dlq_status]) otherwise 0) >= 3
   then [mob] else null
   ```

4. Two more the same way: `prepay_mob` where the code is `"01"`, and `censor_mob` where it is `"16"` or `"96"`.
5. *Group By* `loan_id`, taking the **Min** of each of the three. Load the result: 50,000 rows.
6. In Excel, next to the origination columns, first event is default if `default_mob` is filled, else prepaid
   if `prepay_mob` is, else censored, else open. No sorting is needed, because the minimum finds the first default.
7. Point the `Curves`, `Segments` and `MixAdjust` formulas at that table.

With all the loans, 2007 should reproduce the project: **9.07% at MOB 36**, 13.38% at MOB 60. If
prepayment is zero, go back and check the closing code is still text.

> Part A was tested. Part B's Power Query steps follow the project's rules and file layout, but they have
> **not** been run in Excel. Treat 9.07% as the test that they worked.

### Any other loan book

You need two tables: one row per loan (ID, start date, a few risk measures) and one row per loan per month
(ID, month, days or months past due, reason closed). Then decide five things and write them down:

1. What counts as default, and is it permanent?
2. Which closing reasons are default, early payoff, or neither?
3. What is month 1?
4. What is a vintage: month, quarter or year?
5. Where does a curve stop?

If your arrears are in days, use `=INT(days/30)` as the status: 90 days becomes 3.

---

## Excel traps

| Trap | What happens | Fix |
|---|---|---|
| Codes lose the leading zero | `01` becomes `1` and no prepayments are found | Import as Text |
| Band labels like `<620` | `COUNTIFS` reads `<` as "less than" and counts the wrong loans | Use words: "Below 620" |
| Unsorted monthly rows | The running default flag leaks between loans | Sort by loan, then month |
| Missing score stored as 9999 | It joins the best band | Send it to "Unknown" first |
| Blank cells on a chart | The line drops to zero | Use `NA()` in the chart feed |
| Averaging band rates | Ignores how many loans are in each | Weight by share: `SUMPRODUCT` |
| Dividing by loans still open | Rates look far too high | Divide by all loans written |
| Slow recalculation | Every edit takes seconds | *Formulas > Calculation Options > Manual*, then F9 |

The workbook is generated by `scripts/build_excel_workbook.py`, so changes to its design belong there.
