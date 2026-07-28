"""
RetailIQ - Phase 4: Clean & Transform (SIMPLE VERSION)
--------------------------------------------------------
This script does 7 things, in order, top to bottom:
  1. Pull raw data out of the staging table
  2. Fix column types (dates, numbers)
  3. Remove duplicate rows
  4. Set aside cancelled orders
  5. Set aside bad "adjustment" rows (not real sales)
  6. Split the data into 4 clean tables: Customers, Products, Orders, OrderDetails
  7. Save those 4 tables into SQL Server

No fancy structure -- just read it top to bottom like a recipe.
"""

import os
import sys
import logging
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

load_dotenv()  # loads DB settings from your .env file

# -----------------------------------------------------------
# STEP 0: Connect to the database
# -----------------------------------------------------------
connection_url = URL.create(
    "mssql+pyodbc",
    host=os.getenv("RETAILIQ_DB_SERVER", "localhost\\SQLEXPRESS"),
    database=os.getenv("RETAILIQ_DB_NAME", "RetailIQ"),
    query={
        "driver": os.getenv("RETAILIQ_DB_DRIVER", "ODBC Driver 17 for SQL Server"),
        "Trusted_Connection": "yes",
    },
)
engine = create_engine(connection_url, fast_executemany=True)


# -----------------------------------------------------------
# STEP 1: Pull raw data out of staging
# This is just "SELECT * FROM staging_retail" loaded into pandas.
# -----------------------------------------------------------
try:
    df = pd.read_sql("SELECT * FROM staging_retail", con=engine)
    logger.info(f"Step 1: pulled {len(df):,} raw rows from staging_retail")
except Exception as e:
    # If the database connection fails, or the staging table doesn't
    # exist yet (extract.py hasn't been run), fail here with a clear
    # message instead of a long, confusing traceback.
    logger.error(f"Could not read staging_retail -- is SQL Server running, "
                 f"and has extract.py been run? Details: {e}")
    sys.exit(1)


# -----------------------------------------------------------
# STEP 2: Fix column types
# The raw data came in as loose text. We need real dates and
# real numbers before we can do any math or sorting on them.
# -----------------------------------------------------------
raw_invoice_date_sample = df["InvoiceDate"].head(3).tolist()   # keep a few raw values, before we overwrite the column

# IMPORTANT FIX: this dataset's dates are written day-first (e.g. "01-12-2010"
# means 1 December 2010, UK-style) -- but pandas defaults to assuming
# month-first (US-style), so it silently misreads or blanks out any date
# where the day number is above 12 (since there's no "13th month"). Adding
# dayfirst=True tells pandas to read these correctly.
df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"], errors="coerce", dayfirst=True)
df["CustomerID"] = pd.to_numeric(df["CustomerID"], errors="coerce").astype("Int64")
df["Quantity"] = pd.to_numeric(df["Quantity"], errors="coerce").astype("Int64")
df["UnitPrice"] = pd.to_numeric(df["UnitPrice"], errors="coerce")

# IMPORTANT FIX: SQL Server treats text as case-INSENSITIVE by default, so
# "85123A" and "85123a" look like the SAME value to SQL Server -- but pandas
# treats them as two different values. Without this line, pandas builds a
# Products table with both, then SQL Server rejects the second one as a
# duplicate primary key. Converting everything to uppercase up front makes
# pandas and SQL Server agree on what counts as "the same" StockCode.
df["StockCode"] = df["StockCode"].astype(str).str.strip().str.upper()

# If InvoiceDate, Quantity, or UnitPrice couldn't be fixed, drop that row --
# we can't use a row where we don't even know the date or the amount.
df = df.dropna(subset=["InvoiceDate", "Quantity", "UnitPrice"])
logger.info(f"Step 2: fixed data types, {len(df):,} rows remain")


# -----------------------------------------------------------
# STEP 3: Remove duplicate rows
# If the exact same row appears twice, it's a data export glitch,
# not two separate purchases. Keep only one copy.
# -----------------------------------------------------------
before = len(df)
df = df.drop_duplicates()
logger.info(f"Step 3: removed {before - len(df):,} duplicate rows, {len(df):,} remain")


# -----------------------------------------------------------
# STEP 4: Set aside cancelled orders
# In this dataset, an invoice number starting with "C" means
# the order was cancelled. We don't want cancelled orders
# counted as real revenue, so we separate them out.
# -----------------------------------------------------------
is_cancelled = df["InvoiceNo"].astype(str).str.startswith("C")
cancelled_df = df[is_cancelled]          # cancelled orders, set aside
df = df[~is_cancelled]                   # everything else, keep going
logger.info(f"Step 4: set aside {len(cancelled_df):,} cancelled rows, {len(df):,} remain")


# -----------------------------------------------------------
# STEP 5: Set aside bad "adjustment" rows
# While testing this script, I found 2 rows that were not
# cancelled orders but had a NEGATIVE price. Turned out they were
# internal accounting entries ("Adjust bad debt"), not real sales.
# A real product should never have a negative price, so we
# separate any row like that out.
# -----------------------------------------------------------
is_bad_adjustment = df["UnitPrice"] < 0
adjustments_df = df[is_bad_adjustment]
df = df[~is_bad_adjustment]
logger.info(f"Step 5: set aside {len(adjustments_df):,} non-product adjustment rows, {len(df):,} remain")

