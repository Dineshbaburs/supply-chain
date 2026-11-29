import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database.db_manager import execute_query, bulk_insert, execute_write, sql_date_offset, sql_limit

ALERT_THRESHOLDS = {
    'low_stock_days': 7,
    'critical_stock_days': 3,
    'stockout_high': 0.40,
    'stockout_critical': 0.70,
    'delay_high': 5,
    'delay_critical': 10,
    'supplier_delay_rate': 0.40,
    'supplier_reliability_low': 0.70
}

def _sim_now():
    from models.stockout_risk import get_sim_date
    return get_sim_date()


def generate_alerts(stockout_df=None):
    """Generate all types of alerts and store them in the database."""
    execute_write("DELETE FROM alerts WHERE is_read = 0", ())
    all_alerts = []
    # 1. Low stock / stockout alerts
    if stockout_df is None:
        from models.stockout_risk import calculate_stockout_risk
        stockout_df = calculate_stockout_risk(verbose=False)
    if stockout_df is None or stockout_df.empty:
        stockout_df = pd.DataFrame(columns=['product_id'])
    now = _sim_now()
    for _, row in stockout_df.iterrows():
        if row.get('risk_category') == 'CRITICAL' or row.get('stockout_probability', 0) >= ALERT_THRESHOLDS['stockout_critical']:
            all_alerts.append({
                'alert_type': 'STOCKOUT_CRITICAL',
                'severity': 'CRITICAL',
                'product_id': row['product_id'],
                'warehouse_id': row['warehouse_id'],
                'supplier_id': None,
                'message': (f"CRITICAL STOCKOUT RISK: {row['product_name']} at {row['warehouse_name']} "
                           f"({row['region']}). Stock: {int(row['stock_level'])} units, "
                           f"Risk: {row.get('stockout_probability', 0)*100:.0f}% of running out within {row.get('exposure_days', row.get('lead_time_days', 14)):.0f} days (until the next replenishment can arrive; supplier lead time {row.get('lead_time_days', 14):.0f}d), "
                           f"Days remaining: {row.get('days_of_stock', 0):.1f}, "
                           f"incoming: {int(row.get('incoming_stock', 0))} units")
            })
        elif row.get('risk_category') == 'HIGH' or row.get('stockout_probability', 0) >= ALERT_THRESHOLDS['stockout_high']:
            all_alerts.append({
                'alert_type': 'STOCKOUT_HIGH',
                'severity': 'HIGH',
                'product_id': row['product_id'],
                'warehouse_id': row['warehouse_id'],
                'supplier_id': None,
                'message': (f"HIGH STOCKOUT RISK: {row['product_name']} at {row['warehouse_name']}. "
                           f"Stock: {int(row['stock_level'])} units, "
                           f"Days remaining: {row.get('days_of_stock', 0):.1f}")
            })
        elif row.get('avg_daily_demand', 0) > 0 and row.get('days_of_stock', 999) <= ALERT_THRESHOLDS['low_stock_days']:
            all_alerts.append({
                'alert_type': 'LOW_STOCK',
                'severity': 'MEDIUM',
                'product_id': row['product_id'],
                'warehouse_id': row['warehouse_id'],
                'supplier_id': None,
                'message': (f"LOW STOCK: {row['product_name']} at {row['warehouse_name']}. "
                           f"Only {int(row['stock_level'])} units left ({row.get('days_of_stock', 0):.1f} days of supply).")
            })
    # 2. Delayed shipment alerts
    since = (now - pd.Timedelta(days=30)).strftime('%Y-%m-%d')
    delayed_q = """
        SELECT s.shipment_id, MIN(s.order_id) AS order_id, MAX(s.delay_days) AS delay_days,
               MIN(s.destination_region) AS destination_region, MIN(s.carrier) AS carrier,
               MIN(s.origin_warehouse) AS origin_warehouse, MIN(o.product_id) AS product_id
        FROM shipments s
        JOIN orders o ON s.order_id = o.order_id
        WHERE s.status = 'Delayed' AND s.delay_days > 0 AND s.shipped_date >= ?
        GROUP BY s.shipment_id
        ORDER BY MAX(s.delay_days) DESC
    """
    delayed = execute_query(delayed_q, params=(since,))
    if not delayed.empty:
        names = execute_query("SELECT product_id, product_name FROM products")
        delayed['product_id'] = delayed['product_id'].astype(str)
        names['product_id'] = names['product_id'].astype(str)
        delayed = delayed.merge(names, on='product_id', how='left').head(50)
    for _, row in delayed.iterrows():
        severity = 'CRITICAL' if row['delay_days'] >= ALERT_THRESHOLDS['delay_critical'] else 'HIGH'
        all_alerts.append({
            'alert_type': 'SHIPMENT_DELAY',
            'severity': severity,
            'product_id': row['product_id'],
            'warehouse_id': row['origin_warehouse'],
            'supplier_id': None,
            'message': (f"SHIPMENT DELAYED: {row['product_name']} shipment {row['shipment_id']} "
                       f"via {row['carrier']} to {row['destination_region']} "
                       f"is delayed by {int(row['delay_days'])} days.")
        })
    # 3. Supplier disruption alerts: chronic lateness of recent purchase orders
    from models.stockout_risk import supplier_po_stats
    st = supplier_po_stats(window_days=60)
    if not st.empty:
        names = execute_query("SELECT supplier_id, supplier_name, reliability_score FROM suppliers")
        st = st.merge(names, on='supplier_id', how='left')
        for _, row in st.iterrows():
            if row['n_po'] >= 5 and row['late_rate'] >= ALERT_THRESHOLDS['supplier_delay_rate']:
                all_alerts.append({
                    'alert_type': 'SUPPLIER_DISRUPTION',
                    'severity': 'CRITICAL' if row['late_rate'] >= 0.5 else 'HIGH',
                    'product_id': None, 'warehouse_id': None, 'supplier_id': row['supplier_id'],
                    'message': (f"SUPPLIER DISRUPTION: {row['supplier_name']} delivered {int(row['n_late'])}/{int(row['n_po'])} "
                               f"recent purchase orders more than 2 days late ({row['late_rate']*100:.0f}%), "
                               f"avg {0 if pd.isna(row['avg_delay_days']) else row['avg_delay_days']:.1f} days late. "
                               f"Olist reliability: {0 if pd.isna(row['reliability_score']) else row['reliability_score']:.2f}")
                })
    # 3b. Purchase orders that are past their promised arrival date
    overdue_q = """
        SELECT r.supplier_id, s.supplier_name, COUNT(*) AS n_po, SUM(r.qty) AS units,
               MIN(r.promised_arrival) AS oldest
        FROM replenishment_orders r LEFT JOIN suppliers s ON r.supplier_id = s.supplier_id
        WHERE r.status = 'Open' AND r.promised_arrival < ?
        GROUP BY r.supplier_id, s.supplier_name
        HAVING COUNT(*) >= 3
    """
    overdue = execute_query(overdue_q, params=(now.strftime('%Y-%m-%d'),))
    for _, row in overdue.iterrows():
        all_alerts.append({
            'alert_type': 'SUPPLIER_DISRUPTION',
            'severity': 'CRITICAL' if row['n_po'] >= 8 else 'HIGH',
            'product_id': None, 'warehouse_id': None, 'supplier_id': row['supplier_id'],
            'message': (f"SUPPLIER DISRUPTION: {row['supplier_name']} has {int(row['n_po'])} replenishment "
                       f"orders ({int(row['units'])} units) past their promised arrival date "
                       f"(oldest promised {row['oldest']}).")
        })

    # 4. Demand spike alerts
    demand_q = f"""
        SELECT d.product_id, d.warehouse_id, p.product_name, w.warehouse_name,
               AVG(d.demand) as recent_avg,
               (SELECT AVG(d2.demand) FROM demand_history d2
                WHERE d2.product_id = d.product_id AND d2.warehouse_id = d.warehouse_id
                AND d2.date < {sql_date_offset("(SELECT MAX(date) FROM demand_history)", -30)}
                AND d2.date >= {sql_date_offset("(SELECT MAX(date) FROM demand_history)", -90)}) as baseline_avg
        FROM demand_history d
        JOIN products p ON d.product_id = p.product_id
        JOIN warehouses w ON d.warehouse_id = w.warehouse_id
        WHERE d.date >= {sql_date_offset("(SELECT MAX(date) FROM demand_history)", -14)}
        GROUP BY d.product_id, d.warehouse_id, p.product_name, w.warehouse_name
    """
    demand_spikes = execute_query(demand_q)
    demand_spikes = demand_spikes.dropna()
    if demand_spikes.empty:
        demand_spikes = pd.DataFrame(columns=['product_id','warehouse_id','product_name','warehouse_name','recent_avg','baseline_avg'])
    demand_spikes['spike_ratio'] = demand_spikes['recent_avg'] / demand_spikes['baseline_avg'].clip(lower=0.1)
    for _, row in demand_spikes[demand_spikes['spike_ratio'] > 1.5].iterrows():
        all_alerts.append({
            'alert_type': 'DEMAND_SPIKE',
            'severity': 'MEDIUM',
            'product_id': row['product_id'],
            'warehouse_id': row['warehouse_id'],
            'supplier_id': None,
            'message': (f"DEMAND SPIKE: {row['product_name']} at {row['warehouse_name']} "
                       f"shows {row['spike_ratio']:.1f}x demand increase. "
                       f"Recent avg: {row['recent_avg']:.0f}/day vs baseline {row['baseline_avg']:.0f}/day.")
        })
    if all_alerts:
        alerts_df = pd.DataFrame(all_alerts)
        alerts_df['created_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        alerts_df['is_read'] = 0
        bulk_insert(alerts_df, 'alerts', if_exists='append')
    print(f"Generated {len(all_alerts)} alerts")
    return len(all_alerts)

def get_active_alerts(severity=None, alert_type=None, limit=100):
    conditions = ["is_read = 0"]
    params = []
    if severity:
        conditions.append("severity = ?")
        params.append(severity)
    if alert_type:
        conditions.append("alert_type = ?")
        params.append(alert_type)
    where = " AND ".join(conditions)
    q = f"""
        SELECT id, alert_type, severity, product_id, warehouse_id, supplier_id,
               message, created_at
        FROM alerts
        WHERE {where}
        ORDER BY
            CASE severity WHEN 'CRITICAL' THEN 1 WHEN 'HIGH' THEN 2 WHEN 'MEDIUM' THEN 3 ELSE 4 END,
            created_at DESC
        {sql_limit(limit)}
    """
    return execute_query(q, params=tuple(params))

def mark_alert_read(alert_id):
    execute_write("UPDATE alerts SET is_read = 1 WHERE id = ?", (alert_id,))

def get_alert_summary():
    q = """
        SELECT severity, alert_type, COUNT(*) as count
        FROM alerts WHERE is_read = 0
        GROUP BY severity, alert_type
        ORDER BY CASE severity WHEN 'CRITICAL' THEN 1 WHEN 'HIGH' THEN 2 WHEN 'MEDIUM' THEN 3 ELSE 4 END
    """
    return execute_query(q)

if __name__ == '__main__':
    n = generate_alerts()
    print(f'Generated {n} alerts')
    alerts = get_active_alerts()
    print(alerts[['alert_type', 'severity', 'message']].head(10))

