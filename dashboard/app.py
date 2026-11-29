import streamlit as st
from datetime import datetime, timedelta
import os, sys, time, subprocess, warnings
warnings.filterwarnings("ignore")

#        Page Config (must run before heavy imports so browser updates immediately)
st.set_page_config(
    page_title="IBM Supply Chain Intelligence",
    page_icon="https://upload.wikimedia.org/wikipedia/commons/5/51/IBM_logo.svg",
    layout="wide",
    initial_sidebar_state="expanded"
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

#        IBM Carbon Design System Palette                                                                                                                            
IBM_BLUE        = "#0f62fe"
IBM_BLUE_DARK   = "#0043ce"
IBM_BLUE_LIGHT  = "#4589ff"
IBM_CYAN        = "#1192e8"
IBM_TEAL        = "#009d9a"
IBM_GREEN       = "#24a148"
IBM_RED         = "#da1e28"
IBM_ORANGE      = "#ff832b"
IBM_YELLOW      = "#f1c21b"
IBM_PURPLE      = "#8a3ffc"
IBM_DARK        = "#161616"
IBM_GRAY_90     = "#262626"
IBM_GRAY_80     = "#393939"
IBM_GRAY_70     = "#525252"
IBM_GRAY_60     = "#6f6f6f"
IBM_GRAY_30     = "#c6c6c6"
IBM_GRAY_10     = "#f4f4f4"
IBM_WHITE       = "#ffffff"

PLOTLY_TEMPLATE = dict(
    layout=dict(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="IBM Plex Sans, Arial, sans-serif", size=12),
        title=dict(font=dict(size=14, family="IBM Plex Sans, Arial, sans-serif")),
        xaxis=dict(gridcolor="rgba(128,128,128,0.18)", linecolor="rgba(128,128,128,0.25)"),
        yaxis=dict(gridcolor="rgba(128,128,128,0.18)", linecolor="rgba(128,128,128,0.25)"),
        legend=dict(bgcolor="rgba(128,128,128,0.08)", bordercolor="rgba(128,128,128,0.2)"),
        margin=dict(t=48, b=24, l=16, r=16),
    )
)

STATUS_COLORS = {
    "Delivered":  IBM_GREEN,
    "In Transit": IBM_BLUE,
    "Delayed":    IBM_RED,
    "Processing": IBM_YELLOW,
    "Cancelled":  IBM_GRAY_60,
}

RISK_COLORS = {
    "CRITICAL": IBM_RED,
    "HIGH":     IBM_ORANGE,
    "MEDIUM":   IBM_YELLOW,
    "LOW":      IBM_GREEN,
}

#        IBM Carbon CSS                                                                                                                                                                                     
st.markdown("""
<style>
  @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@300;400;500;600;700&family=IBM+Plex+Mono:wght@400;500&display=swap');

  html, body, [class*="css"] {
    font-family: 'IBM Plex Sans', Arial, sans-serif !important;
  }

  /* Top Header Bar */
  header[data-testid="stHeader"] {
    background-color: transparent !important;
  }

  /* Sidebar */
  section[data-testid="stSidebar"] {
    border-right: 1px solid rgba(128,128,128,0.2) !important;
  }
  section[data-testid="stSidebar"] .stSelectbox label,
  section[data-testid="stSidebar"] .stDateInput label {
    font-size: 0.75rem !important;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    opacity: 0.75;
  }
  /* Sidebar selectboxes — theme-adaptive */
  section[data-testid="stSidebar"] [data-baseweb="select"] > div {
    background-color: rgba(128,128,128,0.08) !important;
    border: 1px solid rgba(128,128,128,0.25) !important;
    border-radius: 4px !important;
    color: inherit !important;
  }
  section[data-testid="stSidebar"] [data-baseweb="select"] * {
    color: inherit !important;
  }
  section[data-testid="stSidebar"] [data-testid="stSelectbox"] .react-aria-ComboBox [role="group"] {
    background-color: rgba(128,128,128,0.08) !important;
    border: 1px solid rgba(128,128,128,0.25) !important;
    border-radius: 4px !important;
  }
  section[data-testid="stSidebar"] [data-testid="stSelectbox"] .react-aria-ComboBox input[role="combobox"] {
    background-color: transparent !important;
    border: 0 !important;
    color: inherit !important;
  }
  section[data-testid="stSidebar"] [data-testid="stSelectbox"] .react-aria-ComboBox input[role="combobox"]::placeholder {
    color: inherit !important;
    opacity: 0.5;
  }
  section[data-testid="stSidebar"] [data-testid="stSelectbox"] .react-aria-ComboBox button,
  section[data-testid="stSidebar"] [data-testid="stSelectbox"] .react-aria-ComboBox svg {
    background-color: transparent !important;
    color: inherit !important;
    fill: currentColor !important;
  }

  /* Sidebar date range — theme-adaptive */
  section[data-testid="stSidebar"] div[data-testid="stDateInput"] {
    background-color: transparent !important;
  }
  section[data-testid="stSidebar"] div[data-testid="stDateInput"] [data-baseweb="input"],
  section[data-testid="stSidebar"] div[data-testid="stDateInput"] [data-testid="stDateInputField"] {
    background-color: rgba(128,128,128,0.08) !important;
    border: 1px solid rgba(128,128,128,0.25) !important;
    border-radius: 4px !important;
    color: inherit !important;
  }
  section[data-testid="stSidebar"] div[data-testid="stDateInput"] [data-baseweb="input"] *,
  section[data-testid="stSidebar"] div[data-testid="stDateInput"] [data-testid="stDateInputField"] * {
    background-color: transparent !important;
    color: inherit !important;
  }
  section[data-testid="stSidebar"] div[data-testid="stDateInput"] input,
  section[data-testid="stSidebar"] div[data-testid="stDateInput"] [data-testid="hidden-dateinput-container"] input {
    color: inherit !important;
    font-family: 'IBM Plex Mono', monospace !important;
    font-size: 0.82rem !important;
  }
  section[data-testid="stSidebar"] [data-testid="stDateInputCalendarButton"] {
    background-color: transparent !important;
    color: inherit !important;
  }
  section[data-testid="stSidebar"] [data-testid="stDateInput"] svg {
    fill: currentColor !important;
    color: inherit !important;
  }

  /* Dropdown menus — theme-adaptive */
  [role="listbox"] {
    background-color: var(--background-color, inherit) !important;
  }
  [role="option"] {
    background-color: transparent !important;
    color: inherit !important;
  }
  [role="option"]:hover,
  [role="option"][aria-selected="true"] {
    background-color: rgba(128,128,128,0.15) !important;
    color: inherit !important;
  }
  [data-baseweb="popover"] {
    border-radius: 4px !important;
    border: 1px solid rgba(128,128,128,0.25) !important;
  }

  /* Date-picker calendars — theme-adaptive */
  [data-baseweb="calendar"] {
    background-color: var(--background-color, inherit) !important;
    color: inherit !important;
  }
  [data-baseweb="calendar"] * {
    color: inherit !important;
  }
  [data-testid="stDateInputCalendar"] {
    background-color: var(--background-color, inherit) !important;
    border: 1px solid rgba(128,128,128,0.25) !important;
    color: inherit !important;
  }
  [data-testid="stDateInputCalendar"] * {
    color: inherit !important;
  }
  [data-testid="stDateInputCalendar"] button,
  [data-testid="stDateInputCalendar"] [role="button"] {
    background-color: transparent !important;
    color: inherit !important;
  }
  [data-testid="stDateInputCalendar"] button:hover,
  [data-testid="stDateInputCalendar"] [role="button"]:hover {
    background-color: rgba(128,128,128,0.15) !important;
  }
  [data-testid="stDateInputCalendar"] [role="button"][data-selected="true"] {
    background-color: #0F62FE !important;
    color: #FFFFFF !important;
  }
  section[data-testid="stSidebar"] [data-testid="stCheckbox"] input {
    accent-color: #0F62FE;
  }

  @media (max-width: 640px) {
    section[data-testid="stSidebar"] [data-baseweb="select"],
    section[data-testid="stSidebar"] [data-testid="stSelectbox"],
    section[data-testid="stSidebar"] [data-testid="stDateInput"],
    section[data-testid="stSidebar"] [data-testid="stSlider"] {
      width: 100% !important;
    }
    [role="listbox"] {
      max-width: calc(100vw - 2rem) !important;
    }
  }

  /* IBM Header Banner (Adaptive Blue Gradient) */
  .ibm-header {
    background: linear-gradient(135deg, #0043ce 0%, #0f62fe 60%, #1192e8 100%);
    padding: 20px 28px 16px 28px;
    border-radius: 0;
    margin: -1rem -1rem 1rem -1rem;
    display: flex; align-items: center; justify-content: space-between;
    border-bottom: 3px solid #4589ff;
  }
  .ibm-header-left { display: flex; align-items: center; gap: 18px; }
  .ibm-logo-box {
    background: #ffffff; color: #0043ce;
    font-size: 1.35rem; font-weight: 700; padding: 6px 14px;
    letter-spacing: -0.02em; border-radius: 2px;
    font-family: 'IBM Plex Sans', sans-serif;
  }
  .ibm-header-title {
    color: #ffffff; font-size: 1.25rem; font-weight: 600;
    letter-spacing: 0.01em; line-height: 1.2;
  }
  .ibm-header-sub {
    color: rgba(255,255,255,0.75); font-size: 0.75rem; font-weight: 400;
    margin-top: 2px; letter-spacing: 0.04em; text-transform: uppercase;
  }
  .ibm-header-right { color: rgba(255,255,255,0.8); font-size: 0.75rem; text-align: right; }
  .ibm-header-ts { font-family: 'IBM Plex Mono', monospace; font-size: 0.7rem; color: rgba(255,255,255,0.65); }

  /* Tabs */
  [data-testid="stTabs"] [role="tablist"] {
    border-bottom: 1px solid rgba(128,128,128,0.2) !important;
    gap: 0 !important; padding: 0 !important;
  }
  [data-testid="stTabs"] [role="tab"] {
    color: inherit !important;
    opacity: 0.7 !important;
    background: transparent !important;
    border: none !important; border-bottom: 3px solid transparent !important;
    padding: 12px 20px !important; font-size: 0.82rem !important;
    font-weight: 500 !important; text-transform: uppercase !important;
    letter-spacing: 0.06em !important; border-radius: 0 !important;
    transition: all 0.2s !important;
  }
  [data-testid="stTabs"] [role="tab"][aria-selected="true"] {
    opacity: 1 !important;
    border-bottom: 3px solid #0f62fe !important;
    background-color: rgba(15,98,254,0.08) !important;
  }
  [data-testid="stTabs"] [role="tab"]:hover {
    opacity: 1 !important;
    background-color: rgba(128,128,128,0.06) !important;
  }

  /* Metric Cards */
  [data-testid="stMetric"] {
    border-left: 3px solid #0f62fe !important;
    border-radius: 0;
    padding: 14px 16px !important;
    background: rgba(128,128,128,0.06);
    border: 1px solid rgba(128,128,128,0.15);
  }
  [data-testid="stMetricLabel"] { font-size: 0.72rem !important; text-transform: uppercase !important; letter-spacing: 0.08em !important; opacity: 0.75; }
  [data-testid="stMetricValue"] { color: inherit !important; font-size: 1.7rem !important; font-weight: 600 !important; font-family: 'IBM Plex Mono', monospace !important; }
  [data-testid="stMetricDelta"] { font-size: 0.75rem !important; }

  /* Section headers */
  .ibm-section {
    font-size: 0.7rem; font-weight: 600;
    text-transform: uppercase; letter-spacing: 0.12em;
    border-bottom: 1px solid rgba(128,128,128,0.25); padding-bottom: 6px;
    margin: 20px 0 12px 0; opacity: 0.8;
  }

  /* Cards */
  .kpi-card {
    background: rgba(128,128,128,0.06);
    border: 1px solid rgba(128,128,128,0.15);
    padding: 14px 16px; margin: 4px 0;
  }
  .kpi-label {
    font-size: 0.68rem; opacity: 0.75;
    text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 4px;
  }
  .insight-card {
    background: rgba(128,128,128,0.06);
    border: 1px solid rgba(128,128,128,0.15);
    border-left: 4px solid #0f62fe;
    padding: 14px; margin: 6px 0; border-radius: 0;
  }

  /* Alert cards */
  .alert-card {
    padding: 10px 14px; border-radius: 0;
    margin: 4px 0; font-size: 0.82rem;
    border-left: 4px solid;
    font-family: 'IBM Plex Sans', sans-serif;
  }
  .alert-CRITICAL { background: rgba(218,30,40,0.12); border-color: #da1e28; }
  .alert-HIGH     { background: rgba(255,131,43,0.12); border-color: #ff832b; }
  .alert-MEDIUM   { background: rgba(241,194,27,0.10); border-color: #f1c21b; }
  .alert-LOW      { background: rgba(36,161,72,0.10);  border-color: #24a148; }

  /* Bottleneck cards */
  .bottleneck-card {
    background: rgba(218,30,40,0.08);
    border: 1px solid rgba(218,30,40,0.3);
    border-left: 4px solid #da1e28;
    padding: 10px 14px; margin: 4px 0;
    font-size: 0.82rem;
  }

  /* DataFrames */
  [data-testid="stDataFrame"] { border: 1px solid rgba(128,128,128,0.2); border-radius: 0; }

  /* Buttons */
  .stButton > button {
    background: #0f62fe !important; color: #ffffff !important;
    border: 1px solid #0043ce !important; border-radius: 0 !important;
    font-family: 'IBM Plex Sans', sans-serif !important;
    font-size: 0.82rem !important; font-weight: 500 !important;
    text-transform: uppercase !important; letter-spacing: 0.04em !important;
    padding: 8px 20px !important;
  }
  .stButton > button:hover { background: #0043ce !important; }

  .stDownloadButton > button {
    background: transparent !important; color: #0f62fe !important;
    border: 1px solid #0f62fe !important; border-radius: 0 !important;
    font-size: 0.82rem !important; font-weight: 500 !important;
  }

  /* Expander */
  [data-testid="stExpander"] {
    background: rgba(128,128,128,0.06) !important;
    border: 1px solid rgba(128,128,128,0.15) !important;
    border-radius: 0 !important;
  }
  [data-testid="stExpander"] summary { color: inherit !important; font-weight: 500 !important; }

  /* Divider */
  hr { border-color: rgba(128,128,128,0.2) !important; }

  .ibm-footer {
    margin-top: 40px; padding: 16px 0;
    border-top: 1px solid rgba(128,128,128,0.2);
    font-size: 0.7rem; text-align: center; letter-spacing: 0.04em;
    opacity: 0.7;
  }
</style>
""", unsafe_allow_html=True)

