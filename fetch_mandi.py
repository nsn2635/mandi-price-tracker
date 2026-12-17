"""Fetch a fresh OGD mandi-price snapshot from an India-based machine.

The output is intentionally a JSON snapshot so Streamlit Community Cloud never
needs to call the geo-restricted OGD endpoint itself.
"""
import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv

load_dotenv()

RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
API_URL = f"https://api.data.gov.in/resource/{RESOURCE_ID}"
API_KEY = os.getenv("DATA_GOV_API_KEY")
PAGE_SIZE = 1000
MAX_PAGES = 10
OUTPUT_PATH = Path(__file__).with_name("latest_snapshot.json")


def fetch_records():
    if not API_KEY:
        raise RuntimeError(
            "DATA_GOV_API_KEY is missing. Add it to the .env file beside this script."
        )

    records = []
    offset = 0
    headers = {"User-Agent": "MandiPriceTracker/1.0"}

    for page in range(MAX_PAGES):
        params = {
            "api-key": API_KEY,
            "format": "json",
            "limit": PAGE_SIZE,
            "offset": offset,
        }
        response = requests.get(API_URL, params=params, headers=headers, timeout=60)
        response.raise_for_status()
        page_records = response.json().get("records", [])

        if not page_records:
            break

        for item in page_records:
            try:
                min_price = float(item["min_price"])
                max_price = float(item["max_price"])
                modal_price = float(item["modal_price"])
            except (KeyError, TypeError, ValueError):
                continue

            records.append([
                item.get("state", "Unknown"),
                item.get("district", "Unknown"),
                item.get("market", "Unknown"),
                item.get("commodity", "Unknown"),
                item.get("arrival_date", ""),
                min_price,
                max_price,
                modal_price,
            ])

        offset += len(page_records)
        print(f"Fetched page {page + 1}: {len(page_records)} source records")

        if len(page_records) < PAGE_SIZE:
            break

    if not records:
        raise RuntimeError(
            "The API returned no valid price records; keeping the previous snapshot."
        )

    payload = {
        "fetched_at": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(),
        "record_count": len(records),
        "records": records,
    }

    temporary_path = OUTPUT_PATH.with_suffix(".json.tmp")
    temporary_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(OUTPUT_PATH)

    print(f"Saved {len(records)} valid records to {OUTPUT_PATH}")
    if len(records) == PAGE_SIZE * MAX_PAGES:
        print("Reached the safety cap; increase MAX_PAGES if you need more history.")


if __name__ == "__main__":
    fetch_records()
