
/*
Retail Revenue & Customer Growth Intelligence

Phase 5.3: Market and Product Performance

Objectives:
    1. Evaluate geographical market performance.
    2. Rank products by merchandise sales.
    3. Measure product revenue concentration.
    4. Identify merchandise reversal exposure.

Source:
    Chen, D. (2012). Online Retail II.
    https://doi.org/10.24432/C5CG6D

License: CC BY 4.0
*/

BEGIN;


-- ==================================================
-- 1. Geographic market performance
-- ==================================================

CREATE OR REPLACE VIEW retail.vw_market_performance AS

WITH market_metrics AS (

    SELECT
        c.country_key,
        c.country_name,

        COUNT(DISTINCT f.invoice_number) FILTER (
            WHERE f.is_merchandise_purchase
        ) AS purchase_orders,

        COUNT(DISTINCT f.customer_key) FILTER (
            WHERE f.is_merchandise_purchase
        ) AS purchasing_customers,

        COALESCE(
            SUM(f.quantity) FILTER (
                WHERE f.is_merchandise_purchase
            ), 0
        ) AS units_purchased,

        SUM(f.gross_sales_gbp) AS gross_sales_gbp,

        SUM(f.reversal_value_gbp) AS reversal_value_gbp,

        SUM(f.net_sales_gbp) AS net_sales_gbp,

        COALESCE(
            SUM(f.gross_sales_gbp) FILTER (
                WHERE f.has_identified_customer
            ), 0
        ) AS identified_gross_sales_gbp

    FROM retail.fact_transactions AS f

    INNER JOIN retail.dim_country AS c
        ON f.country_key = c.country_key

    WHERE f.eligible_revenue_analysis

    GROUP BY
        c.country_key,
        c.country_name

)

SELECT
    *,

    ROUND(
        gross_sales_gbp
        / NULLIF(purchase_orders, 0),
        2
    ) AS gross_aov_gbp,

    ROUND(
        100 * reversal_value_gbp
        / NULLIF(gross_sales_gbp, 0),
        2
    ) AS reversal_value_pct,

    ROUND(
        100 * identified_gross_sales_gbp
        / NULLIF(gross_sales_gbp, 0),
        2
    ) AS identified_sales_coverage_pct,

    ROUND(
        100 * gross_sales_gbp
        / NULLIF(SUM(gross_sales_gbp) OVER (), 0),
        4
    ) AS gross_sales_share_pct,

    ROUND(
        100 * net_sales_gbp
        / NULLIF(SUM(net_sales_gbp) OVER (), 0),
        4
    ) AS net_sales_share_pct,

    DENSE_RANK() OVER (
        ORDER BY net_sales_gbp DESC
    ) AS market_rank

FROM market_metrics;


-- ==================================================
-- 2. Product performance
-- Preserve original product identities.
-- ==================================================

CREATE OR REPLACE VIEW retail.vw_product_performance AS

WITH description_frequency AS (

    SELECT
        product_key,
        product_description,

        COUNT(*) AS description_count

    FROM retail.fact_transactions

    WHERE is_merchandise_purchase

      AND product_description IS NOT NULL

    GROUP BY
        product_key,
        product_description

),

ranked_descriptions AS (

    SELECT
        *,

        ROW_NUMBER() OVER (
            PARTITION BY product_key
            ORDER BY
                description_count DESC,
                product_description
        ) AS description_rank

    FROM description_frequency

),

product_metrics AS (

    SELECT
        p.product_key,
        p.product_code,
        p.normalized_product_code,

        COUNT(DISTINCT f.invoice_number) FILTER (
            WHERE f.is_merchandise_purchase
        ) AS purchase_orders,

        COUNT(DISTINCT f.customer_key) FILTER (
            WHERE f.is_merchandise_purchase
        ) AS purchasing_customers,

        COALESCE(
            SUM(f.quantity) FILTER (
                WHERE f.is_merchandise_purchase
            ), 0
        ) AS units_purchased,

        COALESCE(
            -SUM(f.quantity) FILTER (
                WHERE f.is_merchandise_reversal
            ), 0
        ) AS units_reversed,

        SUM(f.gross_sales_gbp) AS gross_sales_gbp,

        SUM(f.reversal_value_gbp) AS reversal_value_gbp,

        SUM(f.net_sales_gbp) AS net_sales_gbp

    FROM retail.fact_transactions AS f

    INNER JOIN retail.dim_product AS p
        ON f.product_key = p.product_key

    WHERE f.eligible_revenue_analysis

    GROUP BY
        p.product_key,
        p.product_code,
        p.normalized_product_code

)

SELECT
    p.*,

    d.product_description,

    ROUND(
        p.gross_sales_gbp
        / NULLIF(p.units_purchased, 0),
        2
    ) AS average_unit_selling_price_gbp,

    ROUND(
        100 * p.reversal_value_gbp
        / NULLIF(p.gross_sales_gbp, 0),
        2
    ) AS reversal_value_pct,

    ROUND(
        100 * p.gross_sales_gbp
        / NULLIF(SUM(p.gross_sales_gbp) OVER (), 0),
        4
    ) AS gross_sales_share_pct,

    DENSE_RANK() OVER (
        ORDER BY p.net_sales_gbp DESC
    ) AS net_sales_rank