#        IBM Header
ts = datetime.now().strftime("%Y-%m-%d  %H:%M:%S")
st.markdown(
    f'<div class="ibm-header">'
    f'<div class="ibm-header-left">'
    f'<div class="ibm-logo-box">IBM</div>'
    f'<div>'
    f'<div class="ibm-header-title">Supply Chain Intelligence Platform</div>'
    f'<div class="ibm-header-sub">Predictive Analytics &amp; Real-Time Visibility</div>'
    f'</div>'
    f'</div>'
    f'<div class="ibm-header-right">'
    f'<div style="color:rgba(255,255,255,0.9);font-weight:500;font-size:0.8rem;">ENTERPRISE EDITION</div>'
    f'<div class="ibm-header-ts">{ts}</div>'
    f'<div style="color:rgba(255,255,255,0.5);font-size:0.68rem;margin-top:2px;">LIVE &middot; AUTO-REFRESH ENABLED</div>'
    f'</div>'
    f'</div>',
    unsafe_allow_html=True
)

import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go

from database.db_manager import execute_query, init_db, is_db_initialized, sql_limit
from pipeline.analytics import (
    get_kpi_summary, get_shipment_status, get_shipment_analytics, get_demand_trends,
    get_lead_time_analysis, get_order_fulfillment_rate,
    get_supplier_performance, get_warehouse_utilization, get_actionable_insights,
    get_po_lead_time_summary
)
from alerts.alert_system import get_active_alerts, get_alert_summary, generate_alerts
from models.stockout_risk import calculate_stockout_risk, detect_supply_chain_bottlenecks

@st.cache_resource
def initialize_database():
    if not is_db_initialized():
        init_db()

initialize_database()

#        DB Guard                                                                                                                                                                                                       
@st.cache_resource
def ensure_db():
    try:
        r = execute_query(f"SELECT 1 AS c FROM products {sql_limit(1)}")
        return not r.empty
    except Exception:
        return False

if not ensure_db():
    st.error("Database not initialised. Run:  `python setup.py`  then refresh.")
    st.stop()

#        Sidebar                                                                                                                                                                                                          
with st.sidebar:
    st.markdown(f"""
    <div style="padding:12px 0 16px 0; border-bottom:1px solid rgba(128,128,128,0.2); margin-bottom:16px;">
      <div style="font-size:0.65rem;opacity:0.7;text-transform:uppercase;letter-spacing:0.1em;margin-bottom:4px;">Navigation &amp; Filters</div>
      <div style="font-size:0.85rem;font-weight:600;">Control Panel</div>
    </div>
    """, unsafe_allow_html=True)

    @st.cache_data(ttl=300)
    def load_opts():
        p = execute_query("SELECT product_id,product_name,category FROM products ORDER BY product_name")
        w = execute_query("SELECT warehouse_id,warehouse_name,region FROM warehouses ORDER BY region")
        s = execute_query("SELECT supplier_id,supplier_name FROM suppliers ORDER BY supplier_name")
        r = execute_query("SELECT DISTINCT region FROM warehouses ORDER BY region")["region"].tolist()
        c = execute_query("SELECT DISTINCT category FROM products ORDER BY category")["category"].tolist()
        _mx = execute_query("SELECT MAX(order_date) as mx, MIN(order_date) as mn FROM orders")
        _ed = pd.to_datetime(_mx["mx"].iloc[0]).date() if (not _mx.empty and _mx["mx"].iloc[0]) else datetime.now().date()
        _sd = max(pd.to_datetime(_mx["mn"].iloc[0]).date(), _ed - timedelta(days=180)) if (not _mx.empty and _mx["mn"].iloc[0]) else _ed - timedelta(days=180)
        return p, w, s, r, c, _sd, _ed

    prod_df, wh_df, sup_df, regions, cats, start_d, end_d = load_opts()

    st.markdown(f"<div style='font-size:0.65rem;color:{IBM_GRAY_60};text-transform:uppercase;letter-spacing:0.1em;margin-bottom:4px;'>Region</div>", unsafe_allow_html=True)
    sel_region = st.selectbox("Region", ["All"] + regions, label_visibility="collapsed")
    st.markdown(f"<div style='font-size:0.65rem;color:{IBM_GRAY_60};text-transform:uppercase;letter-spacing:0.1em;margin-bottom:4px;margin-top:8px;'>Product Category</div>", unsafe_allow_html=True)
    sel_cat = st.selectbox("Category", ["All"] + cats, label_visibility="collapsed")

    po = prod_df if sel_cat == "All" else prod_df[prod_df["category"] == sel_cat]
    pl = ["All"] + po.apply(lambda r: f"{r['product_id']} | {r['product_name']}", axis=1).tolist()
    st.markdown(f"<div style='font-size:0.65rem;color:{IBM_GRAY_60};text-transform:uppercase;letter-spacing:0.1em;margin-bottom:4px;margin-top:8px;'>Product</div>", unsafe_allow_html=True)
    sel_prod_lbl = st.selectbox("Product", pl, label_visibility="collapsed")
    sel_prod = None if sel_prod_lbl == "All" else sel_prod_lbl.split(" | ")[0]

    wo = wh_df if sel_region == "All" else wh_df[wh_df["region"] == sel_region]
    wl = ["All"] + wo.apply(lambda r: f"{r['warehouse_id']} | {r['warehouse_name']}", axis=1).tolist()
    st.markdown(f"<div style='font-size:0.65rem;color:{IBM_GRAY_60};text-transform:uppercase;letter-spacing:0.1em;margin-bottom:4px;margin-top:8px;'>Warehouse</div>", unsafe_allow_html=True)
    sel_wh_lbl = st.selectbox("Warehouse", wl, label_visibility="collapsed")
    sel_wh = None if sel_wh_lbl == "All" else sel_wh_lbl.split(" | ")[0]

    sl = ["All"] + sup_df.apply(lambda r: f"{r['supplier_id']} | {r['supplier_name']}", axis=1).tolist()
    st.markdown(f"<div style='font-size:0.65rem;color:{IBM_GRAY_60};text-transform:uppercase;letter-spacing:0.1em;margin-bottom:4px;margin-top:8px;'>Supplier</div>", unsafe_allow_html=True)
    sel_sup_lbl = st.selectbox("Supplier", sl, label_visibility="collapsed")
    sel_sup = None if sel_sup_lbl == "All" else sel_sup_lbl.split(" | ")[0]

    st.markdown(f"<hr style='border-color:rgba(128,128,128,0.2);margin:16px 0;'>", unsafe_allow_html=True)
    st.markdown(f"<div style='font-size:0.65rem;color:{IBM_GRAY_60};text-transform:uppercase;letter-spacing:0.1em;margin-bottom:8px;'>Date Range</div>", unsafe_allow_html=True)
    date_start = st.date_input("From", value=start_d, label_visibility="collapsed") or start_d
    date_end   = st.date_input("To",   value=end_d,   label_visibility="collapsed") or end_d
    if date_start > date_end:
        st.sidebar.warning("Start date is after end date; swapped range.")
        date_start, date_end = date_end, date_start

    st.markdown(f"<hr style='border-color:rgba(128,128,128,0.2);margin:16px 0;'>", unsafe_allow_html=True)
    st.markdown(f"<div style='font-size:0.65rem;color:{IBM_GRAY_60};text-transform:uppercase;letter-spacing:0.1em;margin-bottom:8px;'>Live Pipeline</div>", unsafe_allow_html=True)

    @st.cache_resource
    def _replayer():
        return {"proc": None}
    _rp = _replayer()
    _running = _rp["proc"] is not None and _rp["proc"].poll() is None
    rate = st.slider("Replay speed (orders/sec)", 1, 100, 20, disabled=_running)
    pc1, pc2 = st.columns(2)
    if pc1.button("Start", disabled=_running):
        _stream_csv = os.path.join(BASE_DIR, "data", "raw", "stream_events.csv")
        if not os.path.exists(_stream_csv):
            st.sidebar.warning("Stream CSV not found (`data/raw/stream_events.csv`). Run `python setup.py` first.")
        else:
            _rp["proc"] = subprocess.Popen(
                [sys.executable, os.path.join(BASE_DIR, "pipeline", "data_pipeline.py"), "--rate", str(rate)],
                cwd=BASE_DIR)
            st.rerun()
    if pc2.button("Stop", disabled=not _running):
        _rp["proc"].terminate()
        _rp["proc"] = None
        st.rerun()
    st.caption("Replaying orders in date order" if _running else "Replay stopped (or run MQ publisher/consumer)")
    live_mode = st.checkbox("Auto-refresh dashboard", value=_running)
    live_every = st.slider("Refresh every (s)", 3, 30, 5) if live_mode else 5

    st.markdown(f"<hr style='border-color:rgba(128,128,128,0.2);margin:16px 0;'>", unsafe_allow_html=True)
    if st.button("Refresh Alerts"):
        with st.spinner("Regenerating alerts..."):
            generate_alerts()
        st.cache_data.clear()
        st.sidebar.success("Alerts updated.")
    if st.button("Clear Cache"):
        st.cache_data.clear()
        st.sidebar.success("Cache cleared.")

    st.markdown(f"""
    <div class="kpi-card" style="margin-top:32px;padding:12px;border-left:3px solid {IBM_BLUE};font-size:0.72rem;">
      <div style="font-weight:600;color:{IBM_BLUE};margin-bottom:4px;">DATA SOURCES</div>
      DataCo Smart Supply Chain<br/>
      Olist Brazilian E-Commerce<br/>
      M5 Forecasting (Walmart)
    </div>
    """, unsafe_allow_html=True)

