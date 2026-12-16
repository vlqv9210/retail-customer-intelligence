
"""
Retail Revenue & Customer Growth Intelligence

Phase 3.1: Transaction Reconciliation

Purpose:
    Reconcile overlapping workbook observations while
    preserving potentially legitimate repeated transaction
    lines within each source sheet.

Data Source:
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
    PRIVATE_DIR / "audited_transactions.parquet"
)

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

# Preserve the distinction between original text
# descriptions and converted non-text descriptions.
MATCH_COLUMNS = ORIGINAL_COLUMNS + [
    "Description_NonText"
]


def section(title):
    print("\n" + "=" * 80)
    print(title)
    print("=" * 80)


# ==================================================
# 2. Load audited staging data
# ==================================================

section("LOAD AUDITED TRANSACTIONS")

df = pd.read_parquet(INPUT_PATH)

print(f"Source records: {len(df):,}")

assert len(df) == 1067371
assert df["Source_Sheet"].nunique() == 2

assert not df.duplicated(
    subset=["Source_Sheet", "Source_Row"]
).any(), "Source lineage is not unique."

df = df.sort_values(
    ["Source_Sheet", "Source_Row"]
).reset_index(drop=True)


# ==================================================
# 3. Identify overlapping date coverage
# ==================================================

section("SOURCE DATE OVERLAP")

coverage = df.groupby("Source_Sheet").agg(
    Start_Date=("InvoiceDate", "min"),
    End_Date=("InvoiceDate", "max"),
    Records=("Invoice", "size")
)

print(coverage.to_string())

overlap_start = coverage["Start_Date"].max()
overlap_end = coverage["End_Date"].min()

print(f"\nOverlap start: {overlap_start}")
print(f"Overlap end: {overlap_end}")

assert overlap_start <= overlap_end

df["In_Overlap_Period"] = (
    df["InvoiceDate"].between(
        overlap_start,
        overlap_end
    )
)

print(
    "Records in overlapping period:",
    f"{df['In_Overlap_Period'].sum():,}"
)


# ==================================================
# 4. Assign occurrence numbers within each sheet
# ==================================================

section("MULTISET RECONCILIATION")

# Identical transaction lines receive sequential
# occurrence numbers within their original sheets.

df["Occurrence_Number"] = (
    df.groupby(
        ["Source_Sheet"] + MATCH_COLUMNS,
        dropna=False,
        sort=False
    ).cumcount() + 1
)

# Match equivalent occurrences across sheets.
# Preserve the first source occurrence.

df["Cross_Sheet_Match"] = df.duplicated(
    subset=MATCH_COLUMNS + ["Occurrence_Number"],
    keep="first"
)

removed = df.loc[
    df["Cross_Sheet_Match"]
].copy()

reconciled = df.loc[
    ~df["Cross_Sheet_Match"]
].copy()

# Every matched record must belong to the overlap.

assert removed["In_Overlap_Period"].all()

print(
    f"Original records: {len(df):,}"
)

print(
    f"Matched cross-sheet records: {len(removed):,}"
)

print(
    f"Reconciled records: {len(reconciled):,}"
)

print(
    f"Percentage removed: "
    f"{len(removed) / len(df) * 100:.2f}%"
)


# ==================================================
# 5. Investigate remaining identical records
# ==================================================

section("REMAINING REPEATED TRANSACTION LINES")

reconciled["Potential_Repeated_Line"] = (
    reconciled.duplicated(
        subset=MATCH_COLUMNS,
        keep="first"
    )
)

remaining_repeats = (
    reconciled["Potential_Repeated_Line"].sum()
)

print(
    f"Remaining repeated lines: "
    f"{remaining_repeats:,}"
)

print(
    "Remaining repeated lines are retained "
    "in the primary dataset."
)

# Alternative dataset for sensitivity analysis only.

strict = reconciled.loc[
    ~reconciled["Potential_Repeated_Line"]
].copy()


# ==================================================
# 6. Compare alternative reconciliation treatments
# ==================================================

section("FINANCIAL RECONCILIATION")

def summarize(name, frame):

    return {
        "Scenario": name,
        "Records": len(frame),
        "Numeric_Line_Value": frame["Line_Value"].sum(),
        "Positive_Sales_Value":
            frame["Positive_Sales_Value"].sum()
    }


summary = pd.DataFrame([
    summarize("Original dataset", df),
    summarize("Cross-sheet reconciliation", reconciled),
    summarize("Strict exact deduplication", strict)
])

baseline = summary.loc[0, "Positive_Sales_Value"]

summary["Positive_Sales_Change"] = (
    summary["Positive_Sales_Value"] - baseline
)

summary["Positive_Sales_Change_Pct"] = (
    summary["Positive_Sales_Change"]
    / baseline * 100
)

print(summary.round(2).to_string(index=False))

print("\nFinancial value of matched records:")

print(
    f"Numeric line value: "
    f"GBP {removed['Line_Value'].sum():,.2f}"
)

print(
    f"Positive sales value: "
    f"GBP {removed['Positive_Sales_Value'].sum():,.2f}"
)


# ==================================================
# 7. Automated reconciliation checks
# ==================================================

section("RECONCILIATION VALIDATION")

assert len(df) == len(reconciled) + len(removed)

assert not reconciled.duplicated(
    subset=MATCH_COLUMNS + ["Occurrence_Number"]
).any()

for column in [
    "Line_Value",
    "Positive_Sales_Value"
]:

    assert np.isclose(
        df[column].sum(),
        reconciled[column].sum() + removed[column].sum(),
        rtol=0,
        atol=0.01
    ), f"Financial reconciliation failed: {column}"

print("PASS: Source record reconciliation")
print("PASS: Overlapping date validation")
print("PASS: Matched occurrence uniqueness")
print("PASS: Financial value reconciliation")


# ==================================================
# 8. Screen product and special transaction codes
# ==================================================

section("TRANSACTION CODE INVESTIGATION")

# This pattern is only a screening rule.
# Nonstandard codes are NOT automatically excluded.

standard_pattern = (
    reconciled["StockCode"]
    .str.fullmatch(
        r"[0-9]{5}[A-Za-z]*",
        na=False
    )
)

reconciled["Nonstandard_Code"] = (
    ~standard_pattern
)

code_summary = reconciled.groupby(
    ["StockCode", "Nonstandard_Code"],
    dropna=False
).agg(
    Records=("Invoice", "size"),
    Unique_Invoices=("Invoice", "nunique"),
    Numeric_Line_Value=("Line_Value", "sum"),
    Positive_Sales_Value=("Positive_Sales_Value", "sum")
).reset_index()

code_summary = code_summary.sort_values(
    "Records",
    ascending=False
)

nonstandard_summary = code_summary.loc[
    code_summary["Nonstandard_Code"]
]

print(
    f"Nonstandard product codes: "
    f"{len(nonstandard_summary):,}"
)

print("\nTop 30 nonstandard codes:")

print(
    nonstandard_summary.head(30)
    .round(2)
    .to_string(index=False)
)


# ==================================================
# 9. Save private reconciliation outputs
# ==================================================

section("SAVE RECONCILIATION OUTPUTS")

reconciled.to_parquet(
    PRIVATE_DIR / "reconciled_transactions.parquet",
    index=False
)

removed.to_parquet(
    PRIVATE_DIR / "cross_sheet_matched_records.parquet",
    index=False
)

summary.to_csv(
    PRIVATE_DIR / "reconciliation_summary.csv",
    index=False
)

code_summary.to_csv(
    PRIVATE_DIR / "stock_code_audit.csv",
    index=False
)

nonstandard_summary.to_csv(
    PRIVATE_DIR / "nonstandard_code_audit.csv",
    index=False
)

print("Reconciled transaction dataset saved.")
print("Matched records preserved separately.")
print("Original audited dataset remains unchanged.")


# ==================================================
# 10. Completion
# ==================================================

section("TRANSACTION RECONCILIATION COMPLETE")

print(f"Original records: {len(df):,}")
print(f"Matched records: {len(removed):,}")
print(f"Retained records: {len(reconciled):,}")

print("All reconciliation checks passed.")
print("Transaction classification is the next stage.")
