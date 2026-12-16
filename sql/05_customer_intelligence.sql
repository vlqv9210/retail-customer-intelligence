
/*
Retail Revenue & Customer Growth Intelligence

Phase 5.4: Customer Concentration and RFM Segmentation

Objectives:
    1. Construct customer-level purchase profiles.
    2. Measure repeat purchasing behavior.
    3. Investigate customer revenue concentration.
    4. Develop actionable RFM customer segments.

Observation period:
    December 2009 through November 2011.

RFM reference date:
    December 1, 2011.

Source:
    Chen, D. (2012). Online Retail II.
    https://doi.org/10.24432/C5CG6D

License:
    CC BY 4.0
    https://creativecommons.org/licenses/by/4.0/
*/

BEGIN;


-- ==================================================
-- 1. Customer purchase profiles
-- Grain: one identified purchasing customer
-- ==================================================

CREATE OR REPLACE VIEW retail.vw_customer_profile AS

WITH customer_metrics AS (

    SELECT
        customer_key,

        MIN(order_date) AS first_observed_purchase,

        MAX(order_date) AS last_observed_purchase,

        COUNT(*) AS purchase_frequency,

        SUM(transaction_lines) AS transaction_lines,

        SUM(units_purchased) AS units_purchased,

        SUM(gross_order_value_gbp)
            AS monetary_value_gbp

    FROM retail.vw_purchase_orders

    WHERE customer_key IS NOT NULL

      AND order_date >= DATE '2009-12-01'

      AND order_date < DATE '2011-12-01'

    GROUP BY customer_key

)

SELECT
    *,

    DATE '2011-12-01' AS reference_date,

    DATE '2011-12-01' - last_observed_purchase
        AS recency_days,

    last_observed_purchase - first_observed_purchase
        AS observed_purchase_span_days,

    ROUND(
        monetary_value_gbp
        / NULLIF(purchase_frequency, 0),
        2
    ) AS average_order_value_gbp,

    purchase_frequency > 1
        AS is_repeat_customer,

    CASE

        WHEN purchase_frequency > 1

        THEN ROUND(

            (
                last_observed_purchase
                - first_observed_purchase
            )::NUMERIC

            / (purchase_frequency - 1),

            2
        )

        ELSE NULL

    END AS average_purchase_interval_days

FROM customer_metrics;


-- ==================================================
-- 2. Customer revenue concentration
-- ==================================================

CREATE OR REPLACE VIEW
    retail.vw_customer_concentration AS

WITH ranked_customers AS (

    SELECT
        customer_key,
        purchase_frequency,
        monetary_value_gbp,

        ROW_NUMBER() OVER (

            ORDER BY
                monetary_value_gbp DESC,
                customer_key

        ) AS customer_rank,

        COUNT(*) OVER ()
            AS total_customers,

        SUM(monetary_value_gbp) OVER ()
            AS total_identified_sales_gbp,

        SUM(monetary_value_gbp) OVER (

            ORDER BY
                monetary_value_gbp DESC,
                customer_key

            ROWS BETWEEN
                UNBOUNDED PRECEDING
                AND CURRENT ROW

        ) AS cumulative_sales_gbp

    FROM retail.vw_customer_profile

)

SELECT
    *,

    ROUND(

        100 * monetary_value_gbp
        / NULLIF(total_identified_sales_gbp, 0),

        4

    ) AS customer_sales_share_pct,

    ROUND(

        100.0 * customer_rank
        / total_customers,

        4

    ) AS cumulative_customer_pct,

    ROUND(

        100 * cumulative_sales_gbp
        / NULLIF(total_identified_sales_gbp, 0),

        4

    ) AS cumulative_sales_pct

FROM ranked_customers;


-- ==================================================
-- 3. Customer concentration summary
-- ==================================================

CREATE OR REPLACE VIEW
    retail.vw_customer_concentration_summary AS

SELECT

    COUNT(*) AS purchasing_customers,

    MAX(total_identified_sales_gbp)
        AS identified_gross_sales_gbp,

    MAX(cumulative_sales_pct) FILTER (

        WHERE customer_rank
            <= CEIL(total_customers * 0.01)

    ) AS top_1pct_sales_share,

    MAX(cumulative_sales_pct) FILTER (

        WHERE customer_rank
            <= CEIL(total_customers * 0.10)

    ) AS top_10pct_sales_share,

    MAX(cumulative_sales_pct) FILTER (

        WHERE customer_rank
            <= CEIL(total_customers * 0.20)

    ) AS top_20pct_sales_share,

    MIN(customer_rank) FILTER (

        WHERE cumulative_sales_gbp
            >= 0.80 * total_identified_sales_gbp

    ) AS customers_needed_for_80pct_sales,

    ROUND(

        100.0 * MIN(customer_rank) FILTER (

            WHERE cumulative_sales_gbp
                >= 0.80 * total_identified_sales_gbp

        ) / NULLIF(COUNT(*), 0),

        2

    ) AS customer_pct_needed_for_80pct_sales

FROM retail.vw_customer_concentration;


-- ==================================================
-- 4. RFM scores
-- Higher scores indicate stronger observed behavior.
-- PERCENT_RANK preserves tied observations.
-- ==================================================

CREATE OR REPLACE VIEW retail.vw_customer_rfm AS

WITH scored_customers AS (

    SELECT
        *,

        LEAST(

            5,

            1 + FLOOR(

                5 * PERCENT_RANK() OVER (
                    ORDER BY recency_days DESC
                )

            )::INTEGER

        ) AS recency_score,

        LEAST(

            5,

            1 + FLOOR(

                5 * PERCENT_RANK() OVER (
                    ORDER BY purchase_frequency ASC
                )

            )::INTEGER

        ) AS frequency_score,

        LEAST(

            5,

            1 + FLOOR(

                5 * PERCENT_RANK() OVER (
                    ORDER BY monetary_value_gbp ASC
                )

            )::INTEGER

        ) AS monetary_score

    FROM retail.vw_customer_profile

),

