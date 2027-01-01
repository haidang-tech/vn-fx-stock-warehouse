from pathlib import Path
import time
import pandas as pd
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

SYMBOLS_FILE = Path("data/symbols.csv")
OUTPUT_FILE = Path("data/raw/cafef_ratios_2015_2026.csv")
OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

TARGET_YEARS = [2026, 2022, 2018]


def load_symbols() -> list[str]:
    df = pd.read_csv(SYMBOLS_FILE)
    return df["symbol"].dropna().str.strip().str.upper().drop_duplicates().tolist()


def load_done_symbols(path: Path) -> set[str]:
    if not path.exists() or path.stat().st_size == 0:
        return set()
    df = pd.read_csv(path, usecols=["symbol"])
    return set(df["symbol"].dropna().str.strip().str.upper().unique())


def parse_number(val: str) -> float | None:
    s = val.strip().replace(",", "")
    if not s or s in ("-", "N/A"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_cs_table(html: str, symbol: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    tbl = soup.find("table", id="table_cs_cstc")
    if not tbl:
        return []
    rows = tbl.find_all("tr")
    if len(rows) < 2:
        return []

    header_cells = [c.get_text(strip=True) for c in rows[0].find_all(["td", "th"])]
    year_cols = []
    for idx, text in enumerate(header_cells):
        if text.isdigit() and 2015 <= int(text) <= 2026:
            year_cols.append((idx, int(text)))

    records = []
    for r in rows[1:]:
        cells = [c.get_text(strip=True) for c in r.find_all(["td", "th"])]
        if not cells:
            continue
        metric = cells[0]
        if not metric:
            continue
        for idx, yr in year_cols:
            if idx < len(cells):
                num = parse_number(cells[idx])
                if num is not None:
                    records.append(
                        {
                            "symbol": symbol,
                            "year": yr,
                            "metric": metric,
                            "value": num,
                            "source": "cafef",
                        }
                    )
    return records


def save_incremental(rows: list[dict], path: Path) -> None:
    if not rows:
        return
    df = pd.DataFrame(rows)
    wide = df.pivot_table(
        index=["symbol", "year", "source"],
        columns="metric",
        values="value",
        aggfunc="first",
    ).reset_index()
    wide.columns.name = None

    if path.exists() and path.stat().st_size > 0:
        old_df = pd.read_csv(path)
        combined = pd.concat([old_df, wide], ignore_index=True)
        combined = combined.drop_duplicates(subset=["symbol", "year"], keep="last")
    else:
        combined = wide

    combined = combined.sort_values(["symbol", "year"])
    combined.to_csv(path, index=False, encoding="utf-8")


if __name__ == "__main__":
    symbols = load_symbols()
    done = load_done_symbols(OUTPUT_FILE)
    pending = [s for s in symbols if s not in done]
    print(f"Total: {len(symbols)} | Done: {len(done)} | Pending: {len(pending)}")

    if not pending:
        print("All symbols already crawled.")
        raise SystemExit(0)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
        page = context.new_page()
        pending = [s for s in symbols if s not in done][:3]

        for i, sym in enumerate(pending, start=1):
            sym_records = []
            for yr in TARGET_YEARS:
                url = f"https://s.cafef.vn/bao-cao-tai-chinh/{sym}/IncSta/{yr}/0/0/0/ket-qua-hoat-dong-kinh-doanh.chn"
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)
                recs = parse_cs_table(page.content(), sym)
                sym_records.extend(recs)
                time.sleep(0.5)

            save_incremental(sym_records, OUTPUT_FILE)
            years_found = sorted({r["year"] for r in sym_records})
            print(f"[{i}/{len(pending)}] Done {sym}: {len(sym_records)} rows | years: {years_found}")

        browser.close()