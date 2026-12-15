"""Copy the pipeline's aggregate curve tables into dashboard/data/ so the hosted dashboard can read them.

The pipeline writes ``vintage_curves.parquet`` (stage 02) and ``segment_curves.parquet`` (stage 03) to
the gitignored ``data/processed/``. A deployed copy of the dashboard (e.g. Streamlit Community Cloud)
only sees what is committed, so this script writes a trimmed copy to ``dashboard/data/``, which is
committed. Only the columns the dashboard reads are kept, and the script refuses any column it does not
expect, so a loan-level table can never slip through.

Run after re-running stages 02 and 03:

    uv run python scripts/export_dashboard_data.py

then commit ``dashboard/data/*.parquet``. Nothing here changes any number: rows and values are copied as is.
"""
import sys

import pandas as pd

from freddie import config

OUT = config.PROJECT_ROOT / "dashboard" / "data"

# Columns the dashboard reads (dashboard/data.py), per table. Anything else is dropped.
KEEP = {
    "vintage_curves": ["vintage", "year", "mob", "n_loans", "cum_default_rate", "cum_prepay_rate"],
    "segment_curves": ["year", "segment_type", "segment_value", "mob", "n_loans", "cum_default_rate",
                       "cum_prepay_rate", "default_hazard_rate", "small_cohort", "covid_period"],
}
# Columns an aggregate curve table may hold. Any other column (e.g. a loan id) means the wrong file.
ALLOWED = {*KEEP["vintage_curves"], *KEEP["segment_curves"], "marginal_default_rate"}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, cols in KEEP.items():
        src = config.PROCESSED_DIR / f"{name}.parquet"
        if not src.is_file():
            sys.exit(f"missing {src}: run stages 02 and 03 first")
        df = pd.read_parquet(src)
        unexpected = set(df.columns) - ALLOWED
        if unexpected:
            sys.exit(f"{src.name} has unexpected columns {sorted(unexpected)}: not an aggregate curve table")
        dest = OUT / f"{name}.parquet"
        df[cols].to_parquet(dest, index=False)
        print(f"{dest.relative_to(config.PROJECT_ROOT)}: {len(df):,} rows, {dest.stat().st_size / 1024:,.0f} KB")


if __name__ == "__main__":
    main()
