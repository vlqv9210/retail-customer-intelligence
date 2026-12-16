
/*
Retail Revenue & Customer Growth Intelligence

Phase 5.2: Revenue Growth Decomposition

Purpose:
    Quantify the contribution of customer count,
    purchasing frequency, average order value,
    unidentified sales and recorded reversals
    to changes in net merchandise sales.

Method:
    Sequential factor decomposition.

Data Source:
    Chen, D. (2012). Online Retail II.
    https://doi.org/10.24432/C5CG6D

License: CC BY 4.0
*/

BEGIN;


-- ==================================================
-- 1. Monthly revenue growth factors
-- ==================================================

CREATE OR REPLACE VIEW retail.vw_revenue_drivers AS

WITH order_metrics AS (

    SELECT
        DATE_TRUNC('month', order_date)::DATE
            AS month_start,

        COUNT(*) AS total_orders,

        COUNT(*) FILTER (
            WHERE customer_key IS NOT NULL
        ) AS identified_orders,

        COUNT(*) FILTER (
            WHERE customer_key IS NULL
        ) AS unidentified_orders,

        COUNT(DISTINCT customer_key)
            AS identified_customers,

        COALESCE(
            SUM(gross_order_value_gbp) FILTER (
                WHERE customer_key IS NOT NULL
            ), 0
        ) AS identified_gross_sales_gbp,

        COALESCE(
            SUM(gross_order_value_gbp) FILTER (
                WHERE customer_key IS NULL
            ), 0
        ) AS unidentified_gross_sales_gbp

    FROM retail.vw_purchase_orders

    GROUP BY
        DATE_TRUNC('month', order_date)::DATE

)

SELECT
    m.month_start,
    m.year_month,

    o.total_orders,
    o.identified_orders,
    o.unidentified_orders,
    o.identified_customers,

    o.identified_orders::NUMERIC
        / NULLIF(o.identified_customers, 0)
        AS purchase_frequency,

    o.identified_gross_sales_gbp
        / NULLIF(o.identified_orders, 0)
        AS identified_aov_gbp,

    o.identified_gross_sales_gbp,
    o.unidentified_gross_sales_gbp,

    m.gross_sales_gbp,
    m.reversal_value_gbp,
    m.net_sales_gbp,

    100 * o.identified_gross_sales_gbp
        / NULLIF(m.gross_sales_gbp, 0)
        AS identified_sales_coverage_pct

FROM retail.vw_monthly_performance AS m

INNER JOIN order_metrics AS o
    ON m.month_start = o.month_start

WHERE m.is_complete_month;


-- ==================================================
-- 2. Year-over-year revenue decomposition
-- ==================================================

CREATE OR REPLACE VIEW retail.vw_yoy_revenue_decomposition AS

WITH historical_factors AS (

    SELECT
        *,

        LAG(identified_customers, 12) OVER w
            AS previous_customers,

        LAG(purchase_frequency, 12) OVER w
            AS previous_frequency,

        LAG(identified_aov_gbp, 12) OVER w
            AS previous_aov,

        LAG(unidentified_gross_sales_gbp, 12) OVER w
            AS previous_unidentified_sales,

        LAG(reversal_value_gbp, 12) OVER w
            AS previous_reversals,

        LAG(net_sales_gbp, 12) OVER w
            AS previous_net_sales

    FROM retail.vw_revenue_drivers

    WINDOW w AS (
        ORDER BY month_start
    )

),

growth_effects AS (

    SELECT
        *,

        -- Customer count contribution
        (
            identified_customers - previous_customers
        )
        * previous_frequency
        * previous_aov
            AS customer_count_effect_gbp,

        -- Purchasing frequency contribution
        identified_customers
        * (
            purchase_frequency - previous_frequency
        )
        * previous_aov
            AS purchase_frequency_effect_gbp,

        -- Average order value contribution
        identified_customers
        * purchase_frequency
        * (
            identified_aov_gbp - previous_aov
        )
            AS order_value_effect_gbp,

        -- Unidentified-customer sales contribution
        unidentified_gross_sales_gbp
        - previous_unidentified_sales
            AS unidentified_sales_effect_gbp,

        -- Increased reversals reduce net sales
        previous_reversals
        - reversal_value_gbp
            AS reversal_effect_gbp

    FROM historical_factors

    WHERE previous_net_sales IS NOT NULL

),

