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
from database.db_manager import execute_query, bulk_insert, execute_write, get_effective_demand_end

FEATURE_COLS = ['day_of_year', 'day_of_week', 'month', 'quarter', 'week_of_year',
                'is_weekend', 'sin_doy', 'cos_doy', 'sin_dow', 'cos_dow', 't',
                'lag_7', 'lag_14', 'lag_21', 'lag_28',
                'rolling_7_mean', 'rolling_14_mean', 'rolling_28_mean', 'rolling_7_std']


def create_features(df, date_col='date', t0=None):
    dt = pd.to_datetime(df[date_col])
    doy = dt.dt.dayofyear.to_numpy()
    dow = dt.dt.dayofweek.to_numpy()
    origin = pd.to_datetime(t0) if t0 is not None else dt.min()
    feats = {
        date_col: dt,
        'day_of_year': doy,
        'day_of_week': dow,
        'month': dt.dt.month.to_numpy(),
        'quarter': dt.dt.quarter.to_numpy(),
        'week_of_year': dt.dt.isocalendar().week.to_numpy(dtype=int),
        'is_weekend': (dow >= 5).astype(int),
        'sin_doy': np.sin(2 * np.pi * doy / 365),
        'cos_doy': np.cos(2 * np.pi * doy / 365),
        'sin_dow': np.sin(2 * np.pi * dow / 7),
        'cos_dow': np.cos(2 * np.pi * dow / 7),
        't': (dt - origin).dt.days.to_numpy(),
    }
    other = {c: df[c].to_numpy() for c in df.columns if c != date_col}
    return pd.DataFrame({**other, **feats}, index=df.index)


def add_lag_features(df, target_col='demand', lags=(7, 14, 21, 28)):
    df = df.sort_values('date').reset_index(drop=True)
    target = df[target_col]
    shifted1 = target.shift(1)
    lag_cols = {f'lag_{lag}': target.shift(lag).to_numpy() for lag in lags}
    lag_cols['rolling_7_mean'] = shifted1.rolling(7).mean().to_numpy()
    lag_cols['rolling_14_mean'] = shifted1.rolling(14).mean().to_numpy()
    lag_cols['rolling_28_mean'] = shifted1.rolling(28).mean().to_numpy()
    lag_cols['rolling_7_std'] = shifted1.rolling(7).std().to_numpy()
    return pd.concat([df, pd.DataFrame(lag_cols, index=df.index)], axis=1)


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
    ending at the active horizon date (bounded against stray future outlier rows).
    """
    df = execute_query(
        "SELECT date, SUM(demand) AS demand FROM demand_history "
        "WHERE product_id = ? AND warehouse_id = ? GROUP BY date ORDER BY date",
        params=(str(product_id), str(warehouse_id)))
    if df.empty:
        return None
    end = get_effective_demand_end()
    df['date'] = pd.to_datetime(df['date'])
    if end is not None:
        df = df[df['date'] <= end]
        if df.empty:
            return None
        horizon_end = max(df['date'].max(), end)
    else:
        horizon_end = df['date'].max()
    full = pd.date_range(df['date'].min(), horizon_end, freq='D')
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
    lag7_idx = FEATURE_COLS.index('lag_7')
    X = df[FEATURE_COLS].values
    y = df['demand'].values
    split = int(len(df) * 0.85)
    X_train, X_test = X[:split], X[split:]
    y_train, y_test = y[:split], y[split:]
    model = Pipeline([('scaler', StandardScaler()), ('regressor', Ridge(alpha=1.0))])
    model.fit(X_train, y_train)
    preds = np.maximum(model.predict(X_test), 0)
    mae = mean_absolute_error(y_test, preds)
    rmse = np.sqrt(mean_squared_error(y_test, preds))

    # Seasonal-naive baseline: y_hat_t = y_{t-7}
    y_naive = X_test[:, lag7_idx]
    baseline_mae = float(mean_absolute_error(y_test, y_naive))
    baseline_rmse = float(np.sqrt(mean_squared_error(y_test, y_naive)))
    improvement_pct = (
        round(float((baseline_rmse - rmse) / baseline_rmse * 100), 1)
        if baseline_rmse > 1e-6 else 0.0
    )

    return model, df, {
        'mae': round(float(mae), 2),
        'rmse': round(float(rmse), 2),
        'baseline_mae': round(baseline_mae, 2),
        'baseline_rmse': round(baseline_rmse, 2),
        'improvement_pct': improvement_pct,
        'resid_std': float(np.std(y_test - preds)),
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

    # Pre-extract linear weights once to avoid 70x sklearn Pipeline validation overhead per SKU
    if hasattr(model, 'named_steps') and 'scaler' in model.named_steps and 'regressor' in model.named_steps:
        scaler = model.named_steps['scaler']
        reg = model.named_steps['regressor']
        scale = np.where(scaler.scale_ == 0, 1.0, scaler.scale_)
        w = reg.coef_ / scale
        b = float(reg.intercept_ - np.dot(scaler.mean_, w))
        use_fast_dot = True
    else:
        use_fast_dot = False

    base_hist = df['demand'].astype(float).values
    n_base = len(base_hist)
    buf = np.empty(n_base + horizon, dtype=float)
    buf[:n_base] = base_hist

    i_l7, i_l14, i_l21, i_l28 = col_idx['lag_7'], col_idx['lag_14'], col_idx['lag_21'], col_idx['lag_28']
    i_r7m, i_r14m, i_r28m, i_r7s = (
        col_idx['rolling_7_mean'], col_idx['rolling_14_mean'],
        col_idx['rolling_28_mean'], col_idx['rolling_7_std']
    )

    std = max(metrics['resid_std'], 1e-6)
    preds = np.zeros(horizon)
    for i in range(horizon):
        pos = n_base + i
        X[i, i_l7] = buf[pos - 7]
        X[i, i_l14] = buf[pos - 14]
        X[i, i_l21] = buf[pos - 21]
        X[i, i_l28] = buf[pos - 28]
        w7 = buf[pos - 7:pos]
        X[i, i_r7m] = w7.mean()
        X[i, i_r14m] = buf[pos - 14:pos].mean()
        X[i, i_r28m] = buf[pos - 28:pos].mean()
        X[i, i_r7s] = w7.std(ddof=1)
        raw = float(np.dot(X[i], w) + b) if use_fast_dot else float(model.predict(X[i:i + 1])[0])
        p = raw if raw > 0.0 else 0.0
        preds[i] = p
        buf[pos] = p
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
    allh['date'] = pd.to_datetime(allh['date'])
    end = get_effective_demand_end()
    if end is not None:
        allh = allh[allh['date'] <= end]
    else:
        end = allh['date'].max()
    if allh.empty:
        print('  -> no demand records within active horizon')
        return pd.DataFrame()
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
