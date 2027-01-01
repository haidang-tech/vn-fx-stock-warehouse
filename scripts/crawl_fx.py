# Cào tỷ giá USD/VND
from datetime import datetime, timedelta
from pathlib import Path
import pandas as pd
import yfinance as yf

OUTPUT_FILE = Path("data/raw/usd_vnd_raw.csv")
OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)


def fetch_fx(start_date: str, end_date: str) -> pd.DataFrame:
    df = yf.download("VND=X", start=start_date, end=end_date, progress=False)
    if df.empty:
        return pd.DataFrame()
    df = df.reset_index()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0] for c in df.columns]
    keep_cols = ["Date", "Open", "High", "Low", "Close"]
    df = df[keep_cols].copy()
    df.columns = ["trade_date", "open", "high", "low", "close"]
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.strftime("%Y-%m-%d")
    df["pair"] = "USD/VND"
    df["source"] = "yfinance"
    return df


def save_incremental(df: pd.DataFrame, path: Path) -> None:
    if df.empty:
        return
    if path.exists():
        old_df = pd.read_csv(path)
        combined = pd.concat([old_df, df], ignore_index=True)
        combined = combined.drop_duplicates(subset=["trade_date", "pair"], keep="last")
    else:
        combined = df
    combined = combined.sort_values("trade_date")
    combined.to_csv(path, index=False, encoding="utf-8")


if __name__ == "__main__":
    if OUTPUT_FILE.exists():
        last_date = pd.read_csv(OUTPUT_FILE)["trade_date"].max()
        start = (pd.to_datetime(last_date) - timedelta(days=2)).strftime("%Y-%m-%d")
    else:
        start = "2015-01-01"
    end = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    data = fetch_fx(start, end)
    save_incremental(data, OUTPUT_FILE)