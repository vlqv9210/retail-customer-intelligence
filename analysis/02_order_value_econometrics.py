"""Retail Revenue & Customer Growth Intelligence | Phase 7.1.
Order-level OLS, log-level OLS, customer-clustered inference and diagnostics.
Source: Chen, D. (2012), Online Retail II, https://doi.org/10.24432/C5CG6D
Data license: CC BY 4.0, https://creativecommons.org/licenses/by/4.0/
Run from the project root after the validated SQL warehouse is populated.
All outputs are private pending publication review.
"""
from pathlib import Path
from getpass import getuser
import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.stats.diagnostic import het_breuschpagan
from statsmodels.stats.outliers_influence import variance_inflation_factor
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'private' / 'econometrics'
VISUALS = ROOT / 'data' / 'private' / 'visuals'
SQL = """
SELECT p.invoice_number, p.customer_key, p.order_date,
       c.country_name, p.units_purchased, p.distinct_products,
       p.gross_order_value_gbp
FROM retail.vw_purchase_orders p
JOIN retail.dim_country c ON p.country_key = c.country_key
WHERE p.order_date >= DATE '2009-12-01'
  AND p.order_date < DATE '2011-12-01'
ORDER BY p.order_date, p.invoice_number;
"""
FEATURES = ['log_units', 'log_distinct_products', 'log1p_prior_orders',
            'uk', 'q4', 'weekend', 'second_year', 'uk_q4']


def fetch_orders():
    import psycopg
    with psycopg.connect(dbname='retail_intelligence', user=getuser(),
                         host='/tmp', port=5432) as conn:
        with conn.cursor() as cur:
            cur.execute(SQL)
            return pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])


def prepare(orders):
    orders = orders.copy()
    orders['order_date'] = pd.to_datetime(orders['order_date'])
    for c in ['gross_order_value_gbp', 'units_purchased', 'distinct_products']:
        orders[c] = pd.to_numeric(orders[c], errors='raise').astype(float)
        assert np.isfinite(orders[c]).all() and orders[c].gt(0).all(), c
    assert orders['invoice_number'].is_unique
    assert orders[['order_date', 'country_name']].notna().all().all()
    orders['identified'] = orders['customer_key'].notna()
    coverage = orders.groupby('identified').agg(
        orders=('invoice_number', 'size'),
        gross_sales_gbp=('gross_order_value_gbp', 'sum'),
        mean_order_value_gbp=('gross_order_value_gbp', 'mean'),
        median_order_value_gbp=('gross_order_value_gbp', 'median'))
    df = orders.loc[orders['identified']].copy()
    # Only orders on strictly earlier dates count as prior history.
    # Same-day orders share the same history; no future information is used.
    daily = (df.groupby(['customer_key', 'order_date']).size()
             .rename('daily_orders').reset_index()
             .sort_values(['customer_key', 'order_date']))
    daily['prior_orders'] = (daily.groupby('customer_key')['daily_orders'].cumsum()
                             - daily['daily_orders'])
    df = df.merge(daily[['customer_key', 'order_date', 'prior_orders']],
                  on=['customer_key', 'order_date'], how='left', validate='many_to_one')
    assert df['prior_orders'].notna().all() and df['prior_orders'].ge(0).all()
    df['log_units'] = np.log(df['units_purchased'])
    df['log_distinct_products'] = np.log(df['distinct_products'])
    df['log1p_prior_orders'] = np.log1p(df['prior_orders'])
    df['uk'] = df['country_name'].eq('United Kingdom').astype(int)
    df['q4'] = df['order_date'].dt.month.ge(10).astype(int)
    df['weekend'] = df['order_date'].dt.day_of_week.ge(5).astype(int)
    df['second_year'] = df['order_date'].ge(pd.Timestamp('2010-12-01')).astype(int)
    df['uk_q4'] = df['uk'] * df['q4']
    df['log_order_value'] = np.log(df['gross_order_value_gbp'])
    return df, coverage


