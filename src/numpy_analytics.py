"""
RetailIQ - Phase 5: NumPy Statistical Layer (SIMPLE VERSION)
----------------------------------------------------------------
This script answers 4 business questions about the cleaned data,
using NumPy for the actual math. Read it top to bottom like a story:

  Q1. Which customers are most valuable?          -> RFM segmentation
  Q2. Which orders look suspiciously large?        -> outlier detection
  Q3. Is revenue going up or down over time?        -> trend regression
  Q4. Does buying more mean spending more?          -> correlation

No fancy structure -- just read it top to bottom.
"""

import os
import sys
import logging
import numpy as np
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
# STEP 1: Pull the cleaned data
# One row per product per order, with the order's date and
# customer attached to it.
# -----------------------------------------------------------
try:
    df = pd.read_sql("""
        SELECT o.InvoiceNo, o.InvoiceDate, o.CustomerID, od.Quantity, od.UnitPrice
        FROM Orders o
        JOIN OrderDetails od ON o.InvoiceNo = od.InvoiceNo
    """, con=engine)
except Exception as e:
    logger.error(f"Could not read Orders/OrderDetails -- is SQL Server running, "
                 f"and has clean_transform_simple.py been run? Details: {e}")
    sys.exit(1)

df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
df["LineTotal"] = df["Quantity"].astype(float) * df["UnitPrice"].astype(float)
logger.info(f"Step 1: pulled {len(df):,} order line items")


# =================================================================
# Q1: WHICH CUSTOMERS ARE MOST VALUABLE?  (RFM Segmentation)
# =================================================================
# We measure 3 things about each customer:
#   Recency   = how many days ago was their LAST order? (fewer days = better)
#   Frequency = how many separate orders have they placed? (more = better)
#   Monetary  = how much money have they spent in total? (more = better)
#
# Example: imagine 2 customers.
#   Customer A ordered 10 times, spent $500 total, last order 3 days ago.
#   Customer B ordered once, spent $50 total, last order 300 days ago.
#   Customer A is clearly more valuable -- RFM turns that intuition into numbers.
# -----------------------------------------------------------

# Only customers we know the identity of (guests can't be scored individually)
known = df.dropna(subset=["CustomerID"]).copy()
known["CustomerID"] = known["CustomerID"].astype(int)

# "Today" = the day after the most recent order in the whole dataset
today = known["InvoiceDate"].max() + pd.Timedelta(days=1)

# One row per customer, with their Recency/Frequency/Monetary numbers
rfm = known.groupby("CustomerID").agg(
    LastOrderDate=("InvoiceDate", "max"),
    Frequency=("InvoiceNo", "nunique"),
    Monetary=("LineTotal", "sum"),
).reset_index()
rfm["Recency"] = (today - rfm["LastOrderDate"]).dt.days

# Now we turn each raw number into a simple score: 1 (worst), 2 (okay), 3 (best).
# np.percentile finds "what value marks the bottom third / middle third / top third".
recency_cutoffs = np.percentile(rfm["Recency"], [33, 66])
frequency_cutoffs = np.percentile(rfm["Frequency"], [33, 66])
monetary_cutoffs = np.percentile(rfm["Monetary"], [33, 66])

# np.select is like a fast "if / elif / else" that runs on an entire column at once.
# For Recency, SMALLER is better (fewer days since last order), so the logic is flipped.
recency_score = np.select(
    condlist=[rfm["Recency"] <= recency_cutoffs[0], rfm["Recency"] <= recency_cutoffs[1]],
    choicelist=[3, 2],
    default=1,
)
frequency_score = np.select(
    condlist=[rfm["Frequency"] >= frequency_cutoffs[1], rfm["Frequency"] >= frequency_cutoffs[0]],
    choicelist=[3, 2],
    default=1,
)
monetary_score = np.select(
    condlist=[rfm["Monetary"] >= monetary_cutoffs[1], rfm["Monetary"] >= monetary_cutoffs[0]],
    choicelist=[3, 2],
    default=1,
)

# Add the 3 scores together: lowest possible = 3 (1+1+1), highest possible = 9 (3+3+3)
rfm["RFM_Score"] = recency_score + frequency_score + monetary_score

# Turn that final number into a label a human can read
rfm["Segment"] = np.select(
    condlist=[rfm["RFM_Score"] >= 7, rfm["RFM_Score"] >= 5],
    choicelist=["High", "Medium"],
    default="Low",
)

logger.info(f"Step 2 (Q1): customer segments -> {rfm['Segment'].value_counts().to_dict()}")


