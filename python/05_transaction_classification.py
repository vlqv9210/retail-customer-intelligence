
"""
Retail Revenue & Customer Growth Intelligence

Phase 3.2: Transaction Classification

Purpose:
    Distinguish merchandise transactions from shipping,
    discounts, fees, accounting adjustments and other
    non-merchandise activities.

    Preserve all reconciled records and establish
    preliminary business metric eligibility rules.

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

INPUT_PATH = (
    PRIVATE_DIR / "reconciled_transactions.parquet"
)


def section(title):
    print("\n" + "=" * 80)
    print(title)
    print("=" * 80)


# ==================================================
# 2. Load reconciled transactions
# ==================================================

section("LOAD RECONCILED TRANSACTIONS")

df = pd.read_parquet(INPUT_PATH)

original_count = len(df)
original_value = df["Line_Value"].sum()

assert original_count == 1044848

print(f"Records loaded: {original_count:,}")
print(f"Signed transaction value: GBP {original_value:,.2f}")


# ==================================================
# 3. Create standardized classification fields
# ==================================================

# Original identifiers and descriptions are preserved.
# Normalized fields are used only for classification.

df["Normalized_StockCode"] = (
    df["StockCode"]
    .astype("string")
    .str.strip()
    .str.upper()
)

df["Normalized_Description"] = (
    df["Description"]
    .astype("string")
    .str.strip()
    .str.replace(r"\s+", " ", regex=True)
)

df["Invoice_Prefix"] = (
    df["Invoice"]
    .astype("string")
    .str.strip()
    .str.extract(r"^([A-Za-z]+)", expand=False)
    .str.upper()
    .fillna("")
)

print(
    "Stock codes changed by normalization:",
    (
        df["StockCode"]
        != df["Normalized_StockCode"]
    ).sum()
)


# ==================================================
# 4. Define reviewed special-code classifications
# ==================================================

SPECIAL_CODES = {

    # Shipping and carriage
    "POST": "Shipping",
    "DOT": "Shipping",
    "C2": "Shipping",

    # Manual financial entries
    "M": "Manual Adjustment",

    # Discounts
    "D": "Discount",

    # Samples
    "S": "Samples",

    # Fees and commissions
    "BANK CHARGES": "Fees",
    "AMAZONFEE": "Fees",
    "CRUK": "Commission",

    # Accounting entries
    "B": "Accounting Adjustment",
    "ADJUST": "Accounting Adjustment",
    "ADJUST2": "Accounting Adjustment",

    # Test products
    "TEST001": "Test Transaction",
    "TEST002": "Test Transaction"
}


# Nonstandard codes with observed physical
# merchandise descriptions in the audit.
# Codes without supporting descriptions remain
# unresolved rather than being automatically included.

REVIEWED_MERCHANDISE_CODES = {

    "DCGS0058",
    "DCGSSGIRL",
    "DCGSSBOY",
    "DCGS0003",
    "DCGS0076",
    "DCGS0069",
    "DCGS0004",
    "DCGS0066N",
    "DCGS0072",
    "DCGS0070",
    "DCGS0068",
    "DCGS0062",
    "DCGS0037",
    "DCGS0044",
    "DCGS0041",
    "DCGS0075",
    "SP1002",
    "PADS"
}


# ==================================================
# 5. Assign transaction code categories
# ==================================================

section("TRANSACTION CODE CLASSIFICATION")

df["Code_Category"] = "Unresolved"

df["Classification_Rule"] = "Unreviewed stock code"

standard_code = (
    df["Normalized_StockCode"]
    .str.fullmatch(
        r"[0-9]{5}[A-Z]*",
        na=False
    )
)

df.loc[
    standard_code,
    "Code_Category"
] = "Merchandise"

df.loc[
    standard_code,
    "Classification_Rule"
] = "Standard merchandise code pattern"


reviewed_merchandise = (
    df["Normalized_StockCode"]
    .isin(REVIEWED_MERCHANDISE_CODES)
)

df.loc[
    reviewed_merchandise,
    "Code_Category"
] = "Merchandise"

df.loc[
    reviewed_merchandise,
    "Classification_Rule"
] = "Reviewed nonstandard merchandise code"


gift_voucher = (
    df["Normalized_StockCode"]
    .str.fullmatch(
        r"GIFT_0001_\d+",
        na=False
    )
)

df.loc[
    gift_voucher,
    "Code_Category"
] = "Gift Voucher"

df.loc[
    gift_voucher,
    "Classification_Rule"
] = "Reviewed gift voucher code pattern"


# Explicit mappings override general patterns.

special_category = (
    df["Normalized_StockCode"]
    .map(SPECIAL_CODES)
)

special_mask = special_category.notna()

df.loc[
    special_mask,
    "Code_Category"
] = special_category[special_mask]

df.loc[
    special_mask,
    "Classification_Rule"
] = "Reviewed special-code mapping"


# ==================================================
# 6. Flag questionable merchandise descriptions
# ==================================================

section("MERCHANDISE DESCRIPTION REVIEW")

# These indicators require review, not automatic
# permanent exclusion from the analytical dataset.

description_pattern = (
    r"\b(?:adjustment|adjust|damaged|damage|"
    r"missing|lost|broken|faulty|test|"
    r"stocktake|stock check|written off|"
    r"postage|bank charges|bad debt)\b"
)

questionable_description = (
    df["Normalized_Description"]
    .str.contains(
        description_pattern,
        case=False,
        regex=True,
        na=False
    )
)

missing_description = (
    df["Normalized_Description"].isna()
    | df["Normalized_Description"].eq("").fillna(False)
    | df["Description_NonText"]
)

df["Needs_Description_Review"] = (
    df["Code_Category"].eq("Merchandise")
    & df["Price"].gt(0)
    & (
        questionable_description
        | missing_description
    )
)

print(
    "Paid merchandise candidates requiring "
    "description review:",
    f"{df['Needs_Description_Review'].sum():,}"
)


# ==================================================
# 7. Classify transaction direction
# ==================================================

section("TRANSACTION DIRECTION CLASSIFICATION")

valid_numeric = (
    np.isfinite(df["Quantity"])
    & np.isfinite(df["Price"])
)

positive_purchase = (
    valid_numeric
    & df["Quantity"].gt(0)
    & df["Price"].gt(0)
    & df["Invoice_Prefix"].eq("")
)

recorded_reversal = (
    valid_numeric
    & df["Quantity"].lt(0)
    & df["Price"].gt(0)
    & df["Invoice_Prefix"].eq("C")
)

df["Transaction_Direction"] = "Unresolved"

df.loc[
    valid_numeric & df["Price"].eq(0),
    "Transaction_Direction"
] = "Zero Price"

df.loc[
    valid_numeric & df["Price"].lt(0),
    "Transaction_Direction"
] = "Negative Price Entry"

df.loc[
    positive_purchase,
    "Transaction_Direction"
] = "Positive Purchase"

df.loc[
    recorded_reversal,
    "Transaction_Direction"
] = "Recorded Reversal"

df.loc[
    valid_numeric
    & df["Invoice_Prefix"].eq("C")
    & df["Quantity"].gt(0)
    & df["Price"].gt(0),
    "Transaction_Direction"
] = "Cancellation Sign Exception"

df.loc[
    valid_numeric
    & df["Invoice_Prefix"].eq("A"),
    "Transaction_Direction"
] = "Accounting Entry"

df.loc[
    ~valid_numeric,
    "Transaction_Direction"
] = "Invalid Numeric Entry"


# ==================================================
# 8. Define preliminary analytical eligibility
# ==================================================

section("ANALYTICAL POPULATION DEFINITION")

eligible_merchandise = (
    df["Code_Category"].eq("Merchandise")
    & ~df["Needs_Description_Review"]
)

df["Is_Merchandise_Purchase"] = (
    eligible_merchandise
    & df["Transaction_Direction"].eq("Positive Purchase")
)

df["Is_Merchandise_Reversal"] = (
    eligible_merchandise
    & df["Transaction_Direction"].eq("Recorded Reversal")
)

df["Is_Merchandise_Activity"] = (
    df["Is_Merchandise_Purchase"]
    | df["Is_Merchandise_Reversal"]
)

# Missing customer IDs do not affect general
# merchandise revenue eligibility.

df["Is_Customer_Activity"] = (
    df["Is_Merchandise_Activity"]
    & df["Customer ID"].notna()
)

df["Is_Customer_Purchase"] = (
    df["Is_Merchandise_Purchase"]
    & df["Customer ID"].notna()
)


# ==================================================
# 9. Construct preliminary financial metrics
# ==================================================

section("PRELIMINARY MERCHANDISE METRICS")

df["Gross_Merchandise_Sales"] = (
    df["Line_Value"].where(
        df["Is_Merchandise_Purchase"], 0
    )
)

df["Merchandise_Reversal_Value"] = (
    -df["Line_Value"].where(
        df["Is_Merchandise_Reversal"], 0
    )
)

df["Net_Merchandise_Sales"] = (
    df["Gross_Merchandise_Sales"]
    - df["Merchandise_Reversal_Value"]
)

df["Other_Signed_Value"] = (
    df["Line_Value"].where(
        ~df["Is_Merchandise_Activity"], 0
    )
)

gross_sales = df["Gross_Merchandise_Sales"].sum()

reversal_value = df["Merchandise_Reversal_Value"].sum()

net_sales = df["Net_Merchandise_Sales"].sum()

other_value = df["Other_Signed_Value"].sum()

purchase_rows = df["Is_Merchandise_Purchase"].sum()

reversal_rows = df["Is_Merchandise_Reversal"].sum()

customer_rows = df["Is_Customer_Purchase"].sum()

customer_gross_sales = df.loc[
    df["Is_Customer_Purchase"],
    "Gross_Merchandise_Sales"
].sum()

print(f"Merchandise purchase rows: {purchase_rows:,}")
print(f"Merchandise reversal rows: {reversal_rows:,}")

print(f"\nGross merchandise sales: GBP {gross_sales:,.2f}")
print(f"Merchandise reversal value: GBP {reversal_value:,.2f}")
print(f"Net merchandise sales: GBP {net_sales:,.2f}")
print(f"Other signed transaction value: GBP {other_value:,.2f}")

print(
    f"\nIdentified-customer purchase rows: "
    f"{customer_rows:,}"
)

print(
    f"Identified-customer gross sales: "
    f"GBP {customer_gross_sales:,.2f}"
)

if gross_sales > 0:

    reversal_rate = (
        reversal_value / gross_sales * 100
    )

    customer_coverage = (
        customer_gross_sales / gross_sales * 100
    )

    print(
        f"Reversal-to-gross-sales ratio: "
        f"{reversal_rate:.2f}%"
    )

    print(
        f"Identified-customer sales coverage: "
        f"{customer_coverage:.2f}%"
    )


# ==================================================
# 10. Classification summary
# ==================================================

section("CLASSIFICATION SUMMARY")

classification_summary = df.groupby(
    "Code_Category",
    dropna=False
).agg(
    Records=("Invoice", "size"),
    Signed_Line_Value=("Line_Value", "sum"),
    Preliminary_Positive_Value=("Positive_Sales_Value", "sum"),
    Gross_Merchandise_Sales=("Gross_Merchandise_Sales", "sum"),
    Merchandise_Reversal_Value=("Merchandise_Reversal_Value", "sum"),
    Net_Merchandise_Sales=("Net_Merchandise_Sales", "sum")
).sort_values("Records", ascending=False)

print(classification_summary.round(2).to_string())

direction_summary = df.groupby(
    "Transaction_Direction"
).agg(
    Records=("Invoice", "size"),
    Signed_Line_Value=("Line_Value", "sum")
)

print("\nTransaction direction summary:")
print(direction_summary.round(2).to_string())


# ==================================================
# 11. Isolate unresolved transactions
# ==================================================

section("CLASSIFICATION EXCEPTION REVIEW")

df["Needs_Classification_Review"] = (

    df["Code_Category"].eq("Unresolved")

    | df["Needs_Description_Review"]

    | df["Transaction_Direction"].isin([
        "Unresolved",
        "Invalid Numeric Entry",
        "Cancellation Sign Exception"
    ])
)

review = df.loc[
    df["Needs_Classification_Review"]
].copy()

review_summary = review.groupby(
    [
        "Normalized_StockCode",
        "Normalized_Description",
        "Code_Category",
        "Transaction_Direction"
    ],
    dropna=False
).agg(
    Records=("Invoice", "size"),
    Signed_Line_Value=("Line_Value", "sum"),
    Absolute_Value=(
        "Line_Value",
        lambda values: values.abs().sum()
    ),
    Positive_Sales_Value=("Positive_Sales_Value", "sum")
).reset_index()

review_summary = review_summary.sort_values(
    "Absolute_Value",
    ascending=False
)

print(f"Rows requiring further review: {len(review):,}")

print(
    f"Absolute value requiring review: "
    f"GBP {review['Line_Value'].abs().sum():,.2f}"
)

print("\nTop 30 review categories by absolute value:")

print(
    review_summary.head(30)
    .round(2)
    .to_string(index=False)
)


# ==================================================
# 12. Automated validation
# ==================================================

section("CLASSIFICATION VALIDATION")

# Preserve all reconciled observations.
assert len(df) == original_count

# Every record receives a classification.
assert df["Code_Category"].notna().all()
assert df["Transaction_Direction"].notna().all()

# Purchases and reversals cannot overlap.
assert not (
    df["Is_Merchandise_Purchase"]
    & df["Is_Merchandise_Reversal"]
).any()

# Financial values must have the expected direction.
assert df["Gross_Merchandise_Sales"].ge(0).all()
assert df["Merchandise_Reversal_Value"].ge(0).all()

# Customer analysis requires an identified customer.
assert df.loc[
    df["Is_Customer_Activity"],
    "Customer ID"
].notna().all()

# No financial value is lost through classification.
assert np.allclose(
    df["Line_Value"],
    df["Net_Merchandise_Sales"]
    + df["Other_Signed_Value"],
    rtol=0,
    atol=0.000001
)

assert np.isclose(
    original_value,
    net_sales + other_value,
    rtol=0,
    atol=0.01
)

assert np.isclose(
    classification_summary["Signed_Line_Value"].sum(),
    original_value,
    rtol=0,
    atol=0.01
)

print("PASS: Record preservation")
print("PASS: Classification completeness")
print("PASS: Purchase and reversal separation")
print("PASS: Financial sign validation")
print("PASS: Customer identification validation")
print("PASS: Row-level financial reconciliation")
print("PASS: Total financial reconciliation")


# ==================================================
# 13. Export private analytical outputs
# ==================================================

section("SAVE CLASSIFIED TRANSACTIONS")

df.to_parquet(
    PRIVATE_DIR / "classified_transactions.parquet",
    index=False
)

classification_summary.to_csv(
    PRIVATE_DIR / "classification_summary.csv"
)

direction_summary.to_csv(
    PRIVATE_DIR / "transaction_direction_summary.csv"
)

review_summary.to_csv(
    PRIVATE_DIR / "classification_review.csv",
    index=False
)

review.to_parquet(
    PRIVATE_DIR / "classification_review_records.parquet",
    index=False
)

metric_summary = pd.DataFrame([{
    "Source_Records": original_count,
    "Merchandise_Purchase_Rows": purchase_rows,
    "Merchandise_Reversal_Rows": reversal_rows,
    "Gross_Merchandise_Sales": gross_sales,
    "Merchandise_Reversal_Value": reversal_value,
    "Net_Merchandise_Sales": net_sales,
    "Other_Signed_Value": other_value,
    "Total_Signed_Value": original_value,
    "Identified_Customer_Purchase_Rows": customer_rows,
    "Identified_Customer_Gross_Sales": customer_gross_sales,
    "Review_Records": len(review)
}])

metric_summary.to_csv(
    PRIVATE_DIR / "preliminary_merchandise_metrics.csv",
    index=False
)


# ==================================================
# 14. Completion
# ==================================================

section("TRANSACTION CLASSIFICATION COMPLETE")

print(f"Records preserved: {len(df):,}")
print("All classification checks passed.")
print("Private analytical outputs saved.")
print("Preliminary metrics remain subject to review.")
