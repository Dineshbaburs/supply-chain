"""
IBM Supply Chain Intelligence Platform
data/ingest_real_data.py

Ingests and transforms:
1. DataCo Smart Supply Chain (DS1): Products, Orders, Shipments, Regions, Fulfillment Delays.
2. Olist Brazilian E-commerce (DS2): Sellers, Delivery Timestamps, Lead-Time SLAs, Supplier Reliability.
3. Inventory simulation: (s, Q) continuous-review policy simulated day by day (models/inventory_sim.py).

The data is split at a cut-off date. Everything up to the cut-off is loaded as "history";
the last STREAM_DAYS days (default 30) are written to data/raw/stream_events.csv and are
replayed in date order through MQ (or the local replayer), updating the tables as messages arrive.
"""
import os
import sys
import time
import random
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime
import shutil
import zlib

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from database.db_manager import init_db, bulk_insert, execute_write, DB_PATH, MODE
from models.inventory_sim import simulate_inventory

random.seed(42)
np.random.seed(42)

DS1_DIR = os.path.join(BASE_DIR, "Given_dataset", "DS1", "processed")
DS2_DIR = os.path.join(BASE_DIR, "Given_dataset", "DS2", "processed")

# Warehouse Definitions mapped to DataCo Global Regions
REGION_TO_WAREHOUSE = {
    'Western Europe':   'W01',
    'Eastern Europe':   'W01',
    'Central America':  'W02',
    'Caribbean':        'W02',
    'South America':    'W03',
    'Oceania':          'W04',
    'Southeast Asia':   'W05',
    'South Asia':       'W06',
    'Eastern Asia':     'W07',
    'Central Asia':     'W07',
    'Southern Europe':  'W08',
    'Northern Europe':  'W09',
    'West of USA':      'W10',
    'US Center':        'W10',
    'East of USA':      'W11',
    'South of USA':     'W11',
    'Canada':           'W11',
    'West Asia':        'W12',
    'West Africa':      'W12',
    'North Africa':     'W12',
    'Central Africa':   'W12',
    'East Africa':      'W12',
    'Southern Africa':  'W12',
}

WAREHOUSES = [
    {'warehouse_id': 'W01', 'warehouse_name': 'Frankfurt DC',     'region': 'Western Europe',      'country': 'Germany',     'capacity': 35000},
    {'warehouse_id': 'W02', 'warehouse_name': 'Panama City DC',   'region': 'Central America',     'country': 'Panama',      'capacity': 30000},
    {'warehouse_id': 'W03', 'warehouse_name': 'Sao Paulo DC',     'region': 'South America',       'country': 'Brazil',      'capacity': 25000},
    {'warehouse_id': 'W04', 'warehouse_name': 'Sydney DC',        'region': 'Oceania',             'country': 'Australia',   'capacity': 20000},
    {'warehouse_id': 'W05', 'warehouse_name': 'Singapore DC',     'region': 'Southeast Asia',      'country': 'Singapore',   'capacity': 28000},
    {'warehouse_id': 'W06', 'warehouse_name': 'Mumbai DC',        'region': 'South Asia',          'country': 'India',       'capacity': 26000},
    {'warehouse_id': 'W07', 'warehouse_name': 'Shanghai DC',      'region': 'Eastern Asia',        'country': 'China',       'capacity': 40000},
    {'warehouse_id': 'W08', 'warehouse_name': 'Madrid DC',        'region': 'Southern Europe',     'country': 'Spain',       'capacity': 22000},
    {'warehouse_id': 'W09', 'warehouse_name': 'Amsterdam DC',     'region': 'Northern Europe',     'country': 'Netherlands', 'capacity': 24000},
    {'warehouse_id': 'W10', 'warehouse_name': 'Los Angeles DC',   'region': 'West of USA',         'country': 'USA',         'capacity': 35000},
    {'warehouse_id': 'W11', 'warehouse_name': 'New York DC',      'region': 'East of USA',         'country': 'USA',         'capacity': 35000},
    {'warehouse_id': 'W12', 'warehouse_name': 'Dubai DC',         'region': 'Middle East & Africa','country': 'UAE',         'capacity': 25000},
]


