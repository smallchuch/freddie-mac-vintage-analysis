# Freddie Mac Vintage Analysis

How do default and prepayment build up over a mortgage's life, and how much does that depend on
when it was written and who it was written to? This project builds vintage curves from the
Freddie Mac Single-Family Loan-Level **Sample** Dataset (2006, 2007, 2010, 2016 origination years:
pre-crisis, peak-crisis, post-crisis and normal times) and feeds a portfolio dashboard.

See [plan.md](plan.md) for the full plan, definitions and stage-by-stage checklist, and
[docs/LEARNING_GUIDE.md](docs/LEARNING_GUIDE.md) for concepts, questions and challenges to learn the project with.

## Layout

```
src/freddie/     pipeline code (config, load, panel, vintage, segments, export, plots)
notebooks/       one notebook per stage, worked on 2007 first
pipeline/        run_all_years.py: runs the finished stages over every year
docs/            plain-English walkthroughs of each stage's logic, and the learning guide
tests/           pytest on small synthetic fixtures (no real loan data)
dashboard/       stage 05: Streamlit app (app.py; colours and fonts in theme.py)
outputs/         figures and tables
excel/           practice workbook: the same method in Excel formulas, on made-up loans
```

## Explaining it, and doing it in Excel

- [docs/INTERVIEW_GUIDE.md](docs/INTERVIEW_GUIDE.md): the financial concepts, caveats, project set-up and
  likely interview questions with model answers.
- [docs/EXCEL_RECIPE.md](docs/EXCEL_RECIPE.md): the analysis step by step in Excel, with
  [a practice workbook](excel/vintage_analysis_practice.xlsx).

## Setup

Requires [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
uv sync                      # creates .venv with Python 3.11 + all deps (incl. notebook packages)
uv run pytest                # tests
uv run ruff check .          # lint
```

For the notebooks in VS Code, pick `.venv` as the kernel. For a browser instead, run
`uv run --with jupyterlab jupyter lab`.

Dependencies live in `pyproject.toml` and are pinned in `uv.lock`. Add a package with
`uv add <pkg>` (or `uv add --group notebooks <pkg>` for one only the notebooks use).
`requirements.txt` is generated from the lock for tools that want pip
(`pip install -r requirements.txt`); never edit it by hand. After changing dependencies, run

```bash
uv export --format requirements-txt --no-hashes --no-emit-project -o requirements.txt
```

CI fails if `requirements.txt` is out of step with `uv.lock`.

## Data

Everything lives in this one folder: the data sits in `./data/`, which git ignores, so the
loan-level files are never committed (Freddie Mac's terms do not allow redistributing them).
No `.env` is needed for this layout.

```
data/
├── raw/          sample_YYYY/ extracted folders (or the sample_YYYY.zip files)
├── interim/      trimmed orig + perf Parquet per year   (stage 00)
├── processed/    loan-month panel + loan event table    (stage 01)
└── dashboard/    small aggregate tables                 (stage 04)
```

Setting up a new machine (e.g. a laptop):

1. `git clone https://github.com/smallchuch/freddie-mac-vintage-analysis` and `uv sync`.
2. Put the 2006, 2007, 2010 and 2016 sample files in `data/raw/` (from your other machine, or download again from
   [Freddie Mac (Clarity)](https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset);
   the user guide on the same page documents the file layouts). Either extract each zip to
   its own folder (`data/raw/sample_2006/sample_orig_2006.txt`, ...), extract the `.txt`
   files loose into `data/raw/`, or leave the zips as they are; the loader finds any of these.
3. Run the notebooks or the pipeline; Parquet outputs land in
   `data/interim/`, `data/processed/` and `data/dashboard/`:

   ```bash
   uv run python pipeline/run_all_years.py                 # stages 01-03, all years
   uv run python pipeline/run_all_years.py --stages 02 03  # curves only, from saved loan tables
   ```

**Adding or changing vintages:** download that year's sample into `data/raw/`, add the year to
`YEARS` in `src/freddie/config.py`, and run the pipeline. Notebooks 00 to 02 loop over `YEARS`;
notebook 03 does one year at a time (set `year = ...` in its Setup cell). For a one-off year
without touching config: `uv run python pipeline/run_all_years.py --years 2012`.

Optional: to keep the data somewhere else, copy `.env.example` to `.env` and set
`FREDDIE_DATA_DIR` (and `FREDDIE_RAW_DIR` if the zips live elsewhere).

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

## Dashboard

```bash
uv run streamlit run dashboard/app.py
```

It reads only aggregate tables. With `data/processed/vintage_curves.parquet` and
`segment_curves.parquet` present (run stages 02 and 03), it shows the real month-by-month curves;
otherwise it falls back to the committed fixed-MOB tables in `outputs/tables` and labels the curves
between MOB 12/24/36/60 as sample. All colours and fonts live in `dashboard/theme.py`.

### Hosting (Streamlit Community Cloud)

The hosted app can't see `data/processed/`, so a trimmed copy of the two curve tables is committed
in `dashboard/data/` (aggregates only, about 0.8 MB). The dashboard uses it whenever
`data/processed/` has no curves. After re-running stages 02 and 03, refresh it with:

```bash
uv run python scripts/export_dashboard_data.py   # then commit dashboard/data/*.parquet
```

To deploy: on [share.streamlit.io](https://share.streamlit.io) choose *Create app → Deploy a public
app from GitHub*, pick this repo, branch `main`, main file `dashboard/app.py`, and under *Advanced
settings* Python 3.11. Community Cloud installs from `uv.lock` and reads `.streamlit/config.toml`
(theme and static serving for the local plotly.js). No secrets are needed.

## Findings presentation

`presentation/findings.qmd` is a Quarto (revealjs) deck of the project's findings, styled like the
dashboard: it reuses the dashboard's data loader, Plotly template and charts, and its palette and
fonts are generated from `dashboard/theme.py` before every render. Like the dashboard it reads
aggregate tables only, and every number in its text is computed from them.

Install [Quarto](https://quarto.org/docs/get-started/) (1.4 or later), then:

```bash
uv run quarto render presentation     # writes presentation/findings.html (one self-contained file)
uv run quarto preview presentation    # live preview while editing
```

With `data/processed/*_curves.parquet` present it shows the real monthly curves; on a fresh clone
it falls back to the committed fixed-MOB tables and marks the cover "Preview data".
