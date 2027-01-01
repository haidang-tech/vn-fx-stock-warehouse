-- =====================================================================
-- Data Warehouse: Phân tích độ nhạy tỷ giá USD/VND bất đối xứng
-- Architecture: Galaxy Schema (SQL Server / T-SQL)
-- =====================================================================

IF NOT EXISTS (SELECT name FROM sys.databases WHERE name = N'VN_FX_Stock_DW')
BEGIN
    CREATE DATABASE VN_FX_Stock_DW;
END
GO

USE VN_FX_Stock_DW;
GO

-- =====================================================================
-- 1. DIMENSION TABLES
-- =====================================================================

IF OBJECT_ID('dbo.dim_date', 'U') IS NULL
CREATE TABLE dbo.dim_date (
    date_key         INT          NOT NULL PRIMARY KEY, -- YYYYMMDD
    full_date        DATE         NOT NULL UNIQUE,
    [year]           INT          NOT NULL,
    quarter          TINYINT      NOT NULL,
    [month]          TINYINT      NOT NULL,
    [day]            TINYINT      NOT NULL,
    day_of_week      TINYINT      NOT NULL,             -- 1 = Thứ 2 .. 7 = Chủ nhật
    is_weekend       BIT          NOT NULL,
    is_post_q4_2022  BIT          NOT NULL              -- 1 nếu >= 2022-10-17
);
GO

IF OBJECT_ID('dbo.dim_industry', 'U') IS NULL
CREATE TABLE dbo.dim_industry (
    industry_key   INT            NOT NULL PRIMARY KEY,
    industry_name  NVARCHAR(150)  NOT NULL UNIQUE
);
GO

IF OBJECT_ID('dbo.dim_company', 'U') IS NULL
CREATE TABLE dbo.dim_company (
    company_key    INT            NOT NULL PRIMARY KEY,
    industry_key   INT            NOT NULL,
    symbol         VARCHAR(10)    NOT NULL UNIQUE,
    company_name   NVARCHAR(255)  NULL,
    exchange       VARCHAR(10)    NULL,
    trade_group    NVARCHAR(50)   NULL,
    CONSTRAINT FK_dim_company_industry
        FOREIGN KEY (industry_key) REFERENCES dbo.dim_industry(industry_key)
);
GO

-- =====================================================================
-- 2. FACT TABLES (Core)
-- =====================================================================

IF OBJECT_ID('dbo.fact_macro_fx', 'U') IS NULL
CREATE TABLE dbo.fact_macro_fx (
    date_key    INT             NOT NULL PRIMARY KEY,
    [open]      DECIMAL(18, 4)  NULL,
    high        DECIMAL(18, 4)  NULL,
    low         DECIMAL(18, 4)  NULL,
    [close]     DECIMAL(18, 4)  NULL,
    volume      BIGINT          NULL,
    ex_return   DECIMAL(10, 4)  NULL,  -- % thay đổi tỷ giá theo ngày
    ex_pos      DECIMAL(10, 4)  NULL,  -- Cú sốc tăng giá USD (>= 0)
    ex_neg      DECIMAL(10, 4)  NULL,  -- Cú sốc giảm giá USD (<= 0)
    CONSTRAINT FK_fact_macro_fx_date
        FOREIGN KEY (date_key) REFERENCES dbo.dim_date(date_key)
);
GO

IF OBJECT_ID('dbo.fact_stock_daily', 'U') IS NULL
CREATE TABLE dbo.fact_stock_daily (
    date_key      INT             NOT NULL,
    company_key   INT             NOT NULL,
    industry_key  INT             NOT NULL,
    [open]        DECIMAL(18, 4)  NULL,
    high          DECIMAL(18, 4)  NULL,
    low           DECIMAL(18, 4)  NULL,
    [close]       DECIMAL(18, 4)  NULL,
    volume        BIGINT          NULL,
    stock_return  DECIMAL(10, 4)  NULL, -- % lợi suất cổ phiếu theo ngày
    CONSTRAINT PK_fact_stock_daily PRIMARY KEY (date_key, company_key),
    CONSTRAINT FK_fact_stock_date
        FOREIGN KEY (date_key) REFERENCES dbo.dim_date(date_key),
    CONSTRAINT FK_fact_stock_company
        FOREIGN KEY (company_key) REFERENCES dbo.dim_company(company_key),
    CONSTRAINT FK_fact_stock_industry
        FOREIGN KEY (industry_key) REFERENCES dbo.dim_industry(industry_key)
);
GO

IF OBJECT_ID('dbo.fact_financial_annual', 'U') IS NULL
CREATE TABLE dbo.fact_financial_annual (
    [year]          INT             NOT NULL,
    company_key     INT             NOT NULL,
    industry_key    INT             NOT NULL,
    pe              DECIMAL(18, 4)  NULL,
    bvps            DECIMAL(18, 4)  NULL,
    eps             DECIMAL(18, 4)  NULL,
    gross_margin    DECIMAL(10, 4)  NULL,
    roea            DECIMAL(10, 4)  NULL,
    net_margin      DECIMAL(10, 4)  NULL,
    roaa            DECIMAL(10, 4)  NULL,
    debt_to_assets  DECIMAL(10, 4)  NULL,
    [source]        VARCHAR(50)     NULL,
    CONSTRAINT PK_fact_financial_annual PRIMARY KEY ([year], company_key),
    CONSTRAINT FK_fact_fin_company
        FOREIGN KEY (company_key) REFERENCES dbo.dim_company(company_key),
    CONSTRAINT FK_fact_fin_industry
        FOREIGN KEY (industry_key) REFERENCES dbo.dim_industry(industry_key)
);
GO

-- =====================================================================
-- 3. FACT TABLE (Mining / Analytics Output cho Power BI)
-- =====================================================================

IF OBJECT_ID('dbo.fact_mining_results', 'U') IS NULL
CREATE TABLE dbo.fact_mining_results (
    [year]          INT             NOT NULL,
    company_key     INT             NOT NULL,
    industry_key    INT             NOT NULL,
    fx_beta_pos     DECIMAL(12, 6)  NULL,  -- Độ nhạy khi USD tăng giá
    fx_beta_neg     DECIMAL(12, 6)  NULL,  -- Độ nhạy khi USD giảm giá
    p_value         DECIMAL(10, 6)  NULL,
    cluster_label   NVARCHAR(50)    NULL,
    is_watchlist    BIT             NOT NULL DEFAULT 0,
    CONSTRAINT PK_fact_mining_results PRIMARY KEY ([year], company_key),
    CONSTRAINT FK_fact_mining_company
        FOREIGN KEY (company_key) REFERENCES dbo.dim_company(company_key),
    CONSTRAINT FK_fact_mining_industry
        FOREIGN KEY (industry_key) REFERENCES dbo.dim_industry(industry_key)
);
GO

-- =====================================================================
-- 4. INDEXES (Tối ưu truy vấn OLAP & Power BI)
-- =====================================================================

CREATE INDEX IX_fact_stock_company_date
    ON dbo.fact_stock_daily(company_key, date_key);
CREATE INDEX IX_fact_stock_industry_date
    ON dbo.fact_stock_daily(industry_key, date_key);
CREATE INDEX IX_fact_fin_industry_year
    ON dbo.fact_financial_annual(industry_key, [year]);
GO