#        Tabs                                                                                                                                                                                                                   
T = st.tabs([
    "OVERVIEW",
    "INVENTORY & RISK",
    "SHIPMENTS",
    "DEMAND FORECAST",
    "SUPPLIERS",
    "ALERTS",
    "INSIGHTS & REPORT",
])

# helper to apply IBM template
def apply_ibm(fig, height=360):
    fig.update_layout(**PLOTLY_TEMPLATE["layout"])
    fig.update_layout(height=height)
    return fig

#   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  
#  TAB 0  -  OVERVIEW
#   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  
with T[0]:
    @st.cache_data(ttl=60)
    def kpis():
        return get_kpi_summary()
    k = kpis()

    # Live pipeline status
    _ps = execute_query("SELECT key, value FROM pipeline_state")
    _ps = dict(zip(_ps["key"], _ps["value"])) if not _ps.empty else {}
    _tot = int(_ps.get("stream_total", 0) or 0)
    _done = int(_ps.get("stream_processed", 0) or 0)
    _po = execute_query("SELECT COUNT(*) AS n FROM replenishment_orders WHERE status='Open'")
    _ls = execute_query("SELECT COALESCE(SUM(lost_sales_units),0) AS u FROM inventory")
    st.markdown(f"<div class='ibm-section'>LIVE PIPELINE</div>", unsafe_allow_html=True)
    p1, p2, p3, p4 = st.columns(4)
    p1.metric("SIMULATED DATE", _ps.get("sim_date", "n/a"))
    p2.metric("ORDERS STREAMED", f"{_done:,} / {_tot:,}")
    p3.metric("OPEN PURCHASE ORDERS", int(_po["n"].iloc[0]) if not _po.empty else 0)
    p4.metric("LOST SALES (UNITS)", f"{int(_ls['u'].iloc[0]) if not _ls.empty else 0:,}")
    if _tot:
        st.progress(min(_done / _tot, 1.0))

    # KPI row 1
    c1,c2,c3,c4,c5,c6 = st.columns(6)
    c1.metric("INVENTORY VALUE",   f"${k.get('inventory_value',0):,.0f}")
    c2.metric("TOTAL UNITS",       f"{k.get('total_units',0):,}")
    c3.metric("ON-TIME RATE",      f"{k.get('on_time_rate',0):.1f}%",
              delta=f"{k.get('on_time_rate',0)-90:.1f}% vs 90% SLA")
    c4.metric("ACTIVE ALERTS",     k.get("active_alerts",0),
              delta=f"{k.get('critical_alerts',0)} critical", delta_color="inverse")
    c5.metric("IN TRANSIT",        k.get("in_transit",0))
    c6.metric("AVG DELAY (DAYS)",  f"{k.get('avg_delay_days',0):.1f}")

    st.markdown(f"<div class='ibm-section'>ORDER FLOW ANALYSIS</div>", unsafe_allow_html=True)
    col_l, col_r = st.columns([3, 2])

    with col_l:
        @st.cache_data(ttl=120)
        def weekly_orders(sd, ed):
            return get_order_fulfillment_rate(group_by="date", start_date=str(sd), end_date=str(ed))
        od = weekly_orders(date_start, date_end)
        if not od.empty:
            fig = px.area(od, x="week", y="count", color="status",
                         color_discrete_map=STATUS_COLORS,
                         title="Weekly Order Volume by Status")
            fig.update_traces(line_width=1.5)
            st.plotly_chart(apply_ibm(fig, 330), width='stretch')

    with col_r:
        @st.cache_data(ttl=120)
        def region_orders(sd, ed):
            return get_order_fulfillment_rate(group_by="region", start_date=str(sd), end_date=str(ed))
        rd = region_orders(date_start, date_end)
        if not rd.empty:
            rt = rd.groupby("region")["count"].sum().reset_index()
            fig2 = px.pie(rt, names="region", values="count", title="Orders by Region",
                         hole=0.55,
                         color_discrete_sequence=[IBM_BLUE, IBM_CYAN, IBM_TEAL, IBM_PURPLE, IBM_BLUE_LIGHT])
            fig2.update_traces(textposition="inside", insidetextorientation="auto", textfont_color=IBM_WHITE)
            st.plotly_chart(apply_ibm(fig2, 330), width='stretch')

    st.markdown(f"<div class='ibm-section'>WAREHOUSE UTILIZATION</div>", unsafe_allow_html=True)
    @st.cache_data(ttl=120)
    def wh_util():
        return get_warehouse_utilization()
    wu = wh_util()
    if not wu.empty:
        fig3 = go.Figure()
        colors = [IBM_RED if x > 90 else IBM_ORANGE if x > 70 else IBM_GREEN for x in wu["utilization_pct"]]
        fig3.add_bar(x=wu["warehouse_name"], y=wu["utilization_pct"],
                    marker_color=colors, name="Utilization %",
                    text=wu["utilization_pct"].round(1),
                    textposition="outside")
        fig3.add_hline(y=80, line_dash="dash", line_color=IBM_ORANGE, line_width=1.5,
                      annotation_text="80% threshold", annotation_font_color=IBM_ORANGE)
        fig3.update_layout(title="Distribution Center Capacity Utilization (%)",
                          xaxis_tickangle=20, showlegend=False)
        st.plotly_chart(apply_ibm(fig3, 300), width='stretch')

    # Summary stats bar
    del_cnt = k.get("delivered_orders", 0)
    tot_cnt = k.get("total_orders_30d", 1)
    del_pct = del_cnt / max(tot_cnt, 1) * 100
    st.markdown(f"""
    <div style="display:flex;gap:1px;margin:16px 0 4px 0;">
      <div style="flex:{del_pct};background:{IBM_GREEN};height:6px;border-radius:0;"></div>
      <div style="flex:{k.get('in_transit',0)/max(tot_cnt,1)*100};background:{IBM_BLUE};height:6px;"></div>
      <div style="flex:{k.get('delayed_orders',0)/max(tot_cnt,1)*100};background:{IBM_RED};height:6px;"></div>
      <div style="flex:2;background:rgba(128,128,128,0.2);height:6px;"></div>
    </div>
    <div style="display:flex;gap:20px;font-size:0.7rem;color:{IBM_GRAY_60};">
      <span style="color:{IBM_GREEN};"> -  Delivered {del_cnt:,}</span>
      <span style="color:{IBM_BLUE};"> -  In Transit {k.get('in_transit',0):,}</span>
      <span style="color:{IBM_RED};"> -  Delayed {k.get('delayed_orders',0):,}</span>
    </div>
    """, unsafe_allow_html=True)

