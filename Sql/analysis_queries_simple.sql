/* ================================================================
   RetailIQ: Phase 6 - SQL Analysis Layer (SIMPLE VERSION)
   File: sql/analysis_queries.sql

   Each query below is written in TWO STEPS using a CTE (a "WITH"
   block): first we calculate the basic numbers, THEN we apply a
   window function on top of those numbers. Splitting it into two
   steps like this makes each query much easier to read and explain
   out loud, one piece at a time.
   ================================================================ */

USE RetailIQ;
GO


/* ----------------------------------------------------------------
   QUERY 1: Top 10 products by revenue
   Plain English: add up every sale for each product, then show
   the 10 products that made the most money overall.
   ---------------------------------------------------------------- */
SELECT TOP 10
    p.StockCode,
    p.Description,
    SUM(od.LineTotal) AS TotalRevenue,
    SUM(od.Quantity)  AS TotalUnitsSold
FROM OrderDetails od
JOIN Products p ON od.StockCode = p.StockCode
GROUP BY p.StockCode, p.Description
ORDER BY TotalRevenue DESC;


/* ----------------------------------------------------------------
   QUERY 2: Monthly revenue, with last month's number next to it
   Plain English: for each month, show this month's revenue AND
   last month's revenue side by side, so you can see the change.

   LAG(column) OVER (ORDER BY ...) means:
   "go grab this same column's value from the PREVIOUS row."
   Here, "previous row" = "previous month," because we sorted
   by YearMonth.
   ---------------------------------------------------------------- */
SELECT
    YearMonth,
    TotalRevenue,
    LAG(TotalRevenue) OVER (ORDER BY YearMonth) AS PreviousMonthRevenue,
    TotalRevenue - LAG(TotalRevenue) OVER (ORDER BY YearMonth) AS ChangeFromLastMonth
FROM MonthlyRevenue
ORDER BY YearMonth;


/* ----------------------------------------------------------------
   QUERY 3: Revenue by country, with a running total
   Plain English: which countries bring in the most money, and
   what's the cumulative total as you go down the ranked list?
   (e.g. "the top 2 countries together make up $X of all revenue")

   STEP 1 (the WITH block): calculate total revenue per country.
   STEP 2 (the SELECT below it): add a running total on top of
   that already-calculated number.

   SUM(column) OVER (ORDER BY ...) means:
   "add up this column for the current row AND every row above it."
   That's what makes it a running total instead of a plain sum.
   ---------------------------------------------------------------- */
WITH CountryRevenue AS (
    SELECT
        COALESCE(c.Country, 'Unknown/Guest') AS Country,
        SUM(od.LineTotal) AS Revenue
    FROM OrderDetails od
    JOIN Orders o ON od.InvoiceNo = o.InvoiceNo
    LEFT JOIN Customers c ON o.CustomerID = c.CustomerID
    GROUP BY COALESCE(c.Country, 'Unknown/Guest')
)
SELECT
    Country,
    Revenue,
    SUM(Revenue) OVER (ORDER BY Revenue DESC) AS RunningTotal
FROM CountryRevenue
ORDER BY Revenue DESC;


/* ----------------------------------------------------------------
   QUERY 4: Revenue by country AND month, tracked separately per country
   Plain English: same idea as Query 2 and Query 3, but done
   separately for EACH country instead of blending them together.

   STEP 1 (the WITH block): calculate revenue for every
   country + month combination.
   STEP 2 (the SELECT below it): add a running total AND a
   "previous month" comparison -- but reset both every time the
   country changes.

   PARTITION BY Country means:
   "treat each country as its own separate mini-table -- restart
   the running total and the LAG comparison from scratch whenever
   we move to a new country."
   ---------------------------------------------------------------- */
WITH MonthlyCountryRevenue AS (
    SELECT
        COALESCE(c.Country, 'Unknown/Guest') AS Country,
        FORMAT(o.InvoiceDate, 'yyyy-MM') AS YearMonth,
        SUM(od.LineTotal) AS Revenue
    FROM OrderDetails od
    JOIN Orders o ON od.InvoiceNo = o.InvoiceNo
    LEFT JOIN Customers c ON o.CustomerID = c.CustomerID
    GROUP BY COALESCE(c.Country, 'Unknown/Guest'), FORMAT(o.InvoiceDate, 'yyyy-MM')
)
SELECT
    Country,
    YearMonth,
    Revenue,
    SUM(Revenue) OVER (PARTITION BY Country ORDER BY YearMonth) AS RunningTotalForThisCountry,
    LAG(Revenue) OVER (PARTITION BY Country ORDER BY YearMonth) AS PreviousMonthForThisCountry
FROM MonthlyCountryRevenue
ORDER BY Country, YearMonth;


/* ----------------------------------------------------------------
   QUERY 5: Customer segment distribution
   Plain English: how many customers are in each RFM segment
   (from Phase 5), what percent of all customers that is, and how
   much the average person in that segment spends.

   STEP 1 (the WITH block): count customers and average spend
   per segment.
   STEP 2 (the SELECT below it): work out what percentage of the
   GRAND TOTAL each segment represents.

   SUM(column) OVER () with nothing inside the parentheses means:
   "just add up this column across ALL rows, no grouping, no
   sorting" -- giving us one single grand total to divide by.
   ---------------------------------------------------------------- */
WITH SegmentCounts AS (
    SELECT
        Segment,
        COUNT(*) AS CustomerCount,
        AVG(Monetary) AS AvgSpend
    FROM CustomerSegments
    GROUP BY Segment
)
SELECT
    Segment,
    CustomerCount,
    CAST(AvgSpend AS DECIMAL(10,2)) AS AvgSpendPerCustomer,
    CAST(CustomerCount * 100.0 / SUM(CustomerCount) OVER () AS DECIMAL(5,2)) AS PercentOfAllCustomers
FROM SegmentCounts
ORDER BY CustomerCount DESC;
