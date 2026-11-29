
import numpy as np
import pandas as pd


def simulate_inventory(demand_agg, pairs, start, cutoff, seed=42):
    """
    Simulate inventory using a continuous-review (s, Q) policy.

    Returns:
        inventory_df: Final inventory for each product and warehouse.
        po_df: Generated replenishment purchase orders.
        daily_df: Daily inventory simulation history.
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

    inventory_records = []
    purchase_orders = []
    daily_records = []
    po_counter = 1

    for _, pair in locations.drop_duplicates(
        ["product_id", "warehouse_id"]
    ).iterrows():

        product = pair["product_id"]
        warehouse = pair["warehouse_id"]
        supplier = pair["supplier_id"]

        lead = int(np.ceil(pair["lead_days"]))
        reliability = float(pair["reliability"])

        location_demand = demand[
            (demand["product_id"] == product) &
            (demand["warehouse_id"] == warehouse)
        ]

        daily_demand = (
            location_demand.groupby("date")["demand"].sum()
        )

        calendar = pd.date_range(start, cutoff, freq="D")
        daily_demand = daily_demand.reindex(
            calendar, fill_value=0
        ).astype(int)

        # Convert to numpy array for fast O(1) indexing in the daily loop
        demand_arr = daily_demand.values
        n_days = len(calendar)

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

        for day_idx in range(n_days):
            day = calendar[day_idx]

            # Receive purchase orders arriving today
            arriving = [
                po for po in open_orders
                if po["arrival_date"] <= day
            ]

            for po in arriving:
                stock += po["qty"]
                po["status"] = "Received"
                po["actual_arrival"] = day
                open_orders.remove(po)

            # Fulfil daily demand (numpy O(1) indexing instead of Series.loc)
            requested = int(demand_arr[day_idx])
            fulfilled = min(stock, requested)
            lost = requested - fulfilled

            stock -= fulfilled
            lost_sales += lost

            if lost > 0:
                stockout_days += 1

            # Inventory position includes outstanding orders
            incoming = sum(po["qty"] for po in open_orders)
            inventory_position = stock + incoming

            # Place replenishment order when inventory is low
            if inventory_position <= reorder_point:

                delay = (
                    2 + int(rng.poisson(3))
                    if rng.random() > reliability
                    else 0
                )

                promised = day + pd.Timedelta(days=lead)
                arrival = promised + pd.Timedelta(days=delay)

                po = {
                    "po_id": po_counter,
                    "product_id": product,
                    "warehouse_id": warehouse,
                    "supplier_id": supplier,
                    "qty": reorder_qty,
                    "order_date": day,
                    "promised_arrival": promised,
                    "expected_arrival": arrival,
                    "actual_arrival": pd.NaT,
                    "arrival_date": arrival,
                    "status": "Open"
                }

                open_orders.append(po)
                purchase_orders.append(po)
                po_counter += 1

            daily_records.append({
                "date": day,
                "product_id": product,
                "warehouse_id": warehouse,
                "stock_level": stock,
                "demand": requested,
                "fulfilled": fulfilled,
                "lost_sales": lost
            })

        incoming = sum(po["qty"] for po in open_orders)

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

    daily_df = pd.DataFrame(daily_records)

    return inventory_df, po_df, daily_df
