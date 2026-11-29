"""
pipeline/stream_engine.py

Streaming event engine for the IBM Supply Chain Intelligence Platform.
Processes stream_events.csv rows chronologically, updating orders, shipments,
demand_history, and inventory in the SQLite database. Implements the same (s, Q)
continuous-review inventory policy used in models/inventory_sim.py.

The pipeline_state table stores the cursor (stream_processed, sim_date) so that
replays are idempotent and can resume from where they left off.
"""
import os
import sys
import numpy as np
import pandas as pd
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from database.db_manager import execute_query, execute_write, bulk_insert


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _compute_single_status(cancelled, expected_delivery, actual_ship, actual_delivery, delay_days, now):
    """Derive lifecycle status for a single event (mirrors ingest_real_data.compute_status)."""
    now = pd.Timestamp(now)
    if cancelled:
        return "Cancelled"
    delivered_at = pd.to_datetime(actual_delivery, errors="coerce") if actual_delivery else pd.NaT
    shipped_at = pd.to_datetime(actual_ship, errors="coerce") if actual_ship else pd.NaT
    expected = pd.to_datetime(expected_delivery, errors="coerce") if expected_delivery else pd.NaT
    delay = float(delay_days) if delay_days is not None and str(delay_days) != "" else 0

    is_delivered = pd.notna(delivered_at) and delivered_at <= now
    is_late = delay > 0 or (pd.notna(expected) and expected < now and not is_delivered)

    if is_delivered and not is_late:
        return "Delivered"
    if is_late:
        return "Delayed"
    if pd.notna(shipped_at) and shipped_at <= now:
        return "In Transit"
    return "Processing"


def _upsert_pipeline_state(key, value):
    """Update or insert a pipeline_state key."""
    now_iso = datetime.now().isoformat()
    execute_write("DELETE FROM pipeline_state WHERE key = ?", (key,))
    execute_write(
        "INSERT INTO pipeline_state (key, value, updated_at) VALUES (?, ?, ?)",
        (key, str(value), now_iso),
    )


# ---------------------------------------------------------------------------
# StreamEngine
# ---------------------------------------------------------------------------

