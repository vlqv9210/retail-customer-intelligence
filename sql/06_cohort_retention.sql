/*
Retail Revenue & Customer Growth Intelligence
Phase 5.5: Optimized cohort retention and reversal sensitivity
Source: Chen, D. (2012). Online Retail II.
https://doi.org/10.24432/C5CG6D
License: CC BY 4.0 https://creativecommons.org/licenses/by/4.0/
Period: 2009-12-01 through 2011-11-30.
Run once after the preceding warehouse views are committed.
All materialized views are local/private and represent a static snapshot.
If source data changes, refresh in dependency order and rerun validation.
*/
\set ON_ERROR_STOP on
\timing on

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '5min';
SET LOCAL work_mem = '64MB';

-- 1. Aggregate merchandise quantities once, then construct invoice signatures.
-- Preserve the original matching rules and reject mixed customer, country or date invoices.
\echo Building invoice signatures...
CREATE MATERIALIZED VIEW retail.mv_merchandise_invoice_signatures AS
WITH product_quantities AS (
    SELECT invoice_number,
           CASE WHEN is_merchandise_purchase THEN 'Purchase'
                ELSE 'Reversal' END AS direction,
           product_key, unit_price_gbp,
           SUM(ABS(quantity)) AS total_units,
           MIN(customer_key) AS min_customer,
           MAX(customer_key) AS max_customer,
           BOOL_AND(customer_key IS NOT NULL) AS all_identified,
           MIN(country_key) AS min_country,
           MAX(country_key) AS max_country,
           MIN(date_key) AS min_date,
           MAX(date_key) AS max_date,
           MIN(invoice_timestamp) AS first_timestamp,
           MAX(invoice_timestamp) AS last_timestamp
    FROM retail.fact_transactions
    WHERE eligible_revenue_analysis
      AND date_key < DATE '2011-12-01'
    GROUP BY invoice_number, 2, product_key, unit_price_gbp
)
SELECT invoice_number, direction,
       MIN(min_customer) AS customer_key,
       MIN(min_country) AS country_key,
       MIN(min_date) AS invoice_date,
       MIN(first_timestamp) AS first_timestamp,
       MAX(last_timestamp) AS last_timestamp,
       JSONB_AGG(JSONB_BUILD_ARRAY(product_key, unit_price_gbp, total_units)
                 ORDER BY product_key, unit_price_gbp) AS merchandise_signature
FROM product_quantities
GROUP BY invoice_number, direction
HAVING BOOL_AND(all_identified)
   AND MIN(min_customer) = MAX(max_customer)
   AND MIN(min_country) = MAX(max_country)
   AND MIN(min_date) = MAX(max_date);

CREATE INDEX idx_cohort_invoice_match
ON retail.mv_merchandise_invoice_signatures
    (direction, customer_key, country_key, invoice_date);
ANALYZE retail.mv_merchandise_invoice_signatures;

-- 2. Exact, same-day, uniquely matched full merchandise reversal candidates.
-- Compare only invoices for the same customer, country and day.
\echo Matching same-day full reversals...
CREATE MATERIALIZED VIEW retail.vw_same_day_reversal_matches AS
WITH candidate_matches AS (
    SELECT p.invoice_number AS purchase_invoice,
           r.invoice_number AS reversal_invoice,
           p.customer_key, p.country_key, p.invoice_date,
           p.first_timestamp AS purchase_timestamp,
           r.first_timestamp AS reversal_timestamp,
           COUNT(*) OVER (PARTITION BY p.invoice_number) AS purchase_match_count,
           COUNT(*) OVER (PARTITION BY r.invoice_number) AS reversal_match_count
    FROM retail.mv_merchandise_invoice_signatures p
    JOIN retail.mv_merchandise_invoice_signatures r
      ON p.customer_key = r.customer_key
     AND p.country_key = r.country_key
     AND p.invoice_date = r.invoice_date
     AND r.first_timestamp > p.last_timestamp
     AND p.merchandise_signature = r.merchandise_signature
    WHERE p.direction = 'Purchase' AND r.direction = 'Reversal'
)
SELECT purchase_invoice, reversal_invoice, customer_key, country_key,
       invoice_date, purchase_timestamp, reversal_timestamp
FROM candidate_matches
WHERE purchase_match_count = 1 AND reversal_match_count = 1;

CREATE UNIQUE INDEX idx_cohort_matched_purchase
ON retail.vw_same_day_reversal_matches (purchase_invoice);
CREATE UNIQUE INDEX idx_cohort_matched_reversal
ON retail.vw_same_day_reversal_matches (reversal_invoice);
ANALYZE retail.vw_same_day_reversal_matches;

-- 3. Recorded identified-customer purchase events.
\echo Building customer purchase events...
CREATE MATERIALIZED VIEW retail.vw_customer_purchase_events AS
SELECT p.invoice_number, p.customer_key, p.order_date, p.order_timestamp,
       p.country_key, p.gross_order_value_gbp,
       DATE_TRUNC('month', p.order_date)::DATE AS purchase_month,
       m.purchase_invoice IS NOT NULL AS matched_same_day_reversal
FROM retail.vw_purchase_orders p
LEFT JOIN retail.vw_same_day_reversal_matches m
  ON p.invoice_number = m.purchase_invoice
WHERE p.customer_key IS NOT NULL
  AND p.order_date >= DATE '2009-12-01'
  AND p.order_date < DATE '2011-12-01';
CREATE UNIQUE INDEX idx_cohort_purchase_event_invoice
ON retail.vw_customer_purchase_events (invoice_number);
ANALYZE retail.vw_customer_purchase_events;

