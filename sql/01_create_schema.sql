
/*
Retail Revenue & Customer Growth Intelligence

Phase 4.1: PostgreSQL Dimensional Data Warehouse

Purpose:
    Create a star schema for retail business analytics
    with relational constraints and financial validation.

Fact grain:
    One reconciled transaction line.

Data Source:
    Chen, D. (2012). Online Retail II.
    https://doi.org/10.24432/C5CG6D

Data License:
    CC BY 4.0
*/


BEGIN;


-- ==================================================
-- 1. Create analytical schema
-- ==================================================

CREATE SCHEMA retail;


-- ==================================================
-- 2. Customer dimension
-- ==================================================

CREATE TABLE retail.dim_customer (

    customer_key BIGINT
        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    customer_id VARCHAR(50) NOT NULL UNIQUE

);


-- ==================================================
-- 3. Product dimension
-- ==================================================

CREATE TABLE retail.dim_product (

    product_key BIGINT
        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    product_code VARCHAR(100) NOT NULL UNIQUE,

    normalized_product_code VARCHAR(100) NOT NULL

);

-- Original product codes remain distinct until
-- normalization collisions are fully reviewed.


-- ==================================================
-- 4. Country dimension
-- ==================================================

CREATE TABLE retail.dim_country (

    country_key INTEGER
        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    country_name VARCHAR(100) NOT NULL UNIQUE

);


-- ==================================================
-- 5. Date dimension
-- ==================================================

CREATE TABLE retail.dim_date (

    date_key DATE PRIMARY KEY,

    year SMALLINT NOT NULL,

    quarter SMALLINT NOT NULL
        CHECK (quarter BETWEEN 1 AND 4),

    month_number SMALLINT NOT NULL
        CHECK (month_number BETWEEN 1 AND 12),

    month_name VARCHAR(20) NOT NULL,

    year_month CHAR(7) NOT NULL,

    month_start DATE NOT NULL,

    day_of_week VARCHAR(20) NOT NULL,

    is_weekend BOOLEAN NOT NULL,

    is_q4 BOOLEAN NOT NULL,

    is_complete_month BOOLEAN NOT NULL

);


-- ==================================================
-- 6. Transaction fact table
-- ==================================================

