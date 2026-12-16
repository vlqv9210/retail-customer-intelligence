
"""
Retail Revenue & Customer Growth Intelligence

Phase 4.3: PostgreSQL Warehouse Ingestion

Purpose:
    Construct dimension tables and bulk-load the validated
    transaction fact dataset into PostgreSQL.

    Verify record counts, dimension relationships,
    analytical populations and financial reconciliation
    before committing the database transaction.

Source:
    Chen, D. (2012). Online Retail II.
    https://doi.org/10.24432/C5CG6D

License:
    CC BY 4.0
    https://creativecommons.org/licenses/by/4.0/
"""

from pathlib import Path
from decimal import Decimal
from datetime import date
from getpass import getuser

import pandas as pd
import psycopg
from psycopg import sql


# ==================================================
# 1. Project configuration
# ==================================================

ROOT_DIR = Path(__file__).resolve().parents[1]

INPUT_PATH = (
    ROOT_DIR
    / "data"
    / "processed"
    / "transaction_fact.parquet"
)

PRIVATE_DIR = ROOT_DIR / "data" / "private"

DATABASE_CONFIG = {
    "dbname": "retail_intelligence",
    "user": getuser(),
    "host": "/tmp",
    "port": 5432
}

EXPECTED_RECORDS = 1044848

EXPECTED_FINANCIAL_TOTALS = {
    "gross_sales_gbp": Decimal("19700954.46"),
    "reversal_value_gbp": Decimal("719692.94"),
    "net_sales_gbp": Decimal("18981261.52"),
    "other_signed_value_gbp": Decimal("-71499.40"),
    "line_value_gbp": Decimal("18909762.12")
}

ZERO = Decimal("0")


def section(title):

    print("\n" + "=" * 80)
    print(title)
    print("=" * 80)


# ==================================================
# 2. Reusable PostgreSQL COPY function
# ==================================================

def copy_rows(cursor, table, columns, rows):

    statement = sql.SQL(
        "COPY {} ({}) FROM STDIN"
    ).format(
        sql.Identifier("retail", table),
        sql.SQL(", ").join(
            sql.Identifier(column)
            for column in columns
        )
    )

    count = 0

    with cursor.copy(statement) as copy:

        for row in rows:

            copy.write_row(row)

            count += 1

            if count % 100000 == 0:

                print(
                    f"{table}: "
                    f"{count:,} records loaded"
                )

    print(f"{table}: {count:,} records copied")

    return count


# ==================================================
# 3. Load validated analytical dataset
# ==================================================

section("LOAD VALIDATED TRANSACTION DATASET")

df = pd.read_parquet(INPUT_PATH)

assert len(df) == EXPECTED_RECORDS

assert df["transaction_id"].is_unique

assert df["invoice_timestamp"].notna().all()

print(f"Records loaded: {len(df):,}")
print(f"Columns: {len(df.columns):,}")

for column in EXPECTED_FINANCIAL_TOTALS:

    print(
        f"{column}: "
        f"GBP {df[column].sum():,.2f}"
    )


# ==================================================
# 4. Prepare dimension datasets
# ==================================================

section("PREPARE DIMENSION DATASETS")

customers = sorted(
    df["customer_id"]
    .dropna()
    .unique()
    .tolist()
)

countries = sorted(
    df["country"]
    .dropna()
    .unique()
    .tolist()
)

products = (
    df[
        [
            "product_code",
            "normalized_product_code"
        ]
    ]
    .drop_duplicates()
    .sort_values("product_code")
)

# Each original product code must map to one
# normalized representation.

assert products["product_code"].is_unique

# Construct a continuous calendar dimension,
# including dates with no recorded transactions.

calendar = pd.date_range(
    start=df["transaction_date"].min(),
    end=df["transaction_date"].max(),
    freq="D"
)

assert calendar.min().date() == date(2009, 12, 1)
assert calendar.max().date() == date(2011, 12, 9)

date_rows = []

for timestamp in calendar:

    day = timestamp.date()

    date_rows.append((
        day,
        timestamp.year,
        timestamp.quarter,
        timestamp.month,
        timestamp.month_name(),
        timestamp.strftime("%Y-%m"),
        date(timestamp.year, timestamp.month, 1),
        timestamp.day_name(),
        timestamp.dayofweek >= 5,
        timestamp.quarter == 4,
        day < date(2011, 12, 1)
    ))

