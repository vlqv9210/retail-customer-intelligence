
"""
Retail Revenue & Customer Growth Intelligence

Phase 3.3: Data Cleaning and Feature Engineering

Purpose:
    Prepare consistent analytical fields, define
    analytical populations, investigate invoice integrity,
    and construct a database-ready transaction fact dataset.

Source:
    Chen, D. (2012). Online Retail II.
    https://doi.org/10.24432/C5CG6D

License:
    CC BY 4.0
    https://creativecommons.org/licenses/by/4.0/
"""

from pathlib import Path
import pandas as pd
import numpy as np


# ==================================================
# 1. Project configuration
# ==================================================

ROOT_DIR = Path(__file__).resolve().parents[1]

PRIVATE_DIR = ROOT_DIR / "data" / "private"
PROCESSED_DIR = ROOT_DIR / "data" / "processed"

PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

INPUT_PATH = (
    PRIVATE_DIR / "classified_transactions.parquet"
)


def section(title):
    print("\n" + "=" * 80)
    print(title)
    print("=" * 80)


# ==================================================
# 2. Load classified transactions
# ==================================================

section("LOAD CLASSIFIED TRANSACTIONS")

df = pd.read_parquet(INPUT_PATH)

assert len(df) == 1044848

original_value = df["Line_Value"].sum()

print(f"Records loaded: {len(df):,}")
print(f"Signed transaction value: GBP {original_value:,.2f}")


# ==================================================
# 3. Create unique transaction line identifiers
# ==================================================

section("TRANSACTION LINE IDENTIFIERS")

# Source sheet and row preserve the lineage of
# each reconciled transaction.

df["Transaction_ID"] = (
    df["Source_Sheet"].astype("string")
    + ":"
    + df["Source_Row"].astype("string")
)

assert df["Transaction_ID"].is_unique

print(
    f"Unique transaction IDs: "
    f"{df['Transaction_ID'].nunique():,}"
)


# ==================================================
# 4. Standardize analytical identifiers
# ==================================================

section("STANDARDIZE IDENTIFIERS")

df["Customer_Key"] = (
    df["Customer ID"]
    .astype("string")
    .str.strip()
)

df["Customer_Key"] = (
    df["Customer_Key"]
    .replace("", pd.NA)
)

df["Country_Name"] = (
    df["Country"]
    .astype("string")
    .str.strip()
)

# Preserve the original product code until
# normalization collisions are investigated.

df["Product_Key"] = (
    df["StockCode"].astype("string")
)

df["Product_Description"] = (
    df["Normalized_Description"]
    .mask(df["Description_NonText"], pd.NA)
    .replace("", pd.NA)
)

print(
    "Identified customer IDs:",
    f"{df['Customer_Key'].nunique():,}"
)

print(
    "Missing customer IDs:",
    f"{df['Customer_Key'].isna().sum():,}"
)

print(
    "Unique original product codes:",
    f"{df['Product_Key'].nunique():,}"
)


# ==================================================
# 5. Construct calendar features
# ==================================================

section("CALENDAR FEATURE ENGINEERING")

dates = pd.to_datetime(
    df["InvoiceDate"],
    errors="raise"
)

df["Transaction_Date"] = dates.dt.normalize()

df["Year"] = dates.dt.year

df["Quarter"] = dates.dt.quarter

df["Month_Number"] = dates.dt.month

df["Month_Name"] = dates.dt.month_name()

df["Year_Month"] = (
    dates.dt.to_period("M").astype("string")
)

df["Month_Start"] = (
    dates.dt.to_period("M").dt.to_timestamp()
)

df["Day_Of_Week"] = dates.dt.day_name()

df["Hour"] = dates.dt.hour

df["Is_Weekend"] = dates.dt.day_of_week.ge(5)

df["Is_Q4"] = df["Quarter"].eq(4)

# December 2011 is only observed through Dec 9.
# Treat it separately for monthly comparisons.
# This flag describes calendar coverage, not
# proof that every underlying transaction exists.

