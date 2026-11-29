import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database.db_manager import (
    execute_query, execute_write, sql_date_offset, sql_days_between, sql_year_week, sql_limit
)

def get_kpi_summary():
    """Get top-level KPIs for the dashboard header."""
    kpis = {}
    # Total inventory value
    val_q = """
        SELECT SUM(i.stock_level * p.unit_cost) as inventory_value,
               SUM(i.stock_level) as total_units
        FROM inventory i JOIN products p ON i.product_id = p.product_id
    """
    val = execute_query(val_q)
    kpis['inventory_value'] = round(float(val['inventory_value'].iloc[0] or 0), 2)
    kpis['total_units'] = int(val['total_units'].iloc[0] or 0)
    # Order stats (last 30 days)
    ord_q = """
        SELECT COUNT(*) as total, 
               SUM(CASE WHEN status='Delivered' THEN 1 ELSE 0 END) as delivered,
               SUM(CASE WHEN status='Delayed' THEN 1 ELSE 0 END) as delayed,
               SUM(CASE WHEN status='In Transit' THEN 1 ELSE 0 END) as in_transit,
               AVG(CASE WHEN status='Delayed' THEN delay_days ELSE NULL END) as avg_delay
        FROM orders WHERE order_date >= """ + sql_date_offset("(SELECT MAX(order_date) FROM orders)", -30) + """
    """
    ord_stats = execute_query(ord_q)
    kpis['total_orders_30d'] = int(ord_stats['total'].iloc[0] or 0)
    kpis['delivered_orders'] = int(ord_stats['delivered'].iloc[0] or 0)
    kpis['delayed_orders'] = int(ord_stats['delayed'].iloc[0] or 0)
    kpis['in_transit'] = int(ord_stats['in_transit'].iloc[0] or 0)
    kpis['avg_delay_days'] = round(float(ord_stats['avg_delay'].iloc[0] or 0), 1)
    total = kpis['total_orders_30d']
    kpis['on_time_rate'] = round(kpis['delivered_orders'] / max(total, 1) * 100, 1)
    # Active alerts
    alert_q = "SELECT COUNT(*) as cnt FROM alerts WHERE is_read=0"
    alerts = execute_query(alert_q)
    kpis['active_alerts'] = int(alerts['cnt'].iloc[0] or 0)
    critical_q = "SELECT COUNT(*) as cnt FROM alerts WHERE is_read=0 AND severity='CRITICAL'"
    critical = execute_query(critical_q)
    kpis['critical_alerts'] = int(critical['cnt'].iloc[0] or 0)
    # Supplier count
    sup_q = "SELECT COUNT(*) as cnt FROM suppliers"
    kpis['total_suppliers'] = int(execute_query(sup_q)['cnt'].iloc[0] or 0)
    return kpis

def get_inventory_overview(product_id=None, warehouse_id=None, region=None, category=None):
    conditions = ["1=1"]
    params = []
    if product_id:
        conditions.append("i.product_id = ?")
        params.append(product_id)
    if warehouse_id:
        conditions.append("i.warehouse_id = ?")
        params.append(warehouse_id)
    if region:
        conditions.append("w.region = ?")
        params.append(region)
    if category:
        conditions.append("p.category = ?")
        params.append(category)
    where = " AND ".join(conditions)
    q = f"""
        SELECT i.product_id, i.warehouse_id, i.stock_level, i.reserved_stock,
               (i.stock_level - i.reserved_stock) as available_stock,
               i.last_updated,
               p.product_name, p.category, p.unit_cost, p.unit_price,
               p.reorder_point, p.reorder_qty,
               w.warehouse_name, w.region, w.country, w.capacity,
               (i.stock_level * p.unit_cost) as stock_value
        FROM inventory i
        JOIN products p ON i.product_id = p.product_id
        JOIN warehouses w ON i.warehouse_id = w.warehouse_id
        WHERE {where}
        ORDER BY available_stock ASC
    """
    return execute_query(q, params=tuple(params))

