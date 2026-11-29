"""
IBM Supply Chain Intelligence Platform
database/db_manager.py

Supports two modes (set DASHBOARD_MODE in .env):
  - local  : SQLite  (default, no credentials needed)
  - cloud  : IBM Db2 (requires DB2_* env vars from .env)

Usage:
    from database.db_manager import get_engine, execute_query, execute_write, bulk_insert, init_db
"""
import os
import sys
import pandas as pd
import sqlite3
from datetime import datetime, timedelta
from dotenv import load_dotenv

# Load .env if present (silently skip if missing)
load_dotenv(dotenv_path=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

BASE_DIR   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH    = os.path.join(BASE_DIR, "data", "supply_chain.db")
MODE       = os.getenv("DASHBOARD_MODE", "local").strip().lower()

def _get_sqlalchemy():
    """Load SQLAlchemy dynamically to maintain compatibility across all IDE language servers and interpreters."""
    import importlib
    try:
        return importlib.import_module("sqlalchemy")
    except (ImportError, ModuleNotFoundError) as err:
        raise ImportError(
            "SQLAlchemy is required for database engine operations. "
            "Please ensure you have selected the Python 3.11 environment or run: pip install sqlalchemy"
        ) from err


# -- Engine factory ------------------------------------------------------------
def get_engine():
    """Return a SQLAlchemy engine (Db2 in cloud mode, SQLite otherwise)."""
    sa = _get_sqlalchemy()
    _ce = sa.create_engine
    _text = sa.text

    if MODE == "cloud":
        try:
            host   = os.getenv("DB2_HOST", "")
            port   = os.getenv("DB2_PORT", "50000")
            dbname = os.getenv("DB2_DATABASE", "")
            user   = os.getenv("DB2_USER", "")
            pwd    = os.getenv("DB2_PASSWORD", "")
            if not all([host, dbname, user, pwd]):
                raise ValueError("DB2 credentials missing in .env  -  switching to local SQLite.")
            url = f"db2+ibm_db://{user}:{pwd}@{host}:{port}/{dbname}"
            engine = _ce(url)
            schema = os.getenv("DB2_SCHEMA", "").strip()
            if schema:
                import re
                if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
                    raise ValueError(f"Invalid DB2_SCHEMA identifier: {schema!r}")

                @sa.event.listens_for(engine, "connect")
                def _set_db2_schema(dbapi_conn, _conn_record):
                    cur = dbapi_conn.cursor()
                    try:
                        cur.execute(f"SET CURRENT SCHEMA {schema}")
                    finally:
                        cur.close()

            with engine.connect() as c:
                c.execute(_text("SELECT 1 FROM SYSIBM.SYSDUMMY1"))
            print(f"[DB] Connected to IBM Db2  -  {host}:{port}/{dbname}")
            return engine
        except Exception as e:
            print(f"[DB] WARNING: Db2 connection failed ({e}). Falling back to SQLite.")
    # Default: SQLite
    engine = _ce(
        f"sqlite:///{DB_PATH}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    return engine

_engine = None
def _get_engine():
    global _engine
    if _engine is None:
        _engine = get_engine()
    return _engine

def get_connection():
    """Return a raw DBAPI connection for backward compat."""
    return _get_engine().raw_connection()

def execute_query(query, params=None):
    """Run a SELECT query and return a DataFrame."""
    try:
        engine = _get_engine()
        with engine.connect() as conn:
            if params:
                df = pd.read_sql_query(query, conn, params=params)
            else:
                df = pd.read_sql_query(query, conn)
        return df
    except Exception as e:
        print(f"[DB] Query error: {e}")
        raise RuntimeError(f"Database query failed: {e}") from e

def execute_write(query, params=()):
    """Run an INSERT/UPDATE/DELETE statement."""
    try:
        engine = _get_engine()
        with engine.begin() as conn:
            p = tuple(params) if isinstance(params, (list, tuple)) else ((params,) if params != () else ())
            conn.exec_driver_sql(query, p)
    except Exception as e:
        print(f"[DB] Write error: {e}\nQuery: {str(query)[:100]}")
        raise RuntimeError(f"Database write failed: {e}") from e

def bulk_insert(df, table_name, if_exists="append", chunksize=10000):
    """Bulk-insert a DataFrame (chunked for large datasets)."""
    try:
        engine = _get_engine()
        schema = os.getenv("DB2_SCHEMA", None) if MODE == "cloud" else None
        df.to_sql(table_name, engine,
                  if_exists=if_exists, index=False,
                  chunksize=chunksize, schema=schema)
        return len(df)
    except Exception as e:
        print(f"[DB] Bulk insert error ({table_name}): {e}")
        raise RuntimeError(f"Database insert failed for {table_name}: {e}") from e

# -- Dialect-aware SQL helpers ------------------------------------------------
def is_cloud():
    """Return True when running against IBM Db2."""
    return MODE == "cloud"

def sql_date_offset(column, days):
    """SQL expression: column ± N days (positive=future, negative=past).
    SQLite: date(column, '-30 days')   Db2: CHAR(DATE(column) - 30 DAYS, ISO)
    """
    if is_cloud():
        return f"CHAR(DATE({column}) {'+' if days >= 0 else '-'} {abs(days)} DAYS, ISO)"
    sign = f"+{days}" if days >= 0 else str(days)
    return f"date({column}, '{sign} days')"

def sql_days_between(col_end, col_start):
    """SQL expression: integer days between two date/timestamp columns.
    SQLite: julianday(end) - julianday(start)   Db2: DAYS(end) - DAYS(start)
    """
    if is_cloud():
        return f"(DAYS({col_end}) - DAYS({col_start}))"
    return f"CAST(julianday({col_end}) - julianday({col_start}) AS INTEGER)"

def sql_year_week(column):
    """SQL expression: 'YYYY-WW' from a date/timestamp column.
    SQLite: strftime('%Y-%W', col)   Db2: RTRIM(CHAR(YEAR(DATE(col))))||'-'||RIGHT('0'||RTRIM(CHAR(WEEK(DATE(col)))),2)
    """
    if is_cloud():
        return f"(RTRIM(CHAR(YEAR(DATE({column})))) || '-' || RIGHT('0' || RTRIM(CHAR(WEEK(DATE({column})))), 2))"
    return f"strftime('%Y-%W', {column})"

def sql_date(column):
    """SQL expression extracting calendar date from a date/timestamp column."""
    return f"DATE({column})" if is_cloud() else f"date({column})"

def sql_limit(n):
    """SQL row-limit clause compatible with both SQLite and IBM Db2."""
    n = int(n)
    return f"FETCH FIRST {n} ROWS ONLY" if is_cloud() else f"LIMIT {n}"

def compute_date_offset(days):
    """Return an ISO date string offset from today (Python-side, dialect-independent)."""
    return (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")

def get_effective_demand_end():
    """Return latest active demand date, ignoring stray future rows far past the last order."""
    mx = execute_query("SELECT MAX(date) AS mx FROM demand_history")
    if mx.empty or mx["mx"].iloc[0] is None:
        return None
    max_dem = pd.to_datetime(mx["mx"].iloc[0]).normalize()
    try:
        ord_mx = execute_query("SELECT MAX(order_date) AS mx FROM orders")
        if not ord_mx.empty and ord_mx["mx"].iloc[0] is not None:
            max_ord = pd.to_datetime(ord_mx["mx"].iloc[0]).normalize()
            if max_dem > max_ord + pd.Timedelta(days=60):
                return max_ord
    except Exception:
        pass
    return max_dem

# -- Schema (DDL) --------------------------------------------------------------
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    product_name TEXT,
    category TEXT,
    unit_cost REAL,
    unit_price REAL,
    reorder_point INTEGER,
    reorder_qty INTEGER
);

CREATE TABLE IF NOT EXISTS warehouses (
    warehouse_id TEXT PRIMARY KEY,
    warehouse_name TEXT,
    region TEXT,
    country TEXT,
    capacity INTEGER
);

CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id TEXT PRIMARY KEY,
    supplier_name TEXT,
    country TEXT,
    reliability_score REAL,
    avg_lead_days REAL
);

CREATE TABLE IF NOT EXISTS inventory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id TEXT,
    warehouse_id TEXT,
    stock_level INTEGER,
    reserved_stock INTEGER,
    last_updated TIMESTAMP,
    supplier_id TEXT,
    lead_time_days REAL,
    reorder_point INTEGER,
    reorder_qty INTEGER,
    lost_sales_units INTEGER DEFAULT 0,
    stockout_days INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT,
    product_id TEXT,
    warehouse_id TEXT,
    supplier_id TEXT,
    customer_region TEXT,
    order_date TIMESTAMP,
    expected_ship_date TIMESTAMP,
    actual_ship_date TIMESTAMP,
    expected_delivery_date TIMESTAMP,
    actual_delivery_date TIMESTAMP,
    quantity INTEGER,
    status TEXT,
    delay_days INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS demand_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id TEXT,
    warehouse_id TEXT,
    date TEXT,
    demand INTEGER
);