#   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  
#  TAB 1  -  INVENTORY & RISK
#   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  
with T[1]:
    @st.cache_data(ttl=180)
    def risk_data():
        return calculate_stockout_risk(verbose=False)
    rdf = risk_data()

    if not rdf.empty:
        f = rdf.copy()
        if sel_prod:    f = f[f["product_id"]   == sel_prod]
        if sel_wh:      f = f[f["warehouse_id"] == sel_wh]
        if sel_sup:     f = f[f["supplier_id"] == sel_sup]
        if sel_region != "All": f = f[f["region"] == sel_region]
        if sel_cat    != "All": f = f[f["category"] == sel_cat]

        st.markdown(f"<div class='ibm-section'>STOCKOUT RISK SUMMARY</div>", unsafe_allow_html=True)
        c1,c2,c3,c4,c5 = st.columns(5)
        c1.metric("CRITICAL",    len(f[f["risk_category"]=="CRITICAL"]))
        c2.metric("HIGH",        len(f[f["risk_category"]=="HIGH"]))
        c3.metric("MEDIUM",      len(f[f["risk_category"]=="MEDIUM"]))
        c4.metric("NEED REORDER",int(f["needs_replenishment"].sum()))
        c5.metric("SKU-LOCATIONS", len(f))


        col_a, col_b = st.columns([3, 2])

        # STOCKOUT PROBABILITY MATRIX
        with col_a:
            st.markdown(
                "<div class='ibm-section'>STOCKOUT PROBABILITY MATRIX</div>",
                unsafe_allow_html=True
            )

            scatter_df = f.copy()

            # Sort by probability so the most important records
            # are included if the dataset is large.
            scatter_df = scatter_df.sort_values(
                "stockout_probability",
                ascending=False
            ).head(300)
            scatter_df["size_metric"] = pd.to_numeric(
                scatter_df["stock_level"], errors="coerce"
            ).fillna(0).clip(lower=0)

            fig_r = px.scatter(
                scatter_df,
                x="days_of_stock",
                y="stockout_probability",
                color="risk_category",
                size="size_metric",
                hover_data=[
                    "product_name",
                    "warehouse_name",
                    "stock_level",
                    "avg_daily_demand",
                    "category"
                ],
                color_discrete_map=RISK_COLORS,
                labels={
                    "days_of_stock": "Days of Stock",
                    "stockout_probability": "Stockout Probability",
                    "risk_category": "Risk Level",
                    "stock_level": "Stock Units",
                    "size_metric": "Stock Units",
                }
            )

            fig_r.update_layout(
                title={
                    "text": "Stockout Probability vs Days of Stock",
                    "x": 0.02,
                    "xanchor": "left"
                },
                xaxis_title="Days of Stock",
                yaxis_title="Stockout Probability",
                yaxis=dict(tickformat=".0%")
            )

            fig_r.add_vline(
                x=7,
                line_dash="dash",
                line_color=IBM_RED,
                annotation_text="7-day critical",
                annotation_position="bottom right"
            )

            fig_r.add_vline(
                x=14,
                line_dash="dash",
                line_color=IBM_ORANGE,
                annotation_text="14-day warning",
                annotation_position="top right"
            )

            fig_r.add_hline(
                y=0.7,
                line_dash="dot",
                line_color=IBM_RED,
                annotation_text="70% critical threshold"
            )

            st.plotly_chart(
                apply_ibm(fig_r, 400),
                width="stretch"
            )

        # RISK DISTRIBUTION
        with col_b:
            st.markdown(
                "<div class='ibm-section'>RISK DISTRIBUTION</div>",
                unsafe_allow_html=True
            )

            risk_order = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]

            rc = f["risk_category"].value_counts()

            rl = [
                level for level in risk_order
                if level in rc.index
            ]

            rv = [int(rc[level]) for level in rl]
            rcolors = [RISK_COLORS[level] for level in rl]

            fig_d = go.Figure(
                go.Pie(
                    labels=rl,
                    values=rv,
                    hole=0.6,
                    marker_colors=rcolors,
                    textposition="inside",
                    insidetextorientation="auto",
                    textfont_color=IBM_WHITE,
                    textinfo="percent",
                    hovertemplate=(
                        "%{label}<br>"
                        "Count: %{value}<br>"
                        "Share: %{percent}"
                        "<extra></extra>"
                    )
                )
            )

            fig_d.update_layout(
                title={
                    "text": "Inventory Risk Category Distribution",
                    "x": 0.02,
                    "xanchor": "left"
                },
                annotations=[
                    dict(
                        text=f"{len(f)}<br>SKU-Locations",
                        x=0.5,
                        y=0.5,
                        font_size=14,
                        font_color=IBM_GRAY_60,
                        showarrow=False
                    )
                ],
                legend=dict(
                    orientation="h",
                    yanchor="bottom",
                    y=-0.15
                )
            )

            st.plotly_chart(
                apply_ibm(fig_d, 360),
                width="stretch"
            )

            # MINI RISK LEGEND
            for level, color in RISK_COLORS.items():
                cnt = int((f["risk_category"] == level).sum())
                pct = cnt / max(len(f), 1) * 100

                st.markdown(
                    f"""
                    <div style="
                        display:flex;
                        justify-content:space-between;
                        align-items:center;
                        padding:4px 0;
                        border-bottom:1px solid rgba(128,128,128,0.2);
                        font-size:0.78rem;
                    ">
                        <span style="color:{color};font-weight:600;">
                            {level}
                        </span>
                        <span style="
                            color:inherit;
                            font-family:'IBM Plex Mono',monospace;
                        ">
                            {cnt:,} ({pct:.1f}%)
                        </span>
                    </div>
                    """,
                    unsafe_allow_html=True
                )


        st.markdown(f"<div class='ibm-section'>STOCK LEVEL BY CATEGORY</div>", unsafe_allow_html=True)
        cat_s = f.groupby("category").agg(
            total_stock=("stock_level","sum"),
            avg_risk=("stockout_probability","mean"),
            critical=("risk_category", lambda x: (x=="CRITICAL").sum())
        ).reset_index()
        fig_c = px.bar(cat_s, x="category", y="total_stock", color="avg_risk",
                      color_continuous_scale=[[0,IBM_GREEN],[0.4,IBM_YELLOW],[0.7,IBM_ORANGE],[1,IBM_RED]],
                      text="critical",
                      labels={"total_stock":"Total Units","avg_risk":"Avg Risk","critical":"Critical SKUs"},
                      title="Inventory by Category | Color = Avg Stockout Risk")
        fig_c.update_traces(texttemplate="%{text} crit.", textposition="outside",
                           )
        st.plotly_chart(apply_ibm(fig_c, 300), width='stretch')

        st.markdown(f"<div class='ibm-section'>CRITICAL & HIGH RISK ITEMS</div>", unsafe_allow_html=True)
        crit = f[f["risk_category"].isin(["CRITICAL","HIGH"])].sort_values("stockout_probability", ascending=False).head(30)
        if not crit.empty:
            disp = ["product_name","category","warehouse_name","region","supplier_name","stock_level",
                   "incoming_stock","lead_time_days","days_of_stock","stockout_probability",
                   "risk_category","replenishment_qty"]
            st.dataframe(
                crit[disp].style
                    .format({"stockout_probability":"{:.1%}","days_of_stock":"{:.1f}",
                             "stock_level":"{:,}","replenishment_qty":"{:,}",
                             "incoming_stock":"{:,.0f}","lead_time_days":"{:.0f}"})
                    .map(lambda v: f"color:{IBM_RED};font-weight:700" if v=="CRITICAL"
                         else f"color:{IBM_ORANGE};font-weight:600" if v=="HIGH" else "",
                         subset=["risk_category"]),
                width='stretch', height=380
            )

        # GAP FIX: Inventory Trend Chart
        st.markdown(f"<div class='ibm-section'>INVENTORY TREND — STOCK LEVELS BY CATEGORY</div>", unsafe_allow_html=True)
        @st.cache_data(ttl=180)
        def load_inv_trend():
            inv_trend_q = """
                SELECT p.category, SUM(i.stock_level) as total_stock
                FROM inventory i JOIN products p ON i.product_id=p.product_id
                GROUP BY p.category
                ORDER BY total_stock DESC
            """
            return execute_query(inv_trend_q)
        inv_trend = load_inv_trend()
        if not inv_trend.empty:
            fig_inv = px.bar(inv_trend, x="category", y="total_stock", color="category",
                            color_discrete_sequence=[IBM_BLUE, IBM_CYAN, IBM_TEAL, IBM_GREEN, IBM_PURPLE, IBM_ORANGE, IBM_YELLOW, IBM_BLUE_LIGHT],
                            title="Current Stock Levels by Product Category",
                            labels={"total_stock":"Total Units","category":"Category"})
            fig_inv.update_layout(showlegend=False)
            fig_inv.update_traces(text=inv_trend["total_stock"].apply(lambda x: f"{x:,.0f}"),
                                 textposition="outside")
            st.plotly_chart(apply_ibm(fig_inv, 300), width='stretch')

        # GAP FIX: Delay Impact Estimation
        st.markdown(f"<div class='ibm-section'>DELAY IMPACT ESTIMATION — OPERATIONAL RISK</div>", unsafe_allow_html=True)
        from models.stockout_risk import estimate_delay_impact
        @st.cache_data(ttl=180)
        def cached_delay_impact():
            return estimate_delay_impact()
        try:
            di_raw, _di_summary = cached_delay_impact()
            di_df = None
            if di_raw is not None and not di_raw.empty:
                di_df = (di_raw.merge(prod_df[["product_id", "product_name"]], on="product_id", how="left")
                         .groupby("product_name", as_index=False)
                         .agg(delay_days=("delay_days", "mean"), delayed_orders=("order_id", "count"))
                         .sort_values("delay_days", ascending=False))
            if di_df is not None and not di_df.empty:
                col_di1, col_di2 = st.columns([2, 1])
                with col_di1:
                    top_di = di_df.head(15)
                    fig_di = px.bar(top_di, x="product_name", y="delay_days",
                                   color="delay_days",
                                   color_continuous_scale=[[0,IBM_GREEN],[0.5,IBM_YELLOW],[1,IBM_RED]],
                                   title="Estimated Delay Days per Product (Top Delayed)",
                                   labels={"delay_days":"Delay (days)","product_name":"Product"})
                    fig_di.update_layout(showlegend=False, xaxis_tickangle=30)
                    st.plotly_chart(apply_ibm(fig_di, 320), width='stretch')
                with col_di2:
                    st.markdown(f"<div class='ibm-section'>IMPACT SUMMARY</div>", unsafe_allow_html=True)
                    total_delayed_orders = int(di_df["delayed_orders"].sum())
                    avg_delay = di_raw["delay_days"].mean()
                    worst = di_df.iloc[0] if not di_df.empty else None
                    st.markdown(f"""
                    <div style="padding:10px 0;border-bottom:1px solid rgba(128,128,128,0.2);">
                      <div style="font-size:0.65rem;color:{IBM_GRAY_60};text-transform:uppercase;">Delayed Shipments</div>
                      <div style="font-size:1.5rem;font-weight:700;color:{IBM_RED};font-family:'IBM Plex Mono',monospace;">{total_delayed_orders:,}</div>
                    </div>
                    <div style="padding:10px 0;border-bottom:1px solid rgba(128,128,128,0.2);">
                      <div style="font-size:0.65rem;color:{IBM_GRAY_60};text-transform:uppercase;">Avg Delay</div>
                      <div style="font-size:1.5rem;font-weight:700;color:{IBM_ORANGE};font-family:'IBM Plex Mono',monospace;">{avg_delay:.1f}d</div>
                    </div>
                    <div style="padding:10px 0;">
                      <div style="font-size:0.65rem;color:{IBM_GRAY_60};text-transform:uppercase;">Worst Product</div>
                      <div style="font-size:0.85rem;font-weight:600;color:{IBM_RED};margin-top:4px;">{worst['product_name'] if worst is not None else 'N/A'}</div>
                    </div>
                    """, unsafe_allow_html=True)
        except Exception as e:
            st.info(f"Delay impact data not available: {e}")
    else:
        st.info("No inventory records are available for stockout-risk analysis. Run the ingestion pipeline to load inventory and demand history.")

#   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  
#  TAB 2  -  SHIPMENTS
#   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  
with T[2]:
    @st.cache_data(ttl=120)
    def ships_analytics(pid, wid, reg, sid, sd, ed):
        return get_shipment_analytics(product_id=pid, warehouse_id=wid,
                                      region=reg if reg!="All" else None,
                                      supplier_id=sid, start_date=str(sd), end_date=str(ed))
    sa = ships_analytics(sel_prod, sel_wh, sel_region, sel_sup, date_start, date_end)
    sk = sa["kpis"]

    if sk["total"] > 0:
        st.markdown(f"<div class='ibm-section'>SHIPMENT PERFORMANCE</div>", unsafe_allow_html=True)
        c1,c2,c3,c4,c5 = st.columns(5)
        c1.metric("TOTAL SHIPMENTS",  f"{sk['total']:,}")
        c2.metric("DELIVERED",        f"{sk['delivered']:,}")
        c3.metric("IN TRANSIT",       f"{sk['in_transit']:,}")
        c4.metric("DELAYED",          f"{sk['delayed']:,}")
        c5.metric("AVG DELAY",        f"{sk['avg_delay']:.1f}d" if sk["avg_delay"] > 0 else "0d")

        col_l, col_r = st.columns([3,2])
        with col_l:
            st.markdown(f"<div class='ibm-section'>STATUS BY CARRIER</div>", unsafe_allow_html=True)
            cs = sa["by_carrier"]
            fig_c = px.bar(cs, x="carrier", y="count", color="status", barmode="stack",
                          color_discrete_map=STATUS_COLORS,
                          title="Shipment Status by Carrier")
            fig_c.update_layout(legend_title_text="Status")
            st.plotly_chart(apply_ibm(fig_c, 360), width='stretch')

        with col_r:
            st.markdown(f"<div class='ibm-section'>DELAY DISTRIBUTION</div>", unsafe_allow_html=True)
            dh = sa["delay_hist"]
            if not dh.empty:
                fig_h = go.Figure()
                fig_h.add_trace(go.Bar(x=dh["delay_days"], y=dh["count"],
                                       marker_color=IBM_RED,
                                       marker_line_color="rgba(128,128,128,0.4)",
                                       marker_line_width=0.5,
                                       opacity=0.85, name="Delay Days"))
                fig_h.update_layout(title="Delay Distribution (days)",
                                   xaxis_title="Delay (days)", yaxis_title="Frequency")
                st.plotly_chart(apply_ibm(fig_h, 360), width='stretch')

        st.markdown(f"<div class='ibm-section'>DELAY HEATMAP — REGION vs CARRIER</div>", unsafe_allow_html=True)
        hm = sa["heatmap"]
        if not hm.empty:
            hp = hm.pivot(index="destination_region", columns="carrier", values="delay_days").fillna(0)
            fig_hm = px.imshow(hp,
                              aspect="auto",
                              color_continuous_scale=[[0,IBM_GREEN],[0.3,IBM_YELLOW],[0.6,IBM_ORANGE],[1,IBM_RED]],
                              title="Average Delay Days: Region vs Carrier",
                              labels=dict(color="Avg Delay (days)"))
            fig_hm.update_traces(texttemplate="%{z:.1f}", textfont_color=IBM_WHITE)
            st.plotly_chart(apply_ibm(fig_hm, 280), width='stretch')
        else:
            st.info("No shipment delay heatmap data for the selected filters.")

        st.markdown(f"<div class='ibm-section'>LEAD TIME ANALYSIS</div>", unsafe_allow_html=True)
        @st.cache_data(ttl=120)
        def lt(sid, reg, sd, ed):
            return get_lead_time_analysis(supplier_id=sid, region=reg if reg!="All" else None,
                                         start_date=str(sd), end_date=str(ed))
        ldf = lt(sel_sup, sel_region, date_start, date_end)
        if not ldf.empty:
            tops = ldf["supplier_name"].value_counts().head(8).index.tolist()
            fig_lt = px.box(ldf[ldf["supplier_name"].isin(tops)],
                           x="supplier_name", y="actual_lead_days",
                           color="supplier_name",
                           title="Lead Time Distribution by Supplier",
                           labels={"actual_lead_days":"Lead Days"})
            fig_lt.update_layout(showlegend=False, xaxis_tickangle=25)
            st.plotly_chart(apply_ibm(fig_lt, 350), width='stretch')

        st.markdown(f"<div class='ibm-section'>DELAYED ORDERS — TOP 20</div>", unsafe_allow_html=True)
        dtbl = sa["top_delayed"]
        if not dtbl.empty:
            show = ["shipment_id","product_name","supplier_name","destination_region",
                   "carrier","delay_days","estimated_arrival","order_date"]
            st.dataframe(
                dtbl[show].style.map(
                    lambda v: f"color:{IBM_RED};font-weight:700" if isinstance(v, (int,float)) and v>=10 else "",
                    subset=["delay_days"]),
                width='stretch', height=320
            )
    else:
        st.info("No shipment data for the current filter selection.")