def _shipment_filter_clause(product_id=None, warehouse_id=None, region=None,
                            supplier_id=None, start_date=None, end_date=None):
    conditions = ["1=1"]
    params = []
    if product_id:
        conditions.append("o.product_id = ?")
        params.append(product_id)
    if warehouse_id:
        conditions.append("s.origin_warehouse = ?")
        params.append(warehouse_id)
    if region:
        conditions.append("s.destination_region = ?")
        params.append(region)
    if supplier_id:
        conditions.append("o.supplier_id = ?")
        params.append(supplier_id)
    if start_date:
        conditions.append("o.order_date >= ?")
        params.append(start_date)
    if end_date:
        conditions.append("o.order_date <= ?")
        params.append(end_date)
    return " AND ".join(conditions), tuple(params)


def get_shipment_status(product_id=None, warehouse_id=None, region=None,
                        supplier_id=None, start_date=None, end_date=None, limit=500):
    where, params = _shipment_filter_clause(product_id, warehouse_id, region, supplier_id, start_date, end_date)
    lim_clause = sql_limit(limit) if limit else ""
    q = f"""
        SELECT s.shipment_id, s.order_id, s.carrier, s.origin_warehouse,
               s.destination_region, s.status, s.shipped_date,
               s.estimated_arrival, s.actual_arrival, s.delay_days,
               o.product_id, p.product_name, p.category,
               o.quantity, o.supplier_id, sup.supplier_name,
               o.order_date
        FROM shipments s
        JOIN orders o ON s.order_id = o.order_id
        JOIN products p ON o.product_id = p.product_id
        JOIN suppliers sup ON o.supplier_id = sup.supplier_id
        WHERE {where}
        ORDER BY o.order_date DESC
        {lim_clause}
    """
    return execute_query(q, params=params)


def get_shipment_analytics(product_id=None, warehouse_id=None, region=None,
                           supplier_id=None, start_date=None, end_date=None):
    """Aggregate shipment KPIs, carrier/region breakdowns, delay distribution, and top-20 delays over the full filtered window."""
    where, params = _shipment_filter_clause(product_id, warehouse_id, region, supplier_id, start_date, end_date)
    base_from = f"""
        FROM shipments s
        JOIN orders o ON s.order_id = o.order_id
        WHERE {where}
    """
    df = execute_query(f"""
        SELECT s.carrier, s.destination_region, s.status, s.delay_days
        {base_from}
    """, params=params)

    if not df.empty:
        total = len(df)
        delivered = int((df["status"] == "Delivered").sum())
        in_transit = int((df["status"] == "In Transit").sum())
        delayed = int((df["status"] == "Delayed").sum())
        pos_delays = df.loc[df["delay_days"] > 0, "delay_days"]
        avg_delay = float(pos_delays.mean()) if not pos_delays.empty else 0.0

        by_carrier = df.groupby(["carrier", "status"]).size().reset_index(name="count")
        delays = df[df["delay_days"] > 0]
        delay_hist = delays.groupby("delay_days").size().reset_index(name="count").sort_values("delay_days")
        df["clean_delay"] = df["delay_days"].clip(lower=0)
        heatmap = (
            df.groupby(["destination_region", "carrier"])["clean_delay"]
            .mean()
            .reset_index()
            .rename(columns={"clean_delay": "delay_days"})
        )
    else:
        total = delivered = in_transit = delayed = 0
        avg_delay = 0.0
        by_carrier = pd.DataFrame(columns=["carrier", "status", "count"])
        delay_hist = pd.DataFrame(columns=["delay_days", "count"])
        heatmap = pd.DataFrame(columns=["destination_region", "carrier", "delay_days"])

    kpis = {
        "total": total,
        "delivered": delivered,
        "in_transit": in_transit,
        "delayed": delayed,
        "avg_delay": avg_delay,
    }
    top_delayed = execute_query(f"""
        SELECT s.shipment_id, p.product_name, sup.supplier_name,
               s.destination_region, s.carrier, s.delay_days,
               s.estimated_arrival, o.order_date
        FROM shipments s
        JOIN orders o ON s.order_id = o.order_id
        JOIN products p ON o.product_id = p.product_id
        JOIN suppliers sup ON o.supplier_id = sup.supplier_id
        WHERE {where} AND s.status = 'Delayed'
        ORDER BY s.delay_days DESC, o.order_date DESC
        {sql_limit(20)}
    """, params=params)
    return {
        "kpis": kpis,
        "by_carrier": by_carrier,
        "delay_hist": delay_hist,
        "heatmap": heatmap,
        "top_delayed": top_delayed,
    }

