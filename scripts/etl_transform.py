from pathlib import Path
import pandas as pd

DATA_DIR = Path("data")
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

SYMBOLS_FILE = DATA_DIR / "symbols.csv"
FX_FILE = RAW_DIR / "usd_vnd_raw.csv"
STOCK_FILE = RAW_DIR / "stock_daily_raw.csv"
RATIOS_FILE = RAW_DIR / "cafef_ratios_2015_2026.csv"


def build_dim_date(start: str = "2015-01-01", end: str = "2025-12-31") -> pd.DataFrame:
    dates = pd.date_range(start=start, end=end, freq="D")
    dim_date = pd.DataFrame({"full_date": dates})
    dim_date["date_key"] = dim_date["full_date"].dt.strftime("%Y%m%d").astype(int)
    dim_date["year"] = dim_date["full_date"].dt.year
    dim_date["quarter"] = dim_date["full_date"].dt.quarter
    dim_date["month"] = dim_date["full_date"].dt.month
    dim_date["day"] = dim_date["full_date"].dt.day
    dim_date["day_of_week"] = dim_date["full_date"].dt.dayofweek + 1
    dim_date["is_weekend"] = dim_date["day_of_week"].isin([6, 7]).astype(int)
    # Cờ sự kiện mở rộng biên độ tỷ giá Q4/2022 (17/10/2022)
    dim_date["is_post_q4_2022"] = (dim_date["full_date"] >= pd.Timestamp("2022-10-17")).astype(int)
    dim_date["full_date"] = dim_date["full_date"].dt.strftime("%Y-%m-%d")
    cols = [
        "date_key",
        "full_date",
        "year",
        "quarter",
        "month",
        "day",
        "day_of_week",
        "is_weekend",
        "is_post_q4_2022",
    ]
    return dim_date[cols]


def build_dim_industry_and_company() -> tuple[pd.DataFrame, pd.DataFrame]:
    df = pd.read_csv(SYMBOLS_FILE)
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    df = df.drop_duplicates(subset=["symbol"]).sort_values("symbol").reset_index(drop=True)

    ind_col = next((c for c in ["industry", "sector", "nganh", "industry_name"] if c in df.columns), None)
    if ind_col:
        df["industry_name"] = df[ind_col].fillna("Khác").astype(str).str.strip()
    else:
        df["industry_name"] = "Chưa phân ngành"

    dim_industry = (
        df[["industry_name"]]
        .drop_duplicates()
        .sort_values("industry_name")
        .reset_index(drop=True)
    )
    dim_industry.insert(0, "industry_key", dim_industry.index + 1)

    dim_company = df.merge(dim_industry, on="industry_name", how="left")
    dim_company.insert(0, "company_key", dim_company.index + 1)
    if ind_col and ind_col != "industry_name":
        dim_company = dim_company.drop(columns=[ind_col])

    # Đưa khóa lên đầu cho sạch
    front_cols = ["company_key", "industry_key", "symbol"]
    other_cols = [c for c in dim_company.columns if c not in front_cols]
    dim_company = dim_company[front_cols + other_cols]

    return dim_industry, dim_company


def build_fact_macro_fx(dim_date: pd.DataFrame) -> pd.DataFrame:
    if not FX_FILE.exists():
        return pd.DataFrame()
    df = pd.read_csv(FX_FILE)
    date_col = next((c for c in ["trade_date", "date", "Date"] if c in df.columns), None)
    if date_col is None:
        return df

    df["full_date"] = pd.to_datetime(df[date_col]).dt.strftime("%Y-%m-%d")
    df = df.merge(dim_date[["date_key", "full_date"]], on="full_date", how="inner")
    df = df.drop_duplicates(subset=["date_key"]).sort_values("date_key").reset_index(drop=True)

    # Tính cú sốc tỷ giá bất đối xứng EX_POS / EX_NEG nếu có cột close
    val_col = next((c for c in ["close", "usd_vnd", "rate", "Close"] if c in df.columns), None)
    if val_col:
        df["ex_return"] = (df[val_col].pct_change() * 100).round(4)
        df["ex_pos"] = df["ex_return"].clip(lower=0)
        df["ex_neg"] = df["ex_return"].clip(upper=0)

    cols = ["date_key"] + [c for c in df.columns if c not in ("date_key", "full_date", date_col)]
    return df[cols]


