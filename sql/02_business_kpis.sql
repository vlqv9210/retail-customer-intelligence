
/*
Retail Revenue & Customer Growth Intelligence

Phase 5.1: Executive KPIs and Revenue Analytics

Business objectives:
    1. Establish consistent business KPIs.
    2. Aggregate transaction lines into purchase invoices.
    3. Evaluate monthly sales performance.
    4. Calculate comparable MoM and YoY growth.

Source: Chen, D. (2012). Online Retail II.
https://doi.org/10.24432/C5CG6D
License: CC BY 4.0
*/

BEGIN;


-- ==================================================
-- 1. Purchase invoice view
-- Grain: one recorded merchandise purchase invoice
-- ==================================================

CREATE OR REPLACE VIEW retail.vw_purchase_orders AS

SELECT
    invoice_number,
    MIN(invoice_timestamp) AS order_timestamp,
    MIN(date_key) AS order_date,
    MIN(customer_key) AS customer_key,
    MIN(country_key) AS country_key,

    COUNT(*) AS transaction_lines,
    COUNT(DISTINCT product_key) AS distinct_products,

    SUM(quantity) AS units_purchased,
    SUM(gross_sales_gbp) AS gross_order_value_gbp

FROM retail.fact_transactions

WHERE is_merchandise_purchase

GROUP BY invoice_number;


-- ==================================================
-- 2. Executive business KPIs
-- ==================================================

CREATE OR REPLACE VIEW retail.vw_executive_kpis AS

WITH totals AS (

    SELECT
        COUNT(*) AS transaction_records,

        COUNT(*) FILTER (
            WHERE is_merchandise_purchase
        ) AS purchase_lines,

        COUNT(*) FILTER (
            WHERE is_merchandise_reversal
        ) AS reversal_lines,

        COUNT(DISTINCT invoice_number) FILTER (
            WHERE is_merchandise_purchase
        ) AS purchase_orders,

        COUNT(DISTINCT customer_key) FILTER (
            WHERE is_merchandise_purchase
        ) AS purchasing_customers,

        COUNT(DISTINCT product_key) FILTER (
            WHERE is_merchandise_purchase
        ) AS products_sold,

        COUNT(DISTINCT country_key) FILTER (
            WHERE is_merchandise_purchase
        ) AS purchasing_markets,

        SUM(gross_sales_gbp) AS gross_sales_gbp,

        SUM(reversal_value_gbp) AS reversal_value_gbp,

        SUM(net_sales_gbp) AS net_sales_gbp,

        SUM(gross_sales_gbp) FILTER (
            WHERE has_identified_customer
        ) AS identified_gross_sales_gbp

    FROM retail.fact_transactions

)

SELECT
    *,

    ROUND(
        gross_sales_gbp
        / NULLIF(purchase_orders, 0),
        2
    ) AS gross_average_order_value_gbp,

    ROUND(
        100 * reversal_value_gbp
        / NULLIF(gross_sales_gbp, 0),
        2
    ) AS reversal_value_pct,

    ROUND(
        100 * identified_gross_sales_gbp
        / NULLIF(gross_sales_gbp, 0),
        2
    ) AS identified_sales_coverage_pct

FROM totals;


-- ==================================================
-- 3. Monthly business performance
-- ==================================================

CREATE OR REPLACE VIEW retail.vw_monthly_performance AS

WITH calendar_months AS (

    SELECT
        month_start,
        year_month,
        BOOL_AND(is_complete_month) AS is_complete_month

    FROM retail.dim_date

    GROUP BY month_start, year_month

),

monthly_sales AS (

    SELECT
        d.month_start,

        COUNT(DISTINCT f.invoice_number) FILTER (
            WHERE f.is_merchandise_purchase
        ) AS purchase_orders,

        COUNT(DISTINCT f.customer_key) FILTER (
            WHERE f.is_merchandise_purchase
        ) AS purchasing_customers,

        SUM(f.quantity) FILTER (
            WHERE f.is_merchandise_purchase
        ) AS units_purchased,

        SUM(f.gross_sales_gbp) AS gross_sales_gbp,

        SUM(f.reversal_value_gbp) AS reversal_value_gbp,

        SUM(f.net_sales_gbp) AS net_sales_gbp,

        SUM(f.gross_sales_gbp) FILTER (
            WHERE f.has_identified_customer
        ) AS identified_gross_sales_gbp

    FROM retail.fact_transactions AS f

    INNER JOIN retail.dim_date AS d
        ON f.date_key = d.date_key

    WHERE f.eligible_revenue_analysis

    GROUP BY d.month_start

)