def get_demand_trends(product_id=None, warehouse_id=None, region=None,
                      start_date=None, end_date=None, freq='W'):
    conditions = ["1=1"]
    params = []
    if product_id:
        conditions.append("dh.product_id = ?")
        params.append(product_id)
    if warehouse_id:
        conditions.append("dh.warehouse_id = ?")
        params.append(warehouse_id)
    if region:
        conditions.append("w.region = ?")
        params.append(region)
    if start_date:
        conditions.append("dh.date >= ?")
        params.append(start_date)
    if end_date:
        conditions.append("dh.date <= ?")
        params.append(end_date)
    where = " AND ".join(conditions)
    q = f"""
        SELECT dh.date, dh.demand, dh.product_id, dh.warehouse_id,
               p.product_name, p.category, w.region
        FROM demand_history dh
        JOIN products p ON dh.product_id = p.product_id
        JOIN warehouses w ON dh.warehouse_id = w.warehouse_id
        WHERE {where}
        ORDER BY dh.date
    """
    df = execute_query(q, params=tuple(params))
    if df.empty:
        return df
    df['date'] = pd.to_datetime(df['date'])
    return df

def get_lead_time_analysis(supplier_id=None, region=None, start_date=None, end_date=None):
    conditions = ["o.actual_delivery_date IS NOT NULL AND o.status IN ('Delivered', 'Delayed')"]
    params = []
    if supplier_id:
        conditions.append("o.supplier_id = ?")
        params.append(supplier_id)
    if region:
        conditions.append("o.customer_region = ?")
        params.append(region)
    if start_date:
        conditions.append("o.order_date >= ?")
        params.append(start_date)
    if end_date:
        conditions.append("o.order_date <= ?")
        params.append(end_date)
    where = " AND ".join(conditions)
    q = f"""
        SELECT o.order_id, o.supplier_id, sup.supplier_name, o.customer_region,
               o.order_date, o.expected_delivery_date, o.actual_delivery_date,
               {sql_days_between('o.actual_delivery_date', 'o.order_date')} as actual_lead_days,
               {sql_days_between('o.expected_delivery_date', 'o.order_date')} as expected_lead_days,
               o.delay_days, p.category, p.product_name
        FROM orders o
        JOIN suppliers sup ON o.supplier_id = sup.supplier_id
        JOIN products p ON o.product_id = p.product_id
        WHERE {where}
        ORDER BY o.order_date DESC
        {sql_limit(1000)}
    """
    return execute_query(q, params=tuple(params))

def get_order_fulfillment_rate(group_by='status', start_date=None, end_date=None):
    conditions = ["1=1"]
    params = []
    if start_date:
        conditions.append("order_date >= ?")
        params.append(start_date)
    if end_date:
        conditions.append("order_date <= ?")
        params.append(end_date)
    where = " AND ".join(conditions)
    if group_by == 'status':
        q = f"SELECT status, COUNT(*) as count FROM orders WHERE {where} GROUP BY status"
    elif group_by == 'region':
        q = f"SELECT customer_region as region, status, COUNT(*) as count FROM orders WHERE {where} GROUP BY customer_region, status"
    elif group_by == 'supplier':
        q = f"""SELECT sup.supplier_name, o.status, COUNT(*) as count
                FROM orders o JOIN suppliers sup ON o.supplier_id=sup.supplier_id
                WHERE {where} GROUP BY sup.supplier_name, o.status"""
    elif group_by == 'date':
        yw = sql_year_week('order_date')
        q = f"""SELECT {yw} as week, status, COUNT(*) as count
                FROM orders WHERE {where} GROUP BY {yw}, status ORDER BY {yw}"""
    else:
        q = f"SELECT status, COUNT(*) as count FROM orders WHERE {where} GROUP BY status"
    return execute_query(q, params=tuple(params))