print(f"Identified customers: {len(customers):,}")
print(f"Original product codes: {len(products):,}")
print(f"Countries: {len(countries):,}")
print(f"Calendar dates: {len(date_rows):,}")


# ==================================================
# 5. Fact table column specification
# ==================================================

FACT_COLUMNS = [
    "transaction_id",
    "invoice_number",
    "invoice_timestamp",

    "customer_key",
    "product_key",
    "country_key",
    "date_key",

    "product_description",

    "quantity",
    "unit_price_gbp",
    "line_value_gbp",

    "code_category",
    "classification_rule",
    "transaction_direction",

    "is_merchandise_purchase",
    "is_merchandise_reversal",
    "has_identified_customer",

    "eligible_revenue_analysis",
    "eligible_customer_analysis",
    "eligible_purchase_event",
    "eligible_monthly_comparison",

    "gross_sales_gbp",
    "reversal_value_gbp",
    "net_sales_gbp",
    "other_signed_value_gbp",

    "potential_repeated_line",
    "needs_classification_review",

    "source_sheet",
    "source_row"
]


# ==================================================
# 6. Generate database-ready transaction records
# ==================================================

def generate_fact_rows(
    frame,
    customer_map,
    product_map,
    country_map
):

    for row in frame.itertuples(index=False):

        quantity = int(row.quantity)

        # Convert source prices to decimal arithmetic.
        # Do not round unit prices to two decimal places.

        unit_price = Decimal(
            str(row.unit_price_gbp)
        )

        line_value = quantity * unit_price

        is_purchase = bool(
            row.is_merchandise_purchase
        )

        is_reversal = bool(
            row.is_merchandise_reversal
        )

        gross_sales = (
            line_value if is_purchase else ZERO
        )

        reversal_value = (
            -line_value if is_reversal else ZERO
        )

        net_sales = gross_sales - reversal_value

        other_value = line_value - net_sales

        # Verify decimal calculations against
        # the previously validated Python dataset.

        calculated = [
            line_value,
            gross_sales,
            reversal_value,
            net_sales,
            other_value
        ]

        original = [
            row.line_value_gbp,
            row.gross_sales_gbp,
            row.reversal_value_gbp,
            row.net_sales_gbp,
            row.other_signed_value_gbp
        ]

        for actual, expected in zip(
            calculated, original
        ):

            if abs(float(actual) - expected) > 0.000001:

                raise ValueError(
                    "Financial conversion mismatch: "
                    f"{row.transaction_id}"
                )

        # Missing customer IDs remain NULL.

        customer_key = (
            None
            if pd.isna(row.customer_id)
            else customer_map[row.customer_id]
        )

        description = (
            None
            if pd.isna(row.product_description)
            else str(row.product_description)
        )

        yield (
            str(row.transaction_id),
            str(row.invoice_number),
            row.invoice_timestamp.to_pydatetime(),

            customer_key,
            product_map[row.product_code],
            country_map[row.country],
            row.transaction_date.date(),

            description,

            quantity,
            unit_price,
            line_value,

            str(row.code_category),
            str(row.classification_rule),
            str(row.transaction_direction),

            is_purchase,
            is_reversal,
            bool(row.has_identified_customer),

            bool(row.eligible_revenue_analysis),
            bool(row.eligible_customer_analysis),
            bool(row.eligible_purchase_event),
            bool(row.eligible_monthly_comparison),

            gross_sales,
            reversal_value,
            net_sales,
            other_value,

            bool(row.potential_repeated_line),
            bool(row.needs_classification_review),

            str(row.source_sheet),
            int(row.source_row)
        )


# ==================================================
# 7. Connect to PostgreSQL
# ==================================================

section("CONNECT TO POSTGRESQL")

# The connection context commits on success
# and rolls back if an exception occurs.

