"""
pipeline/data_pipeline.py

Local (no-MQ) real-time pipeline: replays data/raw/stream_events.csv - the orders that arrived
AFTER the history cut-off - in strict date order, applying each one to the database through the
same StreamEngine the IBM MQ consumer uses. The cursor is stored in pipeline_state, so the
replay resumes where it stopped.

    python pipeline/data_pipeline.py --rate 20            # replay everything at 20 msgs/s
    python pipeline/data_pipeline.py --rate 5 --max 500
"""
import os
import sys
import time
import argparse
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database.db_manager import execute_query
from pipeline.stream_engine import StreamEngine

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STREAM_CSV = os.path.join(BASE_DIR, "data", "raw", "stream_events.csv")

_events = None
_engine = None


def _load_events():
    global _events
    if _events is None:
        if not os.path.exists(STREAM_CSV):
            raise FileNotFoundError(f"{STREAM_CSV} not found - run `python setup.py` first.")
        df = pd.read_csv(STREAM_CSV)
        _events = df.sort_values("order_date", kind="stable").reset_index(drop=True)
    return _events


def get_engine():
    global _engine
    if _engine is None:
        _engine = StreamEngine()
    return _engine


def refresh_analytics():
    """Recompute stockout risk and regenerate alerts (called every few hundred events)."""
    from models.stockout_risk import calculate_stockout_risk
    from alerts.alert_system import generate_alerts
    risk = calculate_stockout_risk(verbose=False)
    generate_alerts(stockout_df=risk if not risk.empty else None)


def simulate_pipeline_tick(batch=5):
    """Apply the next `batch` stream events. Returns a list of change descriptions ([] when done)."""
    ev = _load_events()
    eng = get_engine()
    start = eng.processed
    changes = []
    for _, row in ev.iloc[start:start + batch].iterrows():
        changes.append(eng.apply_event(row.to_dict(), advance_cursor_on_dup=True))
    return changes


def run_pipeline_loop(rate_hz=10.0, max_events=None, analytics_every=250):
    ev = _load_events()
    eng = get_engine()
    total = len(ev)
    todo = total - eng.processed if max_events is None else min(max_events, total - eng.processed)
    print(f"[PIPELINE] {eng.processed:,}/{total:,} events already applied; replaying {todo:,} at {rate_hz}/s "
          f"(simulated clock: {eng.sim_date.date() if eng.sim_date is not None else 'n/a'})")
    done = 0
    t0 = time.time()
    while done < todo:
        for msg in simulate_pipeline_tick(batch=1):
            if done % 50 == 0:
                print(f"  [{eng.sim_date.date()}] {msg}")
        done += 1
        if done % analytics_every == 0:
            refresh_analytics()
        if rate_hz:
            time.sleep(1.0 / rate_hz)
    refresh_analytics()
    print(f"[PIPELINE] Applied {done:,} events in {time.time()-t0:.1f}s. Stats: {eng.stats}")


def get_pipeline_stats():
    """Order counts by lifecycle status."""
    return execute_query("SELECT status, COUNT(*) as count FROM orders GROUP BY status")


def get_pipeline_state():
    df = execute_query("SELECT key, value FROM pipeline_state")
    return dict(zip(df["key"], df["value"])) if not df.empty else {}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rate", type=float, default=10.0, help="events per second (0 = as fast as possible)")
    ap.add_argument("--max", type=int, default=None, help="stop after N events")
    a = ap.parse_args()
    run_pipeline_loop(rate_hz=a.rate, max_events=a.max)