CREATE TABLE IF NOT EXISTS shipments (
    shipment_id TEXT PRIMARY KEY,
    order_id TEXT,
    carrier TEXT,
    origin_warehouse TEXT,
    destination_region TEXT,
    status TEXT,
    shipped_date TIMESTAMP,
    estimated_arrival TIMESTAMP,
    actual_arrival TIMESTAMP,
    delay_days INTEGER DEFAULT 0
);

-- Replenishment purchase orders raised by the (s,Q) policy. Simulated: DataCo/Olist have no stock data.
CREATE TABLE IF NOT EXISTS replenishment_orders (
    po_id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id TEXT,
    warehouse_id TEXT,
    supplier_id TEXT,
    qty INTEGER,
    order_date TEXT,
    promised_arrival TEXT,
    expected_arrival TEXT,
    actual_arrival TEXT,
    status TEXT
);

-- Key/value store for the streaming pipeline (simulated clock, counters).
CREATE TABLE IF NOT EXISTS pipeline_state (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_type TEXT,
    severity TEXT,
    product_id TEXT,
    warehouse_id TEXT,
    supplier_id TEXT,
    message TEXT,
    created_at TIMESTAMP,
    is_read INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS forecasts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id TEXT,
    warehouse_id TEXT,
    forecast_date TEXT,
    predicted_demand REAL,
    lower_bound REAL,
    upper_bound REAL,
    created_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS m5_forecasts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT,
    cat_id TEXT,
    dept_id TEXT,
    store_id TEXT,
    state_id TEXT,
    forecast_date TEXT,
    actual_demand REAL,
    predicted_demand REAL,
    baseline_demand REAL,
    lower_bound REAL,
    upper_bound REAL,
    model_type TEXT DEFAULT 'ridge_regression'
);

