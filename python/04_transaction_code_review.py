
"""
Retail Revenue & Customer Growth Intelligence

Phase 3.2: Transaction Code Review

Purpose:
    Investigate product codes, descriptions, special
    transactions and invoice prefixes before establishing
    business classification rules.

Source:
    Chen, D. (2012). Online Retail II.
    https://doi.org/10.24432/C5CG6D

License:
    CC BY 4.0
    https://creativecommons.org/licenses/by/4.0/
"""

from pathlib import Path
import pandas as pd


# ==================================================
# 1. Configuration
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

assert len(df) == 1044848

print(f"Records loaded: {len(df):,}")

# Preserve original fields.
# Use temporary normalized descriptions for review.

df["Review_Description"] = (
    df["Description"]
    .astype("string")
    .str.strip()
    .str.replace(r"\s+", " ", regex=True)
    .fillna("[Missing]")
)

df["Invoice_Prefix"] = (
    df["Invoice"]
    .str.extract(r"^([A-Za-z]+)", expand=False)
    .str.upper()
    .fillna("No letter prefix")
)


# ==================================================
# 3. Review all nonstandard product codes
# ==================================================

section("NONSTANDARD PRODUCT CODE REVIEW")

special = df.loc[
    df["Nonstandard_Code"]
].copy()

code_summary = special.groupby(
    "StockCode",
    dropna=False
).agg(
    Records=("Invoice", "size"),
    Unique_Invoices=("Invoice", "nunique"),
    Signed_Line_Value=("Line_Value", "sum"),
    Positive_Sales_Value=("Positive_Sales_Value", "sum"),
    Cancellation_Rows=("Is_Cancelled", "sum")
).reset_index()

# Find the three most frequent descriptions
# associated with each nonstandard code.

description_frequency = (
    special.groupby(
        ["StockCode", "Review_Description"],
        dropna=False
    )
    .size()
    .reset_index(name="Frequency")
)

description_frequency = (
    description_frequency.sort_values(
        ["StockCode", "Frequency"],
        ascending=[True, False]
    )
)

top_descriptions = (
    description_frequency
    .groupby("StockCode", dropna=False)
    .head(3)
    .copy()
)

top_descriptions["Description_Example"] = (
    top_descriptions["Review_Description"]
    + " ("
    + top_descriptions["Frequency"].astype(str)
    + ")"
)

examples = (
    top_descriptions
    .groupby("StockCode")["Description_Example"]
    .agg(" | ".join)
    .rename("Common_Descriptions")
    .reset_index()
)

code_summary = code_summary.merge(
    examples,
    on="StockCode",
    how="left",
    validate="one_to_one"
)

code_summary = code_summary.sort_values(
    "Records",
    ascending=False
)

print(
    f"Nonstandard codes: {len(code_summary):,}"
)

print(
    code_summary.round(2).to_string(index=False)
)

code_summary.to_csv(
    PRIVATE_DIR / "transaction_code_review.csv",
    index=False
)

description_frequency.to_csv(
    PRIVATE_DIR / "special_code_descriptions.csv",
    index=False
)


# ==================================================
# 4. Investigate invoice prefixes
# ==================================================

section("INVOICE PREFIX INVESTIGATION")

prefix_summary = df.groupby(
    "Invoice_Prefix"
).agg(
    Records=("Invoice", "size"),
    Unique_Invoices=("Invoice", "nunique"),
    Signed_Line_Value=("Line_Value", "sum"),
    Positive_Sales_Value=("Positive_Sales_Value", "sum")
)

print(prefix_summary.round(2).to_string())

prefix_summary.to_csv(
    PRIVATE_DIR / "invoice_prefix_review.csv"
)


# ==================================================
# 5. Investigate standard-looking product codes
# ==================================================

section("STANDARD CODE DESCRIPTION REVIEW")

# A numeric-looking stock code does not necessarily
# guarantee that a row represents merchandise sales.

review_pattern = (
    r"\b(?:adjustment|adjust|damaged|damage|"
    r"missing|lost|broken|faulty|test|"
    r"stocktake|stock check|written off|"
    r"postage|bank charges|bad debt)\b"
)

description_flag = (
    df["Review_Description"]
    .str.contains(
        review_pattern,
        case=False,
        regex=True,
        na=False
    )
)

flagged = df.loc[
    ~df["Nonstandard_Code"]
    & description_flag
]

description_review = flagged.groupby(
    ["StockCode", "Review_Description"]
).agg(
    Records=("Invoice", "size"),
    Signed_Line_Value=("Line_Value", "sum"),
    Positive_Sales_Value=("Positive_Sales_Value", "sum")
).reset_index()

description_review = description_review.sort_values(
    "Records",
    ascending=False
)

print(
    f"Standard-code rows flagged for review: "
    f"{len(flagged):,}"
)

print("\nTop 30 flagged descriptions:")

print(
    description_review.head(30)
    .round(2)
    .to_string(index=False)
)

description_review.to_csv(
    PRIVATE_DIR / "standard_code_description_review.csv",
    index=False
)

# Text matching identifies review candidates only.
# It is not an automatic exclusion rule.


# ==================================================
# 6. Investigate transaction sign combinations
# ==================================================

section("TRANSACTION SIGN INVESTIGATION")

df["Quantity_Sign"] = "Positive"

df.loc[
    df["Quantity"] < 0, "Quantity_Sign"
] = "Negative"

df.loc[
    df["Quantity"] == 0, "Quantity_Sign"
] = "Zero"

df.loc[
    df["Quantity"].isna(), "Quantity_Sign"
] = "Missing"

df["Price_Sign"] = "Positive"

df.loc[
    df["Price"] < 0, "Price_Sign"
] = "Negative"

df.loc[
    df["Price"] == 0, "Price_Sign"
] = "Zero"

df.loc[
    df["Price"].isna(), "Price_Sign"
] = "Missing"

sign_summary = df.groupby(
    [
        "Is_Cancelled",
        "Quantity_Sign",
        "Price_Sign"
    ]
).agg(
    Records=("Invoice", "size"),
    Signed_Line_Value=("Line_Value", "sum")
)

print(sign_summary.round(2).to_string())

sign_summary.to_csv(
    PRIVATE_DIR / "transaction_sign_review.csv"
)


# ==================================================
# 7. Create classification mapping template
# ==================================================

section("CREATE CLASSIFICATION MAPPING TEMPLATE")

mapping = code_summary[
    [
        "StockCode",
        "Common_Descriptions",
        "Records",
        "Positive_Sales_Value"
    ]
].copy()

mapping["Code_Category"] = "Pending Review"
mapping["Classification_Reason"] = ""

mapping_path = (
    PRIVATE_DIR / "transaction_code_mapping_template.csv"
)

mapping.to_csv(mapping_path, index=False)

print(f"Codes requiring review: {len(mapping):,}")
print(f"Mapping template saved: {mapping_path.name}")


# ==================================================
# 8. Completion
# ==================================================

section("TRANSACTION CODE REVIEW COMPLETE")

print("Review outputs saved to data/private/")
print("No transaction records removed.")
print("No final classifications assigned.")
print("Reconciled source dataset remains unchanged.")
