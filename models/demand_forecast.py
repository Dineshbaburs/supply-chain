import pandas as pd
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline
from sklearn.metrics import mean_absolute_error, mean_squared_error
from datetime import datetime, timedelta
import os
import sys
import warnings
warnings.filterwarnings('ignore')

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database.db_manager import execute_query, bulk_insert, execute_write

FEATURE_COLS = ['day_of_year', 'day_of_week', 'month', 'quarter', 'week_of_year',
                'is_weekend', 'sin_doy', 'cos_doy', 'sin_dow', 'cos_dow', 't',
                'lag_7', 'lag_14', 'lag_21', 'lag_28',
                'rolling_7_mean', 'rolling_14_mean', 'rolling_28_mean', 'rolling_7_std']


def create_features(df, date_col='date', t0=None):
    df = df.copy()
    df[date_col] = pd.to_datetime(df[date_col])
    df['day_of_year'] = df[date_col].dt.dayofyear
    df['day_of_week'] = df[date_col].dt.dayofweek
    df['month'] = df[date_col].dt.month
    df['quarter'] = df[date_col].dt.quarter
    df['week_of_year'] = df[date_col].dt.isocalendar().week.astype(int)
    df['is_weekend'] = (df['day_of_week'] >= 5).astype(int)
    df['sin_doy'] = np.sin(2 * np.pi * df['day_of_year'] / 365)
    df['cos_doy'] = np.cos(2 * np.pi * df['day_of_year'] / 365)
    df['sin_dow'] = np.sin(2 * np.pi * df['day_of_week'] / 7)
    df['cos_dow'] = np.cos(2 * np.pi * df['day_of_week'] / 7)
    origin = pd.to_datetime(t0) if t0 is not None else df[date_col].min()
    df['t'] = (df[date_col] - origin).dt.days
    return df


def add_lag_features(df, target_col='demand', lags=(7, 14, 21, 28)):
    df = df.sort_values('date').copy()
    for lag in lags:
        df[f'lag_{lag}'] = df[target_col].shift(lag)
    df['rolling_7_mean'] = df[target_col].shift(1).rolling(7).mean()
    df['rolling_14_mean'] = df[target_col].shift(1).rolling(14).mean()
    df['rolling_28_mean'] = df[target_col].shift(1).rolling(28).mean()
    df['rolling_7_std'] = df[target_col].shift(1).rolling(7).std()
    return df


def _series_from_frame(df, end):
    """Continuous daily series (missing day = 0 demand) from a [date, demand] frame, ending at `end`."""
    df = df.copy()
    df['date'] = pd.to_datetime(df['date'])
    full = pd.date_range(df['date'].min(), max(df['date'].max(), pd.to_datetime(end)), freq='D')
    s = df.groupby('date')['demand'].sum().astype(float).reindex(full, fill_value=0.0)
    return s.rename_axis('date').reset_index()


def load_daily_series(product_id, warehouse_id):
    """
    demand_history only has rows for days with orders. Lags/rolling windows must be
    calendar-based, so reindex to a continuous daily series (missing day = 0 demand),
    ending at the latest date in the whole table (not today, the data is historical).
    """
    df = execute_query(
        "SELECT date, SUM(demand) AS demand FROM demand_history "
        "WHERE product_id = ? AND warehouse_id = ? GROUP BY date ORDER BY date",
        params=(str(product_id), str(warehouse_id)))
    if df.empty:
        return None
    end = execute_query("SELECT MAX(date) AS mx FROM demand_history")['mx'].iloc[0]
    df['date'] = pd.to_datetime(df['date'])
    full = pd.date_range(df['date'].min(), max(df['date'].max(), pd.to_datetime(end)), freq='D')
    s = df.set_index('date')['demand'].astype(float).reindex(full, fill_value=0.0)
    return s.rename_axis('date').reset_index()


def train_forecast_model(product_id, warehouse_id, horizon=30, series=None):
    if series is None:
        series = load_daily_series(product_id, warehouse_id)
    if series is None or len(series) < 60 or (series['demand'] > 0).sum() < 10:
        return None, None, None
    t0 = series['date'].min()
    df = create_features(series, t0=t0)
    df = add_lag_features(df)
    df = df.dropna().reset_index(drop=True)
    if len(df) < 40:
        return None, None, None
    X = df[FEATURE_COLS]
    y = df['demand']
    split = int(len(df) * 0.85)
    X_train, X_test = X.iloc[:split], X.iloc[split:]
    y_train, y_test = y.iloc[:split], y.iloc[split:]
    model = Pipeline([('scaler', StandardScaler()), ('regressor', Ridge(alpha=1.0))])
    model.fit(X_train, y_train)
    preds = np.maximum(model.predict(X_test), 0)
    mae = mean_absolute_error(y_test, preds)
    rmse = np.sqrt(mean_squared_error(y_test, preds))

    # Seasonal-naive baseline: y_hat_t = y_{t-7}
    y_naive = X_test['lag_7'].values
    baseline_mae = float(mean_absolute_error(y_test, y_naive))
    baseline_rmse = float(np.sqrt(mean_squared_error(y_test, y_naive)))
    improvement_pct = round(float((baseline_rmse - rmse) / max(baseline_rmse, 1e-6) * 100), 1)

    return model, df, {
        'mae': round(float(mae), 2),
        'rmse': round(float(rmse), 2),
        'baseline_mae': round(baseline_mae, 2),
        'baseline_rmse': round(baseline_rmse, 2),
        'improvement_pct': improvement_pct,
        'resid_std': float(np.std(y_test.values - preds)),
        't0': t0,
        'feature_cols': FEATURE_COLS,
    }


