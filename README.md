# Freddie Mac Vintage Analysis

How do default and prepayment build up over a mortgage's life, and how much does that depend on
when it was written and who it was written to? This project builds vintage curves from the
Freddie Mac Single-Family Loan-Level **Sample** Dataset (2006, 2007, 2010, 2016 origination years:
pre-crisis, peak-crisis, post-crisis and normal times) and feeds a portfolio dashboard.

See [plan.md](plan.md) for the full plan, definitions and stage-by-stage checklist.

## Layout

```
src/freddie/     pipeline code (config, load, panel, vintage, segments, export, plots)
notebooks/       one notebook per stage, worked on 2007 first
pipeline/        run_all_years.py: loops stages 00-04 over every year
tests/           pytest on small synthetic fixtures (no real loan data)
dashboard/       stage 05
outputs/         figures and tables
```

## Setup

Requires [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
uv sync                      # creates .venv with Python 3.11 + all deps
uv run pytest                # tests
uv run ruff check .          # lint
uv run jupyter lab           # or select .venv as the kernel in VS Code
```

## Data

Raw data is **not** in this repo, and must never be committed: Freddie Mac's terms of use do not
allow redistributing the loan-level files.

1. Register at [Freddie Mac (Clarity)](https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset) and download
   `sample_2006.zip`, `sample_2007.zip`, `sample_2010.zip`, `sample_2016.zip`.
   The user guide on the same page
   documents the file layouts.
2. Put them in a data folder outside the repo, laid out like this:

   ```
   <FREDDIE_DATA_DIR>/
   ├── raw/          sample_YYYY.zip (read straight from the zip)
   ├── interim/      trimmed orig + perf Parquet per year   (stage 00)
   ├── processed/    loan-month panel + loan event table    (stage 01)
   └── dashboard/    small aggregate tables                 (stage 04)
   ```

3. Copy `.env.example` to `.env` and set `FREDDIE_DATA_DIR` to that folder.
   `FREDDIE_RAW_DIR` can point `raw/` somewhere else if needed. With neither set,
   the code falls back to `./data/` (gitignored).

## Notebooks

Notebook outputs can print raw loan rows, so outputs are stripped from notebooks on commit
(your local copies keep theirs). Run this once per clone to turn the filter on:

```bash
git config filter.nbstripout.clean "uvx nbstripout"
git config filter.nbstripout.smudge cat
git config filter.nbstripout.required true
git config diff.ipynb.textconv "uvx nbstripout -t"
```

CI fails if a committed notebook still has outputs.
