"""Export aggregate-only Tableau review datasets from the retail warehouse.
Source: Chen, D. (2012). Online Retail II [Dataset]. UCI ML Repository.
https://doi.org/10.24432/C5CG6D | https://creativecommons.org/licenses/by/4.0/
All exported metrics are derived analysis. No customer/invoice identifiers.
Run from the project environment after SQL and predictive analysis.
"""
from pathlib import Path
from getpass import getuser
from decimal import Decimal
import csv
import psycopg

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/private/tableau_review'
RISK = ROOT / 'data/private/predictive/test_risk_quintiles.csv'

# All fields ending in _rate or _share are fractions, not percentage points.
QUERIES = {
    'executive_kpis.csv': """
        SELECT k.gross_sales_gbp, k.net_sales_gbp, k.reversal_value_gbp,
               k.purchase_orders, k.purchasing_customers, k.products_sold,
               k.purchasing_markets, k.gross_average_order_value_gbp,
               k.reversal_value_pct / 100 AS reversal_rate,
               k.identified_sales_coverage_pct / 100 AS identified_sales_share,
               p.product_pct_needed_for_80pct_sales / 100 AS product_share_for_80pct_sales,
               DATE '2009-12-01' AS period_start, DATE '2011-12-09' AS period_end
        FROM retail.vw_executive_kpis k
        CROSS JOIN retail.vw_product_concentration_summary p
    """,
    'monthly_performance.csv': """
        SELECT month_start, year_month, purchase_orders, purchasing_customers,
               gross_sales_gbp, reversal_value_gbp, net_sales_gbp,
               gross_average_order_value_gbp,
               rolling_3_month_net_sales_gbp,
               mom_growth_pct / 100 AS mom_growth_rate,
               yoy_growth_pct / 100 AS yoy_growth_rate
        FROM retail.vw_monthly_growth ORDER BY month_start
    """,
    'revenue_growth_drivers.csv': """
        SELECT month_start, year_month, growth_driver,
               ROUND(contribution_gbp, 2) AS contribution_gbp, impact_rank
        FROM retail.vw_ranked_growth_drivers ORDER BY month_start, impact_rank
    """,
    'market_mix.csv': """
        WITH g AS (
            SELECT CASE WHEN country_name = 'United Kingdom' THEN 'United Kingdom'
                        ELSE 'Other markets' END AS market_group,
                   SUM(gross_sales_gbp) AS gross_sales_gbp,
                   SUM(net_sales_gbp) AS net_sales_gbp
            FROM retail.vw_market_performance GROUP BY 1
        )
        SELECT *, net_sales_gbp / NULLIF(SUM(net_sales_gbp) OVER (), 0)
                  AS net_sales_share
        FROM g ORDER BY net_sales_gbp DESC
    """,
    'product_pareto.csv': """
        WITH p AS (
            SELECT product_rank, cumulative_product_pct / 100 AS cumulative_product_share,
                   cumulative_sales_pct / 100 AS cumulative_sales_share,
                   total_products, cumulative_gross_sales_gbp, total_gross_sales_gbp
            FROM retail.vw_product_concentration
        ), threshold AS (
            SELECT MIN(product_rank) AS r FROM p
            WHERE cumulative_gross_sales_gbp >= 0.8 * total_gross_sales_gbp
        )
        SELECT product_rank, cumulative_product_share, cumulative_sales_share
        FROM p CROSS JOIN threshold
        WHERE product_rank = 1 OR product_rank % 50 = 0
           OR product_rank = total_products OR product_rank = r
        UNION ALL SELECT 0, 0, 0
        ORDER BY product_rank
    """,
    'customer_kpis.csv': """
        SELECT COUNT(*) AS purchasing_customers,
               COUNT(*) FILTER (WHERE is_repeat_customer) AS repeat_customers,
               COUNT(*) FILTER (WHERE is_repeat_customer)::numeric / COUNT(*) AS repeat_customer_rate,
               COUNT(*) FILTER (WHERE customer_segment = 'At Risk') AS at_risk_customers,
               ROUND(AVG(monetary_value_gbp), 2) AS average_historical_gross_spend_gbp,
               DATE '2009-12-01' AS period_start, DATE '2011-11-30' AS period_end
        FROM retail.vw_customer_rfm
    """,
    'customer_segments.csv': """
        SELECT customer_segment, customers, customer_share_pct / 100 AS customer_share,
               gross_sales_gbp, gross_sales_share_pct / 100 AS gross_sales_share,
               average_recency_days, average_purchase_frequency,
               average_customer_value_gbp, repeat_customer_pct / 100 AS repeat_customer_rate
        FROM retail.vw_customer_segment_summary ORDER BY gross_sales_gbp DESC
    """,
    'cohort_retention.csv': """
        SELECT cohort_month, month_number,
               CASE WHEN cohort_size >= 20 AND active_customers >= 10
                          AND cohort_size - active_customers >= 10
                    THEN retention_pct / 100 ELSE NULL END AS retention_rate
        FROM retail.vw_cohort_retention
        WHERE scenario = 'Recorded Purchases' AND month_number BETWEEN 1 AND 12
        ORDER BY cohort_month, month_number
    """,
}