df["Is_Complete_Month"] = (
    dates.ge(pd.Timestamp("2009-12-01"))
    & dates.lt(pd.Timestamp("2011-12-01"))
)

print(
    "Complete-calendar-month records:",
    f"{df['Is_Complete_Month'].sum():,}"
)

print(
    "Partial-period records:",
    f"{(~df['Is_Complete_Month']).sum():,}"
)


# ==================================================
# 6. Define analytical populations
# ==================================================

section("ANALYTICAL POPULATIONS")

df["Has_Identified_Customer"] = (
    df["Customer_Key"].notna()
)

df["Eligible_Revenue_Analysis"] = (
    df["Is_Merchandise_Purchase"]
    | df["Is_Merchandise_Reversal"]
)

df["Eligible_Customer_Analysis"] = (
    df["Eligible_Revenue_Analysis"]
    & df["Has_Identified_Customer"]
)

df["Eligible_Purchase_Event"] = (
    df["Is_Merchandise_Purchase"]
    & df["Has_Identified_Customer"]
)

df["Eligible_Monthly_Comparison"] = (
    df["Eligible_Revenue_Analysis"]
    & df["Is_Complete_Month"]
)

populations = {
    "All reconciled transactions":
        pd.Series(True, index=df.index),

    "Merchandise activity":
        df["Eligible_Revenue_Analysis"],

    "Positive merchandise purchases":
        df["Is_Merchandise_Purchase"],

    "Recorded merchandise reversals":
        df["Is_Merchandise_Reversal"],

    "Identified-customer merchandise activity":
        df["Eligible_Customer_Analysis"],

    "Identified-customer purchase events":
        df["Eligible_Purchase_Event"],

    "Complete-month merchandise activity":
        df["Eligible_Monthly_Comparison"]
}

population_results = []

for name, mask in populations.items():

    population_results.append({
        "Population": name,
        "Records": int(mask.sum()),
        "Share_Of_Reconciled_Records":
            mask.mean() * 100,
        "Gross_Merchandise_Sales":
            df.loc[mask, "Gross_Merchandise_Sales"].sum(),
        "Merchandise_Reversal_Value":
            df.loc[mask, "Merchandise_Reversal_Value"].sum(),
        "Net_Merchandise_Sales":
            df.loc[mask, "Net_Merchandise_Sales"].sum()
    })

population_summary = pd.DataFrame(
    population_results
)

print(
    population_summary.round(2)
    .to_string(index=False)
)

population_summary.to_csv(
    PRIVATE_DIR / "analytical_populations.csv",
    index=False
)


# ==================================================
# 7. Investigate product normalization collisions
# ==================================================

section("PRODUCT IDENTIFIER INTEGRITY")

product_variants = df.groupby(
    "Normalized_StockCode",
    dropna=False
).agg(
    Original_Code_Count=("StockCode", "nunique"),
    Records=("Invoice", "size"),
    Gross_Sales=("Gross_Merchandise_Sales", "sum")
).reset_index()

collisions = product_variants.loc[
    product_variants["Original_Code_Count"] > 1
]

print(
    "Normalized codes with multiple original codes:",
    f"{len(collisions):,}"
)

print(
    collisions.head(20).round(2)
    .to_string(index=False)
)

collisions.to_csv(
    PRIVATE_DIR / "product_code_collisions.csv",
    index=False
)


# ==================================================
# 8. Investigate invoice-level integrity
# ==================================================

section("INVOICE INTEGRITY AUDIT")

# A transaction row is not the same as an order.
# Examine whether each purchase invoice has
# consistent customer, country and date fields.

purchases = df.loc[
    df["Is_Merchandise_Purchase"]
].copy()

purchases["Missing_Customer"] = (
    purchases["Customer_Key"].isna()
)

