/*
Retail Revenue & Customer Growth Intelligence
Phase 9: Market basket and cross-selling opportunities
Source: Chen, D. (2012), Online Retail II.
https://doi.org/10.24432/C5CG6D | CC BY 4.0
https://creativecommons.org/licenses/by/4.0/
Derived analysis; complete months Dec 2009–Nov 2011.
One basket = one recorded merchandise purchase invoice.
Original product codes remain distinct; repeated units count once.
Candidate pairs restricted to 100 most frequent product codes.
All eligible purchase invoices remain in the support denominator.
*/
\timing on
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '5min';

\echo Building product purchase frequencies...
CREATE MATERIALIZED VIEW retail.mv_basket_product_frequency AS
WITH baskets AS MATERIALIZED (
    SELECT DISTINCT invoice_number, product_key
    FROM retail.fact_transactions
    WHERE is_merchandise_purchase
      AND date_key >= DATE '2009-12-01'
      AND date_key < DATE '2011-12-01'
), counts AS (
    SELECT product_key, COUNT(*) AS product_orders
    FROM baskets
    GROUP BY product_key
), totals AS (
    SELECT COUNT(DISTINCT invoice_number) AS total_orders
    FROM baskets
)
SELECT c.product_key, p.product_code, c.product_orders,
       t.total_orders,
       c.product_orders::numeric / t.total_orders AS product_support,
       ROW_NUMBER() OVER (ORDER BY c.product_orders DESC, c.product_key) AS frequency_rank
FROM counts c
JOIN retail.dim_product p USING (product_key)
CROSS JOIN totals t;

CREATE UNIQUE INDEX idx_basket_product_key
    ON retail.mv_basket_product_frequency(product_key);
ANALYZE retail.mv_basket_product_frequency;

\echo Counting co-purchases among the top 100 product codes...
CREATE MATERIALIZED VIEW retail.mv_basket_pair_counts AS
WITH top_products AS MATERIALIZED (
    SELECT product_key
    FROM retail.mv_basket_product_frequency
    WHERE frequency_rank <= 100
), baskets AS MATERIALIZED (
    SELECT DISTINCT f.invoice_number, f.product_key
    FROM retail.fact_transactions f
    JOIN top_products p USING (product_key)
    WHERE f.is_merchandise_purchase
      AND f.date_key >= DATE '2009-12-01'
      AND f.date_key < DATE '2011-12-01'
)
SELECT a.product_key AS product_a_key,
       b.product_key AS product_b_key,
       COUNT(*) AS joint_orders
FROM baskets a
JOIN baskets b ON a.invoice_number = b.invoice_number
               AND a.product_key < b.product_key
GROUP BY a.product_key, b.product_key;

CREATE UNIQUE INDEX idx_basket_pair_keys
    ON retail.mv_basket_pair_counts(product_a_key, product_b_key);
ANALYZE retail.mv_basket_pair_counts;

\echo Calculating directional association rules...
CREATE VIEW retail.vw_market_basket_rules AS
WITH directed AS (
    SELECT product_a_key AS antecedent_key,
           product_b_key AS consequent_key, joint_orders
    FROM retail.mv_basket_pair_counts
    UNION ALL
    SELECT product_b_key, product_a_key, joint_orders
    FROM retail.mv_basket_pair_counts
)
SELECT d.antecedent_key, d.consequent_key,
       a.product_code AS antecedent_code,
       b.product_code AS consequent_code,
       a.product_orders AS antecedent_orders,
       b.product_orders AS consequent_orders,
       d.joint_orders, a.total_orders,
       d.joint_orders::numeric / a.total_orders AS support,
       d.joint_orders::numeric / a.product_orders AS confidence,
       d.joint_orders::numeric * a.total_orders
           / (a.product_orders::numeric * b.product_orders) AS lift
FROM directed d
JOIN retail.mv_basket_product_frequency a
  ON a.product_key = d.antecedent_key
JOIN retail.mv_basket_product_frequency b
  ON b.product_key = d.consequent_key;

\echo Validating basket counts and association rules...
DO $$
DECLARE
    expected_orders bigint;
BEGIN
    SELECT COUNT(*) INTO expected_orders
    FROM retail.vw_purchase_orders
    WHERE order_date >= DATE '2009-12-01'
      AND order_date < DATE '2011-12-01';

    IF expected_orders <= 0 OR NOT EXISTS (
        SELECT 1 FROM retail.mv_basket_product_frequency
    ) OR EXISTS (
        SELECT 1 FROM retail.mv_basket_product_frequency
        WHERE total_orders <> expected_orders
           OR product_orders <= 0 OR product_orders > total_orders
    ) THEN
        RAISE EXCEPTION 'Product frequency denominator mismatch';
    END IF;

    IF EXISTS (
        SELECT 1 FROM retail.vw_market_basket_rules
        WHERE antecedent_key = consequent_key
           OR joint_orders <= 0
           OR joint_orders > LEAST(antecedent_orders, consequent_orders)
           OR support NOT BETWEEN 0 AND 1
           OR confidence NOT BETWEEN 0 AND 1
           OR lift <= 0
    ) THEN
        RAISE EXCEPTION 'Invalid association rule';
    END IF;

    IF (SELECT COUNT(*) FROM retail.vw_market_basket_rules)
       <> 2 * (SELECT COUNT(*) FROM retail.mv_basket_pair_counts) THEN
        RAISE EXCEPTION 'Directional rule count mismatch';
    END IF;

    RAISE NOTICE 'All basket validation checks passed. Total purchase invoices: %', expected_orders;
END $$;
COMMIT;

\echo Market basket analysis complete.
