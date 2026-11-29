"""Regression tests for database horizon bounds, delay clamping, stream upsert, and report formatting."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

import database.db_manager as db_manager
from models.demand_forecast import load_daily_series
from models.stockout_risk import detect_supply_chain_bottlenecks, get_sim_date
from pipeline.analytics import get_order_fulfillment_rate, get_shipment_analytics, get_warehouse_utilization
from pipeline.stream_engine import StreamEngine
from reports.generate_report import generate_html_report


class _TempDbMixin:
    def _init_temp_db(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_sc.db"
        self.orig_db_path = db_manager.DB_PATH
        self.orig_mode = db_manager.MODE
        self.orig_engine = db_manager._engine
        db_manager.DB_PATH = str(self.db_path)
        db_manager.MODE = "local"
        db_manager._engine = None
        db_manager.init_db()

    def _teardown_temp_db(self):
        if db_manager._engine is not None:
            db_manager._engine.dispose()
        db_manager.DB_PATH = self.orig_db_path
        db_manager.MODE = self.orig_mode
        db_manager._engine = self.orig_engine
        self.temp_dir.cleanup()


class BugFixRegressionTests(unittest.TestCase, _TempDbMixin):
    def setUp(self):
        self._init_temp_db()
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("INSERT INTO products (product_id, product_name, category, unit_cost, unit_price, reorder_point, reorder_qty) VALUES ('P1', 'Prod 1', 'Cat', 10.0, 20.0, 10, 20)")
            conn.execute("INSERT INTO warehouses (warehouse_id, warehouse_name, region, country, capacity) VALUES ('W1', 'WH 1', 'West', 'USA', 100)")
            conn.execute("INSERT INTO warehouses (warehouse_id, warehouse_name, region, country, capacity) VALUES ('W2', 'WH 2', 'East', 'USA', 100)")
            conn.execute("INSERT INTO suppliers (supplier_id, supplier_name, country, reliability_score, avg_lead_days) VALUES ('S1', 'Sup 1', 'Brazil', 0.9, 5)")
            conn.execute("INSERT INTO inventory (product_id, warehouse_id, stock_level, reserved_stock, supplier_id, lead_time_days, reorder_point, reorder_qty) VALUES ('P1', 'W1', 25, 0, 'S1', 5, 10, 20)")
            conn.execute("INSERT INTO orders (order_id, product_id, warehouse_id, supplier_id, customer_region, order_date, quantity, status, delay_days) VALUES ('O1', 'P1', 'W1', 'S1', 'West', '2018-01-30', 5, 'Delivered', -2)")
            conn.execute("INSERT INTO orders (order_id, product_id, warehouse_id, supplier_id, customer_region, order_date, quantity, status, delay_days) VALUES ('O2', 'P1', 'W1', 'S1', 'West', '2018-01-31', 5, 'Delayed', 4)")
            conn.execute("INSERT INTO shipments (shipment_id, order_id, carrier, origin_warehouse, destination_region, status, shipped_date, estimated_arrival, actual_arrival, delay_days) VALUES ('SH1', 'O1', 'First Class', 'W1', 'West', 'Delivered', '2018-01-28', '2018-01-30', '2018-01-28', -2)")
            conn.execute("INSERT INTO shipments (shipment_id, order_id, carrier, origin_warehouse, destination_region, status, shipped_date, estimated_arrival, actual_arrival, delay_days) VALUES ('SH2', 'O2', 'First Class', 'W1', 'West', 'Delayed', '2018-01-29', '2018-01-31', '2018-02-04', 4)")
            conn.execute("INSERT INTO demand_history (product_id, warehouse_id, date, demand) VALUES ('P1', 'W1', '2018-01-29', 3)")
            conn.execute("INSERT INTO demand_history (product_id, warehouse_id, date, demand) VALUES ('P1', 'W1', '2018-01-31', 5)")
            conn.execute("INSERT INTO demand_history (product_id, warehouse_id, date, demand) VALUES ('P1', 'W1', '2026-10-30', 99)")
            conn.commit()
        finally:
            conn.close()

    def tearDown(self):
        self._teardown_temp_db()

    def test_horizon_ignores_stray_future_demand(self):
        self.assertEqual(get_sim_date(), pd.Timestamp("2018-01-31"))
        series = load_daily_series("P1", "W1")
        self.assertIsNotNone(series)
        self.assertEqual(series["date"].max(), pd.Timestamp("2018-01-31"))

    def test_delay_clamping_and_warehouse_utilization(self):
        sa = get_shipment_analytics()
        self.assertAlmostEqual(float(sa["heatmap"]["delay_days"].iloc[0]), 2.0, places=3)
        _, reg_df = detect_supply_chain_bottlenecks()
        self.assertAlmostEqual(float(reg_df.loc[reg_df["customer_region"] == "West", "avg_delay"].iloc[0]), 2.0, places=3)
        util = get_warehouse_utilization()
        w2_pct = util.loc[util["warehouse_id"] == "W2", "utilization_pct"].iloc[0]
        self.assertEqual(float(w2_pct), 0.0)
        ful = get_order_fulfillment_rate(group_by="date")
        self.assertFalse(ful.empty)

    def test_stream_update_targets_single_id_when_duplicate_order_product_exists(self):
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("INSERT INTO orders (order_id, product_id, warehouse_id, supplier_id, customer_region, order_date, quantity, status, delay_days) VALUES ('O_DUP', 'P1', 'W1', 'S1', 'West', '2018-02-01', 2, 'Processing', 0)")
            conn.execute("INSERT INTO orders (order_id, product_id, warehouse_id, supplier_id, customer_region, order_date, quantity, status, delay_days) VALUES ('O_DUP', 'P1', 'W1', 'S1', 'West', '2018-02-02', 4, 'Processing', 0)")
            conn.commit()
            ids = [r[0] for r in conn.execute("SELECT id FROM orders WHERE order_id='O_DUP' ORDER BY id").fetchall()]
        finally:
            conn.close()

        eng = StreamEngine()
        eng.apply_event({
            "order_id": "O_DUP",
            "product_id": "P1",
            "warehouse_id": "W1",
            "supplier_id": "S1",
            "customer_region": "West",
            "order_date": "2018-02-01",
            "expected_delivery_date": "2018-02-02",
            "actual_ship_date": "2018-02-01",
            "actual_delivery_date": "2018-02-01",
            "quantity": 2,
            "cancelled": False,
            "delay_days": 0,
        })

        conn = sqlite3.connect(self.db_path)
        try:
            statuses = dict(conn.execute("SELECT id, status FROM orders WHERE order_id='O_DUP'").fetchall())
        finally:
            conn.close()
        self.assertEqual(statuses[ids[0]], "Delivered")
        self.assertEqual(statuses[ids[1]], "Processing")

    def test_html_report_handles_nan_and_none_fields(self):
        out_html = Path(self.temp_dir.name) / "report.html"
        crit_df = pd.DataFrame([{
            "product_name": "Item A",
            "warehouse_name": "WH 1",
            "region": None,
            "stock_level": np.nan,
            "days_of_stock": np.nan,
            "stockout_probability": 0.9,
            "replenishment_qty": np.nan,
            "risk_category": "CRITICAL",
        }])
        sup_df = pd.DataFrame([{
            "supplier_name": "Sup X",
            "country": None,
            "delay_rate": 35.0,
            "avg_lead_days": np.nan,
            "reliability_score": np.nan,
        }])
        alerts_df = pd.DataFrame([{
            "alert_type": "LOW_STOCK",
            "severity": None,
            "message": "Low stock",
        }])
        with (
            mock.patch("reports.generate_report.get_kpi_summary", return_value={"on_time_rate": None, "critical_alerts": None, "avg_delay_days": np.nan}),
            mock.patch("reports.generate_report.get_active_alerts", return_value=alerts_df),
            mock.patch("reports.generate_report.calculate_stockout_risk", return_value=crit_df),
            mock.patch("reports.generate_report.get_supplier_performance", return_value=sup_df),
            mock.patch("reports.generate_report.estimate_delay_impact", return_value=(pd.DataFrame(), {"total_orders": 0})),
        ):
            res_path = generate_html_report(output_path=str(out_html))
        content = Path(res_path).read_text(encoding="utf-8")
        self.assertIn("Supply Chain Intelligence Report", content)
        self.assertIn("Item A", content)


if __name__ == "__main__":
    unittest.main()
