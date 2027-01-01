# VN-FX-Stock Warehouse

Kho dữ liệu phục vụ phân tích **độ nhạy tỷ giá USD/VND bất đối xứng** của cổ phiếu Việt Nam
(hiệu ứng khi USD tăng giá so với khi USD giảm giá).

- **Kiến trúc dữ liệu:** Galaxy Schema (SQL Server / T-SQL, database `VN_FX_Stock_DW`)
- **Lưu trữ:** các bảng thành phần được ETL xuất ra CSV trong `data/processed/`
- **Thu thập & làm sạch:** tự động hóa bằng GitHub Actions (cào dữ liệu ngày → chạy ETL → commit dữ liệu)
- **Phạm vi dữ liệu:** 150 mã cổ phiếu HOSE, 2015–2025 (dữ liệu thô mới hơn, tới 2026)

---

## Mục lục

1. [Cấu trúc project](#1-cấu-trúc-project)
2. [Quy trình tổng thể](#2-quy-trình-tổng-thể)
3. [Chi tiết các script](#3-chi-tiết-các-script)
4. [Tự động hóa với GitHub Actions](#4-tự-động-hóa-với-github-actions)
5. [Mô hình dữ liệu (SQL Server – Galaxy Schema)](#5-mô-hình-dữ-liệu-sql-server--galaxy-schema)
6. [Dữ liệu đầu ra](#6-dữ-liệu-đầu-ra)
7. [Cài đặt & chạy thủ công](#7-cài-đặt--chạy-thủ-công)
8. [Ghi chú & hạn chế](#8-ghi-chú--hạn-chế)

---

## 1. Cấu trúc project

```text
vn-fx-stock-warehouse/
├── .github/
│   └── workflows/
│       ├── crawl_fx.yml              # Cron 18:00 T2–T6: cào tỷ giá USD/VND
│       ├── crawl_stock.yml           # Cron 18:30 T2–T6: cào giá cổ phiếu ngày
│       └── run_etl.yml               # Cron 19:00 T2–T6: chạy ETL → 6 bảng processed
├── data/
│   ├── symbols.csv                   # Danh sách 150 mã + phân ngành/nhóm
│   ├── raw/                          # Dữ liệu thô (incremental, append + dedupe)
│   │   ├── usd_vnd_raw.csv           #   Tỷ giá USD/VND từ yfinance
│   │   ├── stock_daily_raw.csv       #   OHLCV cổ phiếu ngày từ Entrade
│   │   └── cafef_ratios_2015_2026.csv#   Chỉ số tài chính năm từ CafeF
│   └── processed/                    # 6 bảng của Galaxy Schema
│       ├── dim_date.csv
│       ├── dim_industry.csv
│       ├── dim_company.csv
│       ├── fact_macro_fx.csv
│       ├── fact_stock_daily.csv
│       └── fact_financial_annual.csv
├── scripts/
│   ├── crawl_fx.py                   # Cào tỷ giá USD/VND (yfinance)
│   ├── crawl_stock.py                # Cào OHLCV cổ phiếu (Entrade API)
│   ├── crawl_financials_cafef.py     # Cào chỉ số tài chính (Playwright + CafeF)
│   ├── backfill_2022_from_bctc.py    # Tính bù chỉ số năm 2022 từ BCTC
│   └── etl_transform.py              # Làm sạch, join khóa, tính chỉ tiêu → processed/
├── sql/
│   └── schema_ddl.sql                # DDL tạo database & các bảng (T-SQL)
├── requirements.txt                  # pandas, yfinance, requests
└── README.md
```

### Ý nghĩa các file

| File | Vai trò |
|---|---|
| `data/symbols.csv` | Nguồn danh mục: `symbol`, `exchange`, `sector`, `group`, `exchange_2015_2025`. 150 mã, tất cả HOSE; 3 nhóm `XUAT_KHAU_RONG`, `NHAP_KHAU_NGOAI_TE`, `NOI_DIA_DOI_CHUNG` (mỗi nhóm 50 mã); 9 ngành (`sector`). |
| `scripts/crawl_*.py` | Các crawler ghi nối (incremental) vào `data/raw/`, không ghi đè dữ liệu cũ. |
| `scripts/etl_transform.py` | Sinh toàn bộ bảng `data/processed/` từ `symbols.csv` + `data/raw/`. |
| `sql/schema_ddl.sql` | Tạo database `VN_FX_Stock_DW` và định nghĩa schema mục tiêu (dimension, fact, khóa, index). |

---

## 2. Quy trình tổng thể

```mermaid
flowchart LR
    S[symbols.csv<br/>150 mã, ngành, nhóm] --> CS[crawl_stock.py]
    S --> CF[crawl_financials_cafef.py]
    S --> BF[backfill_2022_from_bctc.py]

    YF[yfinance<br/>VND=X] --> CX[crawl_fx.py]
    EN[Entrade API<br/>ohlcs/stock] --> CS
    CAFE[CafeF<br/>Playwright] --> CF
    CAFE --> BF

    CX --> RF[raw/usd_vnd_raw.csv]
    CS --> RS[raw/stock_daily_raw.csv]
    CF --> RR[raw/cafef_ratios_2015_2026.csv]
    RS -. giá close 2022 .-> BF
    BF --> RR

    RF --> ETL[etl_transform.py]
    RS --> ETL
    RR --> ETL
    S --> ETL

    ETL --> DD[dim_date]
    ETL --> DI[dim_industry]
    ETL --> DC[dim_company]
    ETL --> FF[fact_macro_fx]
    ETL --> FS[fact_stock_daily]
    ETL --> FA[fact_financial_annual]

    DD --> SQL[(VN_FX_Stock_DW<br/>SQL Server)]
    DI --> SQL
    DC --> SQL
    FF --> SQL
    FS --> SQL
    FA --> SQL
```

### Các giai đoạn

1. **Thu thập dữ liệu thô** (`data/raw/`)
   - **Tỷ giá USD/VND** — `crawl_fx.py`, chạy tự động hằng ngày.
   - **Giá cổ phiếu ngày (OHLCV)** — `crawl_stock.py`, chạy tự động hằng ngày.
   - **Chỉ số tài chính năm** — `crawl_financials_cafef.py`, chạy thủ công (một lần/mã).
   - **Bù dữ liệu tài chính 2022** — `backfill_2022_from_bctc.py`, chạy thủ công khi thiếu năm 2022.
2. **ETL / làm sạch** (`etl_transform.py`) → sinh 6 bảng trong `data/processed/`.
3. **Tự động hóa** — 3 workflow GitHub Actions, sau mỗi lần crawl/ETL bot tự commit CSV mới lên `main`.
4. **Khai thác** — nạp CSV vào SQL Server theo `sql/schema_ddl.sql` (bảng `fact_mining_results` dành cho kết quả hồi quy/phân cụm) và kết nối Power BI.

---

## 3. Chi tiết các script

### 3.1. `scripts/crawl_fx.py` — Tỷ giá USD/VND

- **Nguồn:** `yfinance`, mã `VND=X` (`Open, High, Low, Close`).
- **Đầu ra:** `data/raw/usd_vnd_raw.csv`
  - Cột: `trade_date, open, high, low, close, pair, source` (`pair = "USD/VND"`, `source = "yfinance"`).
- **Cơ chế incremental:** nếu file đã tồn tại, lấy `trade_date` lớn nhất rồi cào lùi **2 ngày** đến hôm nay + 1; gộp với dữ liệu cũ, bỏ trùng theo `(trade_date, pair)` (giữ bản mới), sắp xếp theo ngày.
- **Hiện trạng:** ~3.124 dòng, 2015-01-01 → 2026-12-31.

### 3.2. `scripts/crawl_stock.py` — Giá cổ phiếu ngày

- **Danh mục:** đọc `symbol` từ `data/symbols.csv` (150 mã).
- **Nguồn:** Entrade `https://services.entrade.com.vn/chart-api/v2/ohlcs/stock` (resolution `1D`, tham số `symbol`, `from`, `to` dạng timestamp).
- **Đầu ra:** `data/raw/stock_daily_raw.csv`
  - Cột: `trade_date, symbol, open, high, low, close, volume`.
- **Cơ chế incremental (theo từng mã):**
  - Mã đã có dữ liệu → cào từ `max(trade_date) − 2 ngày` đến hôm nay.
  - Mã mới → cào từ `2015-01-01`.
  - Gộp, bỏ trùng theo `(trade_date, symbol)`, giữ bản mới; sort theo `symbol, trade_date`.
- **Chịu lỗi:** mã lỗi request được bỏ qua, in danh sách `Skipped`; nghỉ 0,3 giây giữa các mã.
- **Hiện trạng:** ~437.400 dòng, 152 mã (2 mã không còn trong `symbols.csv`), 2015-01-05 → 2026-12-31.

### 3.3. `scripts/crawl_financials_cafef.py` — Chỉ số tài chính năm

- **Danh mục:** `data/symbols.csv`; **nguồn:** CafeF (`s.cafef.vn/bao-cao-tai-chinh/<SYM>/IncSta/...`) qua **Playwright Chromium headless** + **BeautifulSoup**.
- **Bảng dữ liệu:** `table_cs_cstc`, ánh xạ 8 chỉ tiêu tiếng Việt → cột tiếng Anh:

  | Cột | Chỉ tiêu CafeF |
  |---|---|
  | `pe` | P/E |
  | `bvps` | Giá trị sổ sách/cổ phiếu |
  | `eps` | EPS 4 quý gần nhất |
  | `gross_margin` | Tỷ suất lợi nhuận gộp biên |
  | `roea` | ROEA (vốn chủ sở hữu bình quân) |
  | `net_margin` | Tỷ suất sinh lợi trên doanh thu thuần |
  | `roaa` | ROAA (tổng tài sản bình quân) |
  | `debt_to_assets` | Nợ trên Tổng tài sản |

- **Lật trang:** gọi JS `TAI_CHINH.GetChisoTC(page)` cho trang 2–4 đến khi gặp năm ≤ 2015.
- **Đầu ra:** `data/raw/cafef_ratios_2015_2026.csv`
  - Cột: `symbol, year, source, pe, bvps, eps, gross_margin, roea, net_margin, roaa, debt_to_assets` (dạng wide, `source = "cafef"`).
- **Cơ chế incremental:** chỉ cào các mã **chưa có** trong file (theo `symbol`), gộp và bỏ trùng theo `(symbol, year)`.
- **Hiện trạng:** ~1.628 dòng (gồm cả năm 2026), 150 mã, 2015–2026.

### 3.4. `scripts/backfill_2022_from_bctc.py` — Tính bù chỉ số năm 2022

Một số mã bị thiếu chỉ số năm 2022 trên CafeF; script lấy báo cáo tài chính (KQKD, CĐKT) và tự tính lại:

- **Input:** các mã trong `symbols.csv` chưa có dòng năm 2022 trong file ratios; bảng `KQKD` (`table_KQKD`) và `CDKT` (`table_CDKT`) qua Playwright; giá đóng cửa cuối 2022 từ `stock_daily_raw.csv`.
- **Công thức:**

  | Chỉ tiêu | Cách tính |
  |---|---|
  | `gross_margin` | Lợi nhuận gộp / Doanh thu thuần × 100 |
  | `net_margin` | LN sau thuế / Doanh thu thuần × 100 |
  | `roaa` | LN sau thuế / Tổng tài sản bình quân (2021, 2022) × 100 |
  | `roea` | LN sau thuế / Vốn chủ sở hữu bình quân (2021, 2022) × 100 |
  | `debt_to_assets` | Nợ phải trả / Tổng tài sản × 100 |
  | `pe` | Giá đóng cửa 2022 (quy đổi VND) / EPS |
  | `eps` | Lãi cơ bản trên cổ phiếu (chuẩn hóa về nghìn đồng nếu > 100) |
  | `bvps` | Để trống (`None`) |

- **Đầu ra:** ghi thêm vào `cafef_ratios_2015_2026.csv` với `source = "cafef_bctc_calc"`, bỏ trùng theo `(symbol, year)` (giữ bản mới), flush mỗi 10 mã.
- **Hiện trạng:** 145 dòng `cafef_bctc_calc` đã được bổ sung.

### 3.5. `scripts/etl_transform.py` — Làm sạch & sinh Galaxy Schema

Chạy một lần sinh toàn bộ 6 bảng trong `data/processed/`. Đường dẫn tính tương đối theo thư mục gốc repo.

| Hàm | Bảng | Logic chính |
|---|---|---|
| `build_dim_date` | `dim_date.csv` | Dải ngày **2015-01-01 → 2025-12-31** (4.018 ngày). `date_key = YYYYMMDD`; `year, quarter, month, day`; `day_of_week` (1 = Thứ 2 … 7 = Chủ nhật); `is_weekend`; `is_post_q4_2022` = 1 nếu ngày ≥ **2022-10-17** (mốc mở rộng biên độ tỷ giá Q4/2022). |
| `build_dim_industry_and_company` | `dim_industry.csv`, `dim_company.csv` | Đọc `symbols.csv`, chuẩn hóa `symbol` (upper, bỏ trùng, sort). Cột ngành lấy từ `sector` (fallback `industry`, …, thiếu thì `"Khác"`/`"Chưa phân ngành"`). `industry_key` và `company_key` đánh số từ 1. `dim_company` giữ `exchange, group, exchange_2015_2025, industry_name`. |
| `build_fact_macro_fx` | `fact_macro_fx.csv` | Join FX thô với `dim_date` (inner, cắt dữ liệu ngoài 2015–2025), bỏ trùng `date_key`. Tính: `ex_return = pct_change(close) × 100` (%); `ex_pos = max(ex_return, 0)`; `ex_neg = min(ex_return, 0)` — **hai biến cú sốc bất đối xứng**. |
| `build_fact_stock_daily` | `fact_stock_daily.csv` | Join cổ phiếu thô với `dim_date` (inner) và `dim_company` (inner theo `symbol` → chỉ giữ mã có trong danh mục). Bỏ trùng `(date_key, company_key)`. `stock_return = pct_change(close) × 100` theo từng công ty. |
| `build_fact_financial_annual` | `fact_financial_annual.csv` | Lọc năm **2015–2025**, bỏ dòng mà cả 8 chỉ tiêu đều rỗng, join `dim_company`, bỏ trùng `(company_key, year)` giữ bản cuối. Cột: `pe, bvps, eps, gross_margin, roea, net_margin, roaa, debt_to_assets, source`. |

Sau khi chạy, script in số dòng từng bảng và thông báo hoàn tất.

---

## 4. Tự động hóa với GitHub Actions

Cả 3 workflow: chạy trên `ubuntu-latest`, Python **3.12**, cache `pip`, cài `requirements.txt`, có `workflow_dispatch` (chạy tay), quyền `contents: write` để bot commit & push. Nếu không có thay đổi thì không tạo commit (`git diff --cached --quiet`).

| Workflow | Lịch cron (UTC) | Giờ Việt Nam (UTC+7) | Script | File được commit |
|---|---|---|---|---|
| `crawl_fx.yml` | `0 11 * * 1-5` | 18:00, Thứ 2 – Thứ 6 | `scripts/crawl_fx.py` | `data/raw/usd_vnd_raw.csv` |
| `crawl_stock.yml` | `30 11 * * 1-5` | 18:30, Thứ 2 – Thứ 6 | `scripts/crawl_stock.py` | `data/raw/stock_daily_raw.csv` |
| `run_etl.yml` | `0 12 * * 1-5` | 19:00, Thứ 2 – Thứ 6 | `scripts/etl_transform.py` | 6 file trong `data/processed/` |

Thứ tự trong ngày: **crawl FX + crawl cổ phiếu → ETL**. Commit message tự động:

- `chore(fx): update USD/VND raw data`
- `chore(stock): update daily stock raw data`
- `chore(etl): refresh Galaxy Schema CSVs`

> Hai script tài chính (`crawl_financials_cafef.py`, `backfill_2022_from_bctc.py`) **không có workflow** vì cần Playwright/Chromium và chạy theo lô mã — thực hiện thủ công.

---

## 5. Mô hình dữ liệu (SQL Server – Galaxy Schema)

DDL nằm ở `sql/schema_ddl.sql`; database đích **`VN_FX_Stock_DW`** (tạo nếu chưa có).

```mermaid
erDiagram
    dim_date ||--o{ fact_macro_fx : "date_key"
    dim_date ||--o{ fact_stock_daily : "date_key"
    dim_industry ||--o{ dim_company : "industry_key"
    dim_industry ||--o{ fact_stock_daily : "industry_key"
    dim_industry ||--o{ fact_financial_annual : "industry_key"
    dim_industry ||--o{ fact_mining_results : "industry_key"
    dim_company ||--o{ fact_stock_daily : "company_key"
    dim_company ||--o{ fact_financial_annual : "company_key"
    dim_company ||--o{ fact_mining_results : "company_key"
```

### 5.1. Bảng chiều (Dimension)

| Bảng | Khóa chính | Cột |
|---|---|---|
| `dim_date` | `date_key` (INT, YYYYMMDD) | `full_date` (UNIQUE), `year`, `quarter`, `month`, `day`, `day_of_week` (1=T2…7=CN), `is_weekend`, `is_post_q4_2022` |
| `dim_industry` | `industry_key` | `industry_name` (UNIQUE) |
| `dim_company` | `company_key` | `industry_key` (FK), `symbol` (UNIQUE), `company_name`, `exchange`, `trade_group` |

### 5.2. Bảng sự kiện lõi (Fact)

| Bảng | Khóa chính | Cột | Ghi chú |
|---|---|---|---|
| `fact_macro_fx` | `date_key` (FK `dim_date`) | `open, high, low, close, volume`, `ex_return`, `ex_pos`, `ex_neg` | Tỷ giá USD/VND và cú sốc bất đối xứng theo ngày |
| `fact_stock_daily` | `(date_key, company_key)` | `industry_key`, `open, high, low, close, volume`, `stock_return` | FK tới `dim_date`, `dim_company`, `dim_industry` |
| `fact_financial_annual` | `(year, company_key)` | `industry_key`, `pe, bvps, eps, gross_margin, roea, net_margin, roaa, debt_to_assets`, `source` | FK tới `dim_company`, `dim_industry` |

### 5.3. Bảng kết quả khai thác (Mining / Power BI)

`fact_mining_results` — khóa `(year, company_key)`, FK tới `dim_company`, `dim_industry`.

| Cột | Ý nghĩa |
|---|---|
| `fx_beta_pos` | Độ nhạy khi USD **tăng** giá |
| `fx_beta_neg` | Độ nhạy khi USD **giảm** giá |
| `p_value` | Mức ý nghĩa thống kê |
| `cluster_label` | Nhãn cụm/phân loại |
| `is_watchlist` | Cờ theo dõi (BIT, mặc định 0) |

### 5.4. Index tối ưu OLAP

- `IX_fact_stock_company_date` trên `fact_stock_daily(company_key, date_key)`
- `IX_fact_stock_industry_date` trên `fact_stock_daily(industry_key, date_key)`
- `IX_fact_fin_industry_year` trên `fact_financial_annual(industry_key, year)`

---

## 6. Dữ liệu đầu ra

### 6.1. Dữ liệu thô (`data/raw/`)

| File | Số dòng | Khoảng thời gian | Cột |
|---|---:|---|---|
| `usd_vnd_raw.csv` | ~3.124 | 2015-01-01 → 2026-12-31 | `trade_date, open, high, low, close, pair, source` |
| `stock_daily_raw.csv` | ~437.383 | 2015-01-05 → 2026-12-31 | `trade_date, symbol, open, high, low, close, volume` |
| `cafef_ratios_2015_2026.csv` | ~1.628 | 2015 → 2026 | `symbol, year, source, pe, bvps, eps, gross_margin, roea, net_margin, roaa, debt_to_assets` |

### 6.2. Bảng đã làm sạch (`data/processed/`)

| Bảng | Số dòng | Phạm vi | Ghi chú |
|---|---:|---|---|
| `dim_date.csv` | 4.018 | 2015-01-01 → 2025-12-31 | Lịch đầy đủ theo ngày |
| `dim_industry.csv` | 9 | — | 9 ngành |
| `dim_company.csv` | 150 | — | 150 mã, `sector` đổi tên thành `industry_name`; giữ `group`, `exchange`, `exchange_2015_2025` |
| `fact_macro_fx.csv` | ~2.865 | 2015-01-01 → 2025-12-31 | Cắt theo `dim_date`; có `ex_return`, `ex_pos`, `ex_neg` |
| `fact_stock_daily.csv` | ~398.290 | 2015-01-05 → 2025-12-31 | 150 công ty; cắt theo `dim_date` và `dim_company` |
| `fact_financial_annual.csv` | 1.626 | 2015 → 2025 | 1.481 dòng `cafef` + 145 dòng `cafef_bctc_calc`; 150 công ty |

> **Lưu ý:** `dim_date` kết thúc 2025-12-31 nên mọi fact đều bị giới hạn ở 2025-12-31 dù dữ liệu thô đã có tới 2026. Hai mã có trong `stock_daily_raw.csv` nhưng không có trong `symbols.csv` bị loại khi join với `dim_company`.

---

## 7. Cài đặt & chạy thủ công

### Yêu cầu

- Python **3.12+**
- SQL Server (nếu muốn nạp vào database theo DDL)

### Cài đặt

```bash
git clone https://github.com/haidang-tech/vn-fx-stock-warehouse.git
cd vn-fx-stock-warehouse

python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate

pip install -r requirements.txt
# Hai script tài chính cần thêm:
pip install playwright beautifulsoup4 lxml
playwright install chromium
```

### Chạy các crawler

```bash
python scripts/crawl_fx.py                  # cập nhật data/raw/usd_vnd_raw.csv
python scripts/crawl_stock.py               # cập nhật data/raw/stock_daily_raw.csv
python scripts/crawl_financials_cafef.py    # cào các mã còn thiếu (CafeF)
python scripts/backfill_2022_from_bctc.py   # bù chỉ số năm 2022 còn thiếu
```

### Chạy ETL

```bash
python scripts/etl_transform.py
```

### Nạp vào SQL Server

Chạy `sql/schema_ddl.sql` trong SSMS / `sqlcmd` để tạo database và các bảng, sau đó import 6 file CSV trong `data/processed/` tương ứng:

| File CSV | Bảng SQL |
|---|---|
| `dim_date.csv` | `dbo.dim_date` |
| `dim_industry.csv` | `dbo.dim_industry` |
| `dim_company.csv` | `dbo.dim_company` |
| `fact_macro_fx.csv` | `dbo.fact_macro_fx` |
| `fact_stock_daily.csv` | `dbo.fact_stock_daily` |
| `fact_financial_annual.csv` | `dbo.fact_financial_annual` |

Thứ tự nạp: `dim_industry` → `dim_company` → `dim_date` → các bảng `fact_*` để thỏa khóa ngoại.

---

## 8. Ghi chú & hạn chế

- **`requirements.txt`** hiện chỉ có `pandas`, `yfinance`, `requests`; hai script tài chính còn cần `playwright`, `beautifulsoup4`, `lxml` (phải cài thủ công).
- **`fact_mining_results`** đã có DDL nhưng **chưa có script** hồi quy/phân cụm để sinh dữ liệu; bảng này được thiết kế cho output phân tích đưa vào Power BI.
- **`sql/schema_ddl.sql`** tạo bảng có kiểm tra tồn tại (`IF OBJECT_ID ... IS NULL`) nhưng các lệnh `CREATE INDEX` không có kiểm tra — chạy lại lần 2 sẽ báo lỗi index đã tồn tại.
- **Giới hạn thời gian:** ETL dùng `dim_date` 2015–2025 nên fact bị cắt tại 2025-12-31; muốn mở rộng cần sửa `build_dim_date` (và nhớ `fact_financial_annual` cũng lọc cứng 2015–2025).
- **Cột `company_name`** trong DDL `dim_company` hiện không được sinh từ `symbols.csv` (file không có cột tên công ty).
- **Tỷ giá từ yfinance (`VND=X`)** có thể lệch nhẹ so với tỷ giá niêm yết của NHNN/SBV.
