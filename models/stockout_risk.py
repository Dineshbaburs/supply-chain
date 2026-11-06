"""
models/stockout_risk.py

Stockout risk as the brief defines it - forecast demand over the lead time vs current stock:

    P(stockout) = P( forecast demand until the next replenishment lands  >  stock on hand )

  * exposure window E = days until the next replenishment can arrive:
        - an open purchase order's promised date (a few days overdue still counts), or
        - a full supplier lead time L if nothing is on order
    L is the supplier's lead time for that product x warehouse (Olist purchase -> delivery days),
    not a fixed 14 days.
  * demand over E ~ Normal(mu_E, sigma_E)
        mu_E    = sum of the Ridge model's daily forecasts over the next E days   (models/demand_forecast.py)
        sigma_E = sqrt( E * daily forecast variance + mu_daily^2 * Var(arrival time) )
        Var(arrival time) comes from the supplier's Olist on-time rate (a late PO adds ~2-8 days)
  * a PO overdue by more than 10 days is ignored (supplier-disruption case)

Why the window matters: comparing TOTAL stock+incoming with total lead-time demand hides stockouts that
happen BEFORE a purchase order lands. Backtest (see ASSUMPTIONS.md) shows the window version ranks risk correctly.

If no forecast exists for a location the trailing-90-day mean/variance is used instead
(demand_source = 'HISTORY').
"""
import os
import sys
import numpy as np
import pandas as pd
from scipy.stats import norm

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database.db_manager import execute_query

LATE_MEAN_DAYS = 5.0   # average extra delay when a PO is late (matches inventory_sim: 2 + Poisson(4))
LATE_VAR_DAYS = 4.0    # variance of that extra delay
OVERDUE_GRACE_DAYS = 10  # overdue POs older than this are not counted as incoming stock
OVERDUE_EXPECTED_WAIT = 3  # an overdue PO is assumed to land in about this many days


LATE_TOLERANCE_DAYS = 2   # a PO is "late" if it arrives (or is still outstanding) > 2 days after promised


def supplier_po_stats(window_days=None):
    """
    Supplier delivery performance from replenishment purchase orders (the supplier's own behaviour),
    not from DataCo carrier delays. A PO is late when it arrived more than LATE_TOLERANCE_DAYS after
    its promised date, or is still open and past it (overdue).
    Returns one row per supplier: n_po, n_late, late_rate, avg_delay_days, overdue_open, overdue_units, value.
    """
    now = get_sim_date()
    po = execute_query("SELECT supplier_id, product_id, qty, order_date, promised_arrival, actual_arrival, status "
                       "FROM replenishment_orders")
    cols = ["supplier_id", "n_po", "n_late", "late_rate", "avg_delay_days", "overdue_open", "overdue_units", "value"]
    if po.empty:
        return pd.DataFrame(columns=cols)
    if window_days:
        po = po[pd.to_datetime(po["order_date"]) >= now - pd.Timedelta(days=window_days)]
        if po.empty:
            return pd.DataFrame(columns=cols)
    cost = execute_query("SELECT product_id, unit_cost FROM products")
    po["product_id"] = po["product_id"].astype(str)
    cost["product_id"] = cost["product_id"].astype(str)
    po = po.merge(cost, on="product_id", how="left")
    prom = pd.to_datetime(po["promised_arrival"])
    arr = pd.to_datetime(po["actual_arrival"])
    is_open = po["status"] == "Open"
    delay = np.where(is_open, (now - prom).dt.days, (arr - prom).dt.days)
    # open POs that are not yet past their promised date are not late and not yet judged
    judged = (~is_open) | (delay > 0)
    po["delay"] = np.where(judged, delay, np.nan)
    po["late"] = (po["delay"] > LATE_TOLERANCE_DAYS) & judged
    po["overdue_open"] = (is_open & (delay > 0)).astype(int)
    po["overdue_units"] = np.where(is_open & (delay > 0), po["qty"], 0)
    po["value"] = po["qty"] * po["unit_cost"].fillna(0)
    po["late_delay"] = np.where(po["late"], po["delay"], np.nan)
    g = po[judged].groupby("supplier_id").agg(n_po=("late", "size"), n_late=("late", "sum"),
                                              avg_delay_days=("late_delay", "mean")).reset_index()
    o = po.groupby("supplier_id").agg(overdue_open=("overdue_open", "sum"), overdue_units=("overdue_units", "sum"),
                                      value=("value", "sum")).reset_index()
    out = g.merge(o, on="supplier_id", how="outer")
    out[["n_po", "n_late", "overdue_open", "overdue_units", "value"]] = out[["n_po", "n_late", "overdue_open", "overdue_units", "value"]].fillna(0)
    out["late_rate"] = (out["n_late"] / out["n_po"].clip(lower=1)).round(4)
    return out[cols]