def compute_status(cancelled, expected_delivery, actual_ship, actual_delivery, delay_days, now):
    """Derive the shared order/shipment lifecycle status at the given simulation time."""
    cancelled = pd.Series(cancelled)
    index = cancelled.index
    now = pd.Timestamp(now)
    expected = pd.Series(pd.to_datetime(expected_delivery, errors="coerce"), index=index)
    shipped = pd.Series(pd.to_datetime(actual_ship, errors="coerce"), index=index)
    delivered_at = pd.Series(pd.to_datetime(actual_delivery, errors="coerce"), index=index)
    delays = pd.Series(pd.to_numeric(delay_days, errors="coerce"), index=index).fillna(0)
    is_cancelled = cancelled.fillna(False).astype(bool)
    is_delivered = delivered_at.notna() & delivered_at.le(now)
    is_late = delays.gt(0) | (
        expected.notna() & expected.lt(now) & ~is_delivered
    )

    status = pd.Series("Processing", index=index, dtype="object")
    status.loc[shipped.notna() & shipped.le(now)] = "In Transit"
    status.loc[is_late] = "Delayed"
    status.loc[is_delivered & ~is_late] = "Delivered"
    status.loc[is_cancelled] = "Cancelled"
    return status


def ingest_olist_suppliers():
    """Ingest Olist Brazilian E-commerce sellers and compute real lead times and reliability."""
    print("[1/6] Processing Olist Sellers (DS2)...")
    sellers_csv = os.path.join(DS2_DIR, "sellers_processed.csv")
    orders_csv = os.path.join(DS2_DIR, "orders_processed.csv")
    items_csv = os.path.join(DS2_DIR, "order_items_processed.csv")

    sellers_df = pd.read_csv(sellers_csv)
    orders_df = pd.read_csv(orders_csv)
    items_df = pd.read_csv(items_csv)

    merged = items_df.merge(orders_df, on='order_id', how='inner')
    for c in ['order_purchase_timestamp', 'order_delivered_customer_date', 'order_estimated_delivery_date']:
        merged[c] = pd.to_datetime(merged[c], errors='coerce')

    delivered = merged.dropna(
        subset=['order_purchase_timestamp', 'order_delivered_customer_date']
    ).copy()
    delivered['lead_days'] = (delivered['order_delivered_customer_date'] - delivered['order_purchase_timestamp']).dt.total_seconds() / 86400.0
    delivered['on_time'] = (delivered['order_delivered_customer_date'] <= delivered['order_estimated_delivery_date']).astype(int)

    # Calculate real seller SLA performance
    stats = delivered.groupby('seller_id').agg(
        total_orders=('order_id', 'count'),
        avg_lead_days=('lead_days', 'mean'),
        reliability_score=('on_time', 'mean')
    ).reset_index()

    stats = stats[stats['total_orders'] >= 5].merge(sellers_df, on='seller_id', how='left')
    stats = stats.sort_values('total_orders', ascending=False).reset_index(drop=True)

    suppliers = []
    for idx, row in stats.iterrows():
        sid = f"S{idx+1:04d}"
        city = str(row.get('seller_city', 'Sao Paulo')).title()
        state = str(row.get('seller_state', 'SP')).upper()
        name = f"Olist Partner - {city} Logistics ({state})"
        lead = round(float(np.clip(row['avg_lead_days'], 2.0, 35.0)), 1)
        rel = round(float(np.clip(row['reliability_score'], 0.40, 1.0)), 2)
        suppliers.append({
            'supplier_id': sid,
            'supplier_name': name,
            'country': 'Brazil',
            'reliability_score': rel,
            'avg_lead_days': lead,
            'seller_key': row['seller_id']
        })

    sup_df = pd.DataFrame(suppliers)
    print(f"      Calculated {len(sup_df)} qualified Olist suppliers with genuine SLA metrics.")
    return sup_df


def ingest_dataco_products():
    """Ingest DataCo product catalog and compute unit costs and inventory thresholds."""
    print("[2/6] Processing DataCo Products (DS1)...")
    prod_csv = os.path.join(DS1_DIR, "products_processed.csv")
    df = pd.read_csv(prod_csv)
    df = df.drop_duplicates(subset=['product_id']).copy()

    df['product_id'] = df['product_id'].astype(str)
    df['unit_price'] = df['unit_price'].astype(float).round(2)
    df['unit_cost'] = (df['unit_price'] * 0.70).round(2)  # 30% gross margin assumption
    # Catalog defaults only; real per product-warehouse (s, Q) values are set by the simulation.
    df['reorder_point'] = 50
    df['reorder_qty'] = 150

    cols = ['product_id', 'product_name', 'category', 'unit_cost', 'unit_price', 'reorder_point', 'reorder_qty']
    print(f"      Loaded {len(df)} authentic DataCo products across {df['category'].nunique()} categories.")
    return df[cols]


