"""
IBM Supply Chain Intelligence Platform
models/m5_forecaster.py

Company Instruction #3: use M5 to train and test the demand forecast
(seasonal-naive baseline first, then a better model).

Seasonal-Naive (lag-7) vs Ridge Regression with calendar events, SNAP flags and
Fourier seasonality, evaluated on an 85/15 chronological split.
"""
import os
import sys
import numpy as np
import pandas as pd
from datetime import timedelta
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline
from sklearn.metrics import mean_absolute_error, mean_squared_error

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from database.db_manager import bulk_insert, execute_write

M5_DIR = os.path.join(BASE_DIR, "Given_dataset", "cleaned_data")

CAL_PATH = os.path.join(M5_DIR, "cleaned_calendar.csv")

SALES_PATH = os.path.join(
    M5_DIR, "cleaned_sales_train_validation.csv"
)

ID_COLS = ['id', 'item_id', 'dept_id', 'cat_id', 'store_id', 'state_id']
FEATURE_COLS = [
    'day_of_week', 'month', 'is_weekend', 'has_event', 'snap',
    'sin_doy', 'cos_doy', 'sin_dow', 'cos_dow',
    'lag_7', 'lag_14', 'lag_21', 'lag_28',
    'rolling_7_mean', 'rolling_14_mean', 'rolling_28_mean', 'rolling_7_std'
]

_CAL_DF = None
_IDS_DF = None


def get_calendar():
    global _CAL_DF
    if _CAL_DF is None:
        if not os.path.exists(CAL_PATH):
            raise FileNotFoundError(f"M5 Calendar file not found at: {CAL_PATH}")
        cal = pd.read_csv(CAL_PATH)
        cal['date'] = pd.to_datetime(cal['date'])
        # Blank/NaN means no event, as does the literal 'NoEvent'
        ev = cal['event_name_1'].fillna('NoEvent').astype(str).str.strip()
        cal['has_event'] = ((ev != 'NoEvent') & (ev != '')).astype(int)
        _CAL_DF = cal
    return _CAL_DF


def _get_ids():
    """Identifier columns for every row of the sales file; the index is the row position."""
    global _IDS_DF
    if _IDS_DF is None:
        if not os.path.exists(SALES_PATH):
            raise FileNotFoundError(f"M5 sales file not found at: {SALES_PATH}")
        _IDS_DF = pd.read_csv(SALES_PATH, usecols=ID_COLS)
    return _IDS_DF