def analyze(df, out, visuals):
    out.mkdir(parents=True, exist_ok=True)
    visuals.mkdir(parents=True, exist_ok=True)
    X = sm.add_constant(df[FEATURES].astype(float), has_constant='add')
    assert np.isfinite(X.to_numpy()).all()
    assert np.linalg.matrix_rank(X.to_numpy()) == X.shape[1], 'Rank-deficient model'
    groups = pd.factorize(df['customer_key'])[0]
    assert len(np.unique(groups)) > X.shape[1]
    rows, diagnostics, contrasts, summaries = [], [], [], []
    fig, axes = plt.subplots(2, 2, figsize=(12, 9))
    for i, (name, outcome) in enumerate([
            ('Linear', 'gross_order_value_gbp'), ('Log-level', 'log_order_value')]):
        y = df[outcome].astype(float)
        ordinary = sm.OLS(y, X).fit()
        hc3 = ordinary.get_robustcov_results(cov_type='HC3', use_t=True)
        clustered = ordinary.get_robustcov_results(cov_type='cluster', groups=groups, use_t=True)
        ci = clustered.conf_int()
        for j, term in enumerate(X.columns):
            rows.append(dict(model=name, term=term, coefficient=ordinary.params.iloc[j],
                             conventional_se=ordinary.bse.iloc[j], hc3_se=hc3.bse[j],
                             clustered_se=clustered.bse[j], clustered_t=clustered.tvalues[j],
                             clustered_p=clustered.pvalues[j], ci_lower=ci[j, 0], ci_upper=ci[j, 1]))
        # Interaction contrasts: compare both markets at each seasonal state.
        for label, terms in [
            ('Q4 vs other quarters: non-UK', ['q4']),
            ('Q4 vs other quarters: UK', ['q4', 'uk_q4']),
            ('UK vs non-UK: outside Q4', ['uk']),
            ('UK vs non-UK: Q4', ['uk', 'uk_q4'])]:
            vector = np.array([float(t in terms) for t in X.columns])
            test = clustered.t_test(vector)
            effect = float(np.asarray(test.effect).item())
            lo, hi = np.asarray(test.conf_int()).ravel()
            contrasts.append(dict(model=name, contrast=label, estimate=effect,
                                  clustered_p=float(np.asarray(test.pvalue).item()),
                                  ci_lower=lo, ci_upper=hi,
                                  geometric_mean_difference_pct=100*np.expm1(effect) if i else np.nan,
                                  pct_ci_lower=100*np.expm1(lo) if i else np.nan,
                                  pct_ci_upper=100*np.expm1(hi) if i else np.nan))
        lm, lm_p, f_stat, f_p = het_breuschpagan(ordinary.resid, X)
        diagnostics.append(dict(model=name, observations=len(df),
                                customer_clusters=len(np.unique(groups)),
                                r_squared=ordinary.rsquared, adjusted_r_squared=ordinary.rsquared_adj,
                                residual_rmse=np.sqrt(np.mean(ordinary.resid**2)),
                                bp_lm=lm, bp_lm_p=lm_p, bp_f=f_stat, bp_f_p=f_p))
        summaries.append(f'{name}: customer-clustered inference\n{clustered.summary().as_text()}')
        ax = axes[i, 0]
        ax.scatter(ordinary.fittedvalues, ordinary.resid, s=4, alpha=.15, rasterized=True)
        ax.axhline(0, linestyle='--', color='gray')
        ax.set(title=f'{name}: residuals vs fitted', xlabel='Fitted value', ylabel='Residual')
        sm.qqplot(ordinary.resid / np.sqrt(ordinary.mse_resid), line='45', ax=axes[i, 1])
        axes[i, 1].set_title(f'{name}: standardized residual Q-Q')
    coeff = pd.DataFrame(rows)
    diag = pd.DataFrame(diagnostics)
    contrast = pd.DataFrame(contrasts)
    vif = pd.DataFrame({'term': X.columns[1:], 'vif': [
        variance_inflation_factor(X.to_numpy(), i) for i in range(1, X.shape[1])]})
    coeff.to_csv(out / 'order_value_coefficients.csv', index=False)
    diag.to_csv(out / 'order_value_model_diagnostics.csv', index=False)
    contrast.to_csv(out / 'order_value_interaction_contrasts.csv', index=False)
    vif.to_csv(out / 'order_value_vif.csv', index=False)
    (out / 'order_value_model_summaries.txt').write_text('\n\n'.join(summaries), encoding='utf-8')
    fig.text(.01, .01, 'Source: Chen (2012), Online Retail II | CC BY 4.0 | Author analysis', fontsize=8)
    fig.tight_layout(rect=(0, .035, 1, 1))
    fig.savefig(visuals / '06_order_value_diagnostics.png', dpi=300, bbox_inches='tight')
    plt.close(fig)
    print('\nCOEFFICIENTS (customer-clustered inference)')
    print(coeff[['model','term','coefficient','clustered_se','clustered_p']].round(6).to_string(index=False))
    print('\nMODEL DIAGNOSTICS\n' + diag.round(6).to_string(index=False))
    print('\nINTERACTION CONTRASTS\n' + contrast.round(4).to_string(index=False))
    print('\nMULTICOLLINEARITY (VIF)\n' + vif.round(3).to_string(index=False))
    return coeff, diag, contrast


def main():
    print('Loading complete-month purchase invoices from PostgreSQL...', flush=True)
    orders = fetch_orders()
    df, coverage = prepare(orders)
    assert len(df) == 35818, f'Unexpected identified order count: {len(df)}'
    assert df['customer_key'].nunique() == 5824
    print('\nSAMPLE SELECTION (identified vs unidentified)\n' + coverage.round(2).to_string())
    print(f'Analytical sample: {len(df):,} invoices; {df.customer_key.nunique():,} customers')
    OUT.mkdir(parents=True, exist_ok=True)
    coverage.to_csv(OUT / 'order_value_sample_selection.csv')
    print('\nEstimating linear and log-level models...', flush=True)
    analyze(df, OUT, VISUALS)
    print('\nORDER VALUE ECONOMETRICS COMPLETE')
    print(f'Reports: {OUT}\nDiagnostics: {VISUALS / "06_order_value_diagnostics.png"}')
    print('No customer-level data exported. Associations are not causal effects.')


if __name__ == '__main__':
    main()