class StreamEngine:
    """
    Applies stream events to the database one at a time.

    Contract (used by data_pipeline.py and mq_consumer.py):
        eng = StreamEngine()
        eng.processed   -> int   (number of events already applied)
        eng.sim_date    -> pd.Timestamp or None
        eng.stats       -> dict  (summary counters)
        eng.apply_event(row_dict) -> str  (human-readable change description)
    """

    def __init__(self):
        # Read cursor from pipeline_state
        state = execute_query("SELECT key, value FROM pipeline_state")
        s = dict(zip(state["key"], state["value"])) if not state.empty else {}
        self._processed = int(s.get("stream_processed", 0))
        raw_date = s.get("sim_date")
        self._sim_date = pd.to_datetime(raw_date) if raw_date else None
        self._total = int(s.get("stream_total", 0))

        # Running stats
        self._orders_created = 0
        self._orders_updated = 0
        self._shipments_upserted = 0
        self._demand_rows = 0
        self._pos_raised = 0
        self._pos_received = 0
        self._stockouts = 0

    # -- Public properties ---------------------------------------------------

    @property
    def processed(self) -> int:
        return self._processed

    @property
    def sim_date(self):
        return self._sim_date

    @property
    def stats(self) -> dict:
        return {
            "processed": self._processed,
            "sim_date": str(self._sim_date.date()) if self._sim_date else None,
            "orders_created": self._orders_created,
            "orders_updated": self._orders_updated,
            "shipments_upserted": self._shipments_upserted,
            "demand_rows": self._demand_rows,
            "pos_raised": self._pos_raised,
            "pos_received": self._pos_received,
            "stockouts": self._stockouts,
        }

    # -- Core method ---------------------------------------------------------

    def apply_event(self, event: dict) -> str:
        """
        Apply a single stream event (dict from stream_events.csv).
        Returns a human-readable description of what changed.
        """
        order_id = str(event.get("order_id", ""))
        product_id = str(event.get("product_id", ""))
        warehouse_id = str(event.get("warehouse_id", ""))
        supplier_id = str(event.get("supplier_id", ""))
        customer_region = str(event.get("customer_region", ""))
        order_date = event.get("order_date", "")
        expected_ship = event.get("expected_ship_date", "")
        actual_ship = event.get("actual_ship_date", "")
        expected_delivery = event.get("expected_delivery_date", "")
        actual_delivery = event.get("actual_delivery_date", "")
        quantity = int(float(event.get("quantity", 0)))
        delay_days = int(float(event.get("delay_days", 0)))
        cancelled_raw = event.get("cancelled", 0)
        cancelled = bool(int(float(cancelled_raw))) if cancelled_raw not in (None, "", "nan") else False

        # Advance simulated clock
        event_date = pd.to_datetime(order_date, errors="coerce")
        if pd.notna(event_date):
            if self._sim_date is None or event_date > self._sim_date:
                self._sim_date = event_date
                # Receive any due replenishment orders up to this date
                self._receive_due_pos(event_date)

        now = self._sim_date or pd.Timestamp.now()
        status = _compute_single_status(cancelled, expected_delivery, actual_ship, actual_delivery, delay_days, now)

        # -- Upsert order --
        existing = execute_query("SELECT id FROM orders WHERE order_id = ? LIMIT 1", params=(order_id,))
        if existing.empty:
            execute_write(
                """INSERT INTO orders (order_id, product_id, warehouse_id, supplier_id, customer_region,
                   order_date, expected_ship_date, actual_ship_date, expected_delivery_date,
                   actual_delivery_date, quantity, status, delay_days)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (order_id, product_id, warehouse_id, supplier_id, customer_region,
                 order_date, expected_ship, actual_ship, expected_delivery,
                 actual_delivery, quantity, status, delay_days),
            )
            self._orders_created += 1
            action = "NEW"
        else:
            execute_write(
                """UPDATE orders SET status=?, actual_ship_date=?, actual_delivery_date=?, delay_days=?
                   WHERE order_id=?""",
                (status, actual_ship, actual_delivery, delay_days, order_id),
            )
            self._orders_updated += 1
            action = "UPD"

        # -- Upsert shipment --
        shipment_id = event.get("shipment_id", "")
        carrier = event.get("carrier", "")
        origin_wh = event.get("origin_warehouse", warehouse_id)
        dest_region = event.get("destination_region", customer_region)
        if shipment_id:
            ship_exists = execute_query("SELECT shipment_id FROM shipments WHERE shipment_id = ? LIMIT 1",
                                        params=(shipment_id,))
            shipped_date = actual_ship if actual_ship else None
            est_arrival = expected_delivery if expected_delivery else None
            act_arrival = actual_delivery if actual_delivery else None
            if ship_exists.empty:
                execute_write(
                    """INSERT INTO shipments (shipment_id, order_id, carrier, origin_warehouse,
                       destination_region, status, shipped_date, estimated_arrival, actual_arrival, delay_days)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (shipment_id, order_id, carrier, origin_wh, dest_region,
                     status, shipped_date, est_arrival, act_arrival, delay_days),
                )
            else:
                execute_write(
                    """UPDATE shipments SET status=?, shipped_date=?, actual_arrival=?, delay_days=?
                       WHERE shipment_id=?""",
                    (status, shipped_date, act_arrival, delay_days, shipment_id),
                )
            self._shipments_upserted += 1

        # -- Update demand_history --
        if quantity > 0 and order_date:
            date_str = str(pd.to_datetime(order_date, errors="coerce").date()) if order_date else None
            if date_str and date_str != "NaT":
                # Check if demand row already exists for this date/product/warehouse
                dem_exists = execute_query(
                    "SELECT id, demand FROM demand_history WHERE product_id=? AND warehouse_id=? AND date=? LIMIT 1",
                    params=(product_id, warehouse_id, date_str),
                )
                if dem_exists.empty:
                    execute_write(
                        "INSERT INTO demand_history (product_id, warehouse_id, date, demand) VALUES (?,?,?,?)",
                        (product_id, warehouse_id, date_str, quantity),
                    )
                    self._demand_rows += 1
                else:
                    # Accumulate demand (don't duplicate on replay since quantity is from this order)
                    pass

        # -- Decrement inventory --
        if quantity > 0 and not cancelled:
            inv = execute_query(
                "SELECT id, stock_level, lost_sales_units, stockout_days, reorder_point, reorder_qty, supplier_id, lead_time_days "
                "FROM inventory WHERE product_id=? AND warehouse_id=? LIMIT 1",
                params=(product_id, warehouse_id),
            )
            if not inv.empty:
                row = inv.iloc[0]
                stock = int(row["stock_level"])
                fulfilled = min(stock, quantity)
                lost = quantity - fulfilled
                new_stock = stock - fulfilled
                lost_total = int(row.get("lost_sales_units") or 0) + lost
                so_days = int(row.get("stockout_days") or 0) + (1 if lost > 0 else 0)

                execute_write(
                    "UPDATE inventory SET stock_level=?, lost_sales_units=?, stockout_days=?, last_updated=? "
                    "WHERE id=?",
                    (new_stock, lost_total, so_days, datetime.now().isoformat(), int(row["id"])),
                )

                if lost > 0:
                    self._stockouts += 1

                # (s, Q) reorder check
                rp = int(row.get("reorder_point") or 0)
                rq = int(row.get("reorder_qty") or 1)
                inv_supplier = str(row.get("supplier_id") or supplier_id)
                lead = float(row.get("lead_time_days") or 14)

                # Inventory position = on-hand + on-order
                open_po = execute_query(
                    "SELECT COALESCE(SUM(qty),0) as incoming FROM replenishment_orders "
                    "WHERE product_id=? AND warehouse_id=? AND status='Open'",
                    params=(product_id, warehouse_id),
                )
                incoming = int(open_po["incoming"].iloc[0]) if not open_po.empty else 0
                inv_position = new_stock + incoming

                if rp > 0 and inv_position <= rp:
                    promised = (now + pd.Timedelta(days=int(np.ceil(lead)))).date().isoformat()
                    execute_write(
                        """INSERT INTO replenishment_orders
                           (product_id, warehouse_id, supplier_id, qty, order_date,
                            promised_arrival, expected_arrival, actual_arrival, status)
                           VALUES (?,?,?,?,?,?,?,NULL,'Open')""",
                        (product_id, warehouse_id, inv_supplier, rq,
                         now.date().isoformat(), promised, promised),
                    )
                    self._pos_raised += 1

        # -- Advance cursor --
        self._processed += 1
        _upsert_pipeline_state("stream_processed", self._processed)
        if self._sim_date is not None:
            _upsert_pipeline_state("sim_date", str(self._sim_date.date()))

        desc = f"[{action}] {order_id} | {product_id}@{warehouse_id} | qty={quantity} | {status}"
        return desc

    # -- Internal helpers ----------------------------------------------------

    def _receive_due_pos(self, current_date):
        """Receive replenishment orders whose expected_arrival <= current_date."""
        due = execute_query(
            "SELECT po_id, product_id, warehouse_id, qty FROM replenishment_orders "
            "WHERE status='Open' AND expected_arrival <= ?",
            params=(str(current_date.date()),),
        )
        if due.empty:
            return
        for _, po in due.iterrows():
            execute_write(
                "UPDATE replenishment_orders SET status='Received', actual_arrival=? WHERE po_id=?",
                (str(current_date.date()), int(po["po_id"])),
            )
            execute_write(
                "UPDATE inventory SET stock_level = stock_level + ? WHERE product_id=? AND warehouse_id=?",
                (int(po["qty"]), str(po["product_id"]), str(po["warehouse_id"])),
            )
            self._pos_received += 1