def read_query(conn, query):
    with conn.cursor() as cur:
        cur.execute(query)
        headers = [c.name for c in cur.description]
        return headers, cur.fetchall()


def load_risk():
    headers = ['risk_group', 'customers', 'observed_inactivity_rate', 'mean_predicted_probability']
    with RISK.open(newline='', encoding='utf-8') as f:
        raw = list(csv.DictReader(f))
    rows = []
    for r in raw:
        n, inactive = int(r['customers']), int(r['observed_inactive'])
        observed, predicted = Decimal(r['observed_inactivity_rate']), Decimal(r['mean_predicted_probability'])
        assert n >= 20 and inactive >= 10 and n-inactive >= 10
        assert abs(observed - Decimal(inactive)/n) < Decimal('0.000001')
        assert 0 <= predicted <= 1
        rows.append((int(r['risk_group']), n, observed, predicted))
    assert sorted(r[0] for r in rows) == list(range(1, 6))
    assert sum(r[1] for r in rows) == 2768
    assert sum(int(r['observed_inactive']) for r in raw) == 1088
    return headers, sorted(rows)


def main():
    data = {}
    print('Reading aggregate SQL views...')
    with psycopg.connect(dbname='retail_intelligence', user=getuser(), host='/tmp', port=5432) as conn:
        with conn.cursor() as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            cur.execute("SET LOCAL statement_timeout = '120s'")
            cur.execute("""SELECT CASE WHEN g.country_name = 'United Kingdom' THEN 'UK' ELSE 'Other' END,
                                   COUNT(DISTINCT f.customer_key)
                           FROM retail.fact_transactions f JOIN retail.dim_country g USING(country_key)
                           WHERE f.is_merchandise_purchase GROUP BY 1""")
            groups = cur.fetchall()
            assert len(groups) == 2 and all(n >= 10 for _, n in groups)
        for name, query in QUERIES.items():
            data[name] = read_query(conn, query)
            print(f'Read {name}: {len(data[name][1]):,} rows')
    data['risk_groups.csv'] = load_risk()

    expected_counts = {'executive_kpis.csv': 1, 'monthly_performance.csv': 24,
                       'revenue_growth_drivers.csv': 60, 'market_mix.csv': 2,
                       'customer_kpis.csv': 1, 'customer_segments.csv': 6,
                       'cohort_retention.csv': 210, 'risk_groups.csv': 5}
    for name, n in expected_counts.items():
        assert len(data[name][1]) == n, (name, len(data[name][1]), n)
    assert data['executive_kpis.csv'][1][0][3] == 39516
    assert abs(data['executive_kpis.csv'][1][0][1] - Decimal('18981261.52')) <= Decimal('.01')
    assert data['customer_kpis.csv'][1][0][0] == 5824
    assert sum(r[1] for r in data['customer_segments.csv'][1]) == 5824
    assert all(r[1] >= 20 for r in data['customer_segments.csv'][1])
    assert data['product_pareto.csv'][1][-1][1:] == (Decimal('1'), Decimal('1'))
    suppressed = sum(r[2] is None for r in data['cohort_retention.csv'][1])

    # Explicit field selection above; no raw customer identifiers or invoices.
    forbidden = {'customer_id', 'customer_key', 'invoice_number', 'transaction_id', 'source_row', 'product_code'}
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (headers, rows) in data.items():
        assert not forbidden.intersection(headers)
        with (OUT / name).open('w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            writer.writerows(rows)
        print(f'Saved {name}: {len(rows):,} rows')
    (OUT / 'DATA_NOTES.txt').write_text(
        'Source: Chen, D. (2012). Online Retail II [Dataset]. UCI Machine Learning Repository.\n'
        'https://doi.org/10.24432/C5CG6D\nLicense: CC BY 4.0 https://creativecommons.org/licenses/by/4.0/\n'
        'Derived analysis: reconciled overlapping records, classified merchandise transactions, aggregated metrics, modeled inactivity.\n'
        'Executive totals, market mix and product Pareto: Dec 2009 to Dec 9 2011.\n'
        'Monthly trends, growth drivers, RFM, cohorts: Dec 2009 to Nov 2011.\n'
        'Risk groups: held-out September 1 2011 snapshot; next 90 days of recorded purchase activity.\n'
        'All rate/share fields are fractions: format as percentages in Tableau.\n'
        'Cohort cells with fewer than 10 active or inactive customers are blank; unobservable periods are absent.\n'
        'Pareto curve sampled at every 50 ranks plus endpoints and 80% threshold.\n'
        'No joins across different grains; use separate Tableau data sources.\n'
        'Recorded purchase invoices are not necessarily completed orders; inactivity is not confirmed churn.\n'
        'Small-cell suppression is a precaution, not a guarantee of anonymity. Review before publishing.\n', encoding='utf-8')
    print(f'PASS: 9 aggregate CSVs; {suppressed} cohort cells suppressed.')
    print(f'Review folder: {OUT}')
    print('No publication performed.')


if __name__ == '__main__':
    main()
