from pathlib import Path
import time
import pandas as pd
import yfinance as yf

OUTPUT_FILE = Path("data/raw/financial_history_raw.csv")
OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

SYMBOLS_FILE = Path("data/symbols.csv")

def load_symbols() -> list[str]:
    df = pd.read_csv(SYMBOLS_FILE)
    return df["symbol"].dropna().str.strip().str.upper().drop_duplicates().tolist()


def get_row(df: pd.DataFrame, candidates: list[str], col) -> float | None:
    if df is None or df.empty:
        return None
    for name in candidates:
        if name in df.index:
            val = df.loc[name, col]
            if pd.notna(val):
                return float(val)
    return None


def parse_statements(fin: pd.DataFrame, bs: pd.DataFrame, symbol: str, period_type: str) -> list[dict]:
    if fin is None or fin.empty or bs is None or bs.empty:
        return []
    dates = sorted(set(fin.columns).intersection(set(bs.columns)))
    rows = []
    for d in dates:
        revenue = get_row(fin, ["Total Revenue", "Operating Revenue"], d)
        net_income = get_row(fin, ["Net Income", "Net Income Common Stockholders"], d)
        total_assets = get_row(bs, ["Total Assets"], d)
        total_equity = get_row(
            bs, ["Stockholders Equity", "Total Equity Gross Minority Interest", "Common Stock Equity"], d
        )
        total_debt = get_row(bs, ["Total Debt", "Total Liabilities Net Minority Interest"], d)

        roe = (net_income / total_equity) if (net_income is not None and total_equity) else None
        roa = (net_income / total_assets) if (net_income is not None and total_assets) else None
        de = (total_debt / total_equity) if (total_debt is not None and total_equity) else None

        rows.append(
            {
                "fiscal_date": pd.to_datetime(d).strftime("%Y-%m-%d"),
                "period_type": period_type,
                "symbol": symbol,
                "revenue": revenue,
                "net_income": net_income,
                "total_assets": total_assets,
                "total_equity": total_equity,
                "total_debt": total_debt,
                "roe": round(roe, 6) if roe is not None else None,
                "roa": round(roa, 6) if roa is not None else None,
                "debt_to_equity": round(de, 6) if de is not None else None,
                "source": "yfinance",
            }
        )
    return rows


def fetch_financial_history(symbol: str) -> pd.DataFrame:
    t = yf.Ticker(f"{symbol}.VN")
    rows = []
    rows.extend(parse_statements(t.financials, t.balance_sheet, symbol, "Y"))
    rows.extend(parse_statements(t.quarterly_financials, t.quarterly_balance_sheet, symbol, "Q"))
    return pd.DataFrame(rows)


def save_incremental(df: pd.DataFrame, path: Path) -> None:
    if df.empty:
        return
    if path.exists() and path.stat().st_size > 0:
        old_df = pd.read_csv(path)
        combined = pd.concat([old_df, df], ignore_index=True)
        combined = combined.drop_duplicates(subset=["symbol", "period_type", "fiscal_date"], keep="last")
    else:
        combined = df
    combined = combined.sort_values(["symbol", "period_type", "fiscal_date"])
    combined.to_csv(path, index=False, encoding="utf-8")


if __name__ == "__main__":
    for sym in TEST_SYMBOLS:
        data = fetch_financial_history(sym)
        save_incremental(data, OUTPUT_FILE)
        q_cnt = len(data[data["period_type"] == "Q"]) if not data.empty else 0
        y_cnt = len(data[data["period_type"] == "Y"]) if not data.empty else 0
        print(f"Done {sym}: {y_cnt} years, {q_cnt} quarters")
        time.sleep(0.3)