def assign_supplier(product_id, warehouse_id, sup_ids):
    """Stable (process-independent) product x warehouse -> supplier assignment."""
    return sup_ids[zlib.crc32(f"{product_id}|{warehouse_id}".encode()) % len(sup_ids)]


def ingest_dataco_orders_and_shipments(sup_df):
    """
    Build order lines and shipments from DataCo.
    Returns (orders_df, shipments_df) with raw dates; statuses are derived later for a given
    "now" so history and stream use the same lifecycle rules.
    """
    print("[3/6] Processing DataCo Orders & Shipments (DS1)...")
    ord_df = pd.read_csv(os.path.join(DS1_DIR, "orders_processed.csv"))
    shp_df = pd.read_csv(os.path.join(DS1_DIR, "shipments_processed.csv"))
    print(f"      Raw records: {len(ord_df):,} orders, {len(shp_df):,} shipment events.")

    shp = shp_df.drop_duplicates(subset=['order_id']).copy()
    shp['order_id_str'] = shp['order_id'].apply(lambda x: f"ORD{int(x):06d}")
    shp['origin_warehouse'] = shp['region'].map(REGION_TO_WAREHOUSE).fillna('W01')
    shp['shipping_date_dt'] = pd.to_datetime(shp['shipping_date'], errors='coerce')
    shp['scheduled_days'] = pd.to_numeric(shp['scheduled_days'], errors='coerce').fillna(4).astype(int)
    shp['actual_days'] = pd.to_numeric(shp['actual_days'], errors='coerce').fillna(4).astype(int)
    shp['delay_days'] = (shp['actual_days'] - shp['scheduled_days']).clip(lower=0)
    shp['estimated_arrival'] = shp['shipping_date_dt'] + pd.to_timedelta(shp['scheduled_days'], unit='D')
    shp['actual_arrival'] = shp['shipping_date_dt'] + pd.to_timedelta(shp['actual_days'], unit='D')
    shp['ship_cancelled'] = shp['delivery_status'].astype(str).str.lower().str.contains('cancel')

    o = ord_df.copy()
    o['order_id_str'] = o['order_id'].apply(lambda x: f"ORD{int(x):06d}")
    o['product_id'] = o['product_id'].astype(str)
    o['warehouse_id'] = o['region'].map(REGION_TO_WAREHOUSE).fillna('W01')
    o['order_date_dt'] = pd.to_datetime(o['order_date'], errors='coerce')
    o = o.dropna(subset=['order_date_dt'])

    sup_ids = sup_df['supplier_id'].tolist()
    pairs = o[['product_id', 'warehouse_id']].drop_duplicates()
    pairs['supplier_id'] = [assign_supplier(p, w, sup_ids) for p, w in zip(pairs['product_id'], pairs['warehouse_id'])]
    o = o.merge(pairs, on=['product_id', 'warehouse_id'], how='left')

    m = o.merge(
        shp[['order_id_str', 'shipment_id', 'shipping_mode', 'region', 'origin_warehouse', 'shipping_date_dt',
             'scheduled_days', 'actual_days', 'delay_days', 'estimated_arrival', 'actual_arrival', 'ship_cancelled']]
        .rename(columns={'region': 'ship_region'}),
        on='order_id_str', how='left')

    # Orders without a shipment record: assume ship 2 days after order, 4 days scheduled and actual.
    m['shipping_date_dt'] = m['shipping_date_dt'].fillna(m['order_date_dt'] + pd.Timedelta(days=2))
    m['scheduled_days'] = m['scheduled_days'].fillna(4).astype(int)
    m['actual_days'] = m['actual_days'].fillna(4).astype(int)
    m['delay_days'] = m['delay_days'].fillna(0).astype(int)
    m['estimated_arrival'] = m['estimated_arrival'].fillna(m['shipping_date_dt'] + pd.to_timedelta(m['scheduled_days'], unit='D'))
    m['actual_arrival'] = m['actual_arrival'].fillna(m['shipping_date_dt'] + pd.to_timedelta(m['actual_days'], unit='D'))
    m['ship_cancelled'] = m['ship_cancelled'].fillna(False).astype(bool)
    raw_status = m['order_status'].astype(str).str.upper() if 'order_status' in m.columns else pd.Series('', index=m.index)
    m['cancelled'] = raw_status.isin(['CANCELED', 'CANCELLED', 'SUSPECTED_FRAUD']) | m['ship_cancelled']
    m['quantity'] = pd.to_numeric(m['quantity'], errors='coerce').fillna(1).astype(int)
    m['expected_ship_date'] = m['order_date_dt'] + pd.Timedelta(days=2)
    m['shipment_id'] = m['shipment_id'].fillna('SHIP' + m['order_id_str'].str[3:])
    m['shipping_mode'] = m['shipping_mode'].fillna('Standard Class')
    m['origin_warehouse'] = m['origin_warehouse'].fillna(m['warehouse_id'])
    m['ship_region'] = m['ship_region'].fillna(m['region'])
    m = m.sort_values('order_date_dt', kind='stable').reset_index(drop=True)
    print(f"      Processed {len(m):,} order lines (cancelled/fraud: {int(m['cancelled'].sum()):,}).")
    return m