#   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  
#  TAB 3  -  DEMAND FORECAST
#   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  
with T[3]:
    fc_engine = st.radio(
        "DEMAND ANALYTICS ENGINE",
        ["SUPPLY CHAIN PRODUCTS (DataCo Smart Supply Chain)", "M5 WALMART COMPETITION BENCHMARK (Instruction #3)"],
        horizontal=True,
        label_visibility="collapsed"
    )

    if fc_engine == "SUPPLY CHAIN PRODUCTS (DataCo Smart Supply Chain)":
        @st.cache_data(ttl=300)
        def dem(pid, wid, reg, sd, ed):
            return get_demand_trends(product_id=pid, warehouse_id=wid,
                                    region=reg if reg!="All" else None,
                                    start_date=str(sd), end_date=str(ed))
        ddf = dem(sel_prod, sel_wh, sel_region, date_start, date_end)

        if not ddf.empty:
            ddf["date"] = pd.to_datetime(ddf["date"])
            wk = ddf.groupby(pd.Grouper(key="date", freq="W"))["demand"].sum().reset_index()
            wk.columns = ["week","total_demand"]

            st.markdown(f"<div class='ibm-section'>DEMAND TREND ANALYSIS</div>", unsafe_allow_html=True)
            col_l, col_r = st.columns([3, 1])
            with col_l:
                fig_t = go.Figure()
                fig_t.add_scatter(x=wk["week"], y=wk["total_demand"],
                                 name="Weekly Demand", mode="lines+markers",
                                 line=dict(color=IBM_BLUE, width=2),
                                 marker=dict(color=IBM_BLUE_LIGHT, size=4))
                if len(wk) > 2:
                    from scipy.stats import linregress
                    xa = np.arange(len(wk))
                    sl2, ic, _, _, _ = linregress(xa, wk["total_demand"])
                    tv = sl2 * xa + ic
                    fig_t.add_scatter(x=wk["week"], y=tv, name="Trend",
                                     line=dict(color=IBM_ORANGE, dash="dash", width=1.5))
                fig_t.update_layout(title="Weekly Total Demand with Trend",
                                   legend_title_text="Series")
                st.plotly_chart(apply_ibm(fig_t, 360), width='stretch')

            with col_r:
                st.markdown(f"<div class='ibm-section'>STATISTICS</div>", unsafe_allow_html=True)
                stats = ddf["demand"].describe()
                std_val = 0.0 if pd.isna(stats["std"]) else stats["std"]
                metrics = [
                    ("AVG DAILY",  f"{stats['mean']:.1f}"),
                    ("PEAK DAILY", f"{stats['max']:.0f}"),
                    ("STD DEV",    f"{std_val:.1f}"),
                    ("TOTAL DAYS", str((ddf['date'].max()-ddf['date'].min()).days)),
                ]
                for lbl, val in metrics:
                    st.markdown(f"""<div style="padding:10px 0;border-bottom:1px solid rgba(128,128,128,0.2);">
                      <div style="font-size:0.65rem;color:{IBM_GRAY_60};text-transform:uppercase;letter-spacing:0.1em;">{lbl}</div>
                      <div style="font-size:1.3rem;font-weight:600;color:inherit;font-family:'IBM Plex Mono',monospace;">{val}</div>
                    </div>""", unsafe_allow_html=True)

            st.markdown(f"<div class='ibm-section'>CATEGORY DEMAND HEATMAP (LAST 12 WEEKS)</div>", unsafe_allow_html=True)
            cat_d = ddf.groupby(["date","category"])["demand"].sum().reset_index()
            cat_d["week"] = cat_d["date"].dt.to_period("W").astype(str)
            hm2 = cat_d.groupby(["category","week"])["demand"].sum().reset_index()
            last12 = sorted(hm2["week"].unique())[-12:]
            hm2f = hm2[hm2["week"].isin(last12)]
            if not hm2f.empty:
                hp3 = hm2f.pivot(index="category", columns="week", values="demand").fillna(0)
                fig_hm3 = px.imshow(hp3,
                                   aspect="auto",
                                   color_continuous_scale=[[0,"rgba(128,128,128,0.1)"],[0.5,IBM_BLUE],[1,IBM_CYAN]],
                                   title="Demand Intensity by Category",
                                   labels=dict(color="Units"))
                fig_hm3.update_traces(texttemplate="%{z:.0f}", textfont_size=9)
                st.plotly_chart(apply_ibm(fig_hm3, 320), width='stretch')

            st.markdown(f"<div class='ibm-section'>30-DAY PREDICTIVE DEMAND FORECAST & MODEL BENCHMARK (M5 METHODOLOGY)</div>", unsafe_allow_html=True)
            if sel_prod and sel_wh:
                from models.demand_forecast import forecast_with_metrics
                with st.spinner("Training models: Seasonal-Naive Baseline vs. Ridge Regression..."):
                    fc, fc_metrics = forecast_with_metrics(sel_prod, sel_wh, horizon=30)
                if fc is not None and not fc.empty:
                    hist = ddf.sort_values("date").tail(60).groupby("date")["demand"].sum().reset_index()
                    fc["forecast_date"] = pd.to_datetime(fc["forecast_date"])
                    fig_fc = go.Figure()
                    fig_fc.add_scatter(x=hist["date"], y=hist["demand"],
                                      name="Historical", line=dict(color=IBM_BLUE, width=2))
                    # CI shading
                    x_ci = pd.concat([fc["forecast_date"], fc["forecast_date"][::-1]])
                    y_ci = pd.concat([fc["upper_bound"],   fc["lower_bound"][::-1]])
                    fig_fc.add_scatter(x=x_ci, y=y_ci, fill="toself",
                                      fillcolor="rgba(15,98,254,0.12)",
                                      line=dict(color="rgba(0,0,0,0)"), name="95% CI")
                    fig_fc.add_scatter(x=fc["forecast_date"], y=fc["predicted_demand"],
                                      name="Ridge ML Forecast", mode="lines+markers",
                                      line=dict(color=IBM_ORANGE, dash="dash", width=2),
                                      marker=dict(size=5, color=IBM_ORANGE))
                    fig_fc.add_vline(x=str(ddf["date"].max()),
                                    line_dash="dot", line_color=IBM_GRAY_60,
                                    annotation_text="Today", annotation_font_color=IBM_GRAY_60)
                    prod_nm = sel_prod_lbl.split(" | ")[1] if " | " in sel_prod_lbl else sel_prod
                    wh_nm  = sel_wh_lbl.split(" | ")[1]  if " | " in sel_wh_lbl  else sel_wh
                    fig_fc.update_layout(title=f"30-Day Demand Forecast | {prod_nm} @ {wh_nm}",
                                        legend_title_text="Series")
                    st.plotly_chart(apply_ibm(fig_fc, 380), width='stretch')

                    # M5 Benchmark Comparison Card (Instruction 3 Compliance)
                    if fc_metrics:
                        st.markdown(f"<div class='ibm-section'>MODEL EVALUATION & BENCHMARK (M5 FORECASTING STANDARD)</div>", unsafe_allow_html=True)
                        m1, m2, m3 = st.columns(3)
                        with m1:
                            st.markdown(f"""
                            <div class="kpi-card" style="border-left:3px solid {IBM_GRAY_60};">
                              <div class="kpi-label">BASELINE MODEL (SEASONAL-NAIVE)</div>
                              <div style="font-size:1.15rem;font-weight:700;color:inherit;font-family:'IBM Plex Mono',monospace;">
                                MAE: {fc_metrics.get('baseline_mae',0):.2f} &nbsp;|&nbsp; RMSE: {fc_metrics.get('baseline_rmse',0):.2f}
                              </div>
                              <div style="font-size:0.75rem;color:inherit;opacity:0.6;margin-top:4px;">Lag-7 Weekly Persistence Benchmark</div>
                            </div>
                            """, unsafe_allow_html=True)
                        with m2:
                            st.markdown(f"""
                            <div class="kpi-card" style="border-left:3px solid {IBM_BLUE};">
                              <div class="kpi-label">ADVANCED MODEL (RIDGE REGRESSION)</div>
                              <div style="font-size:1.15rem;font-weight:700;color:{IBM_BLUE_LIGHT};font-family:'IBM Plex Mono',monospace;">
                                MAE: {fc_metrics.get('mae',0):.2f} &nbsp;|&nbsp; RMSE: {fc_metrics.get('rmse',0):.2f}
                              </div>
                              <div style="font-size:0.75rem;color:inherit;opacity:0.6;margin-top:4px;">Multi-lag + Calendar + Rolling Features</div>
                            </div>
                            """, unsafe_allow_html=True)
                        with m3:
                            gain = fc_metrics.get('improvement_pct', 0)
                            gain_color = IBM_GREEN if gain > 0 else IBM_ORANGE
                            st.markdown(f"""
                            <div class="kpi-card" style="border-left:3px solid {gain_color};">
                              <div class="kpi-label">MODEL GAIN OVER BASELINE</div>
                              <div style="font-size:1.35rem;font-weight:700;color:{gain_color};font-family:'IBM Plex Mono',monospace;">
                                {gain:+.1f}% ACCURACY
                              </div>
                              <div style="font-size:0.75rem;color:inherit;opacity:0.6;margin-top:4px;">Error Reduction (RMSE improvement)</div>
                            </div>
                            """, unsafe_allow_html=True)
                else:
                    st.info("Insufficient data for this combination. Select a product with more history.")
            else:
                fc_conds, fc_params = ["1=1"], []
                if sel_prod:
                    fc_conds.append("product_id = ?")
                    fc_params.append(str(sel_prod))
                if sel_wh:
                    fc_conds.append("warehouse_id = ?")
                    fc_params.append(str(sel_wh))
                fc_where = " AND ".join(fc_conds)
                fc_n = execute_query(f"SELECT COUNT(*) as c FROM forecasts WHERE {fc_where}", params=tuple(fc_params))["c"].iloc[0]
                if fc_n > 0:
                    fc_agg = execute_query(f"""
                        SELECT forecast_date,
                               SUM(predicted_demand) as total_demand,
                               SUM(lower_bound) as lb, SUM(upper_bound) as ub
                        FROM forecasts WHERE {fc_where} GROUP BY forecast_date ORDER BY forecast_date
                    """, params=tuple(fc_params))
                    if not fc_agg.empty:
                        fig_agg = go.Figure()
                        x_ci2 = pd.concat([fc_agg["forecast_date"], fc_agg["forecast_date"][::-1]])
                        y_ci2 = pd.concat([fc_agg["ub"], fc_agg["lb"][::-1]])
                        fig_agg.add_scatter(x=x_ci2, y=y_ci2, fill="toself",
                                           fillcolor="rgba(15,98,254,0.12)",
                                           line=dict(color="rgba(0,0,0,0)"), name="95% CI")
                        fig_agg.add_scatter(x=fc_agg["forecast_date"], y=fc_agg["total_demand"],
                                           name="Aggregate Forecast",
                                           line=dict(color=IBM_ORANGE, width=2))
                        _scope_lbl = "Filtered Selection" if (sel_prod or sel_wh) else "All Pre-computed Products"
                        fig_agg.update_layout(title=f"30-Day Aggregate Demand Forecast ({_scope_lbl})")
                        st.plotly_chart(apply_ibm(fig_agg, 380), width='stretch')

                        # Methodology note
                        st.markdown(f"""<div class="insight-card">
                          <b style="color:{IBM_BLUE_LIGHT};">M5 FORECASTING BENCHMARK METHODOLOGY ACTIVE</b><br/>
                          <span style="color:inherit;opacity:0.6;font-size:0.82rem;">
                          Per company guidelines, models are evaluated starting with a <b>Seasonal-Naive baseline</b>
                          (lag-7 weekly persistence) and tested against a trained <b>Ridge Regression</b> model with seasonal Fourier terms,
                          rolling statistical windows, and lag vectors. Select a specific product and warehouse in the sidebar to view individual live comparisons!
                          </span>
                        </div>""", unsafe_allow_html=True)
                else:
                    st.markdown(f"""<div class="insight-card">
                      <b style="color:{IBM_BLUE_LIGHT};">SELECT A PRODUCT + WAREHOUSE</b><br/>
                      <span style="color:inherit;opacity:0.6;font-size:0.82rem;">
                      Use the sidebar filters to select a specific product and warehouse to generate
                      a live 30-day demand forecast with confidence intervals. Or run
                      <code>python setup.py</code> to pre-compute forecasts for all products.
                      </span>
                    </div>""", unsafe_allow_html=True)
        else:
            st.info("No demand data for selected filters.")

    #   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  

    else:
        st.markdown(f"""
        <div style="background:rgba(128,128,128,0.08);border:1px solid rgba(128,128,128,0.2);border-left:4px solid {IBM_BLUE};padding:16px 20px;margin-bottom:20px;">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;">
            <div>
              <div style="font-size:0.68rem;color:{IBM_BLUE_LIGHT};text-transform:uppercase;font-weight:700;letter-spacing:0.1em;">
                IBM & CHRIST UNIVERSITY CAPSTONE  —  INSTRUCTION #3 COMPLIANCE
              </div>
              <div style="font-size:1.2rem;font-weight:600;color:inherit;margin-top:2px;">
                M5 Forecasting (Walmart) — Baseline (Seasonal-Naive) vs. Advanced ML (Ridge Regression)
              </div>
            </div>
            <div style="text-align:right;">
              <span class="badge" style="background:rgba(15,98,254,0.2);color:{IBM_BLUE_LIGHT};border:1px solid {IBM_BLUE};padding:4px 10px;font-size:0.72rem;">
                WALMART DATASET (CALIFORNIA CA_1)
              </span>
            </div>
          </div>
          <div style="font-size:0.8rem;color:inherit;opacity:0.6;margin-top:8px;line-height:1.5;">
            <b>Company Directive:</b> <i>"3. Use M5 to train and test the demand forecast (a baseline such as seasonal-naive first, then a better model)."</i><br/>
            Ingests daily sales unit velocity across 1,913 historical days from the authentic Walmart M5 competition dataset. Evaluates a <b>Seasonal-Naive baseline</b> (lag-7 weekly persistence) against an <b>Advanced ML model (Ridge Regression)</b> incorporating multi-lag vectors, 7-day rolling statistics, calendar events (SuperBowl, Thanksgiving, Easter), SNAP food stamp distribution cycles, and annual/weekly Fourier harmonics on an <b>85% chronological training / 15% out-of-sample holdout test split</b>.
          </div>
        </div>
        """, unsafe_allow_html=True)

        m5_meta = execute_query("SELECT DISTINCT cat_id, item_id, dept_id, store_id FROM m5_forecasts ORDER BY cat_id, item_id")
        if m5_meta.empty:
            st.warning("No M5 forecast benchmarks found in database. Run `python models/m5_forecaster.py` to precompute.")
        else:
            # Filters
            f_col1, f_col2, f_col3 = st.columns([1, 2, 1])
            with f_col1:
                cat_opts = ["All Departments"] + sorted(m5_meta["cat_id"].unique().tolist())
                sel_m5_cat = st.selectbox("Department Category", cat_opts, key="m5_sel_cat")
            with f_col3:
                store_opts = sorted(m5_meta["store_id"].unique().tolist())
                sel_m5_store = st.selectbox("Walmart Store", store_opts, key="m5_sel_store")
            with f_col2:
                filtered_items = m5_meta[m5_meta["store_id"] == sel_m5_store]
                if sel_m5_cat != "All Departments":
                    filtered_items = filtered_items[filtered_items["cat_id"] == sel_m5_cat]
                item_labels = filtered_items.apply(lambda r: f"{r['item_id']} | {r['cat_id']} ({r['dept_id']})", axis=1).tolist()
                sel_m5_item_lbl = st.selectbox("M5 Item ID", item_labels, key="m5_sel_item")
                sel_m5_item = sel_m5_item_lbl.split(" | ")[0] if sel_m5_item_lbl else (filtered_items.iloc[0]["item_id"] if not filtered_items.empty else None)

            if not sel_m5_item:
                st.info("No M5 benchmark items match the selected store and department.")
                m5_series = pd.DataFrame()
            else:
                m5_series = execute_query("""
                    SELECT forecast_date, actual_demand, predicted_demand, baseline_demand, lower_bound, upper_bound, cat_id, dept_id
                    FROM m5_forecasts
                    WHERE item_id = ? AND store_id = ?
                    ORDER BY forecast_date
                """, (sel_m5_item, sel_m5_store))

            if not m5_series.empty:
                m5_series["forecast_date"] = pd.to_datetime(m5_series["forecast_date"])
                test_part = m5_series[m5_series["actual_demand"].notnull()].copy()
                future_part = m5_series[m5_series["actual_demand"].isnull()].copy()

                # Metrics
                if not test_part.empty:
                    base_mae = np.mean(np.abs(test_part["actual_demand"] - test_part["baseline_demand"]))
                    base_rmse = np.sqrt(np.mean((test_part["actual_demand"] - test_part["baseline_demand"])**2))
                    ml_mae = np.mean(np.abs(test_part["actual_demand"] - test_part["predicted_demand"]))
                    ml_rmse = np.sqrt(np.mean((test_part["actual_demand"] - test_part["predicted_demand"])**2))
                    imp_pct = (1.0 - ml_rmse / base_rmse) * 100 if base_rmse > 0 else 0
                else:
                    base_mae, base_rmse, ml_mae, ml_rmse, imp_pct = 0, 0, 0, 0, 0

                # KPI Cards
                st.markdown(f"<div class='ibm-section'>MODEL EVALUATION & ACCURACY BENCHMARK — {sel_m5_item}</div>", unsafe_allow_html=True)
                km1, km2, km3, km4 = st.columns(4)
                with km1:
                    st.markdown(f"""
                    <div class="kpi-card" style="border-left:3px solid {IBM_GRAY_60};">
                      <div class="kpi-label">BASELINE MODEL (SEASONAL-NAIVE)</div>
                      <div style="font-size:1.15rem;font-weight:700;color:inherit;font-family:'IBM Plex Mono',monospace;">
                        RMSE: {base_rmse:.3f}
                      </div>
                      <div style="font-size:0.75rem;color:inherit;opacity:0.6;margin-top:4px;">MAE: {base_mae:.3f} | Lag-7 Persistence</div>
                    </div>
                    """, unsafe_allow_html=True)
                with km2:
                    st.markdown(f"""
                    <div class="kpi-card" style="border-left:3px solid {IBM_BLUE};">
                      <div class="kpi-label">ADVANCED ML (RIDGE REGRESSION)</div>
                      <div style="font-size:1.15rem;font-weight:700;color:{IBM_BLUE_LIGHT};font-family:'IBM Plex Mono',monospace;">
                        RMSE: {ml_rmse:.3f}
                      </div>
                      <div style="font-size:0.75rem;color:inherit;opacity:0.6;margin-top:4px;">MAE: {ml_mae:.3f} | Multi-Feature ML</div>
                    </div>
                    """, unsafe_allow_html=True)
                with km3:
                    gain_color = IBM_GREEN if imp_pct > 0 else IBM_ORANGE
                    st.markdown(f"""
                    <div class="kpi-card" style="border-left:3px solid {gain_color};">
                      <div class="kpi-label">ACCURACY IMPROVEMENT GAIN</div>
                      <div style="font-size:1.25rem;font-weight:700;color:{gain_color};font-family:'IBM Plex Mono',monospace;">
                        {imp_pct:+.1f}% ACCURACY
                      </div>
                      <div style="font-size:0.75rem;color:inherit;opacity:0.6;margin-top:4px;">RMSE Error Reduction vs Baseline</div>
                    </div>
                    """, unsafe_allow_html=True)
                with km4:
                    st.markdown(f"""
                    <div class="kpi-card" style="border-left:3px solid {IBM_CYAN};">
                      <div class="kpi-label">EVALUATION SPLIT & HORIZON</div>
                      <div style="font-size:1.15rem;font-weight:700;color:{IBM_CYAN};font-family:'IBM Plex Mono',monospace;">
                        85% / 15% SPLIT
                      </div>
                      <div style="font-size:0.75rem;color:inherit;opacity:0.6;margin-top:4px;">60d Holdout Test + 28d Forecast</div>
                    </div>
                    """, unsafe_allow_html=True)

                # Plotly Forecast Chart
                fig_m5 = go.Figure()
                fig_m5.add_scatter(
                    x=test_part["forecast_date"], y=test_part["actual_demand"],
                    name="Actual Sales (Holdout Test)", mode="lines+markers",
                    line=dict(color=IBM_BLUE, width=2.5),
                    marker=dict(size=4, color=IBM_BLUE_LIGHT)
                )
                fig_m5.add_scatter(
                    x=test_part["forecast_date"], y=test_part["baseline_demand"],
                    name="Seasonal-Naive Baseline (Lag-7)", mode="lines",
                    line=dict(color=IBM_GRAY_60, dash="dot", width=1.5)
                )
                all_preds = m5_series.sort_values("forecast_date")
                x_ci_m5 = pd.concat([all_preds["forecast_date"], all_preds["forecast_date"][::-1]])
                y_ci_m5 = pd.concat([all_preds["upper_bound"], all_preds["lower_bound"][::-1]])
                fig_m5.add_scatter(
                    x=x_ci_m5, y=y_ci_m5, fill="toself",
                    fillcolor="rgba(255, 131, 43, 0.12)",
                    line=dict(color="rgba(0,0,0,0)"),
                    name="95% Confidence Interval"
                )
                fig_m5.add_scatter(
                    x=all_preds["forecast_date"], y=all_preds["predicted_demand"],
                    name="Ridge ML Forecast (Test + 28d Future)", mode="lines+markers",
                    line=dict(color=IBM_ORANGE, width=2.2),
                    marker=dict(size=4, color=IBM_ORANGE)
                )
                if not test_part.empty:
                    split_dt = test_part["forecast_date"].max()
                    fig_m5.add_vline(
                        x=str(split_dt), line_dash="dash", line_color=IBM_ORANGE,
                        annotation_text="End of Test | 28-Day Future Horizon",
                        annotation_font_color=IBM_GRAY_60, annotation_position="top left"
                    )

                item_cat = m5_series.iloc[0]["cat_id"]
                item_dept = m5_series.iloc[0]["dept_id"]
                fig_m5.update_layout(
                    title=f"M5 Walmart Demand Forecast & Holdout Evaluation | {sel_m5_item} ({item_cat} / {item_dept}) @ Store {sel_m5_store}",
                    legend_title_text="Forecast Model / Series",
                    xaxis_title="Date",
                    yaxis_title="Daily Units Sold"
                )
                st.plotly_chart(apply_ibm(fig_m5, 420), width='stretch')

                # Department Benchmark Leaderboard Table
                st.markdown(f"<div class='ibm-section'>DEPARTMENT ACCURACY LEADERBOARD (M5 BENCHMARK COMPARISON)</div>", unsafe_allow_html=True)
                all_m5_eval = execute_query("""
                    SELECT cat_id, dept_id, item_id, store_id,
                           actual_demand, predicted_demand, baseline_demand
                    FROM m5_forecasts
                    WHERE actual_demand IS NOT NULL
                """)
                if not all_m5_eval.empty:
                    lb_rows = []
                    for (c_id, d_id, i_id, s_id), g in all_m5_eval.groupby(["cat_id", "dept_id", "item_id", "store_id"]):
                        b_r = np.sqrt(np.mean((g["actual_demand"] - g["baseline_demand"])**2))
                        m_r = np.sqrt(np.mean((g["actual_demand"] - g["predicted_demand"])**2))
                        b_m = np.mean(np.abs(g["actual_demand"] - g["baseline_demand"]))
                        m_m = np.mean(np.abs(g["actual_demand"] - g["predicted_demand"]))
                        gain = (1.0 - m_r / b_r) * 100 if b_r > 0 else 0
                        lb_rows.append({
                            "Category": c_id,
                            "Department": d_id,
                            "Item ID": i_id,
                            "Store": s_id,
                            "Baseline RMSE": round(b_r, 3),
                            "Ridge ML RMSE": round(m_r, 3),
                            "Baseline MAE": round(b_m, 3),
                            "Ridge ML MAE": round(m_m, 3),
                            "Improvement %": round(gain, 1),
                            "Model Verdict": "Ridge ML Outperforms" if gain > 0 else "Baseline Parity"
                        })
                    lb_df = pd.DataFrame(lb_rows).sort_values("Improvement %", ascending=False)
                    st.dataframe(lb_df, width='stretch', height=280)

                # Feature Explanations & Domain Knowledge
                st.markdown(f"<div class='ibm-section'>M5 FEATURE ENGINEERING & FORECAST METHODOLOGY</div>", unsafe_allow_html=True)
                fe1, fe2, fe3 = st.columns(3)
                with fe1:
                    st.markdown(f"""
                    <div class="insight-card">
                      <b style="color:{IBM_BLUE_LIGHT};">CALENDAR EVENTS & HOLIDAYS</b><br/>
                      <span style="color:inherit;opacity:0.6;font-size:0.8rem;line-height:1.4;">
                        Retail velocity spikes dramatically around key national events. The M5 pipeline extracts event indicators from <code>calendar.csv</code> (SuperBowl, Thanksgiving, Valentine's Day, Memorial Day, Easter) to capture non-linear demand shifts.
                      </span>
                    </div>
                    """, unsafe_allow_html=True)
                with fe2:
                    st.markdown(f"""
                    <div class="insight-card">
                      <b style="color:{IBM_GREEN};">SNAP ASSISTANCE DISBURSEMENT</b><br/>
                      <span style="color:inherit;opacity:0.6;font-size:0.8rem;line-height:1.4;">
                        Supplemental Nutrition Assistance Program (SNAP) benefits in California (Store <code>CA_1</code>) disburse between days 1 and 10 of each month. The <code>snap_CA</code> feature enables the ML model to predict grocery volume spikes.
                      </span>
                    </div>
                    """, unsafe_allow_html=True)
                with fe3:
                    st.markdown(f"""
                    <div class="insight-card">
                      <b style="color:{IBM_ORANGE};">FOURIER HARMONICS & LAGS</b><br/>
                      <span style="color:inherit;opacity:0.6;font-size:0.8rem;line-height:1.4;">
                        Continuous trigonometric Fourier sines and cosines capture annual (365.25d) and weekly (7d) seasonality. Combined with 7-day rolling means and multi-horizon lag vectors (t-1, t-7, t-14, t-28), Ridge ML is benchmarked against naive persistence on a chronological holdout (results shown above).
                      </span>
                    </div>
                    """, unsafe_allow_html=True)