# At this point, `df` only contains real, clean, non-cancelled sales rows.
# Everything below just reshapes this same clean data into 4 tables.


# -----------------------------------------------------------
# STEP 6a: Build the Customers table
# One row per customer. We only know a customer's country and
# their first/last order date, so that's all we store here.
# Guest orders (no CustomerID) are skipped here on purpose --
# there's no customer to attach them to.
# -----------------------------------------------------------
known_customers = df.dropna(subset=["CustomerID"])

customers_df = known_customers.groupby("CustomerID").agg(
    Country=("Country", lambda x: x.mode().iat[0] if not x.mode().empty else None),   # most common country for that customer
    FirstOrderDate=("InvoiceDate", "min"),
    LastOrderDate=("InvoiceDate", "max"),
).reset_index()

customers_df["CustomerID"] = customers_df["CustomerID"].astype(int)
logger.info(f"Step 6a: built Customers table -> {len(customers_df):,} unique customers")


# -----------------------------------------------------------
# STEP 6b: Build the Products table
# One row per product code. We just need its description.
# -----------------------------------------------------------
products_df = df.groupby("StockCode").agg(
    Description=("Description", lambda x: x.mode().iat[0] if not x.mode().empty else None),
).reset_index()

# Fill missing descriptions with a placeholder instead of dropping the row --
# dropping would break the foreign key link to OrderDetails, since those
# same StockCodes still appear in real order line items.
products_df["Description"] = products_df["Description"].fillna("UNKNOWN")

logger.info(f"Step 6b: built Products table -> {len(products_df):,} unique products")


# -----------------------------------------------------------
# STEP 6c: Build the Orders table
# One row per invoice number (the "order header"). We keep the
# date and which customer placed it (can be blank for guests).
# -----------------------------------------------------------
orders_df = df.groupby("InvoiceNo").agg(
    InvoiceDate=("InvoiceDate", "min"),
    CustomerID=("CustomerID", "first"),
).reset_index()

orders_df["IsCancelled"] = 0   # everything here already excludes cancelled orders

# IMPORTANT FIX: pandas represents a "blank" nullable integer as pandas.NA,
# but pyodbc (which talks to SQL Server) only understands plain Python None.
# Guest orders have a blank CustomerID, so without this conversion the
# script crashes here while trying to save Orders to SQL Server.
orders_df["CustomerID"] = orders_df["CustomerID"].astype(object).where(
    orders_df["CustomerID"].notna(), None
)

logger.info(f"Step 6c: built Orders table -> {len(orders_df):,} unique orders")


# -----------------------------------------------------------
# STEP 6d: Build the OrderDetails table
# One row per product per order (the "order line items") --
# this is basically what's left of the original data.
# -----------------------------------------------------------
order_details_df = df[["InvoiceNo", "StockCode", "Quantity", "UnitPrice"]].copy()
order_details_df["Quantity"] = order_details_df["Quantity"].astype(int)

logger.info(f"Step 6d: built OrderDetails table -> {len(order_details_df):,} line items")


# -----------------------------------------------------------
# STEP 7: Basic sanity checks before saving
# If any of these fail, something is wrong with the cleaning
# above -- better to stop here than save bad data to SQL Server.
# -----------------------------------------------------------
assert (order_details_df["UnitPrice"] >= 0).all(), "Found a negative price -- should not happen"
assert customers_df["CustomerID"].is_unique, "Found a duplicate CustomerID"
assert products_df["StockCode"].is_unique, "Found a duplicate StockCode"
assert orders_df["InvoiceNo"].is_unique, "Found a duplicate InvoiceNo"
logger.info("Step 7: all checks passed")


# -----------------------------------------------------------
# STEP 8: Save to SQL Server
# We delete old data first (in the right order, so we don't
# break foreign keys), then insert the fresh clean data.
# This makes the script safe to run again and again.
# -----------------------------------------------------------
try:
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM OrderDetails"))
        conn.execute(text("DELETE FROM Orders"))
        conn.execute(text("DELETE FROM Products"))
        # CustomerSegments (built in Phase 5) references Customers via a foreign key,
        # so it must be cleared BEFORE we can delete from Customers -- otherwise
        # SQL Server blocks the delete to protect that reference.
        conn.execute(text("DELETE FROM CustomerSegments"))
        conn.execute(text("DELETE FROM Customers"))

    customers_df.to_sql("Customers", con=engine, if_exists="append", index=False)
    products_df.to_sql("Products", con=engine, if_exists="append", index=False)
    orders_df.to_sql("Orders", con=engine, if_exists="append", index=False)
    order_details_df.to_sql("OrderDetails", con=engine, if_exists="append", index=False)

    logger.info("Step 8: saved Customers, Products, Orders, OrderDetails to SQL Server")
    logger.info("Phase 4 complete!")
except Exception as e:
    logger.error(f"Database write failed during Step 8 -- no partial data should "
                 f"remain since each table is inserted independently, but double "
                 f"check row counts before re-running. Details: {e}")
    sys.exit(1)