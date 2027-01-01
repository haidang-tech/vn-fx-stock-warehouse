from pathlib import Path
from playwright.sync_api import sync_playwright

HTML_DIR = Path("data/raw/html_cache")
HTML_DIR.mkdir(parents=True, exist_ok=True)


def fetch_cafef_html(symbol: str, url_type: str = "IncSta") -> Path:
    url = f"https://s.cafef.vn/bao-cao-tai-chinh/{symbol}/{url_type}/2026/0/0/0/ket-qua-hoat-dong-kinh-doanh.chn"
    out_file = HTML_DIR / f"{symbol}_{url_type}_2026.html"

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        html = page.content()
        out_file.write_text(html, encoding="utf-8")
        browser.close()

    return out_file


if __name__ == "__main__":
    path = fetch_cafef_html("VNM", "IncSta")
    print(f"Saved: {path} ({path.stat().st_size} bytes)")