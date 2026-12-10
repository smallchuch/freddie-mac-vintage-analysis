"""Run the pipeline stages for every year in config.YEARS using the src/freddie functions.

Usage (from the project root):

    uv run python pipeline/run_all_years.py                    # stages 01 and 02, all years
    uv run python pipeline/run_all_years.py --stages 02        # rebuild curves from saved loan tables
    uv run python pipeline/run_all_years.py --years 2007 --stages 01

Stage 01 includes stage 00's loading step (raw files are read straight into the panel builder;
the interim Parquet files are not needed). Stages 03 and 04 are added once they are worked
through in their notebooks.
"""

import argparse

from freddie import config
from freddie.stages import run_stage_01, run_stage_02

STAGES = ["01", "02"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--years", type=int, nargs="+", default=config.YEARS)
    parser.add_argument("--stages", nargs="+", choices=STAGES, default=STAGES)
    args = parser.parse_args(argv)

    if "01" in args.stages:
        for year in args.years:
            run_stage_01(year)
    if "02" in args.stages:
        run_stage_02(args.years)


if __name__ == "__main__":
    main()