invoice_audit = purchases.groupby(
    "Invoice"
).agg(
    Transaction_Lines=("Transaction_ID", "size"),
    Customer_Count=("Customer_Key", "nunique"),
    Missing_Customer_Lines=("Missing_Customer", "sum"),
    Country_Count=("Country_Name", "nunique"),
    Transaction_Dates=("Transaction_Date", "nunique"),
    Transaction_Times=("InvoiceDate", "nunique"),
    Gross_Order_Value=("Gross_Merchandise_Sales", "sum")
)

invoice_audit["Mixed_Customer_Coverage"] = (
    invoice_audit["Missing_Customer_Lines"].gt(0)
    & invoice_audit["Customer_Count"].gt(0)
)

invoice_audit["Integrity_Exception"] = (
    invoice_audit["Customer_Count"].gt(1)
    | invoice_audit["Country_Count"].gt(1)
    | invoice_audit["Transaction_Dates"].gt(1)
    | invoice_audit["Mixed_Customer_Coverage"]
)

invoice_exceptions = invoice_audit.loc[
    invoice_audit["Integrity_Exception"]
]

print(
    "Unique merchandise purchase invoices:",
    f"{len(invoice_audit):,}"
)

print(
    "Invoices with multiple identified customers:",
    f"{invoice_audit['Customer_Count'].gt(1).sum():,}"
)

print(
    "Invoices with multiple countries:",
    f"{invoice_audit['Country_Count'].gt(1).sum():,}"
)

print(
    "Invoices spanning multiple dates:",
    f"{invoice_audit['Transaction_Dates'].gt(1).sum():,}"
)

print(
    "Invoices with mixed customer coverage:",
    f"{invoice_audit['Mixed_Customer_Coverage'].sum():,}"
)

print(
    "Invoices with multiple timestamps:",
    f"{invoice_audit['Transaction_Times'].gt(1).sum():,}"
)

print(
    "Invoices requiring integrity review:",
    f"{len(invoice_exceptions):,}"
)

invoice_audit.to_csv(
    PRIVATE_DIR / "invoice_integrity_audit.csv"
)

invoice_exceptions.to_csv(
    PRIVATE_DIR / "invoice_integrity_exceptions.csv"
)


# ==================================================
# 9. Monthly coverage and financial summary
# ==================================================

section("MONTHLY FINANCIAL COVERAGE")

monthly_summary = df.groupby("Year_Month").agg(
    Records=("Transaction_ID", "size"),
    Gross_Sales=("Gross_Merchandise_Sales", "sum"),
    Reversal_Value=("Merchandise_Reversal_Value", "sum"),
    Net_Sales=("Net_Merchandise_Sales", "sum"),
    Complete_Month=("Is_Complete_Month", "all")
)

print(monthly_summary.round(2).to_string())

monthly_summary.to_csv(
    PRIVATE_DIR / "monthly_financial_coverage.csv"
)


# ==================================================
# 10. Prepare database-ready transaction fact
# ==================================================

section("PREPARE TRANSACTION FACT DATASET")

