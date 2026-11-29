
import numpy as np
import pandas as pd


def simulate_inventory(demand_agg, pairs, start, cutoff, seed=42, include_daily=True):
    """
    Simulate inventory using a continuous-review (s, Q) policy.

    Returns:
        inventory_df: Final inventory for each product and warehouse.
        po_df: Generated replenishment purchase orders.
        daily_df: Daily inventory simulation history (empty if include_daily=False).
    """

    rng = np.random.default_rng(seed)

    required_demand = {"product_id", "warehouse_id", "date", "demand"}
    required_pairs = {"product_id", "warehouse_id", "supplier_id"}

    if not required_demand.issubset(demand_agg.columns):
        raise ValueError("Demand data is missing required columns.")

    if not required_pairs.issubset(pairs.columns):
        raise ValueError("Product-warehouse pairs are missing required columns.")

    demand = demand_agg.copy()
    locations = pairs.copy()

    demand["product_id"] = demand["product_id"].astype(str)
    demand["warehouse_id"] = demand["warehouse_id"].astype(str)
    demand["date"] = pd.to_datetime(demand["date"]).dt.normalize()
    demand["demand"] = pd.to_numeric(
        demand["demand"], errors="coerce"
    ).fillna(0).clip(lower=0)

    for col, default in [
        ("lead_days", 14.0),
        ("reliability", 0.8)
    ]:
        if col not in locations.columns:
            locations[col] = default

    locations["product_id"] = locations["product_id"].astype(str)
    locations["warehouse_id"] = locations["warehouse_id"].astype(str)
    locations["lead_days"] = pd.to_numeric(
        locations["lead_days"], errors="coerce"
    ).fillna(14).clip(lower=1)

    locations["reliability"] = pd.to_numeric(
        locations["reliability"], errors="coerce"
    ).fillna(0.8).clip(0, 1)

    start = pd.to_datetime(start).normalize()
    cutoff = pd.to_datetime(cutoff).normalize()

    if cutoff < start:
        raise ValueError("Cutoff date cannot be earlier than start date.")

    calendar = pd.date_range(start, cutoff, freq="D")
    n_days = len(calendar)
    zero_demand = np.zeros(n_days, dtype=int)

    # Pre-index demand once instead of filtering the full DataFrame per location
    pair_demand = {}
    if not demand.empty:
        grouped = demand.groupby(["product_id", "warehouse_id", "date"])["demand"].sum()
        for (pid, wid), sub in grouped.groupby(level=[0, 1]):
            pair_demand[(pid, wid)] = sub.droplevel([0, 1])

    inventory_records = []
    purchase_orders = []
    daily_chunks = []
    po_counter = 1

    # Cache Timestamp offsets for fast PO date lookup without Timedelta allocations
    ts_cache = {}
    def _day_ts(idx):
        ts = ts_cache.get(idx)
        if ts is None:
            ts = start + pd.Timedelta(days=int(idx))
            ts_cache[idx] = ts
        return ts

    for _, pair in locations.drop_duplicates(
        ["product_id", "warehouse_id"]
    ).iterrows():

        product = pair["product_id"]
        warehouse = pair["warehouse_id"]
        supplier = pair["supplier_id"]

        lead = int(np.ceil(pair["lead_days"]))
        reliability = float(pair["reliability"])

        sub_series = pair_demand.get((product, warehouse))
        if sub_series is None:
            demand_arr = zero_demand
        else:
            demand_arr = sub_series.reindex(calendar, fill_value=0).astype(int).values

        avg_demand = float(demand_arr.mean())
        demand_std = float(demand_arr.std(ddof=0))

        # Reorder policy
        safety_stock = int(np.ceil(1.65 * demand_std * np.sqrt(lead)))
        reorder_point = int(np.ceil(avg_demand * lead + safety_stock))
        reorder_qty = max(
            1,
            int(np.ceil(avg_demand * lead * 2))
        )

        # Initial stock
        stock = max(reorder_point + reorder_qty, 1)

        lost_sales = 0
        stockout_days = 0
        open_orders = []
        if include_daily:
            stk_arr = np.empty(n_days, dtype=int)
            ful_arr = np.empty(n_days, dtype=int)
            lost_arr = np.empty(n_days, dtype=int)

        for day_idx in range(n_days):
            # Receive purchase orders arriving today
            if open_orders:
                still_open = []
                for po in open_orders:
                    if po["arrival_idx"] <= day_idx:
                        stock += po["qty"]
                        po["status"] = "Received"
                        po["actual_arrival"] = _day_ts(day_idx)
                    else:
                        still_open.append(po)
                open_orders = still_open

            # Fulfil daily demand
            requested = int(demand_arr[day_idx])
            fulfilled = stock if stock < requested else requested
            lost = requested - fulfilled

            stock -= fulfilled
            lost_sales += lost

            if lost > 0:
                stockout_days += 1

            # Inventory position includes outstanding orders
            incoming = sum(po["qty"] for po in open_orders) if open_orders else 0
            inventory_position = stock + incoming

            # Place replenishment order when inventory is low
            if inventory_position <= reorder_point:

                delay = (
                    2 + int(rng.poisson(3))
                    if rng.random() > reliability
                    else 0
                )

                promised_idx = day_idx + lead
                arrival_idx = promised_idx + delay

                po = {
                    "po_id": po_counter,
                    "product_id": product,
                    "warehouse_id": warehouse,
                    "supplier_id": supplier,
                    "qty": reorder_qty,
                    "order_date": _day_ts(day_idx),
                    "promised_arrival": _day_ts(promised_idx),
                    "expected_arrival": _day_ts(arrival_idx),
                    "actual_arrival": pd.NaT,
                    "arrival_idx": arrival_idx,
                    "status": "Open"
                }

                open_orders.append(po)
                purchase_orders.append(po)
                po_counter += 1

            if include_daily:
                stk_arr[day_idx] = stock
                ful_arr[day_idx] = fulfilled
                lost_arr[day_idx] = lost

        if include_daily:
            daily_chunks.append(pd.DataFrame({
                "date": calendar,
                "product_id": product,
                "warehouse_id": warehouse,
                "stock_level": stk_arr,
                "demand": demand_arr,
                "fulfilled": ful_arr,
                "lost_sales": lost_arr,
            }))

        inventory_records.append({
            "product_id": product,
            "warehouse_id": warehouse,
            "stock_level": int(stock),
            "reserved_stock": 0,
            "supplier_id": supplier,
            "lead_time_days": float(lead),
            "reorder_point": reorder_point,
            "reorder_qty": reorder_qty,
            "lost_sales_units": int(lost_sales),
            "stockout_days": int(stockout_days)
        })

    inventory_df = pd.DataFrame(inventory_records)

    po_columns = [
        "po_id", "product_id", "warehouse_id", "supplier_id",
        "qty", "order_date", "promised_arrival",
        "expected_arrival", "actual_arrival", "status"
    ]

    po_df = pd.DataFrame(purchase_orders)

    if po_df.empty:
        po_df = pd.DataFrame(columns=po_columns)
    else:
        po_df = po_df[po_columns]

    daily_columns = ["date", "product_id", "warehouse_id", "stock_level", "demand", "fulfilled", "lost_sales"]
    daily_df = pd.concat(daily_chunks, ignore_index=True) if daily_chunks else pd.DataFrame(columns=daily_columns)

    return inventory_df, po_df, daily_df