#  TAB 4  -  SUPPLIERS
#   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  
with T[4]:
    @st.cache_data(ttl=180)
    def sup_data():
        return get_supplier_performance(), detect_supply_chain_bottlenecks()
    sp, (bn_df, reg_df) = sup_data()

    if not sp.empty:
        sf = (sp if not sel_sup else sp[sp["supplier_id"] == sel_sup]).copy()

        st.markdown(f"<div class='ibm-section'>SUPPLIER PERFORMANCE MATRIX</div>", unsafe_allow_html=True)
        col1, col2 = st.columns([3, 2])
        with col1:
            if not sf.empty:
                sf["order_size"] = pd.to_numeric(sf["total_orders"], errors="coerce").fillna(0).clip(lower=0)
                fig_s = px.scatter(sf, x="on_time_rate", y="avg_lead_days",
                                  color="delay_rate", size="order_size",
                                  hover_data=["supplier_name","country","reliability_score","total_orders"],
                                  color_continuous_scale=[[0,IBM_GREEN],[0.5,IBM_YELLOW],[1,IBM_RED]],
                                  labels={"on_time_rate":"On-Time Rate (%)","avg_lead_days":"Avg Lead Time (days)",
                                          "delay_rate":"Delay Rate (%)","order_size":"Total Orders"},
                                  title="Supplier Quadrant — Performance vs Lead Time")
                fig_s.add_vline(x=85, line_dash="dash", line_color=IBM_GREEN, line_width=1.2,
                               annotation_text="85% OTR target", annotation_font_color=IBM_GREEN)
                fig_s.add_hline(y=14, line_dash="dash", line_color=IBM_ORANGE, line_width=1.2,
                               annotation_text="14-day LT target", annotation_font_color=IBM_ORANGE)
                # Quadrant labels
                fig_s.add_annotation(x=95, y=5,  text="    PREFERRED", showarrow=False,
                                     font=dict(color=IBM_GREEN,  size=9))
                fig_s.add_annotation(x=70, y=22, text="    AT RISK",   showarrow=False,
                                     font=dict(color=IBM_RED,    size=9))
                st.plotly_chart(apply_ibm(fig_s, 400), width='stretch')
            else:
                st.info("No supplier metrics available for the selected filter.")

        with col2:
            st.markdown(f"<div class='ibm-section'>BOTTLENECK SUPPLIERS</div>", unsafe_allow_html=True)
            bns = bn_df[bn_df["is_bottleneck"]].sort_values("bottleneck_score", ascending=False)
            if not bns.empty:
                for _, row in bns.head(8).iterrows():
                    score = row["bottleneck_score"]
                    bar_w = min(int(score * 100), 100)
                    bar_color = IBM_RED if score > 0.5 else IBM_ORANGE
                    st.markdown(f"""
                    <div class="bottleneck-card">
                      <div style="display:flex;justify-content:space-between;margin-bottom:4px;">
                        <span style="font-weight:600;color:inherit;font-size:0.82rem;">{row['supplier_name']}</span>
                        <span style="color:{bar_color};font-family:'IBM Plex Mono',monospace;font-size:0.78rem;">{score:.2f}</span>
                      </div>
                      <div style="font-size:0.72rem;color:{IBM_GRAY_60};margin-bottom:6px;">
                        {row['country']}  |  {row['delay_rate']*100:.0f}% delay rate
                      </div>
                      <div style="background:rgba(128,128,128,0.2);height:3px;border-radius:2px;">
                        <div style="background:{bar_color};width:{bar_w}%;height:3px;border-radius:2px;"></div>
                      </div>
                    </div>
                    """, unsafe_allow_html=True)
            else:
                st.markdown(f"<div style='color:{IBM_GREEN};padding:16px;'>No bottleneck suppliers detected.</div>", unsafe_allow_html=True)

        if not reg_df.empty:
            st.markdown(f"<div class='ibm-section'>DELAY RATE BY DESTINATION REGION</div>", unsafe_allow_html=True)
            fig_r = px.bar(reg_df, x="customer_region", y="delay_rate",
                          color="avg_delay",
                          color_continuous_scale=[[0,IBM_GREEN],[0.5,IBM_YELLOW],[1,IBM_RED]],
                          labels={"customer_region":"Region","delay_rate":"Delay Rate","avg_delay":"Avg Delay (days)"},
                          title="Shipment Delay Rate by Destination Region")
            fig_r.update_traces(text=reg_df["delay_rate"].mul(100).round(1).astype(str)+"%",
                               textposition="outside")
            st.plotly_chart(apply_ibm(fig_r, 300), width='stretch')

        st.markdown(f"<div class='ibm-section'>SUPPLIER SCORECARD</div>", unsafe_allow_html=True)
        dcols = ["supplier_name","country","reliability_score","avg_lead_days",
                "total_orders","on_time_rate","delay_rate","avg_delay_days"]
        def color_delay(v):
            try:
                val = float(str(v).replace("%",""))
                if val >= 30:   return f"color:#da1e28;font-weight:700"
                elif val >= 15: return f"color:#ff832b;font-weight:600"
                elif val >= 5:  return f"color:#f1c21b"
                else:           return f"color:#24a148"
            except Exception:
                return ""
        st.dataframe(
            sf[dcols].sort_values("delay_rate", ascending=False).style.format({
                "reliability_score": "{:.2f}",
                "on_time_rate":  "{:.1f}%",
                "delay_rate":    "{:.1f}%",
                "avg_delay_days":"{:.1f}",
                "total_orders":  "{:,}"
            }).map(color_delay, subset=["delay_rate"]),
            width='stretch', height=380
        )

