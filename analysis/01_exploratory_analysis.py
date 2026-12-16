
"""
Retail Revenue & Customer Growth Intelligence

Phase 6: Exploratory Business Analysis

Purpose:
    Retrieve validated PostgreSQL analytical results
    and generate business-focused visualizations.

Source:
    Chen, D. (2012). Online Retail II.
    https://doi.org/10.24432/C5CG6D

License:
    CC BY 4.0
    https://creativecommons.org/licenses/by/4.0/
"""

from pathlib import Path
from getpass import getuser

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
import seaborn as sns
import psycopg


# ==================================================
# 1. Project configuration
# ==================================================

ROOT_DIR = Path(__file__).resolve().parents[1]

OUTPUT_DIR = ROOT_DIR / "data" / "private" / "visuals"
DATA_DIR = ROOT_DIR / "data" / "private" / "chart_data"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_CONFIG = {
    "dbname": "retail_intelligence",
    "user": getuser(),
    "host": "/tmp",
    "port": 5432
}

sns.set_theme(style="whitegrid")

plt.rcParams.update({
    "figure.dpi": 150,
    "savefig.dpi": 300,
    "axes.titleweight": "bold",
    "axes.titlesize": 14,
    "axes.labelsize": 11,
    "font.size": 10
})

NAVY = "#17324D"
GREEN = "#24785C"
RED = "#BE6464"
BLUE = "#5689A6"
GRAY = "#94A3B8"


# ==================================================
# 2. Reusable functions
# ==================================================

def query_data(conn, query):

    with conn.cursor() as cursor:

        cursor.execute(query)

        columns = [
            column.name
            for column in cursor.description
        ]

        return pd.DataFrame(
            cursor.fetchall(),
            columns=columns
        )


def save_chart(fig, filename):

    fig.text(
        0.01,
        0.01,
        "Source: Chen (2012), Online Retail II | CC BY 4.0 "
        "| Author's analysis",
        fontsize=8,
        color="#64748B"
    )

    fig.tight_layout(rect=[0, 0.04, 1, 1])

    fig.savefig(
        OUTPUT_DIR / filename,
        bbox_inches="tight",
        facecolor="white"
    )

    plt.close(fig)

    print(f"Saved chart: {filename}")


def export_data(df, filename):

    df.to_csv(
        DATA_DIR / filename,
        index=False
    )

    print(f"Saved chart data: {filename}")


# ==================================================
# 3. Retrieve validated SQL results
# ==================================================

print("Connecting to PostgreSQL...")

with psycopg.connect(**DATABASE_CONFIG) as conn:

    monthly = query_data(conn, """
        SELECT *
        FROM retail.vw_monthly_growth
        ORDER BY month_start
    """)

    drivers = query_data(conn, """
        SELECT *
        FROM retail.vw_ranked_growth_drivers
        ORDER BY month_start, impact_rank
    """)

    products = query_data(conn, """
        SELECT
            product_rank,
            cumulative_product_pct,
            cumulative_sales_pct
        FROM retail.vw_product_concentration
        ORDER BY product_rank
    """)

    segments = query_data(conn, """
        SELECT *
        FROM retail.vw_customer_segment_summary
        ORDER BY gross_sales_gbp DESC
    """)

    cohorts = query_data(conn, """
        SELECT *
        FROM retail.vw_cohort_retention
        WHERE scenario = 'Recorded Purchases'
        ORDER BY cohort_month, month_number
    """)

    retention = query_data(conn, """
        SELECT *
        FROM retail.vw_retention_by_age
        ORDER BY scenario, month_number
    """)

print("Analytical datasets loaded successfully.")

assert len(monthly) == 24
assert len(drivers) == 60
assert len(products) == 4896
assert segments["customers"].sum() == 5824
assert len(cohorts) == 300
assert len(retention) == 48


# ==================================================
# 4. Export private chart-ready datasets
# ==================================================