def split_history_stream(m, stream_days):
    latest = m['order_date_dt'].max().normalize()
    cutoff = latest - pd.Timedelta(days=stream_days)
    hist = m[m['order_date_dt'] < cutoff + pd.Timedelta(days=1)].copy()
    stream = m[m['order_date_dt'] >= cutoff + pd.Timedelta(days=1)].copy()
    return hist, stream, cutoff


def to_orders_table(m, now):
    status = compute_status(m['cancelled'], m['expected_delivery'], m['actual_ship'],
                            m['actual_delivery'], m['delay_days'], now)
    fmt = '%Y-%m-%d %H:%M:%S'
    return pd.DataFrame({
        'order_id': m['order_id_str'], 'product_id': m['product_id'], 'warehouse_id': m['warehouse_id'],
        'supplier_id': m['supplier_id'], 'customer_region': m['region'],
        'order_date': m['order_date_dt'].dt.strftime(fmt),
        'expected_ship_date': m['expected_ship_date'].dt.strftime(fmt),
        'actual_ship_date': m['actual_ship'].dt.strftime(fmt),
        'expected_delivery_date': m['expected_delivery'].dt.strftime(fmt),
        'actual_delivery_date': m['actual_delivery'].dt.strftime(fmt),
        'quantity': m['quantity'], 'status': status.values,
        'delay_days': m['delay_days'].astype(int),
    })


def to_shipments_table(m, now):
    mm = m.drop_duplicates(subset=['order_id_str'])
    status = compute_status(mm['cancelled'], mm['expected_delivery'], mm['actual_ship'],
                            mm['actual_delivery'], mm['delay_days'], now)
    fmt = '%Y-%m-%d %H:%M:%S'
    return pd.DataFrame({
        'shipment_id': mm['shipment_id'], 'order_id': mm['order_id_str'], 'carrier': mm['shipping_mode'],
        'origin_warehouse': mm['origin_warehouse'], 'destination_region': mm['ship_region'],
        'status': status.values,
        'shipped_date': mm['actual_ship'].dt.strftime(fmt),
        'estimated_arrival': mm['expected_delivery'].dt.strftime(fmt),
        'actual_arrival': mm['actual_delivery'].dt.strftime(fmt),
        'delay_days': mm['delay_days'].astype(int),
    }).drop_duplicates(subset=['shipment_id'])


