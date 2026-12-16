# Retail Revenue & Customer Growth Intelligence

**End-to-end retail analytics | Python · PostgreSQL · Tableau · Excel · Econometrics · Machine Learning**

An independent business analytics project examining historical sales, customer retention and growth opportunities for a UK-based online retailer. The project transforms more than one million transaction records into validated business metrics, predictive insights and interactive decision-support dashboards.

[**Explore the interactive Tableau dashboards**](https://public.tableau.com/app/profile/vy.vuong/viz/RetailRevenueCustomerGrowthIntelligence/ExecutiveRetailPerformance) · [Executive report (PDF)](reports/Retail_Executive_Report.pdf) · [Technical report (PDF)](reports/Retail_Technical_Report.pdf) · [Excel scenario model](excel/retention_campaign_scenario_model.xlsx)

## Business objectives

- Identify the main drivers of changes in retail revenue over time.
- Measure product and geographic sales concentration to support inventory and market decisions.
- Identify high-value customer segments and opportunities to improve repeat purchasing.
- Evaluate retention across customer cohorts and the sensitivity of retention to recorded reversals.
- Predict 90-day purchase inactivity and assess whether more complex models improve targeting decisions.

## Project at a glance

| Metric | Result |
|---|---:|
| Original transaction records | 1,067,371 |
| Matched cross-sheet records reconciled | 22,523 |
| Validated warehouse fact records | 1,044,848 |
| Historical net merchandise sales | £18.98M |
| Recorded merchandise purchase invoices | 39,516 |
| Identified purchasing customers (complete months) | 5,824 |
| Repeat customer rate (complete months) | 71.72% |
| Automated data quality tests passed | 19/19 |
| Published Tableau dashboards | 2 |

## Business findings

| Finding | Business implication |
|---|---|
| The UK accounts for **85.46%** of net merchandise sales. | Monitor geographic concentration and evaluate diversification opportunities. |
| **21.26%** of products generate 80% of gross merchandise sales. | Prioritize high-contribution products for inventory planning. |
| Champions represent **20.90%** of identified purchasing customers but generate **67.98%** of their gross merchandise sales. | Prioritize retention of high-value customers. |
| **707 at-risk customers** account for approximately £1.53M in historical gross merchandise sales. | Evaluate targeted win-back campaigns; historical spend is not guaranteed recoverable revenue. |
| The highest predicted-risk group recorded **61.19%** inactivity versus **8.32%** in the lowest-risk group. | Use validated risk rankings to inform retention experiments. |

## Analytical approach

```mermaid
flowchart LR
    A[UCI Excel data] --> B[Python ETL and quality tests]
    B --> C[PostgreSQL star schema]
    C --> D[SQL business analytics]
    C --> E[Statistical and predictive analysis]
    D --> F[Aggregate Tableau dashboards]
    E --> F
    D --> G[Excel scenario model and reports]
    E --> G
```

- **Data engineering:** Audited missing values, reconciled overlapping workbook periods, classified merchandise and non-merchandise transactions, preserved an audit trail and validated financial totals.
- **SQL and business intelligence:** Built a PostgreSQL warehouse with one transaction fact table and four dimensions. Used CTEs, window functions, views and materialized results for KPIs, year-over-year growth decomposition, product concentration, RFM segmentation, cohort retention and market basket rules.
- **Econometrics:** Compared level and log-level order-value models, evaluated interaction effects and model diagnostics, and used customer-clustered standard errors.
- **Predictive analytics:** Compared logistic regression and random forest with a recency-only baseline using chronological training, validation and held-out test snapshots.
- **Decision support:** Developed an Excel retention campaign scenario model and two interactive Tableau dashboards supported by aggregate datasets.

## Predictive model evaluation

The model estimates the likelihood of **no recorded purchase in the next 90 days** using customer behavior from the previous 180 days. Logistic regression and random forest were compared against a recency-only baseline using chronological training and validation snapshots. Random forest was selected by validation average precision and evaluated on the held-out September 2011 snapshot of 2,768 eligible customers, of whom 1,088 (39.31%) had no recorded purchase in the next 90 days.

| Held-out metric | Recency-only baseline | Random forest |
|---|---:|---:|
| ROC-AUC | 0.6571 | **0.7312** |
| Average precision | 0.5431 | **0.5884** |
| Top-20% targeting precision | 61.19% | 61.19% |
| Top-20% targeting recall | 31.16% | 31.16% |
| Top-20% targeting lift | 1.56× | 1.56× |
| Inactive customers among 554 targeted | 339 | 339 |

**Business decision:** Random forest improved overall ranking, but the simpler recency-only baseline identified the same number of inactive customers at the selected campaign capacity (not necessarily the same individuals). A transparent recency rule is a practical starting point for a fixed 20% targeting budget; the forest remains useful for broader ranking. Evaluate calibration and stability on new data, and use a randomized holdout to measure incremental campaign impact.

Purchase inactivity over 90 days is not confirmed permanent churn. Customers can appear in multiple historical snapshots; this is a temporal evaluation, not a test on entirely unseen customers.

## Interactive Tableau dashboards

The published workbook contains two dashboards built from reviewed aggregate datasets. Click either preview to open the interactive workbook on Tableau Public, then use the two dashboard tabs to navigate. The images below are static screenshots, not embedded interactive views.

### 1. Executive Retail Performance

Track net merchandise sales, purchase invoices, gross average order value, reversal ratio, monthly revenue, year-over-year growth drivers and product and geographic sales concentration. The month selector applies to the growth-driver comparison.

[![Executive Retail Performance dashboard](visuals/08_tableau_executive_performance.png)](https://public.tableau.com/app/profile/vy.vuong/viz/RetailRevenueCustomerGrowthIntelligence/ExecutiveRetailPerformance)

*Executive KPIs cover the full observed period. Monthly comparisons exclude partial December 2011. Growth contributions are accounting decompositions, not causal effects.*

### 2. Customer Growth & Retention

Explore customer segmentation, repeat purchase rates, at-risk customers, cohort retention and held-out 90-day inactivity across predicted-risk groups.

[![Customer Growth and Retention dashboard](visuals/09_tableau_customer_retention.png)](https://public.tableau.com/app/profile/vy.vuong/viz/RetailRevenueCustomerGrowthIntelligence/ExecutiveRetailPerformance)

*Customer segmentation and retention use complete months through November 2011. Blank cohort cells represent unavailable or suppressed results. Risk groups reflect held-out 90-day purchase inactivity, not permanent churn.*

Both dashboard previews are based on Chen (2012), Online Retail II, UCI Machine Learning Repository, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), cleaned, reconciled and aggregated by Vy Vuong. [Original dataset DOI](https://doi.org/10.24432/C5CG6D).

## Selected visualizations

[Monthly revenue](visuals/01_monthly_revenue.png) · [Revenue growth drivers](visuals/02_revenue_growth_drivers.png) · [Product concentration](visuals/03_product_pareto.png) · [Customer segments](visuals/04_customer_segments.png) · [Cohort retention](visuals/05_cohort_retention.png) · [Predictive evaluation](visuals/07_repeat_purchase_prediction.png)

### Revenue growth drivers

![Revenue growth drivers](visuals/02_revenue_growth_drivers.png)

### Customer cohort retention

![Customer cohort retention](visuals/05_cohort_retention.png)

### Predictive model evaluation

![Predictive evaluation](visuals/07_repeat_purchase_prediction.png)

The public cohort heatmap is rendered from the reviewed aggregate export with small-cell suppression. Invoice-level regression diagnostic plots remain local; the technical report summarizes the diagnostic findings.

## Repository guide

| Path | Contents |
|---|---|
| `python/` | Data profiling, reconciliation, classification, feature engineering and warehouse loading |
| `sql/` | Warehouse schema, business KPIs, growth drivers, product and customer analytics, retention and basket analysis |
| `analysis/` | Exploratory analysis, econometrics, predictive modeling and Tableau exports |
| `tests/` | Automated data quality and financial reconciliation tests |
| `excel/` | Retention campaign scenario model |
| `reports/` | Executive and technical reports |
| `visuals/` | Six reviewed analytical charts and two Tableau dashboard previews |
| `DATA_LICENSE.md` | Dataset attribution, license and responsible data usage |

## Reproduce the analysis locally

The original run used Python 3.14 on macOS and PostgreSQL 17. Install and start PostgreSQL first; the scripts connect to a local Unix socket at `/tmp`, port 5432, using the current operating-system username. Adjust the local connection configuration if your setup differs. The lock file records the original environment and may not be portable to every OS.

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
mkdir -p data/raw data/private data/processed
```

Download the original workbook from the [UCI dataset page](https://archive.ics.uci.edu/dataset/502/online+retail+ii), extract it and place it at `data/raw/online_retail_II.xlsx`. Keep all raw and intermediate data local. The following scripts contain validation checks specific to this dataset version.

```bash
python python/01_data_profiling.py
python python/02_data_quality_audit.py
python python/03_transaction_reconciliation.py
python python/04_transaction_code_review.py
python python/05_transaction_classification.py
python python/06_feature_engineering.py
python -m pytest tests/ -v
```

Create a fresh, empty local database named `retail_intelligence` (do not recreate or overwrite an existing project database). Run each command in order and stop if any command fails. The schema and materialized views are designed for first-time creation; the warehouse loader requires empty tables.

```bash
createdb -h /tmp -p 5432 retail_intelligence
psql -X -h /tmp -p 5432 -d retail_intelligence -v ON_ERROR_STOP=1 -f sql/01_create_schema.sql
python python/07_load_warehouse.py
psql -X -h /tmp -p 5432 -d retail_intelligence -c "ANALYZE;"
for f in sql/0[2-7]_*.sql; do
    psql -X -h /tmp -p 5432 -d retail_intelligence -v ON_ERROR_STOP=1 -f "$f" || break
done
```

After all SQL validations pass:

```bash
python analysis/01_exploratory_analysis.py
python analysis/02_order_value_econometrics.py
python analysis/03_customer_repeat_prediction.py
python analysis/04_export_tableau_data.py
```

Generated outputs are written to `data/private/` or `data/processed/`. The Tableau export writes nine review datasets to `data/private/tableau_review/`. The public visualizations, Tableau dashboard screenshots, PDF reports and Excel workbook are curated deliverables; the analytical scripts do not automatically regenerate the published Tableau workbook or reports. Review any newly generated outputs before sharing them. The public cohort chart intentionally differs from the unsuppressed local chart.

## Scope and limitations

Executive totals cover December 2009 through December 9, 2011. Monthly trends and customer segmentation use complete months through November 2011. Customer analytics exclude transactions without identified customers. Cohorts use first observed purchases, which may not be customers' first-ever purchases. Revenue decomposition and regression results are descriptive associations, not causal effects. Campaign scenario outcomes are hypothetical, not realized business results.

## Data source and attribution

Chen, D. (2012). *Online Retail II* [Dataset]. UCI Machine Learning Repository. [DOI: 10.24432/C5CG6D](https://doi.org/10.24432/C5CG6D). Licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/).

Data were cleaned, reconciled, classified, aggregated and modeled by Vy Vuong. Original transaction records, customer-level profiles, individual predictions, private logs and local database files are not included in the public repository. See [DATA_LICENSE.md](DATA_LICENSE.md) for details. This is independent portfolio research and does not imply endorsement by UCI or the retailer.
