"""Retail Revenue & Customer Growth Intelligence | Phase 8
Predict 90-day purchase inactivity using historical customer snapshots.
Source: Chen, D. (2012), Online Retail II, https://doi.org/10.24432/C5CG6D
Data license: CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).
Only aggregate evaluation outputs are exported. No customer IDs or scores.
"""
from pathlib import Path
from getpass import getuser
import math
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import (average_precision_score, roc_auc_score,
                             brier_score_loss, precision_recall_curve)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/private/predictive'
VIS = ROOT / 'data/private/visuals'
TRAIN = ['2010-06-01', '2010-09-01', '2010-12-01', '2011-03-01']
VALID = '2011-06-01'
TEST = '2011-09-01'
START = pd.Timestamp('2009-12-01')
END = pd.Timestamp('2011-12-01')  # exclusive; final partial month excluded
LOOKBACK = 180
HORIZON = 90
FEATURES = ['recency_days', 'orders_30d', 'orders_90d', 'orders_180d',
            'gross_sales_90d', 'gross_sales_180d', 'average_order_value_180d',
            'active_purchase_days_180d', 'uk_order_share_180d']
TARGET = 'no_purchase_next_90d'


def load_orders():
    import psycopg
    with psycopg.connect(dbname='retail_intelligence', user=getuser(),
                         host='/tmp', port=5432) as conn:
        with conn.cursor() as cur:
            cur.execute('''
                SELECT e.invoice_number, e.customer_key, e.order_date,
                       e.gross_order_value_gbp, c.country_name
                FROM retail.vw_customer_purchase_events AS e
                JOIN retail.dim_country AS c USING (country_key)
                ORDER BY e.order_date, e.invoice_number
            ''')
            return pd.DataFrame(cur.fetchall(), columns=[x.name for x in cur.description])


def prepare_orders(orders):
    orders = orders.copy()
    orders['order_date'] = pd.to_datetime(orders['order_date'])
    orders['gross_order_value_gbp'] = pd.to_numeric(orders['gross_order_value_gbp'])
    assert orders[['invoice_number', 'customer_key', 'order_date',
                   'gross_order_value_gbp', 'country_name']].notna().all().all()
    assert orders['invoice_number'].is_unique
    assert orders['gross_order_value_gbp'].gt(0).all()
    assert orders['order_date'].ge(START).all() and orders['order_date'].lt(END).all()
    orders['is_uk'] = orders['country_name'].eq('United Kingdom').astype(int)
    return orders


def build_snapshot(orders, cutoff):
    cutoff = pd.Timestamp(cutoff)
    history_start = cutoff - pd.Timedelta(days=LOOKBACK)
    label_end = cutoff + pd.Timedelta(days=HORIZON)
    assert history_start >= START and label_end <= END
    # All features strictly precede the cutoff; outcome window starts at cutoff.
    hist = orders.loc[orders['order_date'].ge(history_start) &
                      orders['order_date'].lt(cutoff)].copy()
    assert not hist.empty
    hist['age_days'] = (cutoff - hist['order_date']).dt.days
    hist['in_30d'] = hist['age_days'].le(30).astype(int)
    hist['in_90d'] = hist['age_days'].le(90).astype(int)
    hist['sales_90d'] = hist['gross_order_value_gbp'].where(hist['in_90d'].eq(1), 0)
    frame = hist.groupby('customer_key', sort=True).agg(
        recency_days=('age_days', 'min'), orders_30d=('in_30d', 'sum'),
        orders_90d=('in_90d', 'sum'), orders_180d=('invoice_number', 'size'),
        gross_sales_90d=('sales_90d', 'sum'),
        gross_sales_180d=('gross_order_value_gbp', 'sum'),
        average_order_value_180d=('gross_order_value_gbp', 'mean'),
        active_purchase_days_180d=('order_date', 'nunique'),
        uk_order_share_180d=('is_uk', 'mean')).reset_index()
    future = orders.loc[orders['order_date'].ge(cutoff) & orders['order_date'].lt(label_end)]
    frame[TARGET] = (~frame['customer_key'].isin(future['customer_key'])).astype(int)
    frame['snapshot_date'] = cutoff
    assert frame['customer_key'].is_unique
    assert frame['recency_days'].between(1, LOOKBACK).all()
    assert (frame['orders_30d'] <= frame['orders_90d']).all()
    assert (frame['orders_90d'] <= frame['orders_180d']).all()
    assert np.isfinite(frame[FEATURES].to_numpy(dtype=float)).all()
    return frame


