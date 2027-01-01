from pathlib import Path
import time
import pandas as pd
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

SYMBOLS_FILE = Path("data/symbols.csv")
OUTPUT_FILE = Path("data/raw/cafef_ratios_2015_2026.csv")
OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

METRIC_MAP = {
    "Chỉ số giá thị trường trên thu nhập (P/E)": "pe",
    "Giá trị sổ sách của cổ phiếu (BVPS)": "bvps",
    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)": "eps",
    "Tỷ suất lợi nhuận gộp biên": "gross_margin",
    "Tỷ suất lợi nhuận trên vốn chủ sở hữu bình quân (ROEA)": "roea",
    "Tỷ suất sinh lợi trên doanh thu thuần": "net_margin",
    "Tỷ suất sinh lợi trên tổng tài sản bình quân (ROAA)": "roaa",
    "Tỷ số Nợ trên Tổng tài sản": "debt_to_assets",
}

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


def parse_cs_table(html: str, symbol: str) -> tuple[list[dict], list[int]]:
    soup = BeautifulSoup(html, "lxml")
    tbl = soup.find("table", id="table_cs_cstc")
    if not tbl:
        return [], []
    rows = tbl.find_all("tr")
    if len(rows) < 2:
        return [], []

    header_cells = [c.get_text(strip=True) for c in rows[0].find_all(["td", "th"])]
    year_cols = []
    for idx, text in enumerate(header_cells):
        if text.isdigit() and 2015 <= int(text) <= 2026:
            year_cols.append((idx, int(text)))

    years = [yr for _, yr in year_cols]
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
    return records, years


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
    wide = wide.rename(columns=METRIC_MAP)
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

        for i, sym in enumerate(pending, start=1):
            url = f"https://s.cafef.vn/bao-cao-tai-chinh/{sym}/IncSta/2026/0/0/0/ket-qua-hoat-dong-kinh-doanh.chn"
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(2500)
            except Exception as e:
                print(f"[{i}/{len(pending)}] SKIP {sym} (goto error: {e})")
                continue

            sym_records = []
            seen_years = set()

            # Trang 1 (mặc định đang hiển thị)
            recs, yrs = parse_cs_table(page.content(), sym)
            sym_records.extend(recs)
            seen_years.update(yrs)

            # Lùi sang các trang 2, 3, 4 bằng hàm JS của CafeF
            for page_num in [2, 3, 4]:
                if seen_years and min(seen_years) <= 2015:
                    break
                try:
                    page.evaluate(f"TAI_CHINH.GetChisoTC({page_num})")
                    page.wait_for_timeout(1500)
                except Exception:
                    break
                recs, yrs = parse_cs_table(page.content(), sym)
                if not yrs or set(yrs).issubset(seen_years):
                    break
                sym_records.extend(recs)
                seen_years.update(yrs)

            save_incremental(sym_records, OUTPUT_FILE)
            years_found = sorted(seen_years)
            print(f"[{i}/{len(pending)}] Done {sym}: {len(sym_records)} metrics | years: {years_found}")
            time.sleep(0.3)

        browser.close()