COLUMN_MAPPING = {

    "Transaction_ID": "transaction_id",
    "Invoice": "invoice_number",
    "Product_Key": "product_code",
    "Normalized_StockCode": "normalized_product_code",
    "Product_Description": "product_description",
    "Customer_Key": "customer_id",
    "Country_Name": "country",

    "InvoiceDate": "invoice_timestamp",
    "Transaction_Date": "transaction_date",
    "Quantity": "quantity",
    "Price": "unit_price_gbp",
    "Line_Value": "line_value_gbp",

    "Year": "year",
    "Quarter": "quarter",
    "Month_Number": "month_number",
    "Month_Name": "month_name",
    "Year_Month": "year_month",
    "Month_Start": "month_start",
    "Day_Of_Week": "day_of_week",
    "Hour": "hour",
    "Is_Weekend": "is_weekend",
    "Is_Q4": "is_q4",
    "Is_Complete_Month": "is_complete_month",

    "Code_Category": "code_category",
    "Classification_Rule": "classification_rule",
    "Transaction_Direction": "transaction_direction",

    "Is_Merchandise_Purchase": "is_merchandise_purchase",
    "Is_Merchandise_Reversal": "is_merchandise_reversal",
    "Has_Identified_Customer": "has_identified_customer",

    "Eligible_Revenue_Analysis": "eligible_revenue_analysis",
    "Eligible_Customer_Analysis": "eligible_customer_analysis",
    "Eligible_Purchase_Event": "eligible_purchase_event",
    "Eligible_Monthly_Comparison": "eligible_monthly_comparison",

    "Gross_Merchandise_Sales": "gross_sales_gbp",
    "Merchandise_Reversal_Value": "reversal_value_gbp",
    "Net_Merchandise_Sales": "net_sales_gbp",
    "Other_Signed_Value": "other_signed_value_gbp",

    "Potential_Repeated_Line": "potential_repeated_line",
    "Needs_Classification_Review": "needs_classification_review",
    "Source_Sheet": "source_sheet",
    "Source_Row": "source_row"
}

fact = (
    df[list(COLUMN_MAPPING)]
    .rename(columns=COLUMN_MAPPING)
    .copy()
)

print(f"Fact dataset rows: {len(fact):,}")
print(f"Fact dataset columns: {len(fact.columns):,}")


# ==================================================
# 11. Automated feature validation
# ==================================================

section("FEATURE ENGINEERING VALIDATION")

assert len(fact) == len(df)

assert fact["transaction_id"].is_unique

assert fact["invoice_number"].notna().all()

assert fact["product_code"].notna().all()

assert fact["invoice_timestamp"].notna().all()

assert fact["country"].notna().all()

assert fact["month_number"].between(1, 12).all()

assert fact["quarter"].between(1, 4).all()

assert fact["hour"].between(0, 23).all()

assert np.allclose(
    fact["line_value_gbp"],
    fact["quantity"] * fact["unit_price_gbp"],
    rtol=0,
    atol=0.000001
)

assert np.allclose(
    fact["net_sales_gbp"],
    fact["gross_sales_gbp"]
    - fact["reversal_value_gbp"],
    rtol=0,
    atol=0.000001
)

assert np.allclose(
    fact["line_value_gbp"],
    fact["net_sales_gbp"]
    + fact["other_signed_value_gbp"],
    rtol=0,
    atol=0.000001
)

assert np.isclose(
    fact["line_value_gbp"].sum(),
    original_value,
    rtol=0,
    atol=0.01
)

assert fact.loc[
    fact["eligible_customer_analysis"],
    "customer_id"
].notna().all()

assert not fact.loc[
    fact["year_month"].eq("2011-12"),
    "is_complete_month"
].any()

print("PASS: Record preservation")
print("PASS: Unique transaction identifiers")
print("PASS: Required analytical fields")
print("PASS: Calendar feature validation")
print("PASS: Transaction value calculations")
print("PASS: Merchandise value calculations")
print("PASS: Financial reconciliation")
print("PASS: Customer sample eligibility")
print("PASS: Partial-month identification")


# ==================================================
# 12. Export database-ready analytical dataset
# ==================================================

section("SAVE ANALYTICAL DATASET")

output_path = (
    PROCESSED_DIR / "transaction_fact.parquet"
)

fact.to_parquet(
    output_path,
    index=False
)

print(f"Saved: {output_path.name}")

print(
    f"File size: "
    f"{output_path.stat().st_size / (1024 ** 2):.2f} MB"
)

print(f"Final rows: {len(fact):,}")
print(f"Final columns: {len(fact.columns):,}")


# ==================================================
# 13. Completion
# ==================================================

section("FEATURE ENGINEERING COMPLETE")

print("All feature validation checks passed.")
print("No classified transaction records removed.")
print("Database-ready transaction fact saved.")
print("Invoice and product exceptions remain available.")
