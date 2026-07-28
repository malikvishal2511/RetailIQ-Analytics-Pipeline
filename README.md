# RetailIQ: End-to-End Retail Sales Analytics Pipeline

## Overview

RetailIQ is an end-to-end data pipeline that takes a messy, real-world retail
transaction dataset (541,909 raw rows) and turns it into clean, normalized
SQL Server tables, statistical customer/revenue insights, and visual reports
— fully automated with a single command.

The project was built to demonstrate practical, production-style data
engineering skills: not just writing a script that works once, but building
something that handles dirty data, fails loudly and clearly when something
is wrong, and can be safely re-run at any time.

## Architecture

```
online_retail_raw.csv
        │
        ▼
  staging_retail (SQL Server)          <- raw dump, no cleaning (extract.py)
        │
        ▼
  Clean & Transform (pandas)           <- clean_transform_simple.py
        │
        ▼
  Customers | Products | Orders | OrderDetails   (normalized SQL tables)
        │
        ▼
  NumPy Statistical Layer              <- numpy_analytics.py
        │
        ▼
  CustomerSegments | MonthlyRevenue    (analytics output tables)
        │
        ├──► SQL Analysis Queries (sql/analysis_queries_simple.sql)
        │
        └──► Visualizations           <- visualize_simple.py
                    │
                    ▼
             outputs/*.png (3 charts)
```

One command (`python main.py`) runs the entire flow from top to bottom.

## Tech Stack

Python · Pandas · NumPy · SQL Server Express · SQLAlchemy · pyodbc ·
Matplotlib · python-dotenv · logging

## Key Insights Found

- **Revenue trend:** revenue grew by roughly **£37,881 per month** on average
  over the dataset's ~13-month span, with a projected next-month revenue of
  **£1,083,792**.
- **One order dominates the "top product" ranking:** a single invoice worth
  **£168,469.60** (98 standard deviations above the average order) happened
  to be entirely for one product (StockCode `23843`), making it look like
  the best-selling product overall. This is a good example of why outlier
  detection matters before drawing conclusions from "top N" rankings.
- **145 orders** (out of 22,062) were flagged as statistically unusual via
  z-score outlier detection (|z| > 3), against an average order value of
  £482.37.
- **Customer value distribution (RFM segmentation):** 1,886 customers (43%)
  rated High value, 1,670 (39%) Medium, 783 (18%) Low — based on how
  recently, how often, and how much each customer has purchased.
- **Quantity and spend are strongly correlated** (r = 0.882), confirming
  that larger orders reliably mean more revenue, not just more items.
- **Geographic concentration:** the United Kingdom alone accounts for
  roughly **90% of total revenue** (£4.05M of ~£4.5M), with Ireland,
  Germany, and the Netherlands a distant second tier.

## How to Run

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and set your SQL Server connection details.
3. Place the raw dataset at `data/online_retail_raw.csv`.
4. Run the schema script in SSMS: `sql/schema.sql` (creates the `RetailIQ`
   database and all tables).
5. Run the whole pipeline with one command:
   ```bash
   python main.py
   ```
6. Check `outputs/` for the 3 generated charts, and run the queries in
   `sql/analysis_queries_simple.sql` in SSMS for the SQL-side analysis.

## Design Decisions

**Staging table first, before any cleaning.** Raw data is loaded into
`staging_retail` completely unchanged. This proves the pipeline can reliably
move dirty data into SQL Server, and keeps a permanent, untouched copy to
re-clean from if the transformation logic ever changes.

**A separate `OrderDetails` table, not just `Orders`.** The raw data's true
grain is one row per product per invoice, not one row per invoice. Keeping
`Orders` as a header table and `OrderDetails` as line items avoids
duplicating invoice-level data across every product in an order.

**Guest orders (no CustomerID) are kept, not dropped.** ~25% of orders have
no customer ID attached (guest checkouts). These are still real revenue, so
they're kept in `Orders`/`OrderDetails` with a blank `CustomerID`, just
excluded from customer-level tables like `Customers` and `CustomerSegments`,
since there's no customer to attach them to.

**Cancelled orders and bad "adjustment" rows are set aside, not deleted.**
"C"-prefixed cancelled invoices and a couple of non-product internal
accounting entries are excluded from revenue calculations but kept
separately, in case return-rate or adjustment analysis is useful later.

**Every pipeline script is idempotent (safe to re-run).** Each script
deletes its own tables' existing contents before inserting fresh data, in
an order that respects foreign key dependencies. This means the whole
pipeline can be re-run any number of times without creating duplicates or
requiring manual cleanup.

### Real bugs found and fixed while building this

1. **`pandas.NA` vs. Python `None`.** Pandas represents a missing nullable
   integer as `pandas.NA`, but the SQL Server driver (`pyodbc`) only
   understands Python's `None`. Guest orders have a blank `CustomerID`,
   so without an explicit conversion, the script crashed while saving
   the `Orders` table.

2. **Case-sensitivity mismatch between pandas and SQL Server.** SQL Server
   compares text case-insensitively by default, so `"85123A"` and
   `"85123a"` are treated as the *same* primary key value there — but
   pandas treats them as different strings. 112 real product codes in
   this dataset had exactly this collision, causing duplicate-key errors
   until every `StockCode` was normalized to uppercase.

3. **Foreign key delete-order dependency.** After Phase 5 added a
   `CustomerSegments` table referencing `Customers`, the Phase 4 cleaning
   script broke — it tried to delete `Customers` without first clearing
   the newer table that referenced it. Fixed by adjusting the delete
   order to respect the new dependency.

4. **Day-first vs. month-first date parsing (the big one).** This
   dataset's dates are written UK-style (`"25-12-2010"` = 25 December
   2010), but pandas' `to_datetime` defaults to assuming US-style
   month-first dates. Whenever the day number was above 12 (no "13th
   month" exists), pandas silently produced a blank date instead of an
   error — quietly dropping **57% of the entire dataset** without any
   visible failure. Found by comparing raw sample values against the
   null count after conversion, and fixed with `dayfirst=True`.

## What I'd change at scale

- Read staging data in chunks rather than all at once, to reduce memory
  pressure on SQL Server Express's limited resource allocation.
- Move credentials and connection handling into a shared config module
  instead of repeating the same connection setup in every script.
- Add a proper test suite (e.g. pytest) around the cleaning logic instead
  of relying on manual `assert` checks and print-based verification.
- Store logs to a file (already set up via the `logging` module) for
  historical run tracking, rather than console-only output.
