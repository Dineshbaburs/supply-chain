"""
IBM Supply Chain Intelligence Platform
setup_db2.py

Loads clean IBM supply chain datasets (DataCo + Olist) into IBM Db2 (or SQLite).
Usage:  python setup_db2.py
"""
import os, sys
import pandas as pd
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def print_risk_diagnostics(risk_df):
    if risk_df is None or risk_df.empty:
        print("No risk data available.")
        return

    print("\n===== OVERALL RISK DISTRIBUTION =====")
    dist = (risk_df["risk_category"].value_counts()
            .reindex(["CRITICAL", "HIGH", "MEDIUM", "LOW"], fill_value=0)
            .rename_axis("Risk Category").reset_index(name="SKU Locations"))
    dist["Percentage"] = (dist["SKU Locations"] / len(risk_df) * 100).round(2)
    print(dist.to_string(index=False))

    def breakdown(col, title):
        print(f"\n===== {title} =====")
        g = (risk_df.groupby(col, dropna=False)
             .agg(total=("product_id", "size"),
                  critical=("risk_category", lambda x: (x == "CRITICAL").sum()),
                  high=("risk_category", lambda x: (x == "HIGH").sum()),
                  medium=("risk_category", lambda x: (x == "MEDIUM").sum()),
                  low=("risk_category", lambda x: (x == "LOW").sum()),
                  avg_demand=("avg_daily_demand", "mean"),
                  avg_stock=("available_stock", "mean"))
             .reset_index())
        # days_of_stock is 999 for no-demand items; use only items with demand
        dos = (risk_df[risk_df["avg_daily_demand"] > 0].groupby(col, dropna=False)["days_of_stock"]
               .mean().rename("avg_days_stock").reset_index())
        g = g.merge(dos, on=col, how="left")
        g["high_critical_pct"] = ((g["critical"] + g["high"]) / g["total"] * 100).round(2)
        print(g.sort_values("high_critical_pct", ascending=False).to_string(index=False))

    breakdown("category", "RISK BY PRODUCT CATEGORY")
    breakdown("warehouse_name", "RISK BY WAREHOUSE")

    print("\n===== DEMAND DATA COVERAGE =====")
    print(risk_df["demand_data_status"].value_counts(dropna=False))
    print("\n===== STOCKOUT PROBABILITY STATISTICS =====")
    print(risk_df["stockout_probability"].describe(percentiles=[0.25, 0.50, 0.75, 0.90, 0.95]))


def main():
    mode = os.getenv("DASHBOARD_MODE", "local").lower()
    print("=" * 60)
    print("  IBM SUPPLY CHAIN  -  Db2 Data Load")
    print("=" * 60)
    print(f"\nMode: {mode.upper()}")

    if mode != "cloud":
        print("\nTo load into IBM Db2:")
        print("  1. Set DASHBOARD_MODE=cloud in your .env")
        print("  2. Fill in DB2_HOST, DB2_DATABASE, DB2_USER, DB2_PASSWORD")
        print("  3. Re-run this script.\n")
        print("Running local SQLite setup instead...\n")

    # ingest_real_data.main() calls init_db() itself, so no separate init here.
    from data.ingest_real_data import main as ingest_real_data_main
    print("\n[1/4] Ingesting clean IBM datasets...")
    ingest_real_data_main()

    print("\n[2/4] Exporting raw CSVs for MQ streaming...")
    from pipeline.mq_publisher import export_raw_csvs
    export_raw_csvs()

    if mode == "cloud":
        print("\n[3/4] Verifying and syncing IBM Db2 tables...")
        from database.db_manager import init_db, execute_query, bulk_insert
        init_db()  # Ensure schema/PKs/indexes exist
        raw_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "raw")
        table_map = {
            "products.csv": "products",
            "orders.csv": "orders",
            "inventory.csv": "inventory",
            "shipments.csv": "shipments",
            "demand.csv": "demand_history",
            "suppliers.csv": "suppliers",
        }
        schema = os.getenv("DB2_SCHEMA", None)
        schema_prefix = f"{schema}." if schema else ""
        # Since [1/4] already writes all 9 ingested tables (including warehouses,
        # replenishment_orders, pipeline_state) directly to Db2 when mode=cloud,
        # only backfill from CSV if a table is unexpectedly empty.
        for fname, table in table_map.items():
            cnt_df = execute_query(f"SELECT COUNT(*) AS cnt FROM {schema_prefix}{table}")
            existing_rows = int(cnt_df["cnt"].iloc[0]) if not cnt_df.empty else 0
            if existing_rows > 0:
                print(f"  Verified {existing_rows:,} rows in {schema_prefix}{table}")
                continue
            fpath = os.path.join(raw_dir, fname)
            if not os.path.exists(fpath):
                print(f"  SKIP {fname} (not found)")
                continue
            df = pd.read_csv(fpath)
            df.columns = [c.lower().replace(" ", "_") for c in df.columns]
            bulk_insert(df, table, if_exists="append", chunksize=5000)
            print(f"  Backfilled {len(df):,} rows -> {schema_prefix}{table}")
        for aux_table in ("warehouses", "replenishment_orders", "pipeline_state"):
            cnt_df = execute_query(f"SELECT COUNT(*) AS cnt FROM {schema_prefix}{aux_table}")
            existing_rows = int(cnt_df["cnt"].iloc[0]) if not cnt_df.empty else 0
            print(f"  Verified {existing_rows:,} rows in {schema_prefix}{aux_table}")
    else:
        print("\n[3/4] Skipping Db2 load (local mode).")

    print("\n[4/4] Running forecasts, M5 benchmarks, risk analysis, and alerts...")
    from models.demand_forecast import run_all_forecasts
    run_all_forecasts(horizon=70)
    try:
        from models.m5_forecaster import precompute_m5_benchmarks
        precompute_m5_benchmarks(per_cat=5)
    except Exception as e:
        print(f"  M5 benchmark precomputation skipped: {e}")

    from models.stockout_risk import calculate_stockout_risk
    risk_df = calculate_stockout_risk()
    print_risk_diagnostics(risk_df)

    from alerts.alert_system import generate_alerts
    generate_alerts(stockout_df=risk_df if not risk_df.empty else None)

    print("\n" + "=" * 60)
    print("  SETUP COMPLETE! Launch dashboard:")
    print("  streamlit run dashboard/app.py")
    print("=" * 60)


if __name__ == "__main__":
    main()
