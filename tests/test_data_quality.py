
"""
Retail Revenue & Customer Growth Intelligence

Automated ETL Data Quality Tests

Purpose:
    Independently validate the processed transaction
    dataset before loading it into PostgreSQL.

Source:
    Chen, D. (2012). Online Retail II.
    https://doi.org/10.24432/C5CG6D

License:
    CC BY 4.0
    https://creativecommons.org/licenses/by/4.0/
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest


# ==================================================
# 1. Configuration and shared test fixture
# ==================================================

ROOT_DIR = Path(__file__).resolve().parents[1]

FACT_PATH = (
    ROOT_DIR
    / "data"
    / "processed"
    / "transaction_fact.parquet"
)

PRIVATE_DIR = ROOT_DIR / "data" / "private"


@pytest.fixture(scope="session")
def fact():

    assert FACT_PATH.exists(), (
        "Run the ETL pipeline before testing."
    )

    return pd.read_parquet(FACT_PATH)


# ==================================================
# 2. Dataset structure and record preservation
# ==================================================

def test_dataset_shape(fact):

    assert fact.shape == (1044848, 41)


def test_source_record_reconciliation(fact):

    original = pd.read_parquet(
        PRIVATE_DIR / "audited_transactions.parquet",
        columns=["Line_Value"]
    )

    removed = pd.read_parquet(
        PRIVATE_DIR / "cross_sheet_matched_records.parquet",
        columns=["Line_Value"]
    )

    assert len(original) == len(fact) + len(removed)

    assert np.isclose(
        original["Line_Value"].sum(),
        fact["line_value_gbp"].sum()
        + removed["Line_Value"].sum(),
        rtol=0,
        atol=0.01
    )


def test_transaction_identifier_uniqueness(fact):

    assert fact["transaction_id"].notna().all()

    assert fact["transaction_id"].is_unique

    assert not fact.duplicated(
        subset=["source_sheet", "source_row"]
    ).any()


def test_required_fields(fact):

    required_columns = [
        "transaction_id",
        "invoice_number",
        "product_code",
        "invoice_timestamp",
        "transaction_date",
        "country",
        "quantity",
        "unit_price_gbp",
        "line_value_gbp",
        "code_category",
        "transaction_direction"
    ]

    assert fact[required_columns].notna().all().all()


# ==================================================
# 3. Financial metric validation
# ==================================================

def test_line_value_calculation(fact):

    expected = (
        fact["quantity"]
        * fact["unit_price_gbp"]
    )

    np.testing.assert_allclose(
        fact["line_value_gbp"],
        expected,
        rtol=0,
        atol=0.000001
    )


def test_merchandise_financial_metrics(fact):

    assert fact["gross_sales_gbp"].ge(0).all()

    assert fact["reversal_value_gbp"].ge(0).all()

    np.testing.assert_allclose(
        fact["net_sales_gbp"],
        fact["gross_sales_gbp"]
        - fact["reversal_value_gbp"],
        rtol=0,
        atol=0.000001
    )


def test_financial_reconciliation(fact):

    np.testing.assert_allclose(
        fact["line_value_gbp"],
        fact["net_sales_gbp"]
        + fact["other_signed_value_gbp"],
        rtol=0,
        atol=0.000001
    )


@pytest.mark.parametrize(
    "column, expected",
    [
        ("gross_sales_gbp", 19700954.46),
        ("reversal_value_gbp", 719692.94),
        ("net_sales_gbp", 18981261.52),
        ("other_signed_value_gbp", -71499.40),
        ("line_value_gbp", 18909762.12)
    ]
)
def test_financial_regression_baseline(
    fact, column, expected
):

    assert np.isclose(
        fact[column].sum(),
        expected,
        rtol=0,
        atol=0.01
    )


# ==================================================
# 4. Analytical population validation
# ==================================================

def test_purchase_reversal_separation(fact):

    purchases = fact["is_merchandise_purchase"]
    reversals = fact["is_merchandise_reversal"]

    assert not (purchases & reversals).any()

    assert fact.loc[purchases, "quantity"].gt(0).all()

    assert fact.loc[reversals, "quantity"].lt(0).all()

    assert fact.loc[purchases | reversals,
                    "unit_price_gbp"].gt(0).all()

    assert purchases.sum() == 1015088
    assert reversals.sum() == 17974


def test_revenue_population(fact):

    expected = (
        fact["is_merchandise_purchase"]
        | fact["is_merchandise_reversal"]
    )

    np.testing.assert_array_equal(
        fact["eligible_revenue_analysis"],
        expected
    )

    # Unidentified customers must not be
    # automatically removed from sales analysis.

    unidentified_sales = fact.loc[
        fact["customer_id"].isna(),
        "gross_sales_gbp"
    ].sum()

    assert unidentified_sales > 0


def test_customer_population(fact):

    expected = (
        fact["eligible_revenue_analysis"]
        & fact["customer_id"].notna()
    )

    np.testing.assert_array_equal(
        fact["eligible_customer_analysis"],
        expected
    )

    assert expected.sum() == 805848

    expected_purchases = (
        fact["is_merchandise_purchase"]
        & fact["customer_id"].notna()
    )

    np.testing.assert_array_equal(
        fact["eligible_purchase_event"],
        expected_purchases
    )

    assert expected_purchases.sum() == 788206


# ==================================================
# 5. Calendar and invoice validation
# ==================================================

def test_calendar_features(fact):

    assert fact["month_number"].between(1, 12).all()

    assert fact["quarter"].between(1, 4).all()

    assert fact["hour"].between(0, 23).all()

    expected = (
        fact["invoice_timestamp"].dt.day_of_week.ge(5)
    )

    np.testing.assert_array_equal(
        fact["is_weekend"],
        expected
    )


def test_complete_month_definition(fact):

    complete = fact.loc[fact["is_complete_month"]]

    assert complete["year_month"].nunique() == 24

    assert not fact.loc[
        fact["year_month"].eq("2011-12"),
        "is_complete_month"
    ].any()

    expected = (
        fact["eligible_revenue_analysis"]
        & fact["is_complete_month"]
    )

    np.testing.assert_array_equal(
        fact["eligible_monthly_comparison"],
        expected
    )


def test_purchase_invoice_integrity(fact):

    purchases = fact.loc[
        fact["is_merchandise_purchase"]
    ]

    invoices = purchases.groupby(
        "invoice_number"
    ).agg(
        Customers=("customer_id", "nunique"),
        Countries=("country", "nunique"),
        Dates=("transaction_date", "nunique")
    )

    assert len(invoices) == 39516

    assert invoices["Customers"].le(1).all()

    assert invoices["Countries"].eq(1).all()

    assert invoices["Dates"].eq(1).all()


# ==================================================
# 6. Classification exception validation
# ==================================================

def test_classification_exceptions(fact):

    exceptions = fact.loc[
        fact["needs_classification_review"]
    ]

    assert len(exceptions) == 21

    assert not exceptions[
        "eligible_revenue_analysis"
    ].any()

    assert np.isclose(
        exceptions["line_value_gbp"].abs().sum(),
        373.57,
        rtol=0,
        atol=0.01
    )