#   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  
#  TAB 5  -  ALERTS
#   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  
with T[5]:
    @st.cache_data(ttl=30)
    def al():
        return get_active_alerts(limit=300), get_alert_summary()
    all_al, al_sum = al()

    st.markdown(f"<div class='ibm-section'>ALERT SUMMARY</div>", unsafe_allow_html=True)
    if not all_al.empty:
        sc = all_al["severity"].value_counts()
        c1,c2,c3,c4,c5 = st.columns(5)
        c1.metric("TOTAL ACTIVE",  len(all_al))
        c2.metric("CRITICAL",      sc.get("CRITICAL",0))
        c3.metric("HIGH",          sc.get("HIGH",0))
        c4.metric("MEDIUM",        sc.get("MEDIUM",0))
        c5.metric("LOW",           sc.get("LOW",0))

        # Alert timeline bar
        tc = all_al["alert_type"].value_counts().reset_index()
        tc.columns = ["type","count"]

        col_pie, col_bar = st.columns([1, 2])
        with col_pie:
            st.markdown(f"<div class='ibm-section'>BY TYPE</div>", unsafe_allow_html=True)
            type_colors = {
                "STOCKOUT_CRITICAL": IBM_RED,
                "STOCKOUT_HIGH":     IBM_ORANGE,
                "LOW_STOCK":         IBM_YELLOW,
                "SHIPMENT_DELAY":    IBM_BLUE,
                "SUPPLIER_DISRUPTION": IBM_PURPLE,
                "DEMAND_SPIKE":      IBM_CYAN,
            }
            fig_tp = go.Figure(go.Pie(
                labels=tc["type"].tolist(), values=tc["count"].tolist(),
                hole=0.55,
                marker_colors=[type_colors.get(t, IBM_GRAY_60) for t in tc["type"]],
                textposition="inside",
                insidetextorientation="auto",
                textfont_color=IBM_WHITE
            ))
            fig_tp.update_layout(legend_title_text="Type",
                                title="Active Alerts by Type",
                                annotations=[dict(text=f"{len(all_al)}<br>alerts",
                                                 x=0.5, y=0.5, showarrow=False,
                                                 font_size=13, font_color=IBM_GRAY_60)])
            st.plotly_chart(apply_ibm(fig_tp, 340), width='stretch')

        with col_bar:
            st.markdown(f"<div class='ibm-section'>BY SEVERITY</div>", unsafe_allow_html=True)
            sev_order = ["CRITICAL","HIGH","MEDIUM","LOW"]
            sev_counts = [sc.get(s, 0) for s in sev_order]
            sev_colors = [IBM_RED, IBM_ORANGE, IBM_YELLOW, IBM_GREEN]
            fig_sv = go.Figure()
            for sv, cnt, col in zip(sev_order, sev_counts, sev_colors):
                fig_sv.add_bar(x=[sv], y=[cnt], name=sv, marker_color=col,
                              text=[cnt], textposition="outside",
                              )
            fig_sv.update_layout(title="Alert Count by Severity", showlegend=False)
            st.plotly_chart(apply_ibm(fig_sv, 340), width='stretch')

    st.markdown(f"<div class='ibm-section'>ALERT FEED</div>", unsafe_allow_html=True)
    cf1, cf2 = st.columns([2,2])
    with cf1:
        sev_f = st.selectbox("Filter Severity", ["All","CRITICAL","HIGH","MEDIUM","LOW"])
    with cf2:
        type_f = st.selectbox("Filter Type",
                             ["All","STOCKOUT_CRITICAL","STOCKOUT_HIGH","LOW_STOCK",
                              "SHIPMENT_DELAY","SUPPLIER_DISRUPTION","DEMAND_SPIKE"])

    fa = all_al.copy()
    if not fa.empty and sev_f != "All":
        fa = fa[fa["severity"] == sev_f]
    if not fa.empty and type_f != "All":
        fa = fa[fa["alert_type"] == type_f]

    sev_icons = {"CRITICAL":"[!!!]","HIGH":"[!!]","MEDIUM":"[!]","LOW":"[i]"}
    sev_cols_map = {"CRITICAL":IBM_RED,"HIGH":IBM_ORANGE,"MEDIUM":IBM_YELLOW,"LOW":IBM_GREEN}
    st.markdown(f"<div style='font-size:0.75rem;color:{IBM_GRAY_60};margin-bottom:8px;'>"
                f"Showing {len(fa)} of {len(all_al)} alerts</div>", unsafe_allow_html=True)
    for _, row in fa.head(30).iterrows():
        sev = row["severity"]
        sc2 = sev_cols_map.get(sev, IBM_GRAY_60)
        ts_lbl = str(row["created_at"])[:16] if pd.notna(row.get("created_at")) and row.get("created_at") else ""
        st.markdown(f"""
        <div class="alert-card alert-{sev}">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
            <div style="flex:1;">
              <span style="color:{sc2};font-weight:700;font-size:0.72rem;letter-spacing:0.08em;">
                {sev_icons.get(sev,'[!]')} {row['alert_type']}
              </span>
              <div style="margin-top:3px;">{row['message']}</div>
            </div>
            <div style="font-size:0.68rem;color:{IBM_GRAY_60};white-space:nowrap;font-family:'IBM Plex Mono',monospace;">
              {ts_lbl}
            </div>
          </div>
        </div>
        """, unsafe_allow_html=True)

    if fa.empty:
        st.markdown(f"<div style='color:{IBM_GREEN};padding:24px;text-align:center;border:1px solid rgba(128,128,128,0.2);'>"
                    f"    No alerts match the current filter</div>", unsafe_allow_html=True)

