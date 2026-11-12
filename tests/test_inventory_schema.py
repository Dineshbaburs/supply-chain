import sqlite3
import tempfile
import unittest
from pathlib import Path

import pandas as pd

import database.db_manager as db_manager
from data.ingest_real_data import compute_status


class InventorySchemaMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "legacy.db"
        self.original_db_path = db_manager.DB_PATH
        self.original_mode = db_manager.MODE
        self.original_engine = db_manager._engine
        db_manager.DB_PATH = str(self.db_path)
        db_manager.MODE = "local"
        db_manager._engine = None

        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("""
                CREATE TABLE inventory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id TEXT,
                    warehouse_id TEXT,
                    stock_level INTEGER,
                    reserved_stock INTEGER,
                    last_updated TIMESTAMP
                )
            """)
            conn.execute("""
                INSERT INTO inventory
                    (product_id, warehouse_id, stock_level, reserved_stock)
                VALUES ('P1', 'W1', 42, 3)
            """)
            conn.commit()
        finally:
            conn.close()

    def tearDown(self):
        if db_manager._engine is not None:
            db_manager._engine.dispose()
        db_manager.DB_PATH = self.original_db_path
        db_manager.MODE = self.original_mode
        db_manager._engine = self.original_engine
        self.temp_dir.cleanup()

    def test_initialization_adds_required_schema_without_losing_legacy_rows(self):
        db_manager.init_db()
        db_manager.init_db()

        conn = sqlite3.connect(self.db_path)
        try:
            tables = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            inventory_columns = {
                row[1] for row in conn.execute('PRAGMA table_info("inventory")')
            }
            row = conn.execute("""
                SELECT product_id, warehouse_id, stock_level, supplier_id,
                       lost_sales_units, stockout_days
                FROM inventory WHERE product_id='P1'
            """).fetchone()
        finally:
            conn.close()

        self.assertIn("pipeline_state", tables)
        self.assertIn("replenishment_orders", tables)
        self.assertTrue({
            "supplier_id", "lead_time_days", "reorder_point", "reorder_qty",
            "lost_sales_units", "stockout_days",
        }.issubset(inventory_columns))
        self.assertEqual(row[:3], ("P1", "W1", 42))
        self.assertIsNone(row[3])
        self.assertIsNone(row[4])
        self.assertIsNone(row[5])
        with self.assertRaisesRegex(RuntimeError, "Database query failed"):
            db_manager.execute_query("SELECT * FROM missing_table")


class ShipmentStatusTests(unittest.TestCase):
    def test_statuses_follow_simulation_date_and_cancellation(self):
        now = pd.Timestamp("2026-11-12 12:00:00")
        cancelled = pd.Series([False, False, False, True])
        expected = pd.to_datetime([
            "2026-11-14", "2026-11-14", "2026-11-10", "2026-11-14",
        ])
        shipped = pd.to_datetime([
            "2026-11-13", "2026-11-10", "2026-11-10", "2026-11-13",
        ])
        delivered = pd.to_datetime([
            "2026-11-15", "2026-11-15", "2026-11-11", "2026-11-15",
        ])
        delays = pd.Series([0, 0, 1, 0])

        result = compute_status(
            cancelled, expected, shipped, delivered, delays, now
        )

        self.assertEqual(
            result.tolist(),
            ["Processing", "In Transit", "Delayed", "Cancelled"],
        )


if __name__ == "__main__":
    unittest.main()