export_data(monthly, "monthly_performance.csv")
export_data(drivers, "revenue_growth_drivers.csv")
export_data(products, "product_concentration.csv")
export_data(segments, "customer_segments.csv")
export_data(cohorts, "cohort_retention.csv")
export_data(retention, "retention_sensitivity.csv")


# ==================================================
# 5. Monthly revenue trends
# ==================================================

print("\nCreating monthly revenue chart...")

monthly["month_start"] = pd.to_datetime(
    monthly["month_start"]
)

monthly["net_sales_gbp"] = pd.to_numeric(
    monthly["net_sales_gbp"]
)

monthly["rolling_3_month_net_sales_gbp"] = pd.to_numeric(
    monthly["rolling_3_month_net_sales_gbp"]
)

fig, ax = plt.subplots(figsize=(13, 6))

ax.plot(
    monthly["month_start"],
    monthly["net_sales_gbp"],
    color=NAVY,
    linewidth=2.5,
    marker="o",
    markersize=4,
    label="Monthly net sales"
)

ax.plot(
    monthly["month_start"],
    monthly["rolling_3_month_net_sales_gbp"],
    color=GREEN,
    linewidth=2,
    linestyle="--",
    label="3-month moving average"
)

ax.fill_between(
    monthly["month_start"],
    monthly["net_sales_gbp"],
    alpha=0.08,
    color=BLUE
)

peak = monthly.loc[
    monthly["net_sales_gbp"].idxmax()
]

ax.annotate(
    f"Peak: £{peak['net_sales_gbp']:,.0f}",
    xy=(
        peak["month_start"],
        peak["net_sales_gbp"]
    ),
    xytext=(-140, 10),
    textcoords="offset points",
    arrowprops={"arrowstyle": "->"}
)

ax.set_title(
    "Monthly Net Merchandise Sales"
)

ax.set_xlabel("Complete calendar months")
ax.set_ylabel("Net sales (GBP)")

ax.yaxis.set_major_formatter(
    FuncFormatter(
        lambda x, _: f"£{x / 1000000:.1f}M"
    )
)

ax.legend()
sns.despine()

save_chart(fig, "01_monthly_revenue.png")


# ==================================================
# 6. September 2011 revenue growth contributions
# ==================================================

print("\nCreating revenue driver chart...")

focus = drivers.loc[
    drivers["year_month"] == "2011-09"
].copy()

focus["contribution_gbp"] = pd.to_numeric(
    focus["contribution_gbp"]
)

focus = focus.sort_values("contribution_gbp")

colors = [
    GREEN if value >= 0 else RED
    for value in focus["contribution_gbp"]
]

fig, ax = plt.subplots(figsize=(11, 6))

bars = ax.barh(
    focus["growth_driver"],
    focus["contribution_gbp"],
    color=colors
)

ax.axvline(0, color=NAVY, linewidth=1)

ax.bar_label(
    bars,
    labels=[
        f"{v:+,.0f}"
        for v in focus["contribution_gbp"]
    ],
    padding=5
)

ax.margins(x=0.22)

ax.set_title(
    "September 2011: Year-over-Year Revenue Drivers"
)

ax.set_xlabel("Contribution to net sales change (GBP)")

ax.xaxis.set_major_formatter(
    FuncFormatter(
        lambda x, _: f"£{x / 1000:,.0f}K"
    )
)

sns.despine()

save_chart(fig, "02_revenue_growth_drivers.png")


# ==================================================
# 7. Product Pareto concentration
# ==================================================

print("\nCreating product concentration chart...")

x = pd.to_numeric(
    products["cumulative_product_pct"]
).to_numpy()

y = pd.to_numeric(
    products["cumulative_sales_pct"]
).to_numpy()

threshold_index = np.flatnonzero(y >= 80)[0]

threshold = x[threshold_index]

fig, ax = plt.subplots(figsize=(9, 7))

ax.plot(
    np.r_[0, x],
    np.r_[0, y],
    color=GREEN,
    linewidth=3,
    label="Actual product concentration"
)

ax.plot(
    [0, 100],
    [0, 100],
    linestyle="--",
    color=GRAY,
    label="Equal sales distribution"
)