with psycopg.connect(**DATABASE_CONFIG) as conn:

    with conn.cursor() as cursor:

        cursor.execute(
            "SELECT current_database(), current_user"
        )

        database, user = cursor.fetchone()

        print(f"Database: {database}")
        print(f"Connected user: {user}")


        # ==========================================
        # 8. Prevent accidental duplicate loading
        # ==========================================

        section("WAREHOUSE PRE-LOAD VALIDATION")

        tables = [
            "dim_customer",
            "dim_product",
            "dim_country",
            "dim_date",
            "fact_transactions"
        ]

        # Prevent competing writes during ingestion.

        cursor.execute("""
            LOCK TABLE
                retail.dim_customer,
                retail.dim_product,
                retail.dim_country,
                retail.dim_date,
                retail.fact_transactions
            IN SHARE ROW EXCLUSIVE MODE
        """)

        for table in tables:

            cursor.execute(
                sql.SQL(
                    "SELECT EXISTS (SELECT 1 FROM {})"
                ).format(
                    sql.Identifier("retail", table)
                )
            )

            has_records = cursor.fetchone()[0]

            if has_records:

                raise RuntimeError(
                    f"Table {table} is not empty. "
                    "Load cancelled to prevent "
                    "duplicate records."
                )

        print("PASS: All warehouse tables are empty")


        # ==========================================
        # 9. Bulk-load dimension tables
        # ==========================================

        section("LOAD DIMENSION TABLES")

        copy_rows(
            cursor,
            "dim_customer",
            ["customer_id"],
            ((customer,) for customer in customers)
        )

        copy_rows(
            cursor,
            "dim_country",
            ["country_name"],
            ((country,) for country in countries)
        )

        copy_rows(
            cursor,
            "dim_product",
            [
                "product_code",
                "normalized_product_code"
            ],
            products.itertuples(
                index=False,
                name=None
            )
        )

        copy_rows(
            cursor,
            "dim_date",
            [
                "date_key",
                "year",
                "quarter",
                "month_number",
                "month_name",
                "year_month",
                "month_start",
                "day_of_week",
                "is_weekend",
                "is_q4",
                "is_complete_month"
            ],
            date_rows
        )


        # ==========================================
        # 10. Retrieve generated dimension keys
        # ==========================================

        section("RETRIEVE DIMENSION KEYS")

        cursor.execute("""
            SELECT customer_id, customer_key
            FROM retail.dim_customer
        """)

        customer_map = dict(cursor.fetchall())

        cursor.execute("""
            SELECT product_code, product_key
            FROM retail.dim_product
        """)

        product_map = dict(cursor.fetchall())

        cursor.execute("""
            SELECT country_name, country_key
            FROM retail.dim_country
        """)

        country_map = dict(cursor.fetchall())

        assert len(customer_map) == len(customers)

        assert len(product_map) == len(products)

        assert len(country_map) == len(countries)

        print("PASS: Dimension key mapping")


        # ==========================================
        # 11. Bulk-load transaction fact table
        # ==========================================

        section("LOAD TRANSACTION FACT TABLE")

        loaded_records = copy_rows(
            cursor,
            "fact_transactions",
            FACT_COLUMNS,
            generate_fact_rows(
                df,
                customer_map,
                product_map,
                country_map
            )
        )

        assert loaded_records == EXPECTED_RECORDS


        # ==========================================
        # 12. Validate warehouse row counts
        # ==========================================

        section("WAREHOUSE RECORD VALIDATION")

        expected_counts = {
            "dim_customer": len(customers),
            "dim_product": len(products),
            "dim_country": len(countries),
            "dim_date": len(date_rows),
            "fact_transactions": EXPECTED_RECORDS
        }

        table_counts = []

        for table, expected in expected_counts.items():

            cursor.execute(
                sql.SQL(
                    "SELECT COUNT(*) FROM {}"
                ).format(
                    sql.Identifier("retail", table)
                )
            )

            actual = cursor.fetchone()[0]

            assert actual == expected, (
                f"Unexpected record count: {table}"
            )

            table_counts.append({
                "Table": table,
                "Expected_Records": expected,
                "Actual_Records": actual,
                "Status": "PASS"
            })

            print(f"PASS: {table} — {actual:,} rows")


        # ==========================================
        # 13. Validate financial totals
        # ==========================================

        section("WAREHOUSE FINANCIAL VALIDATION")

        cursor.execute("""
            SELECT
                SUM(gross_sales_gbp),
                SUM(reversal_value_gbp),
                SUM(net_sales_gbp),
                SUM(other_signed_value_gbp),
                SUM(line_value_gbp)
            FROM retail.fact_transactions
        """)

        actual_totals = dict(
            zip(
                EXPECTED_FINANCIAL_TOTALS.keys(),
                cursor.fetchone()
            )
        )

        financial_checks = []

        for column, expected in (
            EXPECTED_FINANCIAL_TOTALS.items()
        ):

            actual = actual_totals[column]

            difference = actual - expected

            assert abs(difference) <= Decimal("0.01"), (
                f"Financial validation failed: {column}"
            )

            financial_checks.append({
                "Metric": column,
                "Expected_Value": expected,
                "Actual_Value": actual,
                "Difference": difference,
                "Status": "PASS"
            })

            print(
                f"PASS: {column} — "
                f"GBP {actual:,.2f}"
            )

        assert (
            actual_totals["gross_sales_gbp"]
            - actual_totals["reversal_value_gbp"]
            == actual_totals["net_sales_gbp"]
        )

        assert (
            actual_totals["net_sales_gbp"]
            + actual_totals["other_signed_value_gbp"]
            == actual_totals["line_value_gbp"]
        )


        # ==========================================
        # 14. Validate analytical populations
        # ==========================================

        section("ANALYTICAL POPULATION VALIDATION")

        cursor.execute("""
            SELECT
                COUNT(*) FILTER (
                    WHERE is_merchandise_purchase
                ),

                COUNT(*) FILTER (
                    WHERE is_merchandise_reversal
                ),

                COUNT(*) FILTER (
                    WHERE eligible_customer_analysis
                ),

                COUNT(*) FILTER (
                    WHERE eligible_purchase_event
                ),

                COUNT(DISTINCT invoice_number) FILTER (
                    WHERE is_merchandise_purchase
                ),

                COUNT(*) FILTER (
                    WHERE needs_classification_review
                )

            FROM retail.fact_transactions
        """)

        actual_populations = cursor.fetchone()

        expected_populations = (
            1015088,
            17974,
            805848,
            788206,
            39516,
            21
        )

        assert actual_populations == expected_populations

        population_names = [
            "Merchandise purchase rows",
            "Merchandise reversal rows",
            "Identified customer activity rows",
            "Identified customer purchase rows",
            "Unique merchandise purchase invoices",
            "Classification exceptions"
        ]

        population_checks = []

        for name, actual, expected in zip(
            population_names,
            actual_populations,
            expected_populations
        ):

            print(f"PASS: {name} — {actual:,}")

            population_checks.append({
                "Population": name,
                "Expected_Records": expected,
                "Actual_Records": actual,
                "Status": "PASS"
            })


        # ==========================================
        # 15. Validate foreign key relationships
        # ==========================================

        section("RELATIONAL INTEGRITY VALIDATION")

        cursor.execute("""
            SELECT COUNT(*)

            FROM retail.fact_transactions AS f

            LEFT JOIN retail.dim_customer AS c
                ON f.customer_key = c.customer_key

            LEFT JOIN retail.dim_product AS p
                ON f.product_key = p.product_key

            LEFT JOIN retail.dim_country AS g
                ON f.country_key = g.country_key

            LEFT JOIN retail.dim_date AS d
                ON f.date_key = d.date_key

            WHERE
                (
                    f.customer_key IS NOT NULL
                    AND c.customer_key IS NULL
                )
                OR p.product_key IS NULL
                OR g.country_key IS NULL
                OR d.date_key IS NULL

                OR f.eligible_monthly_comparison <>
                    (
                        f.eligible_revenue_analysis
                        AND d.is_complete_month
                    )
        """)

        integrity_exceptions = cursor.fetchone()[0]

        assert integrity_exceptions == 0

        print("PASS: Foreign key relationships")
        print("PASS: Calendar dimension consistency")

        print("\nAll pre-commit validations passed.")

# Successful exit commits the transaction.

print("\nDatabase transaction committed successfully.")


# ==================================================
# 16. Export private validation reports
# ==================================================

section("SAVE WAREHOUSE VALIDATION REPORTS")

PRIVATE_DIR.mkdir(parents=True, exist_ok=True)

pd.DataFrame(table_counts).to_csv(
    PRIVATE_DIR / "warehouse_table_counts.csv",
    index=False
)

pd.DataFrame(financial_checks).to_csv(
    PRIVATE_DIR / "warehouse_financial_validation.csv",
    index=False
)

pd.DataFrame(population_checks).to_csv(
    PRIVATE_DIR / "warehouse_population_validation.csv",
    index=False
)


# ==================================================
# 17. Completion
# ==================================================

section("POSTGRESQL WAREHOUSE INGESTION COMPLETE")

print(f"Fact records loaded: {loaded_records:,}")

print("Four dimension tables populated.")
print("All warehouse validations passed.")
print("Financial totals reconcile with Python ETL.")
print("Warehouse ready for business analytics.")