SELECT
    c.month_start,
    c.year_month,
    c.is_complete_month,

    COALESCE(s.purchase_orders, 0)
        AS purchase_orders,

    COALESCE(s.purchasing_customers, 0)
        AS purchasing_customers,

    COALESCE(s.units_purchased, 0)
        AS units_purchased,

    COALESCE(s.gross_sales_gbp, 0)
        AS gross_sales_gbp,

    COALESCE(s.reversal_value_gbp, 0)
        AS reversal_value_gbp,

    COALESCE(s.net_sales_gbp, 0)
        AS net_sales_gbp,

    ROUND(
        s.gross_sales_gbp
        / NULLIF(s.purchase_orders, 0),
        2
    ) AS gross_average_order_value_gbp,

    ROUND(
        100 * s.reversal_value_gbp
        / NULLIF(s.gross_sales_gbp, 0),
        2
    ) AS reversal_value_pct,

    ROUND(
        100 * COALESCE(s.identified_gross_sales_gbp, 0)
        / NULLIF(s.gross_sales_gbp, 0),
        2
    ) AS identified_sales_coverage_pct

FROM calendar_months AS c

LEFT JOIN monthly_sales AS s
    ON c.month_start = s.month_start;


-- ==================================================
-- 4. Comparable monthly revenue growth
-- Excludes incomplete December 2011
-- ==================================================

CREATE OR REPLACE VIEW retail.vw_monthly_growth AS

WITH historical_comparison AS (

    SELECT
        *,

        LAG(net_sales_gbp, 1) OVER (
            ORDER BY month_start
        ) AS previous_month_net_sales,

        LAG(net_sales_gbp, 12) OVER (
            ORDER BY month_start
        ) AS previous_year_net_sales,

        AVG(net_sales_gbp) OVER (
            ORDER BY month_start
            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        ) AS rolling_average,

        COUNT(*) OVER (
            ORDER BY month_start
            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        ) AS rolling_month_count

    FROM retail.vw_monthly_performance

    WHERE is_complete_month

)

SELECT
    month_start,
    year_month,

    purchase_orders,
    purchasing_customers,
    gross_average_order_value_gbp,

    gross_sales_gbp,
    reversal_value_gbp,
    net_sales_gbp,

    previous_month_net_sales,
    previous_year_net_sales,

    ROUND(
        net_sales_gbp - previous_month_net_sales,
        2
    ) AS mom_change_gbp,

    ROUND(
        100 * (
            net_sales_gbp - previous_month_net_sales
        )
        / NULLIF(previous_month_net_sales, 0),
        2
    ) AS mom_growth_pct,

    ROUND(
        net_sales_gbp - previous_year_net_sales,
        2
    ) AS yoy_change_gbp,

    ROUND(
        100 * (
            net_sales_gbp - previous_year_net_sales
        )
        / NULLIF(previous_year_net_sales, 0),
        2
    ) AS yoy_growth_pct,

    CASE
        WHEN rolling_month_count = 3
        THEN ROUND(rolling_average, 2)
        ELSE NULL
    END AS rolling_3_month_net_sales_gbp

FROM historical_comparison;


-- ==================================================
-- 5. Automated business view validation
-- ==================================================

DO $$

BEGIN

    IF (
        SELECT COUNT(*)
        FROM retail.vw_purchase_orders
    ) <> 39516 THEN

        RAISE EXCEPTION 'Purchase order count mismatch';

    END IF;


    IF (
        SELECT COUNT(*)
        FROM retail.vw_monthly_performance
    ) <> 25 THEN

        RAISE EXCEPTION 'Monthly coverage mismatch';

    END IF;


    IF (
        SELECT COUNT(*)
        FROM retail.vw_monthly_growth
    ) <> 24 THEN

        RAISE EXCEPTION 'Complete month count mismatch';

    END IF;


    IF (
        SELECT SUM(gross_order_value_gbp)
        FROM retail.vw_purchase_orders
    ) IS DISTINCT FROM (
        SELECT gross_sales_gbp
        FROM retail.vw_executive_kpis
    ) THEN

        RAISE EXCEPTION 'Order value reconciliation failed';

    END IF;


    IF (
        SELECT SUM(net_sales_gbp)
        FROM retail.vw_monthly_performance
    ) IS DISTINCT FROM (
        SELECT net_sales_gbp
        FROM retail.vw_executive_kpis
    ) THEN

        RAISE EXCEPTION 'Monthly revenue reconciliation failed';

    END IF;

    RAISE NOTICE 'All business KPI validation checks passed';

END $$;


COMMIT;