def get_available_m5_items(per_cat=5, store_id='CA_1'):
    """
    Representative items per category, spread across departments.
    (The sales file is ordered by department, so taking the first N rows would
    never reach FOODS.)
    """
    ids = _get_ids()
    ids = ids[ids['store_id'] == store_id]
    selected = []
    for cat in ['FOODS', 'HOBBIES', 'HOUSEHOLD']:
        cat_df = ids[ids['cat_id'] == cat]
        if cat_df.empty:
            continue
        step = max(1, len(cat_df) // per_cat)
        selected.extend(cat_df.iloc[::step].head(per_cat).to_dict(orient='records'))
    return selected


def load_m5_series(item_id, store_id='CA_1'):
    """Load the daily sales series for one item-store, reading only that row."""
    ids = _get_ids()
    hit = ids[(ids['item_id'] == item_id) & (ids['store_id'] == store_id)]
    if hit.empty:
        return None, None
    pos = int(hit.index[0])
    row = pd.read_csv(SALES_PATH, skiprows=range(1, pos + 1), nrows=1).iloc[0]

    cal = get_calendar()
    state = store_id.split('_')[0]
    snap_col = f'snap_{state}' if f'snap_{state}' in cal.columns else 'snap_CA'
    cal_idx = cal.set_index('d')

    meta = {c: row[c] for c in ID_COLS}
    d_cols = [c for c in row.index if str(c).startswith('d_')]
    df = pd.DataFrame({'d': d_cols, 'demand': row[d_cols].values.astype(float)})
    df['date'] = df['d'].map(cal_idx['date'])
    df['has_event'] = df['d'].map(cal_idx['has_event']).fillna(0).astype(int)
    df['snap'] = df['d'].map(cal_idx[snap_col]).fillna(0).astype(int)
    df = df.dropna(subset=['date']).sort_values('date').reset_index(drop=True)
    return df, meta


def create_m5_features(df):
    df = df.copy()
    df['day_of_year'] = df['date'].dt.dayofyear
    df['day_of_week'] = df['date'].dt.dayofweek
    df['month'] = df['date'].dt.month
    df['is_weekend'] = (df['day_of_week'] >= 5).astype(int)
    df['sin_doy'] = np.sin(2 * np.pi * df['day_of_year'] / 365)
    df['cos_doy'] = np.cos(2 * np.pi * df['day_of_year'] / 365)
    df['sin_dow'] = np.sin(2 * np.pi * df['day_of_week'] / 7)
    df['cos_dow'] = np.cos(2 * np.pi * df['day_of_week'] / 7)
    for lag in [7, 14, 21, 28]:
        df[f'lag_{lag}'] = df['demand'].shift(lag)
    # Rolling windows end at t-7 so they can be rebuilt exactly when forecasting recursively
    df['rolling_7_mean'] = df['demand'].shift(7).rolling(7).mean()
    df['rolling_14_mean'] = df['demand'].shift(7).rolling(14).mean()
    df['rolling_28_mean'] = df['demand'].shift(7).rolling(28).mean()
    df['rolling_7_std'] = df['demand'].shift(7).rolling(7).std().fillna(0)
    return df


def train_and_evaluate_m5(item_id, store_id='CA_1', horizon=28):
    df, meta = load_m5_series(item_id, store_id)
    if df is None or len(df) < 100:
        return None

    df_feat = create_m5_features(df).dropna().reset_index(drop=True)
    split_idx = int(len(df_feat) * 0.85)
    train = df_feat.iloc[:split_idx]
    test = df_feat.iloc[split_idx:].copy()

    X_train, y_train = train[FEATURE_COLS], train['demand']
    X_test, y_test = test[FEATURE_COLS], test['demand']

    # Baseline: seasonal-naive, y_hat_t = y_{t-7}
    y_naive = test['lag_7'].values
    baseline_mae = float(mean_absolute_error(y_test, y_naive))
    baseline_rmse = float(np.sqrt(mean_squared_error(y_test, y_naive)))

    pipeline = Pipeline([('scaler', StandardScaler()), ('regressor', Ridge(alpha=10.0))])
    pipeline.fit(X_train, y_train)
    preds = np.clip(pipeline.predict(X_test), 0, None)

    model_mae = float(mean_absolute_error(y_test, preds))
    model_rmse = float(np.sqrt(mean_squared_error(y_test, preds)))
    improvement_pct = round(float((baseline_rmse - model_rmse) / max(baseline_rmse, 1e-6) * 100), 1)

    test['predicted_demand'] = np.round(preds, 2)
    test['baseline_demand'] = np.round(y_naive, 2)
    resid_std = float(np.std(y_test.values - preds))
    test['lower_bound'] = np.maximum(0, np.round(preds - 1.96 * resid_std, 2))
    test['upper_bound'] = np.round(preds + 1.96 * resid_std, 2)

    # Recursive future projection
    last_date = test['date'].max()
    future_dates = pd.date_range(last_date + timedelta(days=1), periods=horizon, freq='D')
    cal = get_calendar()
    state = store_id.split('_')[0]
    snap_col = f'snap_{state}' if f'snap_{state}' in cal.columns else 'snap_CA'
    fcal = cal[cal['date'].isin(future_dates)]
    event_map = dict(zip(fcal['date'], fcal['has_event']))
    snap_map = dict(zip(fcal['date'], fcal[snap_col]))

    hist = list(df['demand'].values.astype(float))
    future_rows = []
    for dt in future_dates:
        dow, doy = dt.dayofweek, dt.dayofyear
        # Windows mirror create_m5_features: rolling stats cover t-7 and earlier
        w7, w14, w28 = hist[-13:-6], hist[-20:-6], hist[-34:-6]
        row = {
            'date': dt,
            'day_of_week': dow,
            'month': dt.month,
            'is_weekend': int(dow >= 5),
            'has_event': event_map.get(dt, 0),
            'snap': snap_map.get(dt, 0),
            'sin_doy': np.sin(2 * np.pi * doy / 365),
            'cos_doy': np.cos(2 * np.pi * doy / 365),
            'sin_dow': np.sin(2 * np.pi * dow / 7),
            'cos_dow': np.cos(2 * np.pi * dow / 7),
            'lag_7': hist[-7], 'lag_14': hist[-14], 'lag_21': hist[-21], 'lag_28': hist[-28],
            'rolling_7_mean': float(np.mean(w7)),
            'rolling_14_mean': float(np.mean(w14)),
            'rolling_28_mean': float(np.mean(w28)),
            'rolling_7_std': float(np.std(w7, ddof=1)),
        }
        x_row = pd.DataFrame([row])[FEATURE_COLS].astype(float)
        pred_val = float(np.clip(pipeline.predict(x_row)[0], 0, None))
        hist.append(pred_val)
        row['predicted_demand'] = round(pred_val, 2)
        row['baseline_demand'] = round(float(row['lag_7']), 2)
        row['lower_bound'] = round(max(0, pred_val - 1.96 * resid_std), 2)
        row['upper_bound'] = round(pred_val + 1.96 * resid_std, 2)
        future_rows.append(row)

    future_df = pd.DataFrame(future_rows)
    metrics = {
        'baseline_mae': round(baseline_mae, 3),
        'baseline_rmse': round(baseline_rmse, 3),
        'model_mae': round(model_mae, 3),
        'model_rmse': round(model_rmse, 3),
        'improvement_pct': improvement_pct,
        'test_days': len(test),
        'horizon_days': horizon
    }
    return {
        'meta': meta,
        'test_df': test[['date', 'demand', 'predicted_demand', 'baseline_demand', 'lower_bound', 'upper_bound']],
        'future_df': future_df[['date', 'predicted_demand', 'baseline_demand', 'lower_bound', 'upper_bound']],
        'metrics': metrics
    }


def precompute_m5_benchmarks(per_cat=5):
    """Precompute and store benchmark M5 forecasts into table m5_forecasts."""
    print("=" * 60)
    print("  M5 WALMART FORECAST BENCHMARK GENERATION (Instruction #3)")
    print("=" * 60)
    items = get_available_m5_items(per_cat=per_cat)
    print(f"Selected {len(items)} representative M5 items across FOODS, HOBBIES, and HOUSEHOLD.")

    all_records = []
    for i, it in enumerate(items):
        print(f"[{i+1}/{len(items)}] Training M5 forecast for {it['item_id']} at {it['store_id']} ({it['cat_id']})...")
        res = train_and_evaluate_m5(it['item_id'], it['store_id'], horizon=28)
        if res is None:
            continue
        print(f"      baseline RMSE {res['metrics']['baseline_rmse']} | ridge RMSE {res['metrics']['model_rmse']} "
              f"({res['metrics']['improvement_pct']:+.1f}%)")
        meta = res['meta']
        base = {k: meta[k] for k in ('item_id', 'cat_id', 'dept_id', 'store_id', 'state_id')}
        for _, row in res['test_df'].tail(60).iterrows():
            all_records.append({**base,
                'forecast_date': row['date'].strftime('%Y-%m-%d'),
                'actual_demand': row['demand'],
                'predicted_demand': row['predicted_demand'],
                'baseline_demand': row['baseline_demand'],
                'lower_bound': row['lower_bound'],
                'upper_bound': row['upper_bound'],
                'model_type': 'ridge_regression'})
        for _, row in res['future_df'].iterrows():
            all_records.append({**base,
                'forecast_date': row['date'].strftime('%Y-%m-%d'),
                'actual_demand': None,
                'predicted_demand': row['predicted_demand'],
                'baseline_demand': row['baseline_demand'],
                'lower_bound': row['lower_bound'],
                'upper_bound': row['upper_bound'],
                'model_type': 'ridge_regression'})

    if all_records:
        execute_write("DELETE FROM m5_forecasts", ())
        df_save = pd.DataFrame(all_records)
        bulk_insert(df_save, 'm5_forecasts', if_exists='append')
        print(f"Saved {len(df_save):,} M5 benchmark forecast records to table m5_forecasts.")
    else:
        print("No M5 records produced; existing m5_forecasts left untouched.")
    print("M5 Benchmark generation complete.")


if __name__ == "__main__":
    precompute_m5_benchmarks(per_cat=5)
