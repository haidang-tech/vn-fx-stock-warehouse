from datetime import datetime, timedelta
from pathlib import Path
import time
import pandas as pd
import requests

OUTPUT_FILE = Path("data/raw/stock_daily_raw.csv")
OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

TEST_SYMBOLS = ["VNM", "HPG", "FPT", "MWG", "VIC", "GAS", "MSN", "PNJ", "REE", "DGC"]

HEADERS = {"User-Agent": "Mozilla/5.0"}


def fetch_symbol(symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
    start_ts = int(datetime.strptime(start_date, "%Y-%m-%d").timestamp())
    end_ts = int(datetime.strptime(end_date, "%Y-%m-%d").timestamp()) + 86400
    url = "https://services.entrade.com.vn/chart-api/v2/ohlcs/stock"
    params = {
        "from": start_ts,
        "to": end_ts,
        "symbol": symbol,
        "resolution": "1D",
    }
    res = requests.get(url, params=params, headers=HEADERS, timeout=20)
    res.raise_for_status()
    payload = res.json()
    if not payload.get("t"):
        return pd.DataFrame()
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(payload["t"], unit="s").strftime("%Y-%m-%d"),
            "symbol": symbol,
            "open": payload["o"],
            "high": payload["h"],
            "low": payload["l"],
            "close": payload["c"],
            "volume": payload["v"],
        }
    )
    return df


def save_incremental(df: pd.DataFrame, path: Path) -> None:
    if df.empty:
        return
    if path.exists() and path.stat().st_size > 0:
        old_df = pd.read_csv(path)
        combined = pd.concat([old_df, df], ignore_index=True)
        combined = combined.drop_duplicates(subset=["trade_date", "symbol"], keep="last")
    else:
        combined = df
    combined = combined.sort_values(["symbol", "trade_date"])
    combined.to_csv(path, index=False, encoding="utf-8")


if __name__ == "__main__":
    if OUTPUT_FILE.exists() and OUTPUT_FILE.stat().st_size > 0:
        last_date = pd.read_csv(OUTPUT_FILE)["trade_date"].max()
        start = (pd.to_datetime(last_date) - timedelta(days=2)).strftime("%Y-%m-%d")
    else:
        start = "2015-01-01"
    end = datetime.now().strftime("%Y-%m-%d")

    for sym in TEST_SYMBOLS:
        data = fetch_symbol(sym, start, end)
        save_incremental(data, OUTPUT_FILE)
        print(f"Done {sym}: {len(data)} rows")
        time.sleep(0.3)