def build_fact_stock_daily(dim_date: pd.DataFrame, dim_company: pd.DataFrame) -> pd.DataFrame:
    if not STOCK_FILE.exists():
        return pd.DataFrame()
    df = pd.read_csv(STOCK_FILE)
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    date_col = next((c for c in ["trade_date", "date", "Date"] if c in df.columns), None)
    if date_col is None:
        return df

    df["full_date"] = pd.to_datetime(df[date_col]).dt.strftime("%Y-%m-%d")
    df = df.merge(dim_date[["date_key", "full_date"]], on="full_date", how="inner")
    df = df.merge(dim_company[["company_key", "industry_key", "symbol"]], on="symbol", how="inner")
    df = df.drop_duplicates(subset=["date_key", "company_key"]).sort_values(["company_key", "date_key"]).reset_index(drop=True)

    # Tính lợi suất cổ phiếu hàng ngày R (%)
    price_col = next((c for c in ["close", "adj_close", "Close"] if c in df.columns), None)
    if price_col:
        df["stock_return"] = (df.groupby("company_key")[price_col].pct_change() * 100).round(4)

    keep_cols = ["date_key", "company_key", "industry_key"] + [
        c for c in df.columns if c not in ("date_key", "company_key", "industry_key", "symbol", "full_date", date_col)
    ]
    return df[keep_cols]


def build_fact_financial_annual(dim_company: pd.DataFrame) -> pd.DataFrame:
    df = pd.read_csv(RATIOS_FILE)
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    df["year"] = pd.to_numeric(df["year"], errors="coerce")
    df = df[df["year"].between(2015, 2025)].copy()
    df["year"] = df["year"].astype(int)

    ratio_cols = ["pe", "bvps", "eps", "gross_margin", "roea", "net_margin", "roaa", "debt_to_assets"]
    existing_ratios = [c for c in ratio_cols if c in df.columns]
    df = df.dropna(subset=existing_ratios, how="all")

    df = df.merge(dim_company[["company_key", "industry_key", "symbol"]], on="symbol", how="inner")
    df = df.drop_duplicates(subset=["company_key", "year"], keep="last").sort_values(["company_key", "year"])

    cols = ["year", "company_key", "industry_key"] + existing_ratios + (["source"] if "source" in df.columns else [])
    return df[cols]


def main() -> None:
    dim_date = build_dim_date()
    dim_date.to_csv(PROCESSED_DIR / "dim_date.csv", index=False, encoding="utf-8")
    print(f"dim_date: {len(dim_date):,} rows")

    dim_industry, dim_company = build_dim_industry_and_company()
    dim_industry.to_csv(PROCESSED_DIR / "dim_industry.csv", index=False, encoding="utf-8")
    print(f"dim_industry: {len(dim_industry):,} rows")

    dim_company.to_csv(PROCESSED_DIR / "dim_company.csv", index=False, encoding="utf-8")
    print(f"dim_company: {len(dim_company):,} rows")

    fact_fx = build_fact_macro_fx(dim_date)
    if not fact_fx.empty:
        fact_fx.to_csv(PROCESSED_DIR / "fact_macro_fx.csv", index=False, encoding="utf-8")
        print(f"fact_macro_fx: {len(fact_fx):,} rows")

    fact_stock = build_fact_stock_daily(dim_date, dim_company)
    if not fact_stock.empty:
        fact_stock.to_csv(PROCESSED_DIR / "fact_stock_daily.csv", index=False, encoding="utf-8")
        print(f"fact_stock_daily: {len(fact_stock):,} rows")

    fact_fin = build_fact_financial_annual(dim_company)
    fact_fin.to_csv(PROCESSED_DIR / "fact_financial_annual.csv", index=False, encoding="utf-8")
    print(f"fact_financial_annual: {len(fact_fin):,} rows")

    print(f"\nHoàn tất! Toàn bộ bảng Galaxy Schema đã được lưu tại: {PROCESSED_DIR.resolve()}")


if __name__ == "__main__":
    main()