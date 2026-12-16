
"""
Retail Revenue & Customer Growth Intelligence
Phase 2: Initial Data Profiling and Quality Assessment

Purpose:
    Examine the original transaction dataset before making
    cleaning, transformation, or sample selection decisions.

Data Source:
    Chen, D. (2012). Online Retail II.
    UCI Machine Learning Repository.
    https://doi.org/10.24432/C5CG6D

License:
    Creative Commons Attribution 4.0 International
    https://creativecommons.org/licenses/by/4.0/
"""

from pathlib import Path
import hashlib
import pandas as pd


# ==================================================
# 1. Project configuration
# ==================================================

ROOT_DIR = Path(__file__).resolve().parents[1]

RAW_DIR = ROOT_DIR / "data" / "raw"
PRIVATE_DIR = ROOT_DIR / "data" / "private"

INPUT_PATH = RAW_DIR / "online_retail_II.xlsx"

PRIVATE_DIR.mkdir(parents=True, exist_ok=True)

EXPECTED_COLUMNS = {
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country"
}


# ==================================================
# 2. Validate original dataset
# ==================================================

if not INPUT_PATH.exists():
    raise FileNotFoundError(
        f"Dataset not found: {INPUT_PATH}"
    )

print("=" * 80)
print("ONLINE RETAIL II — DATA QUALITY AND PROFILING")
print("=" * 80)

print(f"\nSource file: {INPUT_PATH.name}")

print(
    f"File size: "
    f"{INPUT_PATH.stat().st_size / (1024 ** 2):.2f} MB"
)

# Generate a checksum for reproducibility.
with INPUT_PATH.open("rb") as file:
    checksum = hashlib.file_digest(
        file, "sha256"
    ).hexdigest()

print(f"SHA-256: {checksum}")


# ==================================================
# 3. Inspect and load workbook sheets
# ==================================================

datasets = []

with pd.ExcelFile(
    INPUT_PATH, engine="openpyxl"
) as workbook:

    print("\nWorkbook sheets:")

    for sheet in workbook.sheet_names:
        print(f"  - {sheet}")

    for sheet in workbook.sheet_names:

        print(f"\nLoading sheet: {sheet}")

        sheet_df = pd.read_excel(
            workbook,
            sheet_name=sheet,
            dtype={
                "Invoice": "string",
                "StockCode": "string",
                "Customer ID": "string"
            }
        )

        missing_columns = (
            EXPECTED_COLUMNS - set(sheet_df.columns)
        )

        if missing_columns:
            raise ValueError(
                f"Missing columns in {sheet}: "
                f"{missing_columns}"
            )

        print(f"Rows: {len(sheet_df):,}")
        print(f"Columns: {len(sheet_df.columns)}")

        sheet_df["Source_Sheet"] = sheet

        # Excel row number, including header row.
        sheet_df["Source_Row"] = range(
            2, len(sheet_df) + 2
        )

        datasets.append(sheet_df)


# ==================================================
# 4. Combine historical records
# ==================================================

df = pd.concat(
    datasets,
    ignore_index=True
)

del datasets

print("\n" + "=" * 80)
print("COMBINED DATASET")
print("=" * 80)

print(f"\nTotal records: {len(df):,}")
print(f"Total columns: {len(df.columns)}")

print("\nColumn names:")
print(df.columns.tolist())

print("\nData types:")
print(df.dtypes.to_string())

print("\nMemory usage (MB):")
print(
    round(
        df.memory_usage(deep=True).sum()
        / (1024 ** 2),
        2
    )
)


# ==================================================
# 5. Missing-value assessment
# ==================================================

missing_summary = pd.DataFrame({
    "Missing_Count": df.isna().sum(),
    "Missing_Percentage": df.isna().mean() * 100
})

missing_summary = missing_summary.sort_values(
    "Missing_Count",
    ascending=False
)

print("\nMISSING-VALUE SUMMARY")
print(missing_summary.round(2).to_string())


# ==================================================
# 6. Potential duplicate records
# ==================================================

duplicate_count = df.duplicated(
    subset=sorted(EXPECTED_COLUMNS)
).sum()

print("\nPOTENTIAL EXACT DUPLICATES")

print(f"Duplicate records: {duplicate_count:,}")

print(
    f"Duplicate percentage: "
    f"{duplicate_count / len(df) * 100:.2f}%"
)

# Identical rows are flagged for investigation.
# They are not automatically deleted.


# ==================================================
# 7. Validate numeric and date fields
# ==================================================

quantity = pd.to_numeric(
    df["Quantity"],
    errors="coerce"
)