def model_features(frame):
    # Monotone log transforms mitigate skew; no fitted parameters or future data.
    x = frame[FEATURES].astype(float).copy()
    for col in FEATURES:
        if col != 'uk_order_share_180d':
            x[col] = np.log1p(x[col])
    return x


def make_models():
    return {
        'Logistic regression': make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, random_state=42)),
        'Random forest': RandomForestClassifier(n_estimators=200, max_depth=8,
                                                min_samples_leaf=20, random_state=42, n_jobs=-1)
    }


def risk_order(frame, scores):
    # Stable ties, using private customer keys only to order tied scores.
    return np.lexsort((frame['customer_key'].to_numpy(), -np.asarray(scores)))


def evaluate(frame, scores, name, split, probability=True):
    y = frame[TARGET].to_numpy()
    scores = np.asarray(scores)
    if len(np.unique(y)) != 2:
        raise ValueError(f'{split} requires both outcome classes')
    k = math.ceil(0.20 * len(y))
    top = risk_order(frame, scores)[:k]
    base = y.mean()
    precision = y[top].mean()
    return {'split': split, 'model': name, 'customers': len(y),
            'inactive_customers': int(y.sum()), 'inactivity_rate': base,
            'roc_auc': roc_auc_score(y, scores),
            'average_precision': average_precision_score(y, scores),
            'brier_score': brier_score_loss(y, scores) if probability else np.nan,
            'top20_customers': k, 'top20_inactive_customers': int(y[top].sum()),
            'top20_precision': precision, 'top20_lift': precision/base,
            'top20_recall': y[top].sum()/y.sum()}


