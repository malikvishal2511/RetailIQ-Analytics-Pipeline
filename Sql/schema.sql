/* ================================================================
   RetailIQ: End-to-End Retail Sales Analytics Pipeline
   File: sql/schema.sql
   Purpose: Create database + all tables (staging, normalized, analytics)
   Run this in SSMS, connected to your SQL Server Express instance.
   ================================================================ */

-- ----------------------------------------------------------------
-- 0. CREATE DATABASE
-- ----------------------------------------------------------------
IF DB_ID('RetailIQ') IS NULL
BEGIN
    CREATE DATABASE RetailIQ;
END
GO

USE RetailIQ;
GO

-- ----------------------------------------------------------------
-- 1. STAGING TABLE
-- Raw, unclean dump of the CSV exactly as it comes in.
-- Why staging first: lets you PROVE the pipeline can move dirty
-- data into SQL Server before any transformation happens, and it
-- gives you a permanent, untouched copy to re-run cleaning against
-- if your transform logic changes later.
-- All columns are loosely typed (nvarchar/float) because at this
-- point we have NOT validated nulls, negative values, or bad rows.
-- ----------------------------------------------------------------
IF OBJECT_ID('dbo.staging_retail', 'U') IS NOT NULL DROP TABLE dbo.staging_retail;
GO

CREATE TABLE dbo.staging_retail (
    InvoiceNo     NVARCHAR(20)   NULL,
    StockCode     NVARCHAR(20)   NULL,
    Description   NVARCHAR(500)  NULL,
    Quantity      INT            NULL,
    InvoiceDate   DATETIME       NULL,
    UnitPrice     FLOAT          NULL,
    CustomerID    NVARCHAR(20)   NULL,   -- kept as text: raw CSV has blanks, not just NULLs
    Country       NVARCHAR(100)  NULL
);
GO

-- ----------------------------------------------------------------
-- 2. CUSTOMERS (normalized)
-- One row per customer. Country is captured here as the customer's
-- primary/last-seen country (a customer should not change country
-- per order in this dataset's structure).
-- ----------------------------------------------------------------
IF OBJECT_ID('dbo.Customers', 'U') IS NOT NULL DROP TABLE dbo.Customers;
GO

CREATE TABLE dbo.Customers (
    CustomerID    INT            NOT NULL PRIMARY KEY,
    Country       NVARCHAR(100)  NULL,
    FirstOrderDate DATETIME      NULL,
    LastOrderDate  DATETIME      NULL
);
GO

-- ----------------------------------------------------------------
-- 3. PRODUCTS (normalized)
-- One row per StockCode. Description can vary slightly across raw
-- rows (typos, casing) -- Phase 4 cleaning should pick one canonical
-- description per StockCode (e.g. most frequent value) before insert.
-- ----------------------------------------------------------------
IF OBJECT_ID('dbo.Products', 'U') IS NOT NULL DROP TABLE dbo.Products;
GO

CREATE TABLE dbo.Products (
    StockCode     NVARCHAR(20)   NOT NULL PRIMARY KEY,
    Description   NVARCHAR(500)  NULL
);
GO

-- ----------------------------------------------------------------
-- 4. ORDERS (normalized, header-level)
-- One row per InvoiceNo. IsCancelled flags "C"-prefixed invoices
-- instead of deleting them -- you may still want cancellations for
-- return-rate analysis, just excluded from revenue calculations.
-- ----------------------------------------------------------------
IF OBJECT_ID('dbo.Orders', 'U') IS NOT NULL DROP TABLE dbo.Orders;
GO

CREATE TABLE dbo.Orders (
    InvoiceNo     NVARCHAR(20)   NOT NULL PRIMARY KEY,
    InvoiceDate   DATETIME       NOT NULL,
    CustomerID    INT            NULL,     -- NULL allowed: guest/unknown-customer orders
    IsCancelled   BIT            NOT NULL DEFAULT 0,
    CONSTRAINT FK_Orders_Customers FOREIGN KEY (CustomerID)
        REFERENCES dbo.Customers(CustomerID)
);
GO

-- ----------------------------------------------------------------
-- 5. ORDER DETAILS (normalized, line-item level)
-- The raw data's actual grain is one row per product per invoice,
-- not one row per invoice -- so this line-items table is required
-- to preserve Quantity/UnitPrice per product within an order.
-- (Not explicitly named in the roadmap, but "Orders" alone can't
-- hold this without duplicating product/price columns per invoice.)
-- ----------------------------------------------------------------
IF OBJECT_ID('dbo.OrderDetails', 'U') IS NOT NULL DROP TABLE dbo.OrderDetails;
GO

CREATE TABLE dbo.OrderDetails (
    OrderDetailID INT IDENTITY(1,1) PRIMARY KEY,
    InvoiceNo     NVARCHAR(20)   NOT NULL,
    StockCode     NVARCHAR(20)   NOT NULL,
    Quantity      INT            NOT NULL,
    UnitPrice     DECIMAL(10,2)  NOT NULL,
    LineTotal     AS (CAST(Quantity AS DECIMAL(10,2)) * UnitPrice) PERSISTED,
    CONSTRAINT FK_OrderDetails_Orders FOREIGN KEY (InvoiceNo)
        REFERENCES dbo.Orders(InvoiceNo),
    CONSTRAINT FK_OrderDetails_Products FOREIGN KEY (StockCode)
        REFERENCES dbo.Products(StockCode)
);
GO

-- ----------------------------------------------------------------
-- 6. MONTHLY REVENUE (analytics output table)
-- Populated in Phase 5/6 from NumPy calculations + SQL aggregation.
-- TrendProjection is filled by the np.polyfit regression step.
-- ----------------------------------------------------------------
IF OBJECT_ID('dbo.MonthlyRevenue', 'U') IS NOT NULL DROP TABLE dbo.MonthlyRevenue;
GO

CREATE TABLE dbo.MonthlyRevenue (
    YearMonth        CHAR(7)        NOT NULL PRIMARY KEY,  -- format 'YYYY-MM'
    TotalRevenue     DECIMAL(14,2)  NOT NULL,
    OrderCount       INT            NOT NULL,
    TrendProjection  DECIMAL(14,2)  NULL
);
GO

-- ----------------------------------------------------------------
-- 7. CUSTOMER SEGMENTS (analytics output table, built in Phase 5)
-- Included here now so the full schema exists up front; Phase 5's
-- numpy_analytics.py will populate this via RFM (np.select) logic.
-- ----------------------------------------------------------------
IF OBJECT_ID('dbo.CustomerSegments', 'U') IS NOT NULL DROP TABLE dbo.CustomerSegments;
GO

CREATE TABLE dbo.CustomerSegments (
    CustomerID    INT            NOT NULL PRIMARY KEY,
    Recency       INT            NULL,   -- days since last purchase
    Frequency     INT            NULL,   -- number of distinct invoices
    Monetary      DECIMAL(14,2)  NULL,   -- total spend
    Segment       NVARCHAR(20)   NULL,   -- 'High' / 'Medium' / 'Low'
    CONSTRAINT FK_CustomerSegments_Customers FOREIGN KEY (CustomerID)
        REFERENCES dbo.Customers(CustomerID)
);
GO

PRINT 'RetailIQ schema created successfully.';
