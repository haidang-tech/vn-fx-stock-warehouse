from datetime import datetime, timedelta
from pathlib import Path
import time
import pandas as pd
import requests

OUTPUT_FILE = Path("data/raw/stock_daily_raw.csv")
OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

HEADERS = {"User-Agent": "Mozilla/5.0"}
SYMBOLS_FILE = Path("data/symbols.csv")


def load_symbols() -> list[str]:
    df = pd.read_csv(SYMBOLS_FILE)
    return df["symbol"].dropna().str.strip().str.upper().drop_duplicates().tolist()


def get_last_dates(path: Path) -> dict[str, str]:
    if not path.exists() or path.stat().st_size == 0:
        return {}
    df = pd.read_csv(path, usecols=["symbol", "trade_date"])
    return df.groupby("symbol")["trade_date"].max().to_dict()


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
    symbols = load_symbols()
    last_dates = get_last_dates(OUTPUT_FILE)
    end = datetime.now().strftime("%Y-%m-%d")
    failed = []

    for i, sym in enumerate(symbols, start=1):
        if sym in last_dates:
            start = (pd.to_datetime(last_dates[sym]) - timedelta(days=2)).strftime("%Y-%m-%d")
        else:
            start = "2015-01-01"

        try:
            data = fetch_symbol(sym, start, end)
            save_incremental(data, OUTPUT_FILE)
            print(f"[{i}/{len(symbols)}] Done {sym} (from {start}): {len(data)} rows")
        except requests.RequestException as e:
            failed.append(sym)
            print(f"[{i}/{len(symbols)}] SKIP {sym} (error: {e})")
        time.sleep(0.3)

    if failed:
        print(f"\nSkipped {len(failed)} symbols: {failed}")