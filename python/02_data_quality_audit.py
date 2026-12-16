
"""
Retail Revenue & Customer Growth Intelligence

Phase 2: Comprehensive Data Quality Audit

Purpose:
    Investigate missing data, potential duplicates,
    cancellations, unusual transactions, and the
    financial impact of possible cleaning decisions.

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
# 1. Project configuration
# ==================================================

ROOT_DIR = Path(__file__).resolve().parents[1]

INPUT_PATH = (
    ROOT_DIR / "data" / "raw" / "online_retail_II.xlsx"
)

PRIVATE_DIR = ROOT_DIR / "data" / "private"
PRIVATE_DIR.mkdir(parents=True, exist_ok=True)

ORIGINAL_COLUMNS = [
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country"
]


def section(title):
    print("\n" + "=" * 80)
    print(title)
    print("=" * 80)


# ==================================================
# 2. Load original dataset
# ==================================================

section("LOADING ORIGINAL DATASET")

sheets = pd.read_excel(
    INPUT_PATH,
    sheet_name=None,
    engine="openpyxl",
    dtype={
        "Invoice": "string",
        "StockCode": "string",
        "Customer ID": "string"
    }
)

datasets = []

for sheet_name, sheet_df in sheets.items():

    sheet_df["Source_Sheet"] = sheet_name

    sheet_df["Source_Row"] = range(
        2, len(sheet_df) + 2
    )

    datasets.append(sheet_df)

    print(f"{sheet_name}: {len(sheet_df):,} records")

df = pd.concat(datasets, ignore_index=True)

del datasets, sheets

print(f"Total source records: {len(df):,}")

df["InvoiceDate"] = pd.to_datetime(
    df["InvoiceDate"], errors="coerce"
)

df["Quantity"] = pd.to_numeric(
    df["Quantity"], errors="coerce"
)

df["Price"] = pd.to_numeric(
    df["Price"], errors="coerce"
)

df["Line_Value"] = df["Quantity"] * df["Price"]

df["Month"] = (
    df["InvoiceDate"].dt.to_period("M").astype("string")
)

df["Has_Customer"] = df["Customer ID"].notna()

df["Is_Cancelled"] = (
    df["Invoice"]
    .str.upper()
    .str.startswith("C", na=False)
)

df["Is_Positive_Sale"] = (
    (df["Quantity"] > 0)
    & (df["Price"] > 0)
    & ~df["Is_Cancelled"]
)

df["Positive_Sales_Value"] = (
    df["Line_Value"].where(df["Is_Positive_Sale"], 0)
)


# ==================================================
# 3. Workbook date coverage
# ==================================================

section("WORKBOOK DATE COVERAGE")

sheet_summary = df.groupby("Source_Sheet").agg(
    Records=("Invoice", "size"),
    Start_Date=("InvoiceDate", "min"),
    End_Date=("InvoiceDate", "max"),
    Unique_Invoices=("Invoice", "nunique"),
    Positive_Sales_Value=("Positive_Sales_Value", "sum")
)

print(sheet_summary.to_string())

sheet_summary.to_csv(
    PRIVATE_DIR / "sheet_coverage.csv"
)


# ==================================================
# 4. Potential duplicate investigation
# ==================================================

section("POTENTIAL DUPLICATE INVESTIGATION")

df["Duplicate_Overall"] = df.duplicated(
    subset=ORIGINAL_COLUMNS,
    keep="first"
)

df["Duplicate_Within_Sheet"] = df.duplicated(
    subset=ORIGINAL_COLUMNS + ["Source_Sheet"],
    keep="first"
)

# Additional exact duplicates identified when
# comparing records across workbook sheets.

cross_sheet_duplicates = (
    df["Duplicate_Overall"]
    & ~df["Duplicate_Within_Sheet"]
)

print(
    "Overall exact duplicates:",
    f"{df['Duplicate_Overall'].sum():,}"
)

print(
    "Within-sheet exact duplicates:",
    f"{df['Duplicate_Within_Sheet'].sum():,}"
)

print(
    "Additional cross-sheet duplicates:",
    f"{cross_sheet_duplicates.sum():,}"
)

# Compare alternative treatments without changing
# or deleting any original records.

scenarios = {
    "Retain all records": pd.Series(True, index=df.index),
    "Remove within-sheet duplicates":
        ~df["Duplicate_Within_Sheet"],
    "Remove all exact duplicates":
        ~df["Duplicate_Overall"]
}

scenario_results = []

for scenario, mask in scenarios.items():

    scenario_results.append({
        "Scenario": scenario,
        "Records": int(mask.sum()),
        "All_Numeric_Line_Value":
            df.loc[mask, "Line_Value"].sum(),
        "Positive_Sales_Value":
            df.loc[mask, "Positive_Sales_Value"].sum()
    })

duplicate_impact = pd.DataFrame(scenario_results)

baseline_sales = duplicate_impact.loc[
    0, "Positive_Sales_Value"
]

duplicate_impact["Positive_Sales_Difference"] = (
    duplicate_impact["Positive_Sales_Value"]
    - baseline_sales
)

print("\nDuplicate treatment sensitivity:")

print(duplicate_impact.round(2).to_string(index=False))

duplicate_impact.to_csv(
    PRIVATE_DIR / "duplicate_sensitivity.csv",
    index=False
)


# ==================================================
# 5. Cancellation and quantity investigation
# ==================================================

section("CANCELLATION AND QUANTITY ANALYSIS")

df["Quantity_Status"] = "Positive"

df.loc[
    df["Quantity"] < 0,
    "Quantity_Status"
] = "Negative"

df.loc[
    df["Quantity"] == 0,
    "Quantity_Status"
] = "Zero"

df.loc[
    df["Quantity"].isna(),
    "Quantity_Status"
] = "Missing"

cancellation_summary = df.groupby(
    ["Is_Cancelled", "Quantity_Status"]
).agg(
    Records=("Invoice", "size"),
    Unique_Invoices=("Invoice", "nunique"),
    Line_Value=("Line_Value", "sum")
)

print(cancellation_summary.round(2).to_string())

cancellation_summary.to_csv(
    PRIVATE_DIR / "cancellation_quantity_summary.csv"
)


# ==================================================
# 6. Missing customer identification
# ==================================================

section("CUSTOMER IDENTIFICATION AND SALES COVERAGE")

sales = df.loc[df["Is_Positive_Sale"]].copy()

customer_summary = sales.groupby("Has_Customer").agg(
    Transaction_Rows=("Invoice", "size"),
    Unique_Invoices=("Invoice", "nunique"),
    Positive_Sales_Value=("Line_Value", "sum"),
    Mean_Line_Value=("Line_Value", "mean"),
    Median_Line_Value=("Line_Value", "median"),
    Mean_Quantity=("Quantity", "mean")
)

customer_summary["Sales_Share_Pct"] = (
    customer_summary["Positive_Sales_Value"]
    / customer_summary["Positive_Sales_Value"].sum()
    * 100
)

print(customer_summary.round(2).to_string())

customer_summary.to_csv(
    PRIVATE_DIR / "customer_identification_summary.csv"
)

sales["Identified_Sales_Value"] = (
    sales["Line_Value"].where(sales["Has_Customer"], 0)
)

monthly_coverage = sales.groupby("Month").agg(
    Positive_Sales_Value=("Line_Value", "sum"),
    Identified_Sales_Value=("Identified_Sales_Value", "sum"),
    Transaction_Rows=("Invoice", "size"),
    Identified_Rows=("Has_Customer", "sum")
)

monthly_coverage["Identified_Sales_Pct"] = (
    monthly_coverage["Identified_Sales_Value"]
    / monthly_coverage["Positive_Sales_Value"]
    * 100
)

monthly_coverage["Identified_Rows_Pct"] = (
    monthly_coverage["Identified_Rows"]
    / monthly_coverage["Transaction_Rows"]
    * 100
)

print("\nMonthly customer coverage:")
print(monthly_coverage.round(2).to_string())

monthly_coverage.to_csv(
    PRIVATE_DIR / "monthly_customer_coverage.csv"
)

country_coverage = sales.groupby("Country").agg(
    Positive_Sales_Value=("Line_Value", "sum"),
    Identified_Sales_Value=("Identified_Sales_Value", "sum"),
    Transaction_Rows=("Invoice", "size")
)

country_coverage["Identified_Sales_Pct"] = (
    country_coverage["Identified_Sales_Value"]
    / country_coverage["Positive_Sales_Value"]
    * 100
)

country_coverage = country_coverage.sort_values(
    "Positive_Sales_Value", ascending=False
)

print("\nCustomer coverage by country — top 10 markets:")
print(country_coverage.head(10).round(2).to_string())

country_coverage.to_csv(
    PRIVATE_DIR / "country_customer_coverage.csv"
)


# ==================================================
# 7. Zero and negative price investigation
# ==================================================

section("ZERO AND NEGATIVE PRICE INVESTIGATION")

nonpositive_prices = df.loc[
    df["Price"] <= 0
].copy()

price_summary = nonpositive_prices.groupby(
    ["StockCode", "Description"],
    dropna=False
).agg(
    Records=("Invoice", "size"),
    Minimum_Price=("Price", "min"),
    Maximum_Price=("Price", "max"),
    Line_Value=("Line_Value", "sum")
).sort_values("Records", ascending=False)

print("\nMost frequent nonpositive-price entries:")
print(price_summary.head(20).round(2).to_string())

price_summary.to_csv(
    PRIVATE_DIR / "nonpositive_price_summary.csv"
)

nonpositive_prices.to_csv(
    PRIVATE_DIR / "nonpositive_price_records.csv",
    index=False
)

print("\nNegative price observations:")

print(
    df.loc[
        df["Price"] < 0,
        [
            "StockCode",
            "Description",
            "Quantity",
            "Price",
            "Line_Value"
        ]
    ].to_string(index=False)
)


# ==================================================
# 8. Extreme transaction investigation
# ==================================================

section("EXTREME TRANSACTION INVESTIGATION")

df["Absolute_Line_Value"] = df["Line_Value"].abs()

extreme_transactions = df.nlargest(
    30, "Absolute_Line_Value"
)

display_columns = [
    "InvoiceDate",
    "StockCode",
    "Description",
    "Quantity",
    "Price",
    "Line_Value",
    "Is_Cancelled"
]

print("\nTop 30 transactions by absolute line value:")

print(
    extreme_transactions[display_columns]
    .to_string(index=False)
)

extreme_transactions.to_csv(
    PRIVATE_DIR / "extreme_transactions.csv",
    index=False
)

print("\nPositive line value percentiles:")

print(
    sales["Line_Value"].quantile(
        [0.50, 0.75, 0.90, 0.95, 0.99, 0.999, 1.00]
    ).round(2).to_string()
)


# ==================================================
# 9. Missing product description investigation
# ==================================================

section("PRODUCT DESCRIPTION COMPLETENESS")

known_descriptions = df.loc[
    df["Description"].notna()
]

description_counts = (
    known_descriptions
    .groupby("StockCode")["Description"]
    .nunique()
)

missing_descriptions = df.loc[
    df["Description"].isna()
]

missing_codes = missing_descriptions[
    "StockCode"
].map(description_counts).fillna(0)

print(
    "Missing descriptions:",
    f"{len(missing_descriptions):,}"
)

print(
    "Missing rows with no known description:",
    f"{(missing_codes == 0).sum():,}"
)

print(
    "Missing rows with one known description:",
    f"{(missing_codes == 1).sum():,}"
)

print(
    "Missing rows with multiple candidate descriptions:",
    f"{(missing_codes > 1).sum():,}"
)

# Candidate descriptions must be investigated
# before any imputation is performed.


# ==================================================
# 10. Preserve audited staging dataset
# ==================================================

section("SAVE PRIVATE STAGING DATASET")

# Identify non-text descriptions before conversion.
df["Description_NonText"] = (
    df["Description"].notna()
    & ~df["Description"].map(
        lambda value: isinstance(value, str)
    )
)

print(
    "Non-text product descriptions:",
    f"{df['Description_NonText'].sum():,}"
)

# Standardize the column type for Parquet compatibility.
# Preserve missing values and retain the original workbook.
df["Description"] = df["Description"].astype("string")

df.to_parquet(
    PRIVATE_DIR / "audited_transactions.parquet",
    index=False
)

print("Private staging dataset saved.")

print(f"Original record count: {len(df):,}")

print("No source records were removed.")


# ==================================================
# 11. Completion
# ==================================================

section("COMPREHENSIVE DATA QUALITY AUDIT COMPLETE")

print("Audit results saved to data/private/")
print("Cleaning decisions remain subject to review.")