# =================================================================
# Q2: WHICH ORDERS LOOK SUSPICIOUSLY LARGE?  (Outlier Detection)
# =================================================================
# A z-score answers: "how many standard deviations away from average is this?"
#   z = (this order's total - average order total) / standard deviation
# Most orders will have a z-score close to 0. A z-score bigger than 3
# (or smaller than -3) is a common rule-of-thumb for "this is unusual,
# go take a closer look."
# -----------------------------------------------------------
order_totals = df.groupby("InvoiceNo").agg(OrderTotal=("LineTotal", "sum")).reset_index()

average_order = np.mean(order_totals["OrderTotal"])
spread_of_orders = np.std(order_totals["OrderTotal"])   # "standard deviation"

order_totals["ZScore"] = (order_totals["OrderTotal"] - average_order) / spread_of_orders
order_totals["IsOutlier"] = np.where(np.abs(order_totals["ZScore"]) > 3, 1, 0)

flagged_count = int(order_totals["IsOutlier"].sum())
logger.info(f"Step 3 (Q2): flagged {flagged_count:,} unusually large orders "
      f"out of {len(order_totals):,} (average order = £{average_order:,.2f})")


# =================================================================
# Q3: IS REVENUE GOING UP OR DOWN OVER TIME?  (Trend Regression)
# =================================================================
# np.polyfit draws the "best fit" straight line through a set of points.
# Think of plotting monthly revenue on a graph, then drawing one
# straight line that best represents the overall direction.
# The line's SLOPE tells you the average change per month.
# Plugging in "next month" on that line gives you a forecast.
# -----------------------------------------------------------
df["YearMonth"] = df["InvoiceDate"].dt.to_period("M").astype(str)

monthly_revenue = (
    df.groupby("YearMonth")
    .agg(TotalRevenue=("LineTotal", "sum"), OrderCount=("InvoiceNo", "nunique"))
    .reset_index()
    .sort_values("YearMonth")
    .reset_index(drop=True)
)

month_numbers = np.arange(len(monthly_revenue))          # 0, 1, 2, 3, ... one per month
revenue_values = monthly_revenue["TotalRevenue"].to_numpy()

# "1" here means "fit a straight line" (as opposed to a curve)
slope, intercept = np.polyfit(month_numbers, revenue_values, 1)

# the line's value at each month (for comparing actual vs. trend)
monthly_revenue["TrendProjection"] = slope * month_numbers + intercept

# the line's value one month past the end of our data = the forecast
next_month_forecast = slope * len(monthly_revenue) + intercept

logger.info(f"Step 4 (Q3): revenue trend -> changing by about £{slope:,.2f} per month on average")
logger.info(f"  Forecasted next month's revenue: £{next_month_forecast:,.2f}")
logger.info("  NOTE: double-check your data's last month isn't a PARTIAL month before "
      "reporting this -- a partial month looks like a decline but isn't one.")


# =================================================================
# Q4: DOES BUYING MORE MEAN SPENDING MORE?  (Correlation)
# =================================================================
# np.corrcoef measures how strongly two columns move together.
# The result ranges from -1 to +1:
#   +1  = perfectly together (as one goes up, the other always goes up)
#    0  = no relationship at all
#   -1  = perfectly opposite (as one goes up, the other always goes down)
# -----------------------------------------------------------
correlation_table = np.corrcoef(df["Quantity"].astype(float), df["LineTotal"])
quantity_vs_spend = correlation_table[0, 1]   # the one number we actually care about

logger.info(f"Step 5 (Q4): quantity-vs-spend correlation = {quantity_vs_spend:.3f} "
      f"(closer to 1 = buying more strongly means spending more)")


# =================================================================
# STEP 6: Save the two "storable" results to SQL Server
# (Outlier detection and correlation are one-time findings you'd put
# in a report, not something with a database table of its own.)
# =================================================================
customer_segments_table = rfm[["CustomerID", "Recency", "Frequency", "Monetary", "Segment"]].copy()
monthly_revenue_table = monthly_revenue[["YearMonth", "TotalRevenue", "OrderCount", "TrendProjection"]].copy()

# Basic validation before saving -- catch obviously-wrong data before it
# reaches SQL Server, rather than after.
assert customer_segments_table["CustomerID"].is_unique, "Duplicate CustomerID in CustomerSegments"
assert monthly_revenue_table["YearMonth"].is_unique, "Duplicate YearMonth in MonthlyRevenue"
assert (monthly_revenue_table["TotalRevenue"] >= 0).all(), "Found a negative monthly revenue -- should not happen"

try:
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM CustomerSegments"))
        conn.execute(text("DELETE FROM MonthlyRevenue"))

    customer_segments_table.to_sql("CustomerSegments", con=engine, if_exists="append", index=False)
    monthly_revenue_table.to_sql("MonthlyRevenue", con=engine, if_exists="append", index=False)

    logger.info("Step 6: saved CustomerSegments and MonthlyRevenue to SQL Server")
    logger.info("Phase 5 complete!")
except Exception as e:
    logger.error(f"Database write failed during Step 6: {e}")
    sys.exit(1)