FROM product_metrics AS p

LEFT JOIN ranked_descriptions AS d
    ON p.product_key = d.product_key
    AND d.description_rank = 1;


-- ==================================================
-- 3. Product revenue concentration
-- Pareto analysis using positive gross sales.
-- ==================================================

CREATE OR REPLACE VIEW retail.vw_product_concentration AS

WITH ranked_products AS (

    SELECT
        product_key,
        product_code,
        product_description,
        gross_sales_gbp,

        ROW_NUMBER() OVER (
            ORDER BY
                gross_sales_gbp DESC,
                product_key
        ) AS product_rank,

        COUNT(*) OVER () AS total_products,

        SUM(gross_sales_gbp) OVER ()
            AS total_gross_sales_gbp,

        SUM(gross_sales_gbp) OVER (
            ORDER BY
                gross_sales_gbp DESC,
                product_key

            ROWS BETWEEN
                UNBOUNDED PRECEDING
                AND CURRENT ROW

        ) AS cumulative_gross_sales_gbp

    FROM retail.vw_product_performance

    WHERE gross_sales_gbp > 0

)

SELECT
    *,

    ROUND(
        100.0 * product_rank
        / total_products,
        4
    ) AS cumulative_product_pct,

    ROUND(
        100 * cumulative_gross_sales_gbp
        / NULLIF(total_gross_sales_gbp, 0),
        4
    ) AS cumulative_sales_pct

FROM ranked_products;


-- ==================================================
-- 4. Product concentration summary
-- ==================================================

CREATE OR REPLACE VIEW
    retail.vw_product_concentration_summary AS

SELECT
    COUNT(*) AS products_sold,

    MAX(cumulative_sales_pct) FILTER (
        WHERE product_rank <= 10
    ) AS top_10_sales_share_pct,

    MAX(cumulative_sales_pct) FILTER (
        WHERE product_rank <= 50
    ) AS top_50_sales_share_pct,

    MAX(cumulative_sales_pct) FILTER (
        WHERE product_rank <= 100
    ) AS top_100_sales_share_pct,

    MIN(product_rank) FILTER (

        WHERE cumulative_gross_sales_gbp
            >= 0.80 * total_gross_sales_gbp

    ) AS products_needed_for_80pct_sales,

    ROUND(

        100.0 * MIN(product_rank) FILTER (

            WHERE cumulative_gross_sales_gbp
                >= 0.80 * total_gross_sales_gbp

        ) / NULLIF(COUNT(*), 0),

        2

    ) AS product_pct_needed_for_80pct_sales

FROM retail.vw_product_concentration;


-- ==================================================
-- 5. Automated validation
-- ==================================================

DO $$

BEGIN

    -- Market totals must reconcile with executive KPIs.

    IF EXISTS (

        SELECT 1

        FROM (

            SELECT
                SUM(gross_sales_gbp) AS gross,
                SUM(reversal_value_gbp) AS reversals,
                SUM(net_sales_gbp) AS net

            FROM retail.vw_market_performance

        ) AS m

        CROSS JOIN retail.vw_executive_kpis AS k

        WHERE m.gross IS DISTINCT FROM k.gross_sales_gbp
           OR m.reversals IS DISTINCT FROM k.reversal_value_gbp
           OR m.net IS DISTINCT FROM k.net_sales_gbp

    ) THEN

        RAISE EXCEPTION
            'Market financial reconciliation failed';

    END IF;


    -- Product totals must reconcile independently.

    IF EXISTS (

        SELECT 1

        FROM (

            SELECT
                SUM(gross_sales_gbp) AS gross,
                SUM(reversal_value_gbp) AS reversals,
                SUM(net_sales_gbp) AS net

            FROM retail.vw_product_performance

        ) AS p

        CROSS JOIN retail.vw_executive_kpis AS k

        WHERE p.gross IS DISTINCT FROM k.gross_sales_gbp
           OR p.reversals IS DISTINCT FROM k.reversal_value_gbp
           OR p.net IS DISTINCT FROM k.net_sales_gbp

    ) THEN

        RAISE EXCEPTION
            'Product financial reconciliation failed';

    END IF;


    -- Verify market coverage.

    IF (

        SELECT COUNT(*)

        FROM retail.vw_market_performance

        WHERE gross_sales_gbp > 0

    ) <> 43 THEN

        RAISE EXCEPTION
            'Purchasing market count mismatch';

    END IF;


    -- Verify product coverage.

    IF (

        SELECT COUNT(*)

        FROM retail.vw_product_concentration

    ) <> 4896 THEN

        RAISE EXCEPTION
            'Products sold count mismatch';

    END IF;


    -- Validate the cumulative concentration endpoint.

    IF (

        SELECT MAX(cumulative_sales_pct)

        FROM retail.vw_product_concentration

    ) IS DISTINCT FROM 100.0000 THEN

        RAISE EXCEPTION
            'Product concentration validation failed';

    END IF;


    RAISE NOTICE
        'All market and product validations passed';

END $$;


COMMIT;
