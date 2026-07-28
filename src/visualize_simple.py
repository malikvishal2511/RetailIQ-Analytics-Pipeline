"""
RetailIQ - Phase 7: Visualization (EXTRA SIMPLE VERSION)
------------------------------------------------------------
This script makes 3 pictures out of the numbers already sitting in
SQL Server, and saves each one as an image file you can put in your
README or show in an interview.

  Picture 1: a LINE chart  -> is revenue going up or down over time?
  Picture 2: a BAR chart   -> which products make the most money?
  Picture 3: a PIE chart   -> how many customers are in each segment?

Every picture follows the same 4-step pattern:
  Step A: pull the numbers from SQL Server into a table (DataFrame)
  Step B: tell matplotlib what kind of picture to draw
  Step C: label it (title, axis names) so it's readable
  Step D: save it as a PNG file, then close it
"""

import os
import sys
import logging
import pandas as pd
import matplotlib.pyplot as plt
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

load_dotenv()

# -----------------------------------------------------------
# STEP 0: Connect to the database, and make an "outputs" folder
# to save our pictures into (if it doesn't already exist)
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
engine = create_engine(connection_url)

os.makedirs("outputs", exist_ok=True)


# =================================================================
# PICTURE 1: Line chart -- is revenue going up or down over time?
# =================================================================

# Step A: get the numbers
try:
    monthly_revenue = pd.read_sql("SELECT * FROM MonthlyRevenue ORDER BY YearMonth", con=engine)
except Exception as e:
    logger.error(f"Could not read MonthlyRevenue -- has numpy_analytics.py been run? Details: {e}")
    sys.exit(1)

# Step B: draw the picture
plt.figure(figsize=(10, 5))                     # figsize = width, height of the picture (in inches)
plt.plot(monthly_revenue["YearMonth"], monthly_revenue["TotalRevenue"], marker="o", label="Actual Revenue")
plt.plot(monthly_revenue["YearMonth"], monthly_revenue["TrendProjection"], linestyle="--", label="Trend Line")

# Step C: label it
plt.title("Monthly Revenue Trend")
plt.xlabel("Month")
plt.ylabel("Revenue (£)")
plt.xticks(rotation=45)    # tilts the month labels so they don't overlap each other
plt.legend()               # shows the little box explaining which line is which
plt.tight_layout()         # shrinks things slightly so nothing gets cut off at the edges

# Step D: save it and close it
plt.savefig("outputs/monthly_revenue_trend.png")
plt.close()   # "close" clears the drawing board so the NEXT picture starts blank
logger.info("Picture 1 saved: outputs/monthly_revenue_trend.png")


# =================================================================
# PICTURE 2: Bar chart -- which products make the most money?
# =================================================================

# Step A: get the numbers
try:
    top_products = pd.read_sql("""
        SELECT TOP 10 p.StockCode, SUM(od.LineTotal) AS TotalRevenue
        FROM OrderDetails od
        JOIN Products p ON od.StockCode = p.StockCode
        GROUP BY p.StockCode
        ORDER BY TotalRevenue DESC
    """, con=engine)
except Exception as e:
    logger.error(f"Could not read OrderDetails/Products -- has clean_transform.py been run? Details: {e}")
    sys.exit(1)

# Step B: draw the picture
plt.figure(figsize=(10, 6))
plt.barh(top_products["StockCode"], top_products["TotalRevenue"])   # "barh" = horizontal bars

# Step C: label it
plt.title("Top 10 Products by Revenue")
plt.xlabel("Revenue (£)")
plt.ylabel("Product Code")
plt.gca().invert_yaxis()   # without this, the #1 product would end up at the BOTTOM of the chart
plt.tight_layout()

# Step D: save it and close it
plt.savefig("outputs/top_products.png")
plt.close()
logger.info("Picture 2 saved: outputs/top_products.png")


# =================================================================
# PICTURE 3: Pie chart -- how many customers are in each segment?
# =================================================================

# Step A: get the numbers
try:
    segment_counts = pd.read_sql("""
        SELECT Segment, COUNT(*) AS CustomerCount
        FROM CustomerSegments
        GROUP BY Segment
    """, con=engine)
except Exception as e:
    logger.error(f"Could not read CustomerSegments -- has numpy_analytics.py been run? Details: {e}")
    sys.exit(1)

# Step B: draw the picture
plt.figure(figsize=(7, 7))
plt.pie(
    segment_counts["CustomerCount"],
    labels=segment_counts["Segment"],
    autopct="%1.1f%%",   # shows each slice's percentage, rounded to 1 decimal place
    startangle=90,        # starts the first slice at the top instead of the default 3 o'clock position
)

# Step C: label it
plt.title("Customer Segment Distribution")
plt.tight_layout()

# Step D: save it and close it
plt.savefig("outputs/customer_segments.png")
plt.close()
logger.info("Picture 3 saved: outputs/customer_segments.png")


logger.info("Phase 7 complete! Check the outputs/ folder for all 3 pictures.")