price = pd.to_numeric(
    df["Price"],
    errors="coerce"
)

invoice_date = pd.to_datetime(
    df["InvoiceDate"],
    errors="coerce"
)

print("\nDATE COVERAGE")

print(f"Earliest transaction: {invoice_date.min()}")
print(f"Latest transaction: {invoice_date.max()}")


# ==================================================
# 8. Preliminary data quality indicators
# ==================================================

cancelled = (
    df["Invoice"]
    .str.upper()
    .str.startswith("C", na=False)
)

quality_summary = pd.Series({
    "Missing Customer IDs":
        df["Customer ID"].isna().sum(),

    "Missing Product Descriptions":
        df["Description"].isna().sum(),

    "Missing Invoice Numbers":
        df["Invoice"].isna().sum(),

    "Invalid or Missing Dates":
        invoice_date.isna().sum(),

    "Invalid or Missing Quantities":
        quantity.isna().sum(),

    "Invalid or Missing Prices":
        price.isna().sum(),

    "Cancellation-Prefixed Rows":
        cancelled.sum(),

    "Negative Quantities":
        (quantity < 0).sum(),

    "Zero Quantities":
        (quantity == 0).sum(),

    "Negative Prices":
        (price < 0).sum(),

    "Zero Prices":
        (price == 0).sum(),

    "Potential Exact Duplicates":
        duplicate_count
}, name="Record_Count")

quality_report = quality_summary.to_frame()

quality_report["Percentage"] = (
    quality_report["Record_Count"]
    / len(df) * 100
)

print("\nDATA QUALITY INDICATORS")
print(quality_report.round(2).to_string())

# Categories may overlap and should not be summed.


# ==================================================
# 9. Numerical descriptive statistics
# ==================================================

numeric_profile = pd.DataFrame({
    "Quantity": quantity,
    "Price": price
})

print("\nDESCRIPTIVE STATISTICS")

print(
    numeric_profile.describe(
        percentiles=[
            0.01, 0.05, 0.25,
            0.50, 0.75, 0.95, 0.99
        ]
    ).round(2).to_string()
)


# ==================================================
# 10. Preliminary transaction value assessment
# ==================================================

line_value = quantity * price

positive_sales = (
    (quantity > 0)
    & (price > 0)
    & ~cancelled
)

identified_customer = (
    df["Customer ID"].notna()
)

positive_sales_value = (
    line_value[positive_sales].sum()
)

identified_sales_value = (
    line_value[
        positive_sales & identified_customer
    ].sum()
)

unidentified_sales_value = (
    line_value[
        positive_sales & ~identified_customer
    ].sum()
)

print("\nPRELIMINARY TRANSACTION VALUE")

print(
    f"All numeric line values: "
    f"GBP {line_value.sum():,.2f}"
)

print(
    f"Positive non-cancelled line values: "
    f"GBP {positive_sales_value:,.2f}"
)

print(
    f"Identified-customer positive sales: "
    f"GBP {identified_sales_value:,.2f}"
)

print(
    f"Unidentified-customer positive sales: "
    f"GBP {unidentified_sales_value:,.2f}"
)

if positive_sales_value > 0:

    coverage = (
        identified_sales_value
        / positive_sales_value * 100
    )

    print(
        f"Identified-customer sales coverage: "
        f"{coverage:.2f}%"
    )

# Preliminary values are not finalized revenue KPIs.


# ==================================================
# 11. Dataset cardinality
# ==================================================

print("\nUNIQUE IDENTIFIERS")

for column in [
    "Invoice",
    "StockCode",
    "Customer ID",
    "Country"
]:

    print(
        f"{column}: "
        f"{df[column].nunique():,}"
    )


# ==================================================
# 12. Export private profiling results
# ==================================================

missing_summary.to_csv(
    PRIVATE_DIR / "missing_value_summary.csv"
)

quality_report.to_csv(
    PRIVATE_DIR / "initial_quality_report.csv"
)

numeric_profile.describe(
    percentiles=[
        0.01, 0.05, 0.25,
        0.50, 0.75, 0.95, 0.99
    ]
).to_csv(
    PRIVATE_DIR / "initial_descriptive_statistics.csv"
)

(PRIVATE_DIR / "source_checksum.txt").write_text(
    f"File: {INPUT_PATH.name}\n"
    f"SHA-256: {checksum}\n",
    encoding="utf-8"
)


# ==================================================
# 13. Completion
# ==================================================

print("\n" + "=" * 80)
print("INITIAL DATA PROFILING COMPLETE")
print("No original records were modified or removed.")
print("Profiling results saved to data/private/")
print("=" * 80)