def get_sim_date():
    """Current simulated date: pipeline clock if the stream has started, else last demand date."""
    st = execute_query("SELECT value FROM pipeline_state WHERE key='sim_date'")
    if not st.empty and st["value"].iloc[0]:
        return pd.to_datetime(st["value"].iloc[0]).normalize()
    mx = execute_query("SELECT MAX(date) AS mx FROM demand_history")
    if mx.empty or mx["mx"].iloc[0] is None:
        return pd.Timestamp.today().normalize()
    return pd.to_datetime(mx["mx"].iloc[0]).normalize()


def calculate_stockout_risk(lead_time_days=None, service_level=0.95, verbose=True, lead_time_scale=1.0):
    """
    lead_time_days : optional override (same lead time for every location). Default None = use each
                     location's own supplier lead time.
    lead_time_scale: what-if multiplier on every lead time (0.75 = suppliers 25 % faster).
    """
    inventory = execute_query("""
        SELECT i.product_id, i.warehouse_id, i.stock_level, i.reserved_stock, i.supplier_id,
               i.lead_time_days, i.reorder_point, i.reorder_qty, i.lost_sales_units, i.stockout_days,
               p.product_name, p.category, w.region, w.warehouse_name,
               s.supplier_name, s.reliability_score
        FROM inventory i
        LEFT JOIN products p ON i.product_id = p.product_id
        LEFT JOIN warehouses w ON i.warehouse_id = w.warehouse_id
        LEFT JOIN suppliers s ON i.supplier_id = s.supplier_id
    """)
    if inventory.empty:
        print("[RISK] No inventory records found.")
        return pd.DataFrame()

    now = get_sim_date()
    for c in ("product_id", "warehouse_id"):
        inventory[c] = inventory[c].astype(str)

    # ---- trailing 90-day demand statistics (zero-filled calendar days) ------------------
    start = now - pd.Timedelta(days=89)
    dem = execute_query("SELECT product_id, warehouse_id, date, demand FROM demand_history WHERE date >= ? AND date <= ?",
                        params=(start.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%d")))
    if dem.empty:
        stats = pd.DataFrame(columns=["product_id", "warehouse_id", "hist_mean", "hist_var", "demand_days"])
    else:
        dem["product_id"] = dem["product_id"].astype(str)
        dem["warehouse_id"] = dem["warehouse_id"].astype(str)
        dem["demand"] = pd.to_numeric(dem["demand"], errors="coerce").fillna(0)
        g = dem.groupby(["product_id", "warehouse_id", "date"], as_index=False)["demand"].sum()
        g["sq"] = g["demand"] ** 2
        agg = g.groupby(["product_id", "warehouse_id"]).agg(tot=("demand", "sum"), sq=("sq", "sum"),
                                                              demand_days=("demand", lambda x: int((x > 0).sum()))).reset_index()
        agg["hist_mean"] = agg["tot"] / 90.0
        agg["hist_var"] = (agg["sq"] / 90.0 - agg["hist_mean"] ** 2).clip(lower=0)
        stats = agg[["product_id", "warehouse_id", "hist_mean", "hist_var", "demand_days"]]
    r = inventory.merge(stats, on=["product_id", "warehouse_id"], how="left")
    r["hist_mean"] = r["hist_mean"].fillna(0.0)
    r["hist_var"] = r["hist_var"].fillna(0.0)
    r["demand_days"] = r["demand_days"].fillna(0).astype(int)

    # ---- lead time per location -----------------------------------------------------------
    if lead_time_days is not None:
        r["lead_time_days"] = float(lead_time_days)
    r["lead_time_days"] = (pd.to_numeric(r["lead_time_days"], errors="coerce").fillna(14.0) * lead_time_scale).clip(lower=1)
    r["L"] = np.ceil(r["lead_time_days"]).astype(int)
    rel = pd.to_numeric(r["reliability_score"], errors="coerce").fillna(0.8).clip(0, 1)
    p_late = 1 - rel
    r["lead_var"] = p_late * LATE_VAR_DAYS + p_late * (1 - p_late) * LATE_MEAN_DAYS ** 2 + 1.0

    # ---- open purchase orders -> exposure window ---------------------------------------------
    # Stock only has to last until the next replenishment can arrive:
    #   * an open PO that is due (or only a few days overdue)  -> exposure = days until it lands
    #   * no PO on order                                       -> exposure = a full supplier lead time L
    po = execute_query("SELECT product_id, warehouse_id, qty, promised_arrival FROM replenishment_orders WHERE status = 'Open'")
    r["incoming_stock"] = 0.0
    r["overdue_po_units"] = 0.0
    r["next_po_days"] = np.nan
    if not po.empty:
        po["product_id"] = po["product_id"].astype(str)
        po["warehouse_id"] = po["warehouse_id"].astype(str)
        po["k"] = (pd.to_datetime(po["promised_arrival"]) - now).dt.days
        po = po.merge(r[["product_id", "warehouse_id", "L"]], on=["product_id", "warehouse_id"], how="inner")
        # A PO late by only a few days will still land; one overdue by > OVERDUE_GRACE_DAYS is treated as lost.
        counted = po[(po["k"] >= -OVERDUE_GRACE_DAYS) & (po["k"] <= po["L"])].copy()
        counted["k_eff"] = counted["k"].clip(lower=OVERDUE_EXPECTED_WAIT)   # overdue -> expect it within a few days
        inc = counted.groupby(["product_id", "warehouse_id"]).agg(inc=("qty", "sum"), nxt=("k_eff", "min")).reset_index()
        ovd = po[po["k"] < 0].groupby(["product_id", "warehouse_id"])["qty"].sum().rename("ovd").reset_index()
        r = r.drop(columns=["incoming_stock", "overdue_po_units", "next_po_days"]) \
             .merge(inc, on=["product_id", "warehouse_id"], how="left") \
             .merge(ovd, on=["product_id", "warehouse_id"], how="left")
        r["incoming_stock"] = r["inc"].fillna(0.0)
        r["overdue_po_units"] = r["ovd"].fillna(0.0)
        r["next_po_days"] = r["nxt"]
        r = r.drop(columns=["inc", "ovd", "nxt"])
    r["E"] = np.where(r["next_po_days"].notna(), np.minimum(r["L"], np.maximum(r["next_po_days"], 1)), r["L"]).astype(int)
    r["exposure_days"] = r["E"]

    # ---- forecast demand over the exposure window ---------------------------------------------
    fc = execute_query("SELECT product_id, warehouse_id, forecast_date, predicted_demand, lower_bound, upper_bound FROM forecasts")
    r["fc_sum"] = np.nan
    r["fc_days"] = 0
    r["fc_fill"] = np.nan
    r["fc_var_day"] = np.nan
    if not fc.empty:
        fc["product_id"] = fc["product_id"].astype(str)
        fc["warehouse_id"] = fc["warehouse_id"].astype(str)
        fc["forecast_date"] = pd.to_datetime(fc["forecast_date"])
        fc["k"] = (fc["forecast_date"] - now).dt.days
        fc = fc[fc["k"] >= 1]
        fc["sd"] = ((fc["upper_bound"] - fc["lower_bound"]) / (2 * 1.96)).clip(lower=0)
        m = fc.merge(r[["product_id", "warehouse_id", "E"]], on=["product_id", "warehouse_id"], how="inner")
        m = m[m["k"] <= m["E"]]
        f = m.groupby(["product_id", "warehouse_id"]).agg(fc_sum=("predicted_demand", "sum"),
                                                          fc_days=("predicted_demand", "size"),
                                                          fc_fill=("predicted_demand", "mean"),
                                                          fc_var_day=("sd", lambda x: float((x ** 2).mean()))).reset_index()
        r = r.drop(columns=["fc_sum", "fc_days", "fc_fill", "fc_var_day"]).merge(f, on=["product_id", "warehouse_id"], how="left")
        r["fc_days"] = r["fc_days"].fillna(0).astype(int)

    have_fc = r["fc_days"] > 0
    fill = np.where(have_fc, r["fc_fill"], r["hist_mean"])
    # days the forecast does not cover (stale / shorter than the window) are filled with its own mean
    r["expected_lead_demand"] = np.where(have_fc, r["fc_sum"].fillna(0) + (r["E"] - r["fc_days"]) * fill, r["hist_mean"] * r["E"])
    r["avg_daily_demand"] = np.where(r["E"] > 0, r["expected_lead_demand"] / r["E"], 0.0)
    daily_var = np.where(have_fc, r["fc_var_day"].fillna(0), r["hist_var"])
    # variance of demand over the window + uncertainty in WHEN the replenishment lands
    r["lead_time_std"] = np.sqrt(r["E"] * daily_var + (r["avg_daily_demand"] ** 2) * r["lead_var"])
    r["demand_source"] = np.where(have_fc, "FORECAST", "HISTORY")

    r["stock_level"] = pd.to_numeric(r["stock_level"], errors="coerce").fillna(0)
    r["reserved_stock"] = pd.to_numeric(r["reserved_stock"], errors="coerce").fillna(0)
    r["available_stock"] = (r["stock_level"] - r["reserved_stock"]).clip(lower=0)
    r["effective_stock"] = r["available_stock"] + r["incoming_stock"]

    # ---- probability: demand until the next replenishment lands exceeds stock on hand ----------
    mu, sd, eff = r["expected_lead_demand"].values, r["lead_time_std"].values, r["available_stock"].values
    with np.errstate(divide="ignore", invalid="ignore"):
        prob = np.where(sd > 0, 1 - norm.cdf((eff - mu) / np.where(sd > 0, sd, 1)), (eff < mu).astype(float))
    prob = np.where(mu <= 0, 0.0, prob)
    r["stockout_probability"] = np.clip(prob, 0, 1)

    r["days_of_stock"] = np.where(r["avg_daily_demand"] > 0, r["available_stock"] / r["avg_daily_demand"], 999.0)
    r["safety_stock"] = norm.ppf(service_level) * r["lead_time_std"]
    r["demand_variance"] = daily_var

    r["risk_category"] = np.select(
        [r["stockout_probability"] >= 0.70, r["stockout_probability"] >= 0.40, r["stockout_probability"] >= 0.20],
        ["CRITICAL", "HIGH", "MEDIUM"], default="LOW")

    rp = pd.to_numeric(r["reorder_point"], errors="coerce").fillna(0)
    rq = pd.to_numeric(r["reorder_qty"], errors="coerce").fillna(0)
    r["needs_replenishment"] = ((r["available_stock"] + r["incoming_stock"] <= rp) | (r["stockout_probability"] >= 0.40)) & (r["avg_daily_demand"] > 0)
    # order enough to cover lead-time demand + safety stock, never less than the standard lot
    shortfall = np.ceil((r["expected_lead_demand"] + r["safety_stock"] - r["effective_stock"]).clip(lower=0))
    r["replenishment_qty"] = np.where(r["needs_replenishment"], np.maximum(rq, shortfall), 0).astype(int)
    r["demand_data_status"] = np.where(r["demand_days"] == 0, "NO_RECENT_DEMAND", "AVAILABLE")
    r["as_of_date"] = now.strftime("%Y-%m-%d")

    r = r.drop(columns=["fc_sum", "fc_days", "fc_fill", "fc_var_day", "lead_var", "L", "E"], errors="ignore")

    if verbose:
        print(f"\n========== STOCKOUT RISK SUMMARY (as of {now.date()}) ==========")
        print(f"SKU-location combinations: {len(r):,}   forecast-based: {(r['demand_source']=='FORECAST').sum():,}")
        for c in ("CRITICAL", "HIGH", "MEDIUM", "LOW"):
            print(f"{c.title():9s}: {(r['risk_category'] == c).sum():,}")
        print(f"Need replenishment: {int(r['needs_replenishment'].sum()):,}")
        print("=" * 52 + "\n")
    return r


def detect_supply_chain_bottlenecks():
    """Bottleneck suppliers (late/overdue purchase orders + Olist reliability) and delayed regions (DataCo)."""
    sup = execute_query("SELECT supplier_id, supplier_name, country, reliability_score, avg_lead_days FROM suppliers")
    st = supplier_po_stats()
    supplier_perf = sup.merge(st, on="supplier_id", how="left")
    for c in ("n_po", "n_late", "overdue_open", "overdue_units", "value"):
        supplier_perf[c] = supplier_perf[c].fillna(0)
    supplier_perf["late_rate"] = supplier_perf["late_rate"].fillna(0)
    supplier_perf["total_orders"] = supplier_perf["n_po"].astype(int)
    supplier_perf["delayed_orders"] = supplier_perf["n_late"].astype(int)
    supplier_perf["cancelled_orders"] = 0
    supplier_perf["delay_rate"] = supplier_perf["late_rate"]
    supplier_perf["bottleneck_score"] = (
        supplier_perf["delay_rate"] * 0.5 +
        (supplier_perf["avg_delay_days"].fillna(0) / 14).clip(upper=1) * 0.3 +
        ((1 - supplier_perf["reliability_score"].fillna(0.8)) * 0.2)
    ).round(4)
    supplier_perf["is_bottleneck"] = (supplier_perf["bottleneck_score"] > 0.3) & (supplier_perf["n_po"] >= 5)
    regional_q = """
        SELECT destination_region as customer_region,
               COUNT(*) as total_shipments,
               SUM(CASE WHEN status = 'Delayed' THEN 1 ELSE 0 END) as delayed,
               AVG(delay_days) as avg_delay
        FROM shipments
        GROUP BY destination_region
    """
    regional = execute_query(regional_q)
    regional['delay_rate'] = (regional['delayed'] / regional['total_shipments'].clip(lower=1)).round(4)
    return supplier_perf, regional

def estimate_delay_impact(days_ahead=30):
    """Estimate financial and operational impact of current delays."""
    delayed_q = """
        SELECT o.order_id, o.product_id, o.warehouse_id, o.quantity, o.delay_days,
               p.unit_price, p.unit_cost, w.region
        FROM orders o
        JOIN products p ON o.product_id = p.product_id
        JOIN warehouses w ON o.warehouse_id = w.warehouse_id
        WHERE o.status = 'Delayed'
    """
    delayed = execute_query(delayed_q)
    if delayed.empty:
        return pd.DataFrame(), {'total_value_at_risk': 0, 'total_orders': 0}
    delayed['order_value'] = delayed['quantity'] * delayed['unit_price']
    delayed['holding_cost'] = delayed['quantity'] * delayed['unit_cost'] * 0.002 * delayed['delay_days']
    delayed['lost_margin'] = delayed['order_value'] * 0.05 * (delayed['delay_days'] / 7)
    delayed['total_impact'] = delayed['holding_cost'] + delayed['lost_margin']
    summary = {
        'total_value_at_risk': round(delayed['order_value'].sum(), 2),
        'total_holding_cost': round(delayed['holding_cost'].sum(), 2),
        'total_lost_margin': round(delayed['lost_margin'].sum(), 2),
        'total_financial_impact': round(delayed['total_impact'].sum(), 2),
        'total_orders': len(delayed),
        'avg_delay_days': round(delayed['delay_days'].mean(), 1)
    }
    return delayed, summary

if __name__ == '__main__':
    risk_df = calculate_stockout_risk()
    print(risk_df[['product_id', 'warehouse_id', 'stockout_probability', 'risk_category']].head(10))