CREATE TABLE retail.fact_transactions (

    -- Transaction identifiers

    transaction_id VARCHAR(100) PRIMARY KEY,

    invoice_number VARCHAR(50) NOT NULL,

    invoice_timestamp TIMESTAMP NOT NULL,


    -- Dimension relationships

    customer_key BIGINT
        REFERENCES retail.dim_customer(customer_key),

    product_key BIGINT NOT NULL
        REFERENCES retail.dim_product(product_key),

    country_key INTEGER NOT NULL
        REFERENCES retail.dim_country(country_key),

    date_key DATE NOT NULL
        REFERENCES retail.dim_date(date_key),


    -- Transaction-level product description

    product_description TEXT,


    -- Original financial observations

    quantity BIGINT NOT NULL,

    unit_price_gbp NUMERIC NOT NULL,

    line_value_gbp NUMERIC NOT NULL,


    -- Transaction classification

    code_category VARCHAR(100) NOT NULL,

    classification_rule VARCHAR(150) NOT NULL,

    transaction_direction VARCHAR(100) NOT NULL,


    -- Analytical population indicators

    is_merchandise_purchase BOOLEAN NOT NULL,

    is_merchandise_reversal BOOLEAN NOT NULL,

    has_identified_customer BOOLEAN NOT NULL,

    eligible_revenue_analysis BOOLEAN NOT NULL,

    eligible_customer_analysis BOOLEAN NOT NULL,

    eligible_purchase_event BOOLEAN NOT NULL,

    eligible_monthly_comparison BOOLEAN NOT NULL,


    -- Calculated financial measures

    gross_sales_gbp NUMERIC NOT NULL
        CHECK (gross_sales_gbp >= 0),

    reversal_value_gbp NUMERIC NOT NULL
        CHECK (reversal_value_gbp >= 0),

    net_sales_gbp NUMERIC NOT NULL,

    other_signed_value_gbp NUMERIC NOT NULL,


    -- Data quality and source lineage

    potential_repeated_line BOOLEAN NOT NULL,

    needs_classification_review BOOLEAN NOT NULL,

    source_sheet VARCHAR(100) NOT NULL,

    source_row INTEGER NOT NULL
        CHECK (source_row >= 2),


    -- Unique source lineage

    CONSTRAINT uq_transaction_source
        UNIQUE (source_sheet, source_row),


    -- Calendar integrity

    CONSTRAINT chk_transaction_date
        CHECK (
            date_key = invoice_timestamp::DATE
        ),


    -- Financial integrity

    CONSTRAINT chk_line_value
        CHECK (
            line_value_gbp = quantity * unit_price_gbp
        ),

    CONSTRAINT chk_net_sales
        CHECK (
            net_sales_gbp =
            gross_sales_gbp - reversal_value_gbp
        ),

    CONSTRAINT chk_financial_reconciliation
        CHECK (
            line_value_gbp =
            net_sales_gbp + other_signed_value_gbp
        ),


    -- Purchase and reversal integrity

    CONSTRAINT chk_transaction_separation
        CHECK (
            NOT (
                is_merchandise_purchase
                AND is_merchandise_reversal
            )
        ),

    CONSTRAINT chk_purchase_direction
        CHECK (
            NOT is_merchandise_purchase
            OR (quantity > 0 AND unit_price_gbp > 0)
        ),

    CONSTRAINT chk_reversal_direction
        CHECK (
            NOT is_merchandise_reversal
            OR (quantity < 0 AND unit_price_gbp > 0)
        ),


    -- Customer and sample eligibility

    CONSTRAINT chk_customer_identification
        CHECK (
            has_identified_customer =
            (customer_key IS NOT NULL)
        ),

    CONSTRAINT chk_revenue_population
        CHECK (
            eligible_revenue_analysis =
            (
                is_merchandise_purchase
                OR is_merchandise_reversal
            )
        ),

    CONSTRAINT chk_customer_population
        CHECK (
            eligible_customer_analysis =
            (
                eligible_revenue_analysis
                AND has_identified_customer
            )
        ),

    CONSTRAINT chk_purchase_event
        CHECK (
            eligible_purchase_event =
            (
                is_merchandise_purchase
                AND has_identified_customer
            )
        )

);


-- ==================================================
-- 7. Analytical indexes
-- ==================================================

CREATE INDEX idx_fact_date
    ON retail.fact_transactions(date_key);

CREATE INDEX idx_fact_customer
    ON retail.fact_transactions(customer_key);

CREATE INDEX idx_fact_product
    ON retail.fact_transactions(product_key);

CREATE INDEX idx_fact_country
    ON retail.fact_transactions(country_key);

CREATE INDEX idx_fact_invoice
    ON retail.fact_transactions(invoice_number);

CREATE INDEX idx_fact_category
    ON retail.fact_transactions(code_category);


-- Composite index for customer purchase histories.

CREATE INDEX idx_fact_customer_date
    ON retail.fact_transactions(
        customer_key, date_key
    );


-- ==================================================
-- 8. Database documentation
-- ==================================================

COMMENT ON SCHEMA retail IS
    'Dimensional warehouse for retail business analytics';

COMMENT ON TABLE retail.fact_transactions IS
    'One reconciled retail transaction line per record';

COMMENT ON TABLE retail.dim_customer IS
    'Identified customers from the source dataset';

COMMENT ON TABLE retail.dim_product IS
    'Original product codes and normalized variants';

COMMENT ON TABLE retail.dim_country IS
    'Geographical markets in the source dataset';

COMMENT ON TABLE retail.dim_date IS
    'Calendar attributes for historical business analysis';

COMMENT ON COLUMN
    retail.fact_transactions.customer_key IS
    'NULL indicates an unidentified customer';

COMMENT ON COLUMN
    retail.fact_transactions.net_sales_gbp IS
    'Gross merchandise sales less recorded merchandise reversals';


COMMIT;