def get_supplier_performance():
    """
    Supplier scorecard. Delivery performance comes from the supplier's replenishment purchase orders
    (late = arrived/outstanding > 2 days after the promised date); reliability_score and avg_lead_days
    are the real Olist seller metrics.
    """
    from models.stockout_risk import supplier_po_stats
    sup = execute_query("SELECT supplier_id, supplier_name, country, reliability_score, avg_lead_days FROM suppliers")
    st = supplier_po_stats()
    df = sup.merge(st, on="supplier_id", how="left")
    for c in ("n_po", "n_late", "overdue_open", "overdue_units", "value"):
        df[c] = df[c].fillna(0)
    df["total_orders"] = df["n_po"].astype(int)
    df["delayed"] = df["n_late"].astype(int)
    df["delivered"] = (df["n_po"] - df["n_late"]).astype(int)
    df["cancelled"] = 0
    df["total_order_value"] = df["value"]
    df["on_time_rate"] = ((1 - df["late_rate"].fillna(0)) * 100).where(df["n_po"] > 0, 100.0).round(1)
    df["delay_rate"] = (df["late_rate"].fillna(0) * 100).round(1)
    return df.sort_values("delayed", ascending=False).reset_index(drop=True)

def get_warehouse_utilization():
    q = """
        SELECT w.warehouse_id, w.warehouse_name, w.region, w.capacity,
               SUM(i.stock_level) as current_stock,
               COUNT(DISTINCT i.product_id) as product_count,
               SUM(i.stock_level * p.unit_cost) as stock_value
        FROM warehouses w
        LEFT JOIN inventory i ON w.warehouse_id = i.warehouse_id
        LEFT JOIN products p ON i.product_id = p.product_id
        GROUP BY w.warehouse_id, w.warehouse_name, w.region, w.capacity
    """
    df = execute_query(q)
    df['current_stock'] = df['current_stock'].fillna(0)
    df['stock_value'] = df['stock_value'].fillna(0.0)
    df['utilization_pct'] = (df['current_stock'] / df['capacity'].clip(lower=1) * 100).round(1)
    return df

def get_po_lead_time_summary(min_po=5, limit=10):
    """Promised vs actual replenishment lead time per supplier (received purchase orders)."""
    po = execute_query("""
        SELECT r.supplier_id, sup.supplier_name, sup.country, r.order_date, r.promised_arrival, r.actual_arrival
        FROM replenishment_orders r JOIN suppliers sup ON r.supplier_id = sup.supplier_id
        WHERE r.status = 'Received'
    """)
    if po.empty:
        return pd.DataFrame(columns=['supplier_name', 'country', 'avg_lead', 'exp_lead', 'n', 'late_rate'])
    od = pd.to_datetime(po['order_date'])
    po['exp'] = (pd.to_datetime(po['promised_arrival']) - od).dt.days
    po['act'] = (pd.to_datetime(po['actual_arrival']) - od).dt.days
    po['late'] = (po['act'] - po['exp']) > 2
    g = po.groupby(['supplier_id', 'supplier_name', 'country']).agg(
        avg_lead=('act', 'mean'), exp_lead=('exp', 'mean'), n=('act', 'size'), late_rate=('late', 'mean')).reset_index()
    g = g[g['n'] >= min_po]
    g[['avg_lead', 'exp_lead']] = g[['avg_lead', 'exp_lead']].round(1)
    g['late_rate'] = (g['late_rate'] * 100).round(1)
    return g.sort_values('avg_lead', ascending=False).head(limit).reset_index(drop=True)