-- 4. First observed purchase cohorts, with observable zero-activity months.
-- Unobservable months are omitted, not treated as zero retention.
\echo Building cohort retention matrix...
CREATE MATERIALIZED VIEW retail.vw_cohort_retention AS
WITH purchase_scenarios AS (
    SELECT 'Recorded Purchases'::TEXT AS scenario, customer_key, purchase_month
    FROM retail.vw_customer_purchase_events
    UNION ALL
    SELECT 'Reversal-Adjusted'::TEXT AS scenario, customer_key, purchase_month
    FROM retail.vw_customer_purchase_events
    WHERE NOT matched_same_day_reversal
), customer_months AS (
    SELECT DISTINCT scenario, customer_key, purchase_month FROM purchase_scenarios
), customer_cohorts AS (
    SELECT scenario, customer_key, MIN(purchase_month) AS cohort_month
    FROM customer_months GROUP BY scenario, customer_key
), cohort_sizes AS (
    SELECT scenario, cohort_month, COUNT(*) AS cohort_size
    FROM customer_cohorts GROUP BY scenario, cohort_month
), cohort_activity AS (
    SELECT c.scenario, c.cohort_month, m.purchase_month AS activity_month,
           COUNT(*) AS active_customers
    FROM customer_cohorts c
    JOIN customer_months m ON c.scenario = m.scenario AND c.customer_key = m.customer_key
    GROUP BY c.scenario, c.cohort_month, m.purchase_month
), complete_months AS (
    SELECT DISTINCT month_start FROM retail.dim_date WHERE is_complete_month
), cohort_grid AS (
    SELECT s.scenario, s.cohort_month, m.month_start AS activity_month, s.cohort_size,
           (EXTRACT(YEAR FROM m.month_start)::INTEGER - EXTRACT(YEAR FROM s.cohort_month)::INTEGER) * 12
           + EXTRACT(MONTH FROM m.month_start)::INTEGER - EXTRACT(MONTH FROM s.cohort_month)::INTEGER AS month_number
    FROM cohort_sizes s JOIN complete_months m ON m.month_start >= s.cohort_month
)
SELECT g.scenario, g.cohort_month, g.activity_month, g.month_number, g.cohort_size,
       COALESCE(a.active_customers, 0) AS active_customers,
       ROUND(100.0 * COALESCE(a.active_customers, 0) / NULLIF(g.cohort_size, 0), 2) AS retention_pct
FROM cohort_grid g LEFT JOIN cohort_activity a
  ON g.scenario = a.scenario AND g.cohort_month = a.cohort_month AND g.activity_month = a.activity_month;
CREATE UNIQUE INDEX idx_cohort_retention_cell
ON retail.vw_cohort_retention (scenario, cohort_month, month_number);
ANALYZE retail.vw_cohort_retention;

-- 5. Weighted lifecycle-month retention across observable cohorts.
\echo Building weighted retention curve...
CREATE MATERIALIZED VIEW retail.vw_retention_by_age AS
SELECT scenario, month_number, COUNT(*) AS observable_cohorts,
       SUM(cohort_size) AS eligible_customers, SUM(active_customers) AS active_customers,
       ROUND(100.0 * SUM(active_customers) / NULLIF(SUM(cohort_size), 0), 2) AS weighted_retention_pct
FROM retail.vw_cohort_retention
GROUP BY scenario, month_number;

-- 6. Validate the snapshot before committing any new objects.
\echo Running cohort validations...
DO $$
BEGIN
    IF EXISTS (SELECT purchase_invoice FROM retail.vw_same_day_reversal_matches GROUP BY purchase_invoice HAVING COUNT(*) > 1)
       OR EXISTS (SELECT reversal_invoice FROM retail.vw_same_day_reversal_matches GROUP BY reversal_invoice HAVING COUNT(*) > 1) THEN
        RAISE EXCEPTION 'Ambiguous reversal matches';
    END IF;
    IF (SELECT COUNT(DISTINCT customer_key) FROM retail.vw_customer_purchase_events) <> 5824 THEN
        RAISE EXCEPTION 'Customer population mismatch';
    END IF;
    IF (SELECT COUNT(*) FROM retail.vw_customer_purchase_events) IS DISTINCT FROM
       (SELECT SUM(purchase_frequency) FROM retail.vw_customer_profile) THEN
        RAISE EXCEPTION 'Purchase event count mismatch';
    END IF;
    IF EXISTS (SELECT 1 FROM retail.vw_cohort_retention WHERE month_number = 0 AND active_customers <> cohort_size) THEN
        RAISE EXCEPTION 'Month zero retention mismatch';
    END IF;
    IF EXISTS (SELECT 1 FROM retail.vw_cohort_retention WHERE retention_pct NOT BETWEEN 0 AND 100 OR active_customers > cohort_size OR month_number < 0 OR activity_month >= DATE '2011-12-01') THEN
        RAISE EXCEPTION 'Invalid retention observation';
    END IF;
    IF (SELECT SUM(cohort_size) FROM retail.vw_cohort_retention WHERE scenario = 'Recorded Purchases' AND month_number = 0) IS DISTINCT FROM 5824 THEN
        RAISE EXCEPTION 'Cohort population mismatch';
    END IF;
    IF (SELECT SUM(cohort_size) FROM retail.vw_cohort_retention WHERE scenario = 'Reversal-Adjusted' AND month_number = 0) IS DISTINCT FROM
       (SELECT COUNT(DISTINCT customer_key) FROM retail.vw_customer_purchase_events WHERE NOT matched_same_day_reversal) THEN
        RAISE EXCEPTION 'Adjusted cohort population mismatch';
    END IF;
    RAISE NOTICE 'All cohort retention validations passed';
END $$;
COMMIT;
