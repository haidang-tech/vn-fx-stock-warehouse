from pathlib import Path
import re
import time
import pandas as pd
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

SYMBOLS_FILE = Path("data/symbols.csv")
RATIOS_FILE = Path("data/raw/cafef_ratios_2015_2026.csv")
STOCK_FILE = Path("data/raw/stock_daily_raw.csv")


def parse_number(val: str) -> float | None:
    s = val.strip().replace(",", "")
    if not s or s in ("-", "N/A"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def normalize_label(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def parse_summary_table(html: str, table_id: str, target_years: set[int]) -> dict[int, dict[str, float]]:
    soup = BeautifulSoup(html, "lxml")
    tbl = soup.find("table", id=table_id)
    if not tbl:
        return {}
    rows = tbl.find_all("tr")
    if len(rows) < 2:
        return {}

    h_cells = [c.get_text(" ", strip=True) for c in rows[0].find_all(["td", "th"])]
    year_cols: dict[int, int] = {}
    for idx, text in enumerate(h_cells):
        t = text.strip()
        if re.search(r"Q[1-4]", t, re.IGNORECASE):
            continue
        m = re.search(r"(20\d{2})", t)
        if m:
            yr = int(m.group(1))
            if yr in target_years:
                year_cols[idx] = yr

    if not year_cols:
        return {}

    result: dict[int, dict[str, float]] = {yr: {} for yr in year_cols.values()}
    for r in rows[1:]:
        cells = [c.get_text(" ", strip=True) for c in r.find_all(["td", "th"])]
        if len(cells) < 2:
            continue
        label = normalize_label(cells[0])
        if not label:
            continue
        for idx, yr in year_cols.items():
            if idx < len(cells):
                num = parse_number(cells[idx])
                if num is not None:
                    result[yr][label] = num
    return result


def fetch_yearly_report(page, report_type: str, table_id: str, target_years: set[int]) -> dict[int, dict[str, float]]:
    collected: dict[int, dict[str, float]] = {}
    for pg in [1, 2]:
        try:
            page.evaluate(f"TAI_CHINH.getDataReportSummary({pg}, 4, '{report_type}', 1)")
            page.wait_for_timeout(1200)
        except Exception:
            continue
        parsed = parse_summary_table(page.content(), table_id, target_years)
        for yr, vals in parsed.items():
            if vals and yr not in collected:
                collected[yr] = vals
        if target_years.issubset(collected.keys()):
            return collected
    return collected


def pick_metric(data: dict[str, float], keywords: list[str]) -> float | None:
    for kw in keywords:
        for k, v in data.items():
            if kw in k:
                return v
    return None


def load_2022_close_prices() -> dict[str, float]:
    if not STOCK_FILE.exists():
        return {}
    df = pd.read_csv(STOCK_FILE, usecols=["symbol", "trade_date", "close"])
    df = df[df["trade_date"].str.startswith("2022-")]
    df = df.sort_values(["symbol", "trade_date"])
    last_close = df.groupby("symbol")["close"].last().to_dict()
    return {str(k).upper(): float(v) for k, v in last_close.items()}


def compute_2022_ratios(
    inc_2022: dict[str, float],
    bs_2021: dict[str, float],
    bs_2022: dict[str, float],
    close_2022: float | None,
) -> dict[str, float | None]:
    rev = pick_metric(inc_2022, ["doanh thu thuần", "tổng doanh thu hoạt động"])
    gp = pick_metric(inc_2022, ["lợi nhuận gộp"])
    ni = pick_metric(
        inc_2022,
        [
            "lợi nhuận sau thuế của cổ đông công ty mẹ",
            "lợi nhuận sau thuế thu nhập doanh nghiệp",
            "lợi nhuận sau thuế",
        ],
    )
    eps = pick_metric(inc_2022, ["lãi cơ bản trên cổ phiếu", "thu nhập trên mỗi cổ phần"])

    assets_22 = pick_metric(bs_2022, ["tổng cộng tài sản", "tổng tài sản"])
    assets_21 = pick_metric(bs_2021, ["tổng cộng tài sản", "tổng tài sản"])
    liab_22 = pick_metric(bs_2022, ["nợ phải trả"])
    equity_22 = pick_metric(bs_2022, ["vốn chủ sở hữu"])
    equity_21 = pick_metric(bs_2021, ["vốn chủ sở hữu"])

    avg_assets = (assets_21 + assets_22) / 2 if (assets_21 and assets_22) else assets_22
    avg_equity = (equity_21 + equity_22) / 2 if (equity_21 and equity_22) else equity_22

    gross_margin = round((gp / rev) * 100, 2) if (gp is not None and rev) else None
    net_margin = round((ni / rev) * 100, 2) if (ni is not None and rev) else None
    roaa = round((ni / avg_assets) * 100, 2) if (ni is not None and avg_assets) else None
    roea = round((ni / avg_equity) * 100, 2) if (ni is not None and avg_equity) else None
    debt_to_assets = round((liab_22 / assets_22) * 100, 2) if (liab_22 is not None and assets_22) else None

    pe = None
    if close_2022 is not None and eps and eps != 0:
        price_vnd = close_2022 * 1000 if close_2022 < 1000 else close_2022
        pe = round(price_vnd / eps, 2)

    return {
        "pe": pe,
        "bvps": None,
        "eps": round(eps / 1000, 2) if (eps is not None and abs(eps) > 100) else eps,
        "gross_margin": gross_margin,
        "roea": roea,
        "net_margin": net_margin,
        "roaa": roaa,
        "debt_to_assets": debt_to_assets,
    }


def save_rows(rows: list[dict], path: Path) -> None:
    if not rows:
        return
    new_df = pd.DataFrame(rows)
    old_df = pd.read_csv(path)
    combined = pd.concat([old_df, new_df], ignore_index=True)
    combined = combined.drop_duplicates(subset=["symbol", "year"], keep="last")
    combined = combined.sort_values(["symbol", "year"])
    combined.to_csv(path, index=False, encoding="utf-8")


if __name__ == "__main__":
    symbols = pd.read_csv(SYMBOLS_FILE)["symbol"].str.strip().str.upper().tolist()
    df_existing = pd.read_csv(RATIOS_FILE)
    have_2022 = set(df_existing.loc[df_existing["year"] == 2022, "symbol"].str.upper())
    pending = [s for s in symbols if s not in have_2022]

    print(f"Cần tính bù năm 2022 cho {len(pending)} mã.")
    if not pending:
        raise SystemExit(0)

    close_2022_map = load_2022_close_prices()
    buffer_rows = []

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
                page.wait_for_timeout(2000)

                inc_data = fetch_yearly_report(page, "KQKD", "table_KQKD", {2022})
                bs_data = fetch_yearly_report(page, "CDKT", "table_CDKT", {2021, 2022})

                inc_22 = inc_data.get(2022, {})
                bs_21 = bs_data.get(2021, {})
                bs_22 = bs_data.get(2022, {})

                if not inc_22 and not bs_22:
                    print(f"[{i}/{len(pending)}] SKIP {sym} (không tìm thấy cột năm 2022)")
                    continue

                ratios = compute_2022_ratios(inc_22, bs_21, bs_22, close_2022_map.get(sym))
                row = {"symbol": sym, "year": 2022, "source": "cafef_bctc_calc", **ratios}
                buffer_rows.append(row)
                print(
                    f"[{i}/{len(pending)}] OK {sym} -> ROAA:{ratios['roaa']} | ROEA:{ratios['roea']} | "
                    f"GM:{ratios['gross_margin']} | NM:{ratios['net_margin']} | D/A:{ratios['debt_to_assets']}"
                )

                if len(buffer_rows) >= 10:
                    save_rows(buffer_rows, RATIOS_FILE)
                    buffer_rows.clear()
            except Exception as e:
                print(f"[{i}/{len(pending)}] ERR {sym}: {e}")
            time.sleep(0.3)

        if buffer_rows:
            save_rows(buffer_rows, RATIOS_FILE)
        browser.close()