def get_actionable_insights(stockout_df=None):
    """Replenishment list, where delays happen, and how to reduce lead time (with a what-if)."""
    from models.stockout_risk import calculate_stockout_risk, get_sim_date
    insights = []
    if stockout_df is None or stockout_df.empty:
        stockout_df = calculate_stockout_risk(verbose=False)

    # 1. Which items need replenishment (forecast demand over lead time vs stock + incoming)
    if stockout_df is not None and not stockout_df.empty:
        rep = stockout_df[stockout_df['needs_replenishment']].sort_values(
            ['stockout_probability', 'days_of_stock'], ascending=[False, True]).head(15)
        if not rep.empty:
            insights.append({
                'type': 'REPLENISHMENT',
                'title': f"{int(stockout_df['needs_replenishment'].sum())} Locations Need Replenishment (top {len(rep)} shown)",
                'data': rep[['product_name', 'warehouse_name', 'supplier_name', 'stock_level', 'incoming_stock',
                             'lead_time_days', 'stockout_probability', 'replenishment_qty']].round(2),
                'priority': 'CRITICAL'})

    # 2. Where delays are happening: region x carrier hot-spots over the last 90 days
    since = (get_sim_date() - pd.Timedelta(days=90)).strftime('%Y-%m-%d')
    hot = execute_query("""
        SELECT destination_region, carrier, COUNT(*) AS shipments,
               SUM(CASE WHEN status='Delayed' THEN 1 ELSE 0 END) AS delayed,
               AVG(CASE WHEN delay_days > 0 THEN delay_days END) AS avg_delay_days
        FROM shipments WHERE shipped_date >= ? AND status <> 'Cancelled'
        GROUP BY destination_region, carrier HAVING COUNT(*) >= 20
    """, params=(since,))
    if not hot.empty:
        hot['delay_rate_pct'] = (hot['delayed'] / hot['shipments'] * 100).round(1)
        hot['avg_delay_days'] = hot['avg_delay_days'].round(1)
        insights.append({
            'type': 'DELAY_HOTSPOTS',
            'title': 'Delay Hot-Spots: Region x Carrier (last 90 days)',
            'data': hot.sort_values('delay_rate_pct', ascending=False).head(10)[
                ['destination_region', 'carrier', 'shipments', 'delay_rate_pct', 'avg_delay_days']],
            'priority': 'HIGH'})

    # 3. Most delayed shipments still open or recent
    delays = execute_query(f"""
        SELECT s.shipment_id, s.carrier, s.destination_region, s.delay_days, s.estimated_arrival
        FROM shipments s WHERE s.status = 'Delayed' AND s.shipped_date >= ?
        ORDER BY s.delay_days DESC {sql_limit(10)}
    """, params=(since,))
    if not delays.empty:
        insights.append({'type': 'DELAYS', 'title': f'Top {len(delays)} Most Delayed Shipments (last 90 days)',
                         'data': delays, 'priority': 'HIGH'})

    # 4. How to reduce lead time: slowest / least reliable suppliers + what-if
    lt = get_po_lead_time_summary(limit=5)
    if not lt.empty:
        insights.append({'type': 'LEAD_TIME', 'title': 'Suppliers with the Longest Replenishment Lead Times',
                         'data': lt, 'priority': 'MEDIUM'})
    base = stockout_df
    if base is not None and not base.empty:
        rows = []
        for scale in (1.0, 0.85, 0.75, 0.5):
            r = base if scale == 1.0 else calculate_stockout_risk(verbose=False, lead_time_scale=scale)
            rows.append({'scenario': 'Current lead times' if scale == 1.0 else f'Lead times {int((1-scale)*100)}% shorter',
                         'critical_or_high_locations': int(r['risk_category'].isin(['CRITICAL', 'HIGH']).sum()),
                         'avg_stockout_probability_pct': round(float(r['stockout_probability'].mean() * 100), 2),
                         'locations_needing_replenishment': int(r['needs_replenishment'].sum())})
        insights.append({'type': 'LEAD_TIME_WHATIF',
                         'title': 'What-if: impact of faster suppliers on stockout risk',
                         'data': pd.DataFrame(rows), 'priority': 'MEDIUM'})
    return insights

if __name__ == '__main__':
    kpis = get_kpi_summary()
    print("KPIs:", kpis)