def generate_demand_and_inventory(hist, all_pairs, sup_df, cutoff):
    """
    Demand = non-cancelled order quantity per product x warehouse x order date (history only).
    Inventory = day-by-day (s, Q) simulation (see models/inventory_sim.py for the assumptions).
    """
    print("[4/6] Aggregating demand and simulating inventory (s,Q policy)...")
    h = hist[~hist['cancelled']].copy()
    h['date'] = h['order_date_dt'].dt.strftime('%Y-%m-%d')
    demand_agg = (h.groupby(['product_id', 'warehouse_id', 'date'], as_index=False)['quantity'].sum()
                  .rename(columns={'quantity': 'demand'}))
    demand_agg['demand'] = demand_agg['demand'].astype(int)
    if demand_agg.empty:
        raise ValueError("No valid demand records were found.")
    print(f"      Observed daily demand records: {len(demand_agg):,}")

    sup = sup_df.set_index('supplier_id')
    pairs = all_pairs.copy()
    pairs['lead_days'] = pairs['supplier_id'].map(sup['avg_lead_days']).fillna(14.0)
    pairs['reliability'] = pairs['supplier_id'].map(sup['reliability_score']).fillna(0.8)

    start = pd.to_datetime(demand_agg['date']).min()
    inv_df, po_df, _ = simulate_inventory(demand_agg, pairs, start, cutoff, seed=42, include_daily=False)
    inv_df['last_updated'] = (cutoff + pd.Timedelta(hours=23, minutes=59)).strftime('%Y-%m-%d %H:%M:%S')
    print(f"      Simulated {len(inv_df):,} product-warehouse stock positions, {len(po_df):,} purchase orders "
          f"({int((po_df['status'] == 'Open').sum()):,} still open at cut-off).")
    fill = 1 - inv_df['lost_sales_units'].sum() / max(demand_agg['demand'].sum(), 1)
    print(f"      Simulated unit fill rate over history: {fill:.1%} "
          f"(locations that ever stocked out: {(inv_df['stockout_days'] > 0).mean():.0%})")
    return demand_agg, inv_df, po_df


