# India Mandi Price Tracker

A live agricultural market analytics dashboard built with **Python**, **SQLite**, **Streamlit**, and India's **Open Government Data (data.gov.in)** API.

**Live Demo:** https://mandi-price-tracker.streamlit.app

## Features
- **OGD API Ingestion:** Fetches daily wholesale commodity prices (`min_price`, `max_price`, `modal_price`) from `data.gov.in` with automated type sanitization and graceful cloud snapshot fallback (`seed_data.json`).
- **SQLite Persistence:** Stores records in a single deduplicated table using `UNIQUE(market, commodity, arrival_date)` and `INSERT OR IGNORE` with parameterized queries.
- **DSA Analytics Layer:**
  - **Min-Heap (`heapq.nsmallest`):** Extracts Top-K cheapest mandis in $O(n \log k)$ time.
  - **Max-Heap (`heapq.nlargest`):** Ranks Top-K highest price-spread mandis in $O(n \log k)$ time.
  - **Hash Map (`defaultdict`):** Computes state-level average modal prices in a single $O(n)$ pass.

## Run Locally
```bash
git clone [https://github.com/nsn2635/mandi-price-tracker.git](https://github.com/nsn2635/mandi-price-tracker.git)
cd mandi-price-tracker
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Add DATA_GOV_API_KEY=your_key to .env
streamlit run app.py