def _forecast_from_model(model, df, metrics, product_id, warehouse_id, horizon):
    last_date = pd.to_datetime(df['date'].max())
    future_dates = pd.date_range(last_date + timedelta(days=1), periods=horizon, freq='D')
    fut = create_features(pd.DataFrame({'date': future_dates}), t0=metrics['t0'])
    static = fut[[c for c in FEATURE_COLS if not (c.startswith('lag_') or c.startswith('rolling_'))]]
    col_idx = {c: i for i, c in enumerate(FEATURE_COLS)}
    X = np.zeros((horizon, len(FEATURE_COLS)))
    for c in static.columns:
        X[:, col_idx[c]] = static[c].values.astype(float)
    hist = list(df['demand'].astype(float).values)
    std = max(metrics['resid_std'], 1e-6)
    preds = np.zeros(horizon)
    for i in range(horizon):
        for lag in (7, 14, 21, 28):
            X[i, col_idx[f'lag_{lag}']] = hist[-lag]
        X[i, col_idx['rolling_7_mean']] = np.mean(hist[-7:])
        X[i, col_idx['rolling_14_mean']] = np.mean(hist[-14:])
        X[i, col_idx['rolling_28_mean']] = np.mean(hist[-28:])
        X[i, col_idx['rolling_7_std']] = np.std(hist[-7:], ddof=1)
        p = max(float(model.predict(pd.DataFrame(X[i:i + 1], columns=FEATURE_COLS))[0]), 0.0)
        preds[i] = p
        hist.append(p)
    now = datetime.now().isoformat()
    return pd.DataFrame({
        'product_id': product_id, 'warehouse_id': warehouse_id,
        'forecast_date': [d.date().isoformat() for d in future_dates],
        'predicted_demand': np.round(preds, 2),
        'lower_bound': np.round(np.maximum(0.0, preds - 1.96 * std), 2),
        'upper_bound': np.round(preds + 1.96 * std, 2),
        'created_at': now,
    })


def forecast_product_warehouse(product_id, warehouse_id, horizon=30, series=None):
    model, df, metrics = train_forecast_model(product_id, warehouse_id, horizon, series=series)
    if model is None:
        return None
    return _forecast_from_model(model, df, metrics, product_id, warehouse_id, horizon)


def forecast_with_metrics(product_id, warehouse_id, horizon=30):
    """Return (forecast DataFrame, metrics dict) - Baseline vs Ridge. Trains once."""
    model, df, metrics = train_forecast_model(product_id, warehouse_id, horizon)
    if model is None:
        return None, None
    return _forecast_from_model(model, df, metrics, product_id, warehouse_id, horizon), metrics


def run_all_forecasts(horizon=30, limit=None):
    """Forecast every product x warehouse that has demand history (limit = top-N products by volume)."""
    print('Running demand forecasts...')
    allh = execute_query("SELECT product_id, warehouse_id, date, demand FROM demand_history")
    if allh.empty:
        print('  -> demand_history is empty')
        return pd.DataFrame()
    allh['product_id'] = allh['product_id'].astype(str)
    allh['warehouse_id'] = allh['warehouse_id'].astype(str)
    end = pd.to_datetime(allh['date']).max()
    vol = allh.groupby('product_id')['demand'].sum().sort_values(ascending=False)
    keep = set(vol.index[:limit]) if limit else set(vol.index)
    allh = allh[allh['product_id'].isin(keep)]
    groups = list(allh.groupby(['product_id', 'warehouse_id']))
    out, total = [], len(groups)
    for n, ((pid, wid), g) in enumerate(groups, 1):
        if n % 100 == 0:
            print(f'  Forecasting {n}/{total}...')
        res = forecast_product_warehouse(pid, wid, horizon, series=_series_from_frame(g[['date', 'demand']], end))
        if res is not None:
            out.append(res)
    if out:
        all_df = pd.concat(out, ignore_index=True)
        execute_write("DELETE FROM forecasts", ())
        bulk_insert(all_df, 'forecasts', if_exists='append')
        print(f'  -> {len(all_df):,} forecast records saved for {len(out):,} of {total:,} locations')
        return all_df
    print('  -> no product/warehouse pair had enough demand history')
    return pd.DataFrame()


def get_demand_forecast(product_id, warehouse_id):
    q = """
        SELECT forecast_date, predicted_demand, lower_bound, upper_bound
        FROM forecasts
        WHERE product_id = ? AND warehouse_id = ?
        ORDER BY forecast_date
    """
    return execute_query(q, params=(product_id, warehouse_id))


if __name__ == '__main__':
    run_all_forecasts(horizon=30, limit=5)