reconciled_effects AS (

    SELECT
        *,

        net_sales_gbp - previous_net_sales
            AS observed_sales_change_gbp,

        customer_count_effect_gbp
        + purchase_frequency_effect_gbp
        + order_value_effect_gbp
        + unidentified_sales_effect_gbp
        + reversal_effect_gbp
            AS explained_sales_change_gbp

    FROM growth_effects

)

SELECT
    *,

    100 * observed_sales_change_gbp
        / NULLIF(previous_net_sales, 0)
        AS yoy_growth_pct,

    observed_sales_change_gbp
    - explained_sales_change_gbp
        AS reconciliation_difference_gbp

FROM reconciled_effects;


-- ==================================================
-- 3. Identify dominant monthly growth drivers
-- ==================================================

CREATE OR REPLACE VIEW retail.vw_ranked_growth_drivers AS

WITH unpivoted_effects AS (

    SELECT
        d.month_start,
        d.year_month,
        d.observed_sales_change_gbp,

        e.growth_driver,
        e.contribution_gbp

    FROM retail.vw_yoy_revenue_decomposition AS d

    CROSS JOIN LATERAL (

        VALUES

            (
                'Customer count',
                d.customer_count_effect_gbp
            ),

            (
                'Purchase frequency',
                d.purchase_frequency_effect_gbp
            ),

            (
                'Average order value',
                d.order_value_effect_gbp
            ),

            (
                'Unidentified sales',
                d.unidentified_sales_effect_gbp
            ),

            (
                'Merchandise reversals',
                d.reversal_effect_gbp
            )

    ) AS e (
        growth_driver,
        contribution_gbp
    )

)

SELECT
    *,

    CASE
        WHEN contribution_gbp > 0
            THEN 'Positive contribution'
        WHEN contribution_gbp < 0
            THEN 'Negative contribution'
        ELSE 'No change'
    END AS contribution_direction,

    ROW_NUMBER() OVER (

        PARTITION BY month_start

        ORDER BY
            ABS(contribution_gbp) DESC,
            growth_driver

    ) AS impact_rank

FROM unpivoted_effects;


-- ==================================================
-- 4. Automated revenue decomposition validation
-- ==================================================

DO $$

BEGIN

    -- Verify complete-month coverage.

    IF (
        SELECT COUNT(*)
        FROM retail.vw_revenue_drivers
    ) <> 24 THEN

        RAISE EXCEPTION
            'Expected 24 complete months';

    END IF;


    -- Verify sufficient identified-customer activity.

    IF EXISTS (

        SELECT 1

        FROM retail.vw_revenue_drivers

        WHERE identified_customers <= 0
           OR identified_orders <= 0
           OR identified_aov_gbp IS NULL

    ) THEN

        RAISE EXCEPTION
            'Invalid monthly revenue factors';

    END IF;


    -- Verify gross sales population reconciliation.

    IF EXISTS (

        SELECT 1

        FROM retail.vw_revenue_drivers

        WHERE identified_gross_sales_gbp
              + unidentified_gross_sales_gbp
              <> gross_sales_gbp

           OR identified_orders
              + unidentified_orders
              <> total_orders

    ) THEN

        RAISE EXCEPTION
            'Revenue population reconciliation failed';

    END IF;


    -- Verify the factor identity.

    IF EXISTS (

        SELECT 1

        FROM retail.vw_revenue_drivers

        WHERE ABS(

            identified_customers
            * purchase_frequency
            * identified_aov_gbp

            - identified_gross_sales_gbp

        ) > 0.01

    ) THEN

        RAISE EXCEPTION
            'Revenue factor identity failed';

    END IF;


    -- Verify year-over-year coverage.

    IF (
        SELECT COUNT(*)
        FROM retail.vw_yoy_revenue_decomposition
    ) <> 12 THEN

        RAISE EXCEPTION
            'Expected 12 year-over-year comparisons';

    END IF;


    -- Validate decomposition accuracy.

    IF EXISTS (

        SELECT 1

        FROM retail.vw_yoy_revenue_decomposition

        WHERE reconciliation_difference_gbp IS NULL

           OR ABS(
               reconciliation_difference_gbp
           ) > 0.01

    ) THEN

        RAISE EXCEPTION
            'Revenue decomposition failed';

    END IF;


    -- Five driver contributions per comparison.

    IF (
        SELECT COUNT(*)
        FROM retail.vw_ranked_growth_drivers
    ) <> 60 THEN

        RAISE EXCEPTION
            'Growth driver count mismatch';

    END IF;


    RAISE NOTICE
        'All revenue decomposition validations passed';

END $$;


COMMIT;