ax.axhline(
    80,
    color=RED,
    linestyle=":"
)

ax.axvline(
    threshold,
    color=RED,
    linestyle=":"
)

ax.scatter(
    threshold,
    y[threshold_index],
    color=RED,
    zorder=5
)

ax.annotate(
    f"{threshold:.2f}% of products\n"
    "generate 80% of gross sales",
    xy=(threshold, y[threshold_index]),
    xytext=(35, 60),
    arrowprops={"arrowstyle": "->"}
)

ax.set_xlim(0, 100)
ax.set_ylim(0, 105)

ax.set_title("Product Revenue Concentration")

ax.set_xlabel("Cumulative share of products (%)")
ax.set_ylabel("Cumulative share of gross sales (%)")

ax.legend(loc="lower right")

sns.despine()

save_chart(fig, "03_product_pareto.png")


# ==================================================
# 8. RFM customer segmentation
# ==================================================

print("\nCreating customer segmentation chart...")

segments["customer_share_pct"] = pd.to_numeric(
    segments["customer_share_pct"]
)

segments["gross_sales_share_pct"] = pd.to_numeric(
    segments["gross_sales_share_pct"]
)

positions = np.arange(len(segments))
width = 0.36

fig, ax = plt.subplots(figsize=(13, 7))

customer_bars = ax.bar(
    positions - width / 2,
    segments["customer_share_pct"],
    width,
    color=GRAY,
    label="Customer share"
)

sales_bars = ax.bar(
    positions + width / 2,
    segments["gross_sales_share_pct"],
    width,
    color=GREEN,
    label="Gross sales share"
)

ax.bar_label(
    customer_bars,
    fmt="%.1f%%",
    padding=3,
    fontsize=9
)

ax.bar_label(
    sales_bars,
    fmt="%.1f%%",
    padding=3,
    fontsize=9
)

ax.set_xticks(positions)

ax.set_xticklabels(
    segments["customer_segment"],
    rotation=20,
    ha="right"
)

ax.set_ylim(0, 80)

ax.set_title(
    "Customer Segments: Population vs. Sales Contribution"
)

ax.set_ylabel("Percentage share")
ax.legend()

sns.despine()

save_chart(fig, "04_customer_segments.png")


# ==================================================
# 9. Customer cohort retention heatmap
# ==================================================

print("\nCreating cohort retention heatmap...")

cohorts["cohort_month"] = pd.to_datetime(
    cohorts["cohort_month"]
).dt.strftime("%Y-%m")

cohorts["retention_pct"] = pd.to_numeric(
    cohorts["retention_pct"]
)

# Display months 1-12.
# Month zero is omitted because it is always 100%.
# Unobservable future months remain missing.

matrix = cohorts.pivot(
    index="cohort_month",
    columns="month_number",
    values="retention_pct"
).reindex(columns=range(1, 13))

fig, ax = plt.subplots(figsize=(14, 11))

sns.heatmap(
    matrix,
    mask=matrix.isna(),
    annot=True,
    fmt=".1f",
    cmap="YlGnBu",
    linewidths=0.5,
    vmin=0,
    vmax=50,
    annot_kws={"size": 8},
    cbar_kws={"label": "Retention (%)"},
    ax=ax
)

ax.set_title(
    "Monthly Customer Cohort Retention"
)

ax.set_xlabel(
    "Months since first observed purchase"
)

ax.set_ylabel("First observed purchase cohort")

save_chart(fig, "05_cohort_retention.png")


# ==================================================
# 10. Completion
# ==================================================

print("\n" + "=" * 70)
print("EXPLORATORY BUSINESS ANALYSIS COMPLETE")
print("=" * 70)

print("Five business visualizations generated.")
print("Six aggregate chart datasets exported.")
print("All analytical population checks passed.")

print(f"\nCharts: {OUTPUT_DIR}")
print(f"Chart data: {DATA_DIR}")

print("\nNo transaction-level records exported.")
print("Outputs remain private pending publication review.")