CREATE INDEX IF NOT EXISTS idx_orders_oid ON orders(order_id);
CREATE INDEX IF NOT EXISTS idx_orders_pid ON orders(product_id);
CREATE INDEX IF NOT EXISTS idx_orders_wid ON orders(warehouse_id);
CREATE INDEX IF NOT EXISTS idx_orders_sid ON orders(supplier_id);
CREATE INDEX IF NOT EXISTS idx_orders_dt ON orders(order_date);
CREATE INDEX IF NOT EXISTS idx_orders_st ON orders(status);
CREATE INDEX IF NOT EXISTS idx_shipments_oid ON shipments(order_id);
CREATE INDEX IF NOT EXISTS idx_shipments_delay ON shipments(delay_days);
CREATE INDEX IF NOT EXISTS idx_demand_pwd ON demand_history(product_id, warehouse_id, date);
CREATE INDEX IF NOT EXISTS idx_inventory_pw ON inventory(product_id, warehouse_id);
CREATE INDEX IF NOT EXISTS idx_po_pw ON replenishment_orders(product_id, warehouse_id, status);
CREATE INDEX IF NOT EXISTS idx_m5_item ON m5_forecasts(item_id, store_id);
"""

def _to_db2_ddl(stmt):
    """Translate a SQLite DDL statement to valid IBM Db2 LUW DDL."""
    import re
    s = stmt.strip()
    s = re.sub(r"CREATE TABLE IF NOT EXISTS\s+", "CREATE TABLE ", s, flags=re.IGNORECASE)
    s = re.sub(r"CREATE INDEX IF NOT EXISTS\s+", "CREATE INDEX ", s, flags=re.IGNORECASE)
    s = s.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY")
    s = re.sub(r"\bTEXT PRIMARY KEY\b", "VARCHAR(128) NOT NULL PRIMARY KEY", s)
    s = re.sub(r"\bmessage TEXT\b", "message VARCHAR(2000)", s)
    s = re.sub(r"\bTEXT\b", "VARCHAR(255)", s)
    s = re.sub(r"\bREAL\b", "DOUBLE", s)
    return s


_REQUIRED_TABLES = frozenset({
    "products", "warehouses", "suppliers", "inventory", "orders",
    "demand_history", "shipments", "replenishment_orders",
    "pipeline_state", "alerts", "forecasts", "m5_forecasts",
})
_REQUIRED_INDEXES = frozenset({
    "idx_orders_oid", "idx_orders_pid", "idx_orders_wid", "idx_orders_sid",
    "idx_orders_dt", "idx_orders_st", "idx_shipments_oid", "idx_shipments_delay",
    "idx_demand_pwd", "idx_inventory_pw", "idx_po_pw", "idx_m5_item",
})
_REQUIRED_INVENTORY_COLUMNS = frozenset({
    "supplier_id", "lead_time_days", "reorder_point", "reorder_qty",
    "lost_sales_units", "stockout_days",
})


def is_db_initialized():
    """Fast read-only check so dashboard startup avoids opening write transactions on ready local DBs."""
    if is_cloud() or not os.path.exists(DB_PATH):
        return False
    conn = None
    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=5)
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if not _REQUIRED_TABLES.issubset(tables):
            return False
        indexes = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")
        }
        if not _REQUIRED_INDEXES.issubset(indexes):
            return False
        inv_cols = {row[1] for row in conn.execute('PRAGMA table_info("inventory")')}
        return _REQUIRED_INVENTORY_COLUMNS.issubset(inv_cols)
    except Exception:
        return False
    finally:
        if conn is not None:
            conn.close()


def init_db():
    """Initialize all tables (SQLite executescript; Db2 text execution)."""
    try:
        if is_cloud():
            sa = _get_sqlalchemy()
            engine = _get_engine()
            with engine.begin() as conn:
                for stmt in SCHEMA_SQL.strip().split(";"):
                    stmt = stmt.strip()
                    # Strip leading SQL line comments cleanly before sending statement
                    lines = [ln for ln in stmt.splitlines() if not ln.strip().startswith("--")]
                    clean_stmt = "\n".join(lines).strip()
                    if not clean_stmt:
                        continue
                    try:
                        conn.execute(sa.text(_to_db2_ddl(clean_stmt)))
                    except Exception as e:
                        msg = str(e).lower()
                        if any(tok in msg for tok in ("already exists", "sql0601n", "42710", "already defined")):
                            continue
                        raise
        else:
            conn = sqlite3.connect(DB_PATH, timeout=30)
            try:
                conn.executescript(SCHEMA_SQL)
                inventory_columns = {
                    row[1] for row in conn.execute('PRAGMA table_info("inventory")')
                }
                additions = {
                    "supplier_id": "TEXT",
                    "lead_time_days": "REAL",
                    "reorder_point": "INTEGER",
                    "reorder_qty": "INTEGER",
                    # These cannot be reconstructed for databases created before
                    # the simulation tracked them, so legacy rows remain NULL.
                    "lost_sales_units": "INTEGER",
                    "stockout_days": "INTEGER",
                }
                for column, definition in additions.items():
                    if column not in inventory_columns:
                        conn.execute(f'ALTER TABLE inventory ADD COLUMN "{column}" {definition}')

                # Restore inventory metadata only where it can be derived from
                # existing order, supplier, and product records using single-pass joins.
                if conn.execute("SELECT 1 FROM inventory WHERE supplier_id IS NULL LIMIT 1").fetchone():
                    conn.execute("""
                        WITH ranked AS (
                            SELECT o.product_id, o.warehouse_id, o.supplier_id,
                                   ROW_NUMBER() OVER (
                                       PARTITION BY o.product_id, o.warehouse_id
                                       ORDER BY COUNT(*) DESC, o.supplier_id ASC
                                   ) AS rn
                            FROM orders o
                            WHERE o.supplier_id IS NOT NULL
                            GROUP BY o.product_id, o.warehouse_id, o.supplier_id
                        )
                        UPDATE inventory
                        SET supplier_id = ranked.supplier_id
                        FROM ranked
                        WHERE inventory.product_id = ranked.product_id
                          AND inventory.warehouse_id = ranked.warehouse_id
                          AND inventory.supplier_id IS NULL
                          AND ranked.rn = 1
                    """)
                if conn.execute(
                    "SELECT 1 FROM inventory WHERE lead_time_days IS NULL AND supplier_id IS NOT NULL LIMIT 1"
                ).fetchone():
                    conn.execute("""
                        UPDATE inventory
                        SET lead_time_days = s.avg_lead_days
                        FROM suppliers s
                        WHERE s.supplier_id = inventory.supplier_id
                          AND inventory.lead_time_days IS NULL
                          AND inventory.supplier_id IS NOT NULL
                    """)
                if conn.execute("SELECT 1 FROM inventory WHERE reorder_point IS NULL LIMIT 1").fetchone():
                    conn.execute("""
                        UPDATE inventory
                        SET reorder_point = p.reorder_point
                        FROM products p
                        WHERE p.product_id = inventory.product_id
                          AND inventory.reorder_point IS NULL
                    """)
                if conn.execute("SELECT 1 FROM inventory WHERE reorder_qty IS NULL LIMIT 1").fetchone():
                    conn.execute("""
                        UPDATE inventory
                        SET reorder_qty = p.reorder_qty
                        FROM products p
                        WHERE p.product_id = inventory.product_id
                          AND inventory.reorder_qty IS NULL
                    """)
                conn.commit()
            finally:
                conn.close()
        print("Database initialized successfully.")
    except Exception as e:
        print(f"[DB] Init error: {e}")
        raise

