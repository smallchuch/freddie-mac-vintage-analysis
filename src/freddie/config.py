"""Shared settings for the Freddie Mac pipeline: data folder paths, column names and dtypes for the
orig and perf files, and the zero balance code lists that define default, prepayment and censoring."""
import os
from pathlib import Path

# YEARS AND REPORTING CHOICES

YEARS = [2006, 2007, 2010, 2016]   # origination years in the sample (pre-GFC, peak, post, normal)
FIXED_MOBS = [12, 24, 36, 60]      # ages at which vintages are compared (stage 02)
# A cohort's curve stops at the age by which 99% of its loans have been observed at the data
# cut-off (decision 2026-12-11). The strict "youngest loan" rule let a few loans with first
# payment dates years after origination (2007 sample: one in May 2012) cut whole curves short.
HORIZON_QUANTILE = 0.01

# PATHING

# Project root found from this file's location (src/freddie/config.py -> parents[2]),
# so the same code runs on any machine or drive (PC E:, laptop C:).
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Data lives in <project>/data/ (gitignored) by default. To keep it elsewhere set FREDDIE_DATA_DIR (in your shell or in a .env file
# at the project root, see .env.example) to the folder that holds raw/, interim/,
# processed/ and dashboard/. FREDDIE_RAW_DIR optionally points raw/ somewhere else.
# With neither set, everything uses <project>/data/.
try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:  # python-dotenv is optional
    pass

DATA_DIR = Path(os.environ.get("FREDDIE_DATA_DIR") or PROJECT_ROOT / "data").expanduser()

RAW_DIR = Path(os.environ.get("FREDDIE_RAW_DIR") or DATA_DIR / "raw").expanduser()
INTERIM_DIR = DATA_DIR / "interim"
PROCESSED_DIR = DATA_DIR / "processed"
DASHBOARD_DIR = DATA_DIR / "dashboard"
TABLES_DIR = PROJECT_ROOT / "outputs" / "tables"   # small aggregate tables, safe to share

# COLUMNS HEADERS

ORIG_COLS = [
        "credit_score",                  # 1  Classic FICO
        "first_payment_date",            # 2
        "first_time_homebuyer",          # 3
        "maturity_date",                 # 4
        "msa",                           # 5
        "mi_pct",                        # 6
        "num_units",                     # 7
        "occupancy_status",              # 8
        "orig_cltv",                     # 9
        "orig_dti",                      # 10
        "orig_upb",                      # 11
        "orig_ltv",                      # 12
        "orig_interest_rate",            # 13
        "channel",                       # 14
        "prepayment_penalty_flag",       # 15
        "amortization_type",             # 16
        "property_state",                # 17
        "property_type",                 # 18
        "postal_code",                   # 19
        "loan_id",                       # 20 Loan Identifier (join key)
        "loan_purpose",                  # 21
        "orig_loan_term",                # 22
        "num_borrowers",                 # 23
        "seller_name",                   # 24
        "super_conforming_flag",         # 25
        "pre_harp_loan_id",              # 26
        "special_eligibility_program",   # 27
        "harp_flag",                     # 28
        "property_valuation_method",     # 29
        "interest_only_flag",            # 30
        "vantage_score",                 # 31 VantageScore 4.0
    ]
        
ORIG_DTYPES = {
        "credit_score": "Int64",
        "first_payment_date": "string",          # YYYYMM, convert in stage 01
        "first_time_homebuyer": "category",
        "maturity_date": "string",
        "msa": "string",                         # code, not a quantity
        "mi_pct": "Int64",
        "num_units": "Int64",
        "occupancy_status": "category",
        "orig_cltv": "Int64",
        "orig_dti": "Int64",
        "orig_upb": "Int64",
        "orig_ltv": "Int64",
        "orig_interest_rate": "float64",
        "channel": "category",
        "prepayment_penalty_flag": "category",
        "amortization_type": "category",
        "property_state": "category",
        "property_type": "category",
        "postal_code": "string",                 # code; looks numeric but don't treat it as a number
        "loan_id": "string",
        "loan_purpose": "category",
        "orig_loan_term": "Int64",
        "num_borrowers": "Int64",
        "seller_name": "category",
        "super_conforming_flag": "category",
        "pre_harp_loan_id": "string",
        "special_eligibility_program": "category",
        "harp_flag": "category",
        "property_valuation_method": "string",   # 1/2/3/9 codes (string: see PERF_DTYPES note)
        "interest_only_flag": "category",
        "vantage_score": "Int64",                # blank for older loans
    }

PERF_COLS = [
        "loan_id",                           # 1  join key
        "period",                            # 2  YYYYMM
        "current_upb",                       # 3
        "current_dlq_status",                # 4  00, 01, 02... or RA
        "loan_age",                          # 5
        "remaining_months",                  # 6  to legal maturity
        "defect_settlement_date",            # 7
        "modification_flag",                 # 8
        "zero_balance_code",                 # 9
        "zero_balance_date",                 # 10
        "current_interest_rate",             # 11
        "current_non_int_bearing_upb",       # 12
        "ddlpi",                             # 13 due date of last paid instalment
        "mi_recoveries",                     # 14
        "net_sales_proceeds",                # 15
        "non_mi_recoveries",                 # 16
        "total_expenses",                    # 17
        "legal_costs",                       # 18
        "maintenance_costs",                 # 19
        "taxes_and_insurance",               # 20
        "misc_expenses",                     # 21
        "actual_loss",                       # 22
        "cumulative_mod_costs",              # 23
        "rate_step_flag",                    # 24
        "payment_deferral_flag",             # 25
        "eltv",                              # 26 estimated LTV
        "zero_balance_removal_upb",          # 27
        "dlq_accrued_interest",              # 28
        "dlq_due_to_disaster",               # 29
        "borrower_assistance_plan",          # 30
        "current_period_mod_costs",          # 31
        "current_int_bearing_upb",           # 32
        "mi_cancellation_flag",              # 33
        "servicer_name",                     # 34
        "bankruptcy_cramdown_costs",         # 35
    ]

# Code columns that look like numbers ("01", "09") must be read as "string", NOT "category":
# from pandas 3, read_csv(dtype="category") turns all-numeric codes into numbers, so "01" becomes 1
# and isin(["01"]) silently matches nothing (found 2026-12-11: no prepayments were being flagged).
PERF_DTYPES = {
        "loan_id": "string",
        "period": "string",                        # YYYYMM, convert in stage 01
        "current_upb": "float64",
        "current_dlq_status": "string",            # text: keeps "00" and "RA" (see note above)
        "loan_age": "Int64",
        "remaining_months": "Int64",
        "defect_settlement_date": "string",
        "modification_flag": "category",
        "zero_balance_code": "string",             # "01", "03"... text keeps the leading zero (see note above)
        "zero_balance_date": "string",
        "current_interest_rate": "float64",
        "current_non_int_bearing_upb": "float64",
        "ddlpi": "string",
        "mi_recoveries": "float64",
        "net_sales_proceeds": "string",            # can be "C" or "U", not just numbers
        "non_mi_recoveries": "float64",
        "total_expenses": "float64",
        "legal_costs": "float64",
        "maintenance_costs": "float64",
        "taxes_and_insurance": "float64",
        "misc_expenses": "float64",
        "actual_loss": "float64",
        "cumulative_mod_costs": "float64",
        "rate_step_flag": "category",
        "payment_deferral_flag": "category",
        "eltv": "Int64",                           # 999 = unknown
        "zero_balance_removal_upb": "float64",
        "dlq_accrued_interest": "float64",
        "dlq_due_to_disaster": "category",
        "borrower_assistance_plan": "category",
        "current_period_mod_costs": "float64",
        "current_int_bearing_upb": "float64",
        "mi_cancellation_flag": "category",
        "servicer_name": "category",
        "bankruptcy_cramdown_costs": "float64",
    }

PERF_KEEP = [
        "loan_id",
        "period",
        "current_upb",
        "current_dlq_status",
        "loan_age",
        "zero_balance_code",
        "zero_balance_date",
    ]


# EVENT_CODES  - building loan table

DEFAULT_ZBC = ['02', '03', '09', '15']
PREPAY_ZBC  = ['01']
CENSOR_ZBC  = ['16', '96']


# STAGE 03: SEGMENTS (decisions agreed with Chuch, 2026-12-10; see docs/stage_03_walkthrough.md)

# Band edges include their TOP value: LTV exactly 80 goes in "60-80", exactly 90 in "80-90",
# matching how "up to 80%" lending policies are written. Edges are (upper limits, labels);
# the last band has no upper limit.
SCORE_BANDS = ([619, 679, 739], ["<620", "620-679", "680-739", "740+"])
LTV_BANDS = ([60, 80, 90], ["<=60", "60-80", "80-90", ">90"])   # also used for CLTV
DTI_BANDS = ([36, 43], ["<=36", "36-43", ">43"])

# Freddie Mac writes "not available" as a number. Left alone, 9999 would land in the 740+ band.
MISSING_CODES = {
    "credit_score": 9999,
    "orig_ltv": 999,
    "orig_cltv": 999,
    "orig_dti": 999,
}
UNKNOWN = "Unknown"

# Readable labels for the one-letter origination codes (user guide). "9" means not available.
CATEGORY_LABELS = {
    "loan_purpose": {"P": "Purchase", "C": "Cash-out refi", "N": "No cash-out refi", "R": "Refi (unspecified)"},
    "occupancy_status": {"P": "Owner occupied", "I": "Investor", "S": "Second home"},
    "first_time_homebuyer": {"Y": "First home buyer", "N": "Not first home buyer"},
    "channel": {"R": "Retail", "B": "Broker", "C": "Correspondent", "T": "TPO (unspecified)"},
}

TOP_N_STATES = 10        # the rest go in "Other"
MIN_COHORT_SIZE = 300    # cohorts smaller than this are flagged (kept, not hidden)

# COVID forbearance window. Loans on payment holidays were reported as delinquent, so 90+ DPD
# "defaults" in this window are partly forbearance, not credit loss. Flagged, not removed.
COVID_START = "2020-03"
COVID_END = "2021-12"