segmented_customers AS (

    SELECT
        *,

        CONCAT(
            recency_score,
            frequency_score,
            monetary_score
        ) AS rfm_score,

        CASE

            WHEN recency_score >= 4
             AND frequency_score >= 4
             AND monetary_score >= 4

                THEN 'Champions'

            WHEN recency_score >= 3
             AND frequency_score >= 4

                THEN 'Loyal Customers'

            WHEN recency_score <= 2
             AND frequency_score >= 3

                THEN 'At Risk'

            WHEN purchase_frequency = 1
             AND recency_days <= 90

                THEN 'Recent One-Time Customers'

            WHEN recency_score <= 2

                THEN 'Inactive Customers'

            ELSE 'Developing Customers'

        END AS customer_segment

    FROM scored_customers

)

SELECT
    *

FROM segmented_customers;


-- ==================================================
-- 5. Customer segment summary
-- Aggregate output for business reporting.
-- ==================================================

CREATE OR REPLACE VIEW
    retail.vw_customer_segment_summary AS

WITH segment_metrics AS (

    SELECT
        customer_segment,

        COUNT(*) AS customers,

        SUM(purchase_frequency)
            AS purchase_orders,

        SUM(monetary_value_gbp)
            AS gross_sales_gbp,

        AVG(recency_days)
            AS average_recency_days,

        AVG(purchase_frequency)
            AS average_purchase_frequency,

        AVG(monetary_value_gbp)
            AS average_customer_value_gbp,

        COUNT(*) FILTER (
            WHERE is_repeat_customer
        ) AS repeat_customers

    FROM retail.vw_customer_rfm

    GROUP BY customer_segment

)

SELECT
    customer_segment,
    customers,

    ROUND(

        100.0 * customers
        / NULLIF(SUM(customers) OVER (), 0),

        2

    ) AS customer_share_pct,

    purchase_orders,

    ROUND(gross_sales_gbp, 2)
        AS gross_sales_gbp,

    ROUND(

        100 * gross_sales_gbp
        / NULLIF(SUM(gross_sales_gbp) OVER (), 0),

        2

    ) AS gross_sales_share_pct,

    ROUND(average_recency_days, 1)
        AS average_recency_days,

    ROUND(average_purchase_frequency, 2)
        AS average_purchase_frequency,

    ROUND(average_customer_value_gbp, 2)
        AS average_customer_value_gbp,

    repeat_customers,

    ROUND(

        100.0 * repeat_customers
        / NULLIF(customers, 0),

        2

    ) AS repeat_customer_pct

FROM segment_metrics;


-- ==================================================
-- 6. Automated customer analytics validation
-- ==================================================

DO $$

BEGIN

    -- One profile per customer.

    IF (

        SELECT COUNT(*)
        FROM retail.vw_customer_profile

    ) <> (

        SELECT COUNT(DISTINCT customer_key)
        FROM retail.vw_customer_profile

    ) THEN

        RAISE EXCEPTION
            'Duplicate customer profiles';

    END IF;


    -- Validate customer profile dates and values.

    IF EXISTS (

        SELECT 1

        FROM retail.vw_customer_profile

        WHERE recency_days <= 0

           OR purchase_frequency <= 0

           OR monetary_value_gbp <= 0

           OR first_observed_purchase
                > last_observed_purchase

           OR last_observed_purchase
                >= reference_date

    ) THEN

        RAISE EXCEPTION
            'Invalid customer profile';

    END IF;


    -- Reconcile identified-customer sales against
    -- the previous complete-month revenue views.

    IF (

        SELECT SUM(monetary_value_gbp)

        FROM retail.vw_customer_profile

    ) IS DISTINCT FROM (

        SELECT SUM(identified_gross_sales_gbp)

        FROM retail.vw_revenue_drivers

    ) THEN

        RAISE EXCEPTION
            'Customer sales reconciliation failed';

    END IF;


    -- Reconcile identified purchase invoice counts.

    IF (

        SELECT SUM(purchase_frequency)

        FROM retail.vw_customer_profile

    ) IS DISTINCT FROM (

        SELECT SUM(identified_orders)

        FROM retail.vw_revenue_drivers

    ) THEN

        RAISE EXCEPTION
            'Customer order reconciliation failed';

    END IF;


    -- Validate RFM score range.

    IF EXISTS (

        SELECT 1

        FROM retail.vw_customer_rfm

        WHERE recency_score NOT BETWEEN 1 AND 5

           OR frequency_score NOT BETWEEN 1 AND 5

           OR monetary_score NOT BETWEEN 1 AND 5

           OR customer_segment IS NULL

    ) THEN

        RAISE EXCEPTION
            'Invalid RFM score or segment';

    END IF;


    -- Every customer must belong to one segment.

    IF (

        SELECT SUM(customers)

        FROM retail.vw_customer_segment_summary

    ) <> (

        SELECT COUNT(*)

        FROM retail.vw_customer_profile

    ) THEN

        RAISE EXCEPTION
            'Customer segmentation count mismatch';

    END IF;


    -- Verify the concentration endpoint.

    IF (

        SELECT MAX(cumulative_sales_pct)

        FROM retail.vw_customer_concentration

    ) IS DISTINCT FROM 100.0000 THEN

        RAISE EXCEPTION
            'Customer concentration failed';

    END IF;


    RAISE NOTICE
        'All customer intelligence validations passed';

END $$;


COMMIT;
