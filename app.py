import heapq
import json
import os
import sqlite3
from collections import defaultdict

import requests
import streamlit as st

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

DB_PATH = "mandi_prices.db"
RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
API_URL = f"https://api.data.gov.in/resource/{RESOURCE_ID}"
SNAPSHOT_URL = (
    "https://raw.githubusercontent.com/nsn2635/mandi-price-tracker/main/"
    "latest_snapshot.json"
)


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


def seed_if_empty(conn: sqlite3.Connection) -> None:
    count = conn.execute("SELECT COUNT(*) FROM mandi_prices").fetchone()[0]
    if count == 0 and os.path.exists("seed_data.json"):
        with open("seed_data.json", "r", encoding="utf-8") as f:
            rows = json.load(f)
        conn.executemany(
            """
            INSERT OR IGNORE INTO mandi_prices
            (state, district, market, commodity, arrival_date, min_price, max_price, modal_price)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()


@st.cache_data(ttl=1800, show_spinner=False)
def load_latest_snapshot() -> dict | None:
    """Read the latest snapshot published by the India-based laptop fetcher."""
    try:
        response = requests.get(SNAPSHOT_URL, timeout=20)
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, dict) and isinstance(payload.get("records"), list):
            return payload
    except (requests.RequestException, ValueError):
        pass
    return None


def sync_snapshot(conn: sqlite3.Connection, payload: dict) -> int:
    """Import snapshot rows and refresh prices for records already in SQLite."""
    rows = []
    for r in payload.get("records", []):
        if not isinstance(r, (list, tuple)) or len(r) != 8:
            continue
        try:
            min_p, max_p, modal_p = (float(r[5]), float(r[6]), float(r[7]))
        except (TypeError, ValueError):
            continue
        rows.append((
            r[0] or "Unknown", r[1] or "Unknown", r[2] or "Unknown",
            r[3] or "Unknown", r[4] or "", min_p, max_p, modal_p,
        ))

    conn.executemany(
        """
        INSERT INTO mandi_prices
        (state, district, market, commodity, arrival_date, min_price, max_price, modal_price)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(market, commodity, arrival_date) DO UPDATE SET
            state = excluded.state,
            district = excluded.district,
            min_price = excluded.min_price,
            max_price = excluded.max_price,
            modal_price = excluded.modal_price
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def safe_float(val) -> float | None:
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def fetch_and_store(
    conn: sqlite3.Connection, api_key: str, commodity: str = "All", limit: int = 50
) -> int:
    if commodity == "All":
        offset = conn.execute("SELECT COUNT(*) FROM mandi_prices").fetchone()[0]
    else:
        offset = conn.execute(
            "SELECT COUNT(*) FROM mandi_prices WHERE commodity = ?", (commodity,)
        ).fetchone()[0]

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
    cheapest = heapq.nsmallest(k, rows, key=lambda x: x[7])
    volatile = heapq.nlargest(k, rows, key=lambda x: x[6] - x[5])

    state_totals = defaultdict(list)
    for r in rows:
        state_totals[r[0]].append(r[7])
    state_avg = {
        state: round(sum(prices) / len(prices), 2)
        for state, prices in state_totals.items()
    }
    return cheapest, volatile, state_avg


st.set_page_config(page_title="India Mandi Price Tracker", layout="wide")
st.title("India Mandi Price Tracker")
st.caption("Powered by India OGD (data.gov.in) • SQLite • Python Heap & Hash Map Analytics")

conn = init_db()
seed_if_empty(conn)
snapshot = load_latest_snapshot()
snapshot_count = sync_snapshot(conn, snapshot) if snapshot else 0
api_key = get_api_key()

with st.sidebar:
    st.header("Data Sync (OGD API)")
    if snapshot:
        st.caption(
            f"Latest laptop snapshot: {snapshot.get('fetched_at', 'timestamp unavailable')} "
            f"• {snapshot_count} records loaded"
        )
    else:
        st.caption("Using bundled seed data until the laptop publishes its first snapshot.")

    crop_to_fetch = st.selectbox("Crop to Fetch", ["Onion", "Potato", "Tomato", "Wheat", "All"])
    if st.button("Fetch Latest Prices", use_container_width=True):
        if not api_key or api_key == "your_actual_api_key_here":
            st.error("Add your DATA_GOV_API_KEY in .env or Streamlit Secrets.")
        else:
            try:
                inserted = fetch_and_store(conn, api_key, commodity=crop_to_fetch)
                st.success(f"Synced! Added {inserted} new records.")
            except requests.exceptions.RequestException:
                st.warning(
                    "Live data.gov.in API is geo-restricted from cloud servers. "
                    "Displaying the latest laptop-synced snapshot instead."
                )
            except Exception as e:
                st.error(f"Unexpected error: {e}")

commodities = [
    row[0]
    for row in conn.execute(
        "SELECT commodity FROM mandi_prices GROUP BY commodity ORDER BY COUNT(*) DESC"
    )
]

if not commodities:
    st.info("Database is empty. Use the sidebar to fetch live mandi prices.")
else:
    col_a, col_b = st.columns([2, 1])
    with col_a:
        selected = st.selectbox("Select Commodity", commodities)
    with col_b:
        k = st.slider("Top K Mandis", min_value=3, max_value=10, value=5)

    rows = conn.execute(
        "SELECT state, district, market, commodity, arrival_date, min_price, max_price, modal_price "
        "FROM mandi_prices WHERE commodity = ?",
        (selected,),
    ).fetchall()

    cheapest, volatile, state_avg = top_k_analysis(rows, k)

    m1, m2, m3 = st.columns(3)
    m1.metric("Mandis Tracked", len(rows))
    m2.metric("Lowest Modal Price", f"₹{cheapest[0][7]:,.0f}/q")
    m3.metric("Avg Modal Price", f"₹{sum(r[7] for r in rows) / len(rows):,.0f}/q")

    col1, col2 = st.columns(2)
    with col1:
        st.subheader(f"Top {k} Cheapest Mandis (Min-Heap)")
        st.table([{"State": r[0], "Market": r[2], "Modal (₹/q)": r[7]} for r in cheapest])
    with col2:
        st.subheader(f"Top {k} Price Spreads (Max-Heap)")
        st.table([{"State": r[0], "Market": r[2], "Spread (₹/q)": round(r[6] - r[5], 2)} for r in volatile])

    st.subheader("Average Modal Price by State (Hash Map)")
    st.bar_chart(state_avg)