def main():
    t0 = time.time()
    print("=" * 65)
    print("  INGESTING CLEAN IBM SUPPLY CHAIN DATASETS (DataCo + Olist)")
    print("=" * 65)
    print()

    print("[0/6] Initializing database...")
    reset_database = os.getenv("RESET_DATABASE", "false").strip().lower() == "true"

    if reset_database and MODE != "cloud" and os.path.exists(DB_PATH):
        backup_path = DB_PATH + ".backup_" + datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copy2(DB_PATH, backup_path)
        print(f"      Database backup created: {backup_path}")
        os.remove(DB_PATH)
        print("      Previous database removed after backup.")
    elif MODE != "cloud" and os.path.exists(DB_PATH):
        conn = sqlite3.connect(DB_PATH)
        try:
            populated_tables = []
            for table in ("products", "warehouses", "suppliers", "orders", "shipments",
                          "demand_history", "inventory"):
                exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
                if exists and conn.execute(f'SELECT 1 FROM "{table}" LIMIT 1').fetchone():
                    populated_tables.append(table)
        finally:
            conn.close()
        if populated_tables:
            raise RuntimeError(
                "Existing supply-chain data found in " + ", ".join(populated_tables) +
                ". To rebuild safely, back up your data and set RESET_DATABASE=true in your .env file.")
        print("      Existing database is empty; initializing it for ingestion.")

    init_db()

    def insert_or_raise(dataframe, table_name):
        inserted = bulk_insert(dataframe, table_name, if_exists='append')
        if inserted != len(dataframe):
            raise RuntimeError(f"Failed to insert {len(dataframe)} rows into {table_name}; "
                               f"database helper reported {inserted}.")

    # Suppliers (Olist), warehouses
    sup_df = ingest_olist_suppliers()
    sup_insert = sup_df[['supplier_id', 'supplier_name', 'country', 'reliability_score', 'avg_lead_days']]
    insert_or_raise(sup_insert, 'suppliers')
    wh_df = pd.DataFrame(WAREHOUSES)
    insert_or_raise(wh_df[['warehouse_id', 'warehouse_name', 'region', 'country', 'capacity']], 'warehouses')
    print(f"      Loaded {len(wh_df)} global distribution centers.")

    # Orders + shipments (DataCo), split into history and stream
    prod_df = ingest_dataco_products()
    m = ingest_dataco_orders_and_shipments(sup_df)
    m['actual_ship'] = m['shipping_date_dt']
    m['expected_delivery'] = m['estimated_arrival']
    m['actual_delivery'] = m['actual_arrival']

    stream_days = int(os.getenv("STREAM_DAYS", "30"))
    hist, stream, cutoff = split_history_stream(m, stream_days)
    now = cutoff + pd.Timedelta(hours=23, minutes=59, seconds=59)
    print(f"      History: {len(hist):,} order lines up to {cutoff.date()}  |  "
          f"Stream (replayed live): {len(stream):,} order lines after that.")

    orders_hist = to_orders_table(hist, now)
    shipments_hist = to_shipments_table(hist, now)
    insert_or_raise(orders_hist, 'orders')
    insert_or_raise(shipments_hist, 'shipments')

    # Demand + simulated inventory + purchase orders
    all_pairs = m[['product_id', 'warehouse_id', 'supplier_id']].drop_duplicates(['product_id', 'warehouse_id'])
    demand_df, inv_df, po_df = generate_demand_and_inventory(hist, all_pairs, sup_df, cutoff)
    insert_or_raise(demand_df, 'demand_history')
    insert_or_raise(inv_df, 'inventory')
    if len(po_df):
        insert_or_raise(po_df, 'replenishment_orders')

    # Catalog-level reorder defaults = average of simulated location policies
    agg = inv_df.groupby('product_id').agg(rp=('reorder_point', 'mean'), rq=('reorder_qty', 'mean')).round().astype(int)
    prod_df = prod_df.merge(agg, left_on='product_id', right_index=True, how='left')
    prod_df['reorder_point'] = prod_df['rp'].fillna(prod_df['reorder_point']).astype(int)
    prod_df['reorder_qty'] = prod_df['rq'].fillna(prod_df['reorder_qty']).astype(int)
    insert_or_raise(prod_df.drop(columns=['rp', 'rq']), 'products')

    # Stream events (orders + their shipment), strictly in date order
    ev = to_orders_table(stream, stream['order_date_dt'].min() - pd.Timedelta(days=1)) if len(stream) else pd.DataFrame()
    if len(stream):
        ev['status'] = 'Processing'
        ev['cancelled'] = stream['cancelled'].astype(int).values
        ev['shipment_id'] = stream['shipment_id'].values
        ev['carrier'] = stream['shipping_mode'].values
        ev['origin_warehouse'] = stream['origin_warehouse'].values
        ev['destination_region'] = stream['ship_region'].values
        ev = ev.sort_values('order_date', kind='stable').reset_index(drop=True)

    raw_dir = os.path.join(BASE_DIR, "data", "raw")
    os.makedirs(raw_dir, exist_ok=True)
    ev.to_csv(os.path.join(raw_dir, "stream_events.csv"), index=False)
    orders_hist.to_csv(os.path.join(raw_dir, "orders.csv"), index=False)
    shipments_hist.to_csv(os.path.join(raw_dir, "shipments.csv"), index=False)
    sup_insert.to_csv(os.path.join(raw_dir, "suppliers.csv"), index=False)
    inv_df.to_csv(os.path.join(raw_dir, "inventory.csv"), index=False)
    demand_df.to_csv(os.path.join(raw_dir, "demand.csv"), index=False)
    print(f"      Exported CSVs to data/raw/ (stream_events.csv = {len(ev):,} events for the live replay).")

    now_iso = datetime.now().isoformat()
    for k, v in {"sim_date": str(cutoff.date()), "stream_total": str(len(ev)), "stream_processed": "0",
                 "history_cutoff": str(cutoff.date())}.items():
        execute_write("DELETE FROM pipeline_state WHERE key = ?", (k,))
        execute_write("INSERT INTO pipeline_state (key, value, updated_at) VALUES (?,?,?)", (k, v, now_iso))

    print("      Creating database query indexes...")
    if MODE != "cloud":
        with sqlite3.connect(DB_PATH) as conn:
            cur = conn.cursor()
            for stmt in ("CREATE INDEX IF NOT EXISTS idx_orders_oid ON orders(order_id)",
                         "CREATE INDEX IF NOT EXISTS idx_orders_pid ON orders(product_id)",
                         "CREATE INDEX IF NOT EXISTS idx_orders_wid ON orders(warehouse_id)",
                         "CREATE INDEX IF NOT EXISTS idx_orders_sid ON orders(supplier_id)",
                         "CREATE INDEX IF NOT EXISTS idx_orders_dt ON orders(order_date)",
                         "CREATE INDEX IF NOT EXISTS idx_orders_st ON orders(status)",
                         "CREATE INDEX IF NOT EXISTS idx_shipments_oid ON shipments(order_id)",
                         "CREATE INDEX IF NOT EXISTS idx_shipments_delay ON shipments(delay_days)",
                         "CREATE INDEX IF NOT EXISTS idx_demand_pwd ON demand_history(product_id, warehouse_id, date)",
                         "CREATE INDEX IF NOT EXISTS idx_inventory_pw ON inventory(product_id, warehouse_id)"):
                cur.execute(stmt)

    print()
    print("=" * 65)
    print(f"  DATA INGESTION COMPLETED IN {time.time()-t0:.1f}s!")
    print("=" * 65)


if __name__ == '__main__':
    main()