def run_analysis(orders, output, visuals):
    output.mkdir(parents=True, exist_ok=True)
    visuals.mkdir(parents=True, exist_ok=True)
    orders = prepare_orders(orders)
    dates = TRAIN + [VALID, TEST]
    for a, b in zip(dates, dates[1:]):
        assert pd.Timestamp(a) + pd.Timedelta(days=HORIZON) <= pd.Timestamp(b)
    snapshots = {d: build_snapshot(orders, d) for d in dates}
    summary = pd.DataFrame([
        {'snapshot_date': d, 'split': 'train' if d in TRAIN else ('validation' if d == VALID else 'test'),
         'eligible_customers': len(s), 'inactive_customers': int(s[TARGET].sum()),
         'inactivity_rate': s[TARGET].mean(),
         'feature_start': (pd.Timestamp(d)-pd.Timedelta(days=LOOKBACK)).date(),
         'label_end_exclusive': (pd.Timestamp(d)+pd.Timedelta(days=HORIZON)).date()}
        for d, s in snapshots.items()])
    train = pd.concat([snapshots[d] for d in TRAIN], ignore_index=True)
    valid, test = snapshots[VALID], snapshots[TEST]
    assert train[TARGET].nunique() == 2
    models = make_models()
    results = [evaluate(valid, valid['recency_days'], 'Recency-only baseline', 'validation', False)]
    print('Training models on historical snapshots...')
    for name, model in models.items():
        model.fit(model_features(train), train[TARGET])
        scores = model.predict_proba(model_features(valid))[:, 1]
        results.append(evaluate(valid, scores, name, 'validation'))
    # Choose among the two ML models before inspecting test performance.
    selected = max(results[1:], key=lambda r: r['average_precision'])['model']
    print(f'Selected on validation average precision: {selected}')
    final_train = pd.concat([train, valid], ignore_index=True)
    model = make_models()[selected]
    model.fit(model_features(final_train), final_train[TARGET])
    test_scores = model.predict_proba(model_features(test))[:, 1]
    results.append(evaluate(test, test['recency_days'], 'Recency-only baseline', 'test', False))
    results.append(evaluate(test, test_scores, selected, 'test'))
    metrics = pd.DataFrame(results)
    # Test risk groups are rankings, not probability-calibrated categories.
    ordered = risk_order(test, test_scores)
    buckets = np.array_split(ordered, 5)
    quintiles = pd.DataFrame([
        {'risk_group': i+1, 'customers': len(b),
         'observed_inactive': int(test.iloc[b][TARGET].sum()),
         'observed_inactivity_rate': test.iloc[b][TARGET].mean(),
         'mean_predicted_probability': test_scores[b].mean()}
        for i, b in enumerate(buckets) if len(b)])
    assert quintiles['customers'].sum() == len(test)
    assert quintiles['observed_inactive'].sum() == test[TARGET].sum()
    if selected == 'Logistic regression':
        importance = pd.DataFrame({'feature': FEATURES, 'standardized_log_odds_coefficient': model[-1].coef_[0]})
    else:
        importance = pd.DataFrame({'feature': FEATURES, 'impurity_importance': model.feature_importances_})
    summary.to_csv(output / 'snapshot_summary.csv', index=False)
    metrics.to_csv(output / 'model_evaluation.csv', index=False)
    quintiles.to_csv(output / 'test_risk_quintiles.csv', index=False)
    importance.to_csv(output / 'selected_model_features.csv', index=False)
    (output / 'methodology.txt').write_text(
        f'Selected model: {selected}\nTarget: no recorded purchase in the next 90 days.\n'
        'Eligibility: at least one observed purchase in prior 180 days.\n'
        'Training snapshots can contain repeated customers; time-based validation tests later behavior, not generalization to entirely new customers.\n'
        'Selected by validation average precision; refitted on train and validation. Test not used for selection.\n'
        'Top 20% is a hypothetical targeting capacity, not an optimized treatment threshold.\n'
        'Recency baseline is a ranking score, not a probability; its Brier score is undefined.\n'
        'Recorded purchases include possible reversals; inactivity is not proven churn.\n'
        'Feature importance is descriptive, not causal; forest impurity importance may favor continuous features.\n'
        'Source: Chen, D. (2012), Online Retail II, https://doi.org/10.24432/C5CG6D | CC BY 4.0 | derived analysis.\n', encoding='utf-8')
    print('\nSNAPSHOT POPULATIONS\n', summary.to_string(index=False))
    print('\nMODEL EVALUATION\n', metrics.round(4).to_string(index=False))
    print('\nHELD-OUT RISK GROUPS\n', quintiles.round(4).to_string(index=False))
    fig, ax = plt.subplots(figsize=(9, 5.5))
    for name, score in [(selected, test_scores), ('Recency-only baseline', test['recency_days'])]:
        precision, recall, _ = precision_recall_curve(test[TARGET], score)
        ax.step(recall, precision, where='post', label=name)
    ax.axhline(test[TARGET].mean(), linestyle='--', label='Random ranking baseline')
    ax.set(xlim=(0,1), ylim=(0,1.02), xlabel='Recall', ylabel='Precision',
           title='90-Day Purchase Inactivity: Held-Out Evaluation')
    ax.legend(loc='best')
    fig.text(.01,.015,'Source: Chen (2012), Online Retail II | CC BY 4.0 | Derived analysis', fontsize=8)
    fig.tight_layout(rect=(0,.04,1,1))
    fig.savefig(visuals / '07_repeat_purchase_prediction.png', dpi=300)
    plt.close(fig)
    print('\nCUSTOMER PREDICTION COMPLETE — aggregate outputs only.')
    return metrics


if __name__ == '__main__':
    orders = load_orders()
    assert len(orders) == 35818, 'Unexpected purchase invoice count'
    assert orders['customer_key'].nunique() == 5824, 'Unexpected customer population'
    run_analysis(orders, OUT, VIS)
