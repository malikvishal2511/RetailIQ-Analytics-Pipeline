"""
RetailIQ - Phase 3: Extract + Load Raw Data
--------------------------------------------
Reads the raw Online Retail CSV and pushes it, UNCHANGED, into the
staging_retail table in SQL Server. No cleaning happens here on purpose:
this script's only job is to prove that dirty data can move from a flat
file into SQL Server reliably. Cleaning happens later in
clean_transform.py, which reads FROM staging_retail rather than from
the CSV again.

Usage:
    python src/extract.py
"""

import os
import sys
import logging
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

# Set up logging: prints timestamped messages to the console, same as
# print() did before, but also makes it easy to redirect these messages
# to a log FILE later (for a real production job) without changing any
# of the code below -- just change this one config line.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# Load variables from a local .env file into the environment.
# Safe to call even if .env doesn't exist -- it just does nothing.
load_dotenv()

# ----------------------------------------------------------------
# Config
# Values are read from environment variables so credentials never
# get hardcoded or committed to the repo. Set these in a local .env
# file (see .env.example) or your shell environment.
# ----------------------------------------------------------------
DB_SERVER   = os.getenv("RETAILIQ_DB_SERVER", "localhost\\SQLEXPRESS")
DB_NAME     = os.getenv("RETAILIQ_DB_NAME", "RetailIQ")
DB_DRIVER   = os.getenv("RETAILIQ_DB_DRIVER", "ODBC Driver 17 for SQL Server")
CSV_PATH    = os.getenv("RETAILIQ_CSV_PATH", "data/online_retail_raw.csv")
STAGING_TABLE = "staging_retail"

# Expected raw columns -- used as a sanity check before loading.
EXPECTED_COLUMNS = [
    "InvoiceNo", "StockCode", "Description", "Quantity",
    "InvoiceDate", "UnitPrice", "CustomerID", "Country",
]


def get_engine():
    """Build a SQLAlchemy engine using Windows Authentication (Trusted_Connection).
    Switch to UID/PWD auth if your SQL Server instance uses SQL logins instead."""
    connection_url = URL.create(
        "mssql+pyodbc",
        host=DB_SERVER,
        database=DB_NAME,
        query={
            "driver": DB_DRIVER,
            "Trusted_Connection": "yes",
        },
    )
    return create_engine(connection_url, fast_executemany=True)


def extract(csv_path: str) -> pd.DataFrame:
    """Read the raw CSV with no cleaning applied."""
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"Raw CSV not found at: {csv_path}")

    df = pd.read_csv(csv_path, encoding="ISO-8859-1")

    missing = [c for c in EXPECTED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"CSV is missing expected columns: {missing}")

    logger.info(f"Read {len(df):,} rows and {len(df.columns)} columns from {csv_path}")
    return df


def load_to_staging(df: pd.DataFrame, engine) -> None:
    """Push the raw DataFrame into staging_retail, replacing prior contents.
    if_exists='replace' is intentional here: staging is meant to always
    reflect the latest raw extract, not accumulate across runs."""
    try:
        df.to_sql(
            STAGING_TABLE,
            con=engine,
            if_exists="replace",
            index=False,
            chunksize=5000,
        )
        logger.info(f"Loaded {len(df):,} rows into dbo.{STAGING_TABLE}")
    except Exception as e:
        # Wrapping the actual DB write in its own try/except means we can
        # give a specific, useful error message right where the DB call
        # happens, instead of a generic one from further up the chain.
        logger.error(f"Database write failed while loading {STAGING_TABLE}: {e}")
        raise


def main():
    try:
        engine = get_engine()
        df = extract(CSV_PATH)
        load_to_staging(df, engine)
        logger.info("Phase 3 complete: raw data staged successfully.")
    except FileNotFoundError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception as e:
        logger.error(f"Failed to extract/load raw data: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()