#   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  
#  TAB 6  -  INSIGHTS & REPORT
#   *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *    *  
with T[6]:
    @st.cache_data(ttl=300)
    def ins(stockout_cached):
        return get_actionable_insights(stockout_df=stockout_cached if (stockout_cached is not None and not stockout_cached.empty) else None)
    insights = ins(rdf if not rdf.empty else None)
    k2 = kpis()

    # Health score
    health = min(100, max(0,
        k2.get("on_time_rate",75) * 0.5 +
        max(0, 100 - k2.get("critical_alerts",0) * 5) * 0.3 +
        max(0, 100 - k2.get("avg_delay_days",0) * 10) * 0.2
    ))
    health_color = IBM_GREEN if health >= 75 else IBM_ORANGE if health >= 50 else IBM_RED
    health_label = "GOOD" if health >= 75 else "AT RISK" if health >= 50 else "CRITICAL"

    # Executive header
    now_str = datetime.now().strftime("%B %d, %Y  -  %H:%M UTC+5:30")
    st.markdown(f"""
    <div style="background:rgba(128,128,128,0.08);border:1px solid rgba(128,128,128,0.2);
                border-left:4px solid {IBM_BLUE};padding:20px 24px;margin-bottom:20px;">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;">
        <div>
          <div style="font-size:0.65rem;color:inherit;opacity:0.75;text-transform:uppercase;
                      letter-spacing:0.1em;margin-bottom:6px;">IBM SUPPLY CHAIN INTELLIGENCE</div>
          <div style="font-size:1.4rem;font-weight:700;color:inherit;">Executive Summary Report</div>
          <div style="font-size:0.78rem;color:inherit;opacity:0.75;margin-top:4px;font-family:'IBM Plex Mono',monospace;">{now_str}</div>
        </div>
        <div style="text-align:right;">
          <div style="font-size:0.65rem;color:inherit;opacity:0.75;text-transform:uppercase;letter-spacing:0.1em;">CHAIN HEALTH</div>
          <div style="font-size:2.2rem;font-weight:700;color:{health_color};font-family:'IBM Plex Mono',monospace;">{health:.0f}</div>
          <div style="font-size:0.75rem;color:{health_color};font-weight:600;">{health_label}</div>
        </div>
      </div>
    </div>
    """, unsafe_allow_html=True)

    # Health gauge
    col_g, col_kpi = st.columns([1, 2])
    with col_g:
        fig_g = go.Figure(go.Indicator(
            mode="gauge+number",
            value=round(health, 1),
            number={"font": {"color": health_color, "size": 38, "family": "IBM Plex Mono"}},
            gauge={
                "axis": {"range": [0, 100], "tickcolor": IBM_GRAY_60,
                         "tickfont": {"color": IBM_GRAY_60, "size": 10}},
                "bar":  {"color": health_color, "thickness": 0.25},
                "bgcolor": "rgba(128,128,128,0.15)",
                "bordercolor": IBM_GRAY_70,
                "steps": [
                    {"range": [0,  50], "color": "rgba(218,30,40,0.15)"},
                    {"range": [50, 75], "color": "rgba(255,131,43,0.15)"},
                    {"range": [75,100], "color": "rgba(36,161,72,0.15)"},
                ],
                "threshold": {"value": 80, "line": {"color": IBM_BLUE, "width": 2},
                              "thickness": 0.8}
            }
        ))
        fig_g.update_layout(**{k: v for k, v in PLOTLY_TEMPLATE["layout"].items()
                               if k not in ["xaxis","yaxis","margin"]},
                           height=260, margin=dict(t=20, b=20, l=20, r=20))
        st.plotly_chart(fig_g, width='stretch')

    with col_kpi:
        st.markdown(f"<div class='ibm-section'>KEY PERFORMANCE INDICATORS</div>", unsafe_allow_html=True)
        kpi_rows = [
            ("Inventory Value",        f"${k2.get('inventory_value',0):>14,.0f}", IBM_BLUE_LIGHT),
            ("Total Units in Stock",   f"{k2.get('total_units',0):>14,}",         'inherit'),
            ("On-Time Delivery Rate",  f"{k2.get('on_time_rate',0):>13.1f}%",     IBM_GREEN if k2.get('on_time_rate',0)>=90 else IBM_ORANGE),
            ("Orders Last 30 Days",    f"{k2.get('total_orders_30d',0):>14,}",    'inherit'),
            ("Currently In Transit",   f"{k2.get('in_transit',0):>14,}",          IBM_BLUE_LIGHT),
            ("Active Alerts",          f"{k2.get('active_alerts',0):>14,}",       IBM_YELLOW),
            ("Critical Alerts",        f"{k2.get('critical_alerts',0):>14,}",     IBM_RED),
            ("Avg Delay (when delayed)",f"{k2.get('avg_delay_days',0):>13.1f}d",  IBM_ORANGE if k2.get('avg_delay_days',0)>3 else IBM_GREEN),
        ]
        for lbl, val, col in kpi_rows:
            st.markdown(f"""<div style="display:flex;justify-content:space-between;
              padding:6px 0;border-bottom:1px solid rgba(128,128,128,0.2);font-size:0.82rem;">
              <span style="color:{IBM_GRAY_60};">{lbl}</span>
              <span style="color:{col};font-family:'IBM Plex Mono',monospace;font-weight:600;">{val}</span>
            </div>""", unsafe_allow_html=True)

    # Recommendations
    st.markdown(f"<div class='ibm-section'>ACTIONABLE RECOMMENDATIONS</div>", unsafe_allow_html=True)
    icon_map = {"CRITICAL":"    ","HIGH":"    ","MEDIUM":"    "}
    color_map = {"CRITICAL": IBM_RED, "HIGH": IBM_ORANGE, "MEDIUM": IBM_YELLOW}
    for ins_item in insights:
        pri = ins_item["priority"]
        col = color_map.get(pri, IBM_BLUE)
        icon = icon_map.get(pri, "    ")
        with st.expander(f"{icon}  {ins_item['title']}", expanded=(pri=="CRITICAL")):
            if not ins_item["data"].empty:
                st.dataframe(ins_item["data"], width='stretch', height=220)

    # Lead-time reduction
    st.markdown(f"<div class='ibm-section'>LEAD TIME REDUCTION OPPORTUNITIES</div>", unsafe_allow_html=True)
    @st.cache_data(ttl=120)
    def po_lt_summary():
        return get_po_lead_time_summary()
    lrdf = po_lt_summary()
    if not lrdf.empty:
        lrdf["excess"] = (lrdf["avg_lead"] - lrdf["exp_lead"]).clip(lower=0)
        fig_lr = go.Figure()
        fig_lr.add_bar(x=lrdf["supplier_name"], y=lrdf["exp_lead"],
                      name="Expected Lead Time", marker_color=IBM_BLUE)
        fig_lr.add_bar(x=lrdf["supplier_name"], y=lrdf["excess"],
                      name="Excess (Reducible)", marker_color=IBM_RED,
                      text=lrdf["excess"].apply(lambda v: f"+{v:.1f}d"),
                      textposition="outside", textfont_color=IBM_RED)
        fig_lr.update_layout(barmode="stack", title="Replenishment Lead Time — Promised vs Excess Days (purchase orders)",
                            legend_title_text="Component")
        fig_lr.update_xaxes(tickangle=30)
        st.plotly_chart(apply_ibm(fig_lr, 360), width='stretch')

    with st.expander("MODEL ASSUMPTIONS & METHOD (stock is simulated - see ASSUMPTIONS.md)"):
        st.markdown("""
**Stock is simulated** (DataCo / Olist / M5 contain no inventory). Continuous-review **(s, Q)** policy per product x warehouse:
reorder point `s = mu*L + 1.65*sigma*sqrt(L)` (~95 % service), order quantity `Q = ceil(2 * L * mu_daily)` (2x lead-time days of demand), start stock `s+Q`,
daily replay of demand, purchase orders arriving after the **Olist seller's** real lead time (late with probability `1 - on-time rate`).

**Stockout risk** = P( forecast demand until the next replenishment lands > stock on hand ). Demand is the Ridge forecast;
the window is the next open purchase order's promised date, or a full supplier lead time if none is on order.

**Real-time**: history is loaded up to a cut-off; later orders are replayed in date order (IBM MQ or local replayer) and
update orders, shipments, demand, stock, purchase orders and alerts as each message arrives. The simulated date is the pipeline clock.

**Supplier performance** is measured on the supplier's purchase orders (late = more than 2 days after promised), because DataCo has no supplier field;
each product x warehouse is assigned one Olist seller by a stable hash.
""")

    # Downloads
    st.markdown(f"<div class='ibm-section'>EXPORT REPORTS</div>", unsafe_allow_html=True)
    dc1, dc2, dc3, dc4 = st.columns(4)
    with dc1:
        st.download_button("[ Download ] Stockout Risk Report", data=rdf.to_csv(index=False) if not rdf.empty else "",
                          file_name=f"IBM_stockout_{datetime.now():%Y%m%d}.csv",
                          mime="text/csv")
    with dc2:
        @st.cache_data(ttl=60)
        def alerts_dl_csv():
            df = get_active_alerts(limit=1000)
            return df.to_csv(index=False) if not df.empty else ""
        al_csv = alerts_dl_csv()
        if al_csv:
            st.download_button("[ Download ] Active Alerts", data=al_csv,
                              file_name=f"IBM_alerts_{datetime.now():%Y%m%d}.csv",
                              mime="text/csv")
    with dc3:
        if not sp.empty:
            st.download_button("[ Download ] Supplier Scorecard", data=sp.to_csv(index=False),
                              file_name=f"IBM_suppliers_{datetime.now():%Y%m%d}.csv",
                              mime="text/csv")
    with dc4:
        @st.cache_data(ttl=300)
        def m5_csv_data():
            try:
                return execute_query("SELECT * FROM m5_forecasts").to_csv(index=False)
            except Exception:
                return ""
        st.download_button("[ Download ] M5 Forecast Benchmarks", data=m5_csv_data(),
                          file_name=f"IBM_m5_benchmarks_{datetime.now():%Y%m%d}.csv",
                          mime="text/csv")

    st.markdown(f"<div class='ibm-section'>FULL INSIGHT REPORT (HTML)</div>", unsafe_allow_html=True)
    st.markdown(f"""<div class="insight-card" style="margin-bottom:12px;">
      <b style="color:{IBM_BLUE_LIGHT};">Generate Complete IBM Supply Chain Intelligence Report</b><br/>
      <span style="color:inherit;opacity:0.6;font-size:0.82rem;">
      Produces a professional IBM-branded HTML report with KPIs, critical stockout items,
      alert summary, supplier bottleneck analysis, delay impact, and actionable recommendations.
      </span>
    </div>""", unsafe_allow_html=True)
    if st.button("GENERATE FULL HTML REPORT"):
        with st.spinner("Generating IBM Supply Chain Intelligence Report..."):
            try:
                from reports.generate_report import generate_html_report
                report_path = generate_html_report()
                with open(report_path, "r", encoding="utf-8") as rf:
                    report_html = rf.read()
                st.download_button(
                    label="[ Download ] HTML Report",
                    data=report_html,
                    file_name=f"IBM_Supply_Chain_Report_{datetime.now():%Y%m%d_%H%M%S}.html",
                    mime="text/html"
                )
                st.success("Report generated! Click the button above to download.")
            except Exception as e:
                st.error(f"Report generation failed: {e}")

    st.markdown(f"""
    <div class="ibm-footer">
      IBM Supply Chain Intelligence Platform &nbsp;&middot;&nbsp;
      Built on IBM Carbon Design System &nbsp; | &nbsp;
      Powered by Ridge Regression &amp; Statistical Risk Modelling &nbsp; | &nbsp;
      (c) {datetime.now().year} IBM Corporation
    </div>
    """, unsafe_allow_html=True)

# Live mode: re-run the script so every tab picks up rows written by the pipeline.
if live_mode:
    time.sleep(live_every)
    st.cache_data.clear()
    st.rerun()
