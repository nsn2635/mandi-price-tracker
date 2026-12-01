import heapq
import os
import sqlite3
from collections import defaultdict

import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

DB_PATH = "mandi_prices.db"
RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
API_URL = f"https://api.data.gov.in/resource/{RESOURCE_ID}"


def get_api_key() -> str:
    return os.getenv("DATA_GOV_API_KEY") or st.secrets.get("DATA_GOV_API_KEY", "")


def init_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS mandi_prices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            state TEXT,
            district TEXT,
            market TEXT,
            commodity TEXT,
            arrival_date TEXT,
            min_price REAL,
            max_price REAL,
            modal_price REAL,
            UNIQUE(market, commodity, arrival_date)
        )
        """
    )
    conn.commit()
    return conn


def safe_float(val) -> float | None:
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def fetch_and_store(
    conn: sqlite3.Connection, api_key: str, commodity: str = "All", limit: int = 50
) -> int:
    offset = conn.execute("SELECT COUNT(*) FROM mandi_prices").fetchone()[0]
    params = {"api-key": api_key, "format": "json", "limit": limit, "offset": offset}
    if commodity != "All":
        params["filters[commodity]"] = commodity
    headers = {"User-Agent": "Mozilla/5.0"}
    resp = requests.get(API_URL, params=params, headers=headers, timeout=45)
    resp.raise_for_status()
    records = resp.json().get("records", [])
    rows = []
    for r in records:
        min_p = safe_float(r.get("min_price"))
        max_p = safe_float(r.get("max_price"))
        mod_p = safe_float(r.get("modal_price"))
        if None in (min_p, max_p, mod_p):
            continue
        rows.append((
            r.get("state", "Unknown"),
            r.get("district", "Unknown"),
            r.get("market", "Unknown"),
            r.get("commodity", "Unknown"),
            r.get("arrival_date", ""),
            min_p,
            max_p,
            mod_p,
        ))

    before = conn.total_changes
    conn.executemany(
        """
        INSERT OR IGNORE INTO mandi_prices
        (state, district, market, commodity, arrival_date, min_price, max_price, modal_price)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    conn.commit()
    return conn.total_changes - before


def top_k_analysis(rows: list[tuple], k: int = 5):
    # Min-Heap: Top-K cheapest mandis by modal_price in O(n log k)
    cheapest = heapq.nsmallest(k, rows, key=lambda x: x[7])
    # Max-Heap: Top-K highest price spread (max_price - min_price) in O(n log k)
    volatile = heapq.nlargest(k, rows, key=lambda x: x[6] - x[5])

    # Hash Map: O(n) single-pass average modal price by state
    state_totals = defaultdict(list)
    for r in rows:
        state_totals[r[0]].append(r[7])
    state_avg = {
        state: round(sum(prices) / len(prices), 2)
        for state, prices in state_totals.items()
    }
    return cheapest, volatile, state_avg


st.set_page_config(page_title="India Mandi Price Tracker", layout="wide")
st.title("India Mandi Price Tracker (OGD + SQLite + DSA)")

conn = init_db()
api_key = get_api_key()

crop_to_fetch = st.selectbox("Crop to Fetch", ["Onion", "Potato", "Tomato", "Wheat", "All"])



if st.button("Fetch Latest Prices from data.gov.in"):
    if not api_key or api_key == "your_actual_api_key_here":
        st.error("Add your DATA_GOV_API_KEY in .env (local) or Streamlit Secrets.")
    else:
        try:
            inserted = fetch_and_store(conn, api_key, commodity=crop_to_fetch)
            st.success(f"Synced! Added {inserted} new records to SQLite.")
        except Exception as e:
            st.error(f"API request failed: {e}")



commodities = [
    row[0]
    for row in conn.execute("SELECT DISTINCT commodity FROM mandi_prices ORDER BY commodity")
]

if not commodities:
    st.info("Database is empty. Click the button above to fetch live mandi prices.")
else:
    selected = st.selectbox("Select Commodity", commodities)
    k = st.slider("Top K Mandis", min_value=3, max_value=10, value=5)

    rows = conn.execute(
        "SELECT state, district, market, commodity, arrival_date, min_price, max_price, modal_price "
        "FROM mandi_prices WHERE commodity = ?",
        (selected,),
    ).fetchall()

    cheapest, volatile, state_avg = top_k_analysis(rows, k)

    col1, col2 = st.columns(2)
    with col1:
        st.subheader(f"Top {k} Cheapest Mandis (Min-Heap)")
        st.table([{"State": r[0], "Market": r[2], "Modal (₹/q)": r[7]} for r in cheapest])
    with col2:
        st.subheader(f"Top {k} Price Spreads (Max-Heap)")
        st.table([{"State": r[0], "Market": r[2], "Spread (₹/q)": round(r[6] - r[5], 2)} for r in volatile])

    st.subheader("Average Modal Price by State (Hash Map)")
    st.bar_chart(state_avg)