-- ============================================================================
-- SEC EDGAR XBRL Corporate Financial Ratio & Accounting-Anomaly Warehouse
-- Engine: DuckDB SQL
-- Enforces XBRL qtrs=0 (BS) vs qtrs=4 (IS/CF) isolation, GAAP tag coalescing,
-- LAG()-based 8-factor Beneish M-Score, and Altman Z-Score distress zones.
-- ============================================================================

CREATE OR REPLACE TABLE dim_companies AS
SELECT
    cik,
    ARG_MAX(name, fy) AS company_name,
    ARG_MAX(ticker, fy) AS ticker,
    CAST(ARG_MAX(sic, fy) AS INTEGER) AS sic,
    ARG_MAX(sector, fy) AS sector,
    ARG_MAX(stprba, fy) AS state,
    ARG_MAX(fye, fy) AS fye,
    MIN(fy) AS first_fy,
    MAX(fy) AS last_fy,
    COUNT(DISTINCT adsh) AS filings_count
FROM raw_sub
WHERE form IN ('10-K', '10-K/A')
GROUP BY cik;

CREATE OR REPLACE TABLE dim_taxonomy_tags AS
SELECT
    tag,
    version,
    tlabel,
    iord,
    crdr,
    CASE
        WHEN tag IN (
            'Revenues',
            'RevenueFromContractWithCustomerExcludingAssessedTax',
            'SalesRevenueNet',
            'RevenueFromContractWithCustomerIncludingAssessedTax'
        ) THEN 'revenue'
        WHEN tag IN ('CostOfRevenue', 'CostOfGoodsAndServicesSold', 'CostOfGoodsSold') THEN 'cogs'
        WHEN tag IN ('SellingGeneralAndAdministrativeExpense', 'GeneralAndAdministrativeExpense') THEN 'sga_expense'
        WHEN tag IN ('DepreciationDepletionAndAmortization', 'DepreciationAndAmortization', 'Depreciation') THEN 'depreciation_amortization'
        WHEN tag = 'OperatingIncomeLoss' THEN 'operating_income_ebit'
        WHEN tag IN ('NetIncomeLoss', 'ProfitLoss') THEN 'net_income'
        WHEN tag IN ('NetCashProvidedByUsedInOperatingActivities', 'NetCashProvidedByUsedInOperatingActivitiesContinuingOperations') THEN 'operating_cash_flow'
        WHEN tag IN ('AccountsReceivableNetCurrent', 'ReceivablesNetCurrent') THEN 'accounts_receivable'
        WHEN tag = 'AssetsCurrent' THEN 'current_assets'
        WHEN tag IN (
            'PropertyPlantAndEquipmentNet',
            'PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization'
        ) THEN 'ppe_net'
        WHEN tag = 'Assets' THEN 'total_assets'
        WHEN tag = 'LiabilitiesCurrent' THEN 'current_liabilities'
        WHEN tag IN ('LongTermDebtNoncurrent', 'LongTermDebtAndCapitalLeaseObligations', 'LongTermDebt') THEN 'long_term_debt'
        WHEN tag = 'Liabilities' THEN 'total_liabilities'
        WHEN tag = 'RetainedEarningsAccumulatedDeficit' THEN 'retained_earnings'
        WHEN tag IN ('StockholdersEquity', 'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest') THEN 'stockholders_equity'
        WHEN tag = 'EntityPublicFloat' THEN 'market_value_equity'
        ELSE 'other'
    END AS canonical_line_item,
    CASE tag
        WHEN 'Revenues' THEN 1
        WHEN 'RevenueFromContractWithCustomerExcludingAssessedTax' THEN 2
        WHEN 'SalesRevenueNet' THEN 3
        WHEN 'CostOfRevenue' THEN 1
        WHEN 'CostOfGoodsAndServicesSold' THEN 2
        WHEN 'CostOfGoodsSold' THEN 3
        WHEN 'AccountsReceivableNetCurrent' THEN 1
        WHEN 'ReceivablesNetCurrent' THEN 2
        WHEN 'PropertyPlantAndEquipmentNet' THEN 1
        WHEN 'PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization' THEN 2
        WHEN 'LongTermDebtNoncurrent' THEN 1
        WHEN 'LongTermDebtAndCapitalLeaseObligations' THEN 2
        WHEN 'NetCashProvidedByUsedInOperatingActivities' THEN 1
        WHEN 'NetCashProvidedByUsedInOperatingActivitiesContinuingOperations' THEN 2
        WHEN 'SellingGeneralAndAdministrativeExpense' THEN 1
        WHEN 'GeneralAndAdministrativeExpense' THEN 2
        WHEN 'DepreciationDepletionAndAmortization' THEN 1
        WHEN 'DepreciationAndAmortization' THEN 2
        ELSE 1
    END AS tag_priority
FROM raw_tag;

CREATE OR REPLACE TABLE fct_xbrl_facts AS
WITH pre_dedup AS (
    SELECT
        adsh,
        tag,
        version,
        stmt,
        plabel,
        report,
        line,
        ROW_NUMBER() OVER (
            PARTITION BY adsh, tag, version
            ORDER BY
                CASE stmt WHEN 'BS' THEN 1 WHEN 'IS' THEN 2 WHEN 'CF' THEN 3 ELSE 9 END,
                report,
                line
        ) AS rn
    FROM raw_pre
),
joined_facts AS (
    SELECT
        s.adsh,
        s.cik,
        s.ticker,
        s.name AS company_name,
        s.sector,
        s.fy AS fiscal_year,
        s.period,
        s.filed,
        p.stmt,
        p.plabel,
        n.tag,
        n.version,
        t.canonical_line_item,
        t.tag_priority,
        n.ddate,
        n.qtrs,
        n.uom,
        CAST(n.value AS DOUBLE) AS value
    FROM raw_num n
    INNER JOIN raw_sub s
        ON n.adsh = s.adsh
    INNER JOIN pre_dedup p
        ON n.adsh = p.adsh
        AND n.tag = p.tag
        AND n.version = p.version
        AND p.rn = 1
    INNER JOIN dim_taxonomy_tags t
        ON n.tag = t.tag
        AND n.version = t.version
    WHERE s.form IN ('10-K', '10-K/A')
      AND n.uom = 'USD'
      AND (n.coreg IS NULL OR TRIM(n.coreg) = '')
      AND CAST(n.ddate AS VARCHAR) = CAST(s.period AS VARCHAR)
      AND (
            (p.stmt = 'BS' AND n.qtrs = 0)
         OR (p.stmt IN ('IS', 'CF') AND n.qtrs = 4)
      )
      AND t.canonical_line_item <> 'other'
)
SELECT
    adsh,
    cik,
    ticker,
    company_name,
    sector,
    fiscal_year,
    period,
    filed,
    stmt,
    plabel,
    tag,
    version,
    canonical_line_item,
    ddate,
    qtrs,
    uom,
    value
FROM joined_facts
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY cik, fiscal_year, canonical_line_item
    ORDER BY filed DESC, tag_priority ASC
) = 1;

CREATE OR REPLACE TABLE mart_standardized_financials AS
WITH pivoted AS (
    SELECT
        cik,
        fiscal_year,
        MAX(adsh) AS adsh,
        MAX(ticker) AS ticker,
        MAX(company_name) AS company_name,
        MAX(sector) AS sector,
        MAX(period) AS period,
        MAX(filed) AS filed,
        MAX(CASE WHEN canonical_line_item = 'revenue' THEN value END) AS revenue,
        MAX(CASE WHEN canonical_line_item = 'revenue' THEN tag END) AS revenue_tag_used,
        MAX(CASE WHEN canonical_line_item = 'cogs' THEN value END) AS cogs,
        MAX(CASE WHEN canonical_line_item = 'sga_expense' THEN value END) AS sga_expense,
        MAX(CASE WHEN canonical_line_item = 'depreciation_amortization' THEN value END) AS depreciation_amortization,
        MAX(CASE WHEN canonical_line_item = 'operating_income_ebit' THEN value END) AS operating_income_ebit,
        MAX(CASE WHEN canonical_line_item = 'net_income' THEN value END) AS net_income,
        MAX(CASE WHEN canonical_line_item = 'operating_cash_flow' THEN value END) AS operating_cash_flow,
        MAX(CASE WHEN canonical_line_item = 'accounts_receivable' THEN value END) AS accounts_receivable,
        MAX(CASE WHEN canonical_line_item = 'current_assets' THEN value END) AS current_assets,
        MAX(CASE WHEN canonical_line_item = 'ppe_net' THEN value END) AS ppe_net,
        MAX(CASE WHEN canonical_line_item = 'ppe_net' THEN tag END) AS ppe_tag_used,
        MAX(CASE WHEN canonical_line_item = 'total_assets' THEN value END) AS total_assets,
        MAX(CASE WHEN canonical_line_item = 'current_liabilities' THEN value END) AS current_liabilities,
        MAX(CASE WHEN canonical_line_item = 'long_term_debt' THEN value END) AS long_term_debt,
        MAX(CASE WHEN canonical_line_item = 'total_liabilities' THEN value END) AS total_liabilities,
        MAX(CASE WHEN canonical_line_item = 'retained_earnings' THEN value END) AS retained_earnings,
        MAX(CASE WHEN canonical_line_item = 'stockholders_equity' THEN value END) AS stockholders_equity,
        MAX(CASE WHEN canonical_line_item = 'market_value_equity' THEN value END) AS market_value_equity
    FROM fct_xbrl_facts
    GROUP BY cik, fiscal_year
)
SELECT
    *,
    (revenue - cogs) AS gross_profit,
    (current_assets - current_liabilities) AS working_capital,
    ABS(total_assets - (total_liabilities + stockholders_equity)) AS balance_identity_diff,
    (ABS(total_assets - (total_liabilities + stockholders_equity)) <= GREATEST(1.0, ABS(total_assets) * 1e-4)) AS balance_identity_ok
FROM pivoted;

CREATE OR REPLACE TABLE mart_forensic_scores AS
WITH lagged AS (
    SELECT
        *,
        LAG(fiscal_year) OVER (PARTITION BY cik ORDER BY fiscal_year) AS prev_fy,
        LAG(revenue) OVER (PARTITION BY cik ORDER BY fiscal_year) AS prev_revenue,
        LAG(cogs) OVER (PARTITION BY cik ORDER BY fiscal_year) AS prev_cogs,
        LAG(sga_expense) OVER (PARTITION BY cik ORDER BY fiscal_year) AS prev_sga,
        LAG(depreciation_amortization) OVER (PARTITION BY cik ORDER BY fiscal_year) AS prev_dep,
        LAG(accounts_receivable) OVER (PARTITION BY cik ORDER BY fiscal_year) AS prev_ar,
        LAG(current_assets) OVER (PARTITION BY cik ORDER BY fiscal_year) AS prev_ca,
        LAG(ppe_net) OVER (PARTITION BY cik ORDER BY fiscal_year) AS prev_ppe,
        LAG(total_assets) OVER (PARTITION BY cik ORDER BY fiscal_year) AS prev_ta,
        LAG(current_liabilities) OVER (PARTITION BY cik ORDER BY fiscal_year) AS prev_cl,
        LAG(long_term_debt) OVER (PARTITION BY cik ORDER BY fiscal_year) AS prev_ltd
    FROM mart_standardized_financials
),
ratios AS (
    SELECT
        adsh,
        cik,
        ticker,
        company_name,
        sector,
        fiscal_year,
        revenue,
        revenue_tag_used,
        gross_profit,
        operating_income_ebit,
        net_income,
        operating_cash_flow,
        accounts_receivable,
        total_assets,
        total_liabilities,
        stockholders_equity,
        market_value_equity,
        -- Beneish 8-factor indices (computed only when consecutive prior fiscal year exists)
        CASE WHEN prev_fy = fiscal_year - 1
            THEN (accounts_receivable / NULLIF(revenue, 0)) / NULLIF(prev_ar / NULLIF(prev_revenue, 0), 0)
        END AS dsri,
        CASE WHEN prev_fy = fiscal_year - 1
            THEN ((prev_revenue - prev_cogs) / NULLIF(prev_revenue, 0)) / NULLIF((revenue - cogs) / NULLIF(revenue, 0), 0)
        END AS gmi,
        CASE WHEN prev_fy = fiscal_year - 1
            THEN (1.0 - (current_assets + ppe_net) / NULLIF(total_assets, 0))
                 / NULLIF(1.0 - (prev_ca + prev_ppe) / NULLIF(prev_ta, 0), 0)
        END AS aqi,
        CASE WHEN prev_fy = fiscal_year - 1
            THEN revenue / NULLIF(prev_revenue, 0)
        END AS sgi,
        CASE WHEN prev_fy = fiscal_year - 1
            THEN (prev_dep / NULLIF(prev_dep + prev_ppe, 0))
                 / NULLIF(depreciation_amortization / NULLIF(depreciation_amortization + ppe_net, 0), 0)
        END AS depi,
        CASE WHEN prev_fy = fiscal_year - 1
            THEN (sga_expense / NULLIF(revenue, 0)) / NULLIF(prev_sga / NULLIF(prev_revenue, 0), 0)
        END AS sgai,
        CASE WHEN prev_fy = fiscal_year - 1
            THEN ((long_term_debt + current_liabilities) / NULLIF(total_assets, 0))
                 / NULLIF((prev_ltd + prev_cl) / NULLIF(prev_ta, 0), 0)
        END AS lvgi,
        (net_income - operating_cash_flow) / NULLIF(total_assets, 0) AS tata,
        -- Altman Z-Score 5 components
        (current_assets - current_liabilities) / NULLIF(total_assets, 0) AS wc_to_ta,
        retained_earnings / NULLIF(total_assets, 0) AS re_to_ta,
        operating_income_ebit / NULLIF(total_assets, 0) AS ebit_to_ta,
        market_value_equity / NULLIF(total_liabilities, 0) AS mve_to_tl,
        revenue / NULLIF(total_assets, 0) AS sales_to_ta
    FROM lagged
),
scored AS (
    SELECT
        *,
        CASE
            WHEN dsri IS NOT NULL AND gmi IS NOT NULL AND aqi IS NOT NULL
             AND sgi IS NOT NULL AND depi IS NOT NULL AND sgai IS NOT NULL
             AND lvgi IS NOT NULL AND tata IS NOT NULL
            THEN -4.84
                 + 0.920 * dsri
                 + 0.528 * gmi
                 + 0.404 * aqi
                 + 0.892 * sgi
                 + 0.115 * depi
                 - 0.172 * sgai
                 + 4.679 * tata
                 - 0.327 * lvgi
        END AS beneish_m_score,
        1.2 * wc_to_ta + 1.4 * re_to_ta + 3.3 * ebit_to_ta + 0.6 * mve_to_tl + 1.0 * sales_to_ta AS altman_z_score
    FROM ratios
)
SELECT
    *,
    CASE
        WHEN beneish_m_score IS NULL THEN 'Insufficient History'
        WHEN beneish_m_score > -1.78 THEN 'Manipulator Likely'
        ELSE 'Normal'
    END AS beneish_flag,
    CASE
        WHEN altman_z_score > 2.99 THEN 'Safe'
        WHEN altman_z_score >= 1.81 THEN 'Grey'
        ELSE 'Distress'
    END AS altman_zone,
    CASE
        WHEN beneish_m_score IS NULL THEN 'Baseline Year'
        WHEN beneish_m_score <= -1.78 THEN 'Within Normal Bounds'
        WHEN 4.679 * tata >= GREATEST(0.920 * (dsri - 1.0), 0.528 * (gmi - 1.0), 0.404 * (aqi - 1.0), 0.892 * (sgi - 1.0))
            THEN 'TATA (Accruals Quality)'
        WHEN 0.920 * (dsri - 1.0) >= GREATEST(0.528 * (gmi - 1.0), 0.404 * (aqi - 1.0), 0.892 * (sgi - 1.0))
            THEN 'DSRI (Receivables Bloat)'
        WHEN 0.404 * (aqi - 1.0) >= GREATEST(0.528 * (gmi - 1.0), 0.892 * (sgi - 1.0))
            THEN 'AQI (Asset Capitalization)'
        WHEN 0.528 * (gmi - 1.0) >= 0.892 * (sgi - 1.0)
            THEN 'GMI (Margin Compression)'
        ELSE 'SGI (Aggressive Sales Growth)'
    END AS primary_anomaly_driver,
    CASE
        WHEN beneish_m_score > -1.78 AND altman_z_score < 1.81 THEN 'Dual Red Flag'
        WHEN beneish_m_score > -1.78 THEN 'Manipulation Alert'
        WHEN altman_z_score < 1.81 THEN 'Distress Watch'
        WHEN altman_z_score <= 2.99 THEN 'Grey Monitor'
        ELSE 'Clean'
    END AS forensic_risk_tier
FROM scored;

CREATE OR REPLACE TABLE mart_sector_anomaly_summary AS
SELECT
    sector,
    fiscal_year,
    COUNT(*) AS companies_count,
    SUM(CASE WHEN beneish_m_score IS NOT NULL THEN 1 ELSE 0 END) AS beneish_evaluable_count,
    SUM(CASE WHEN beneish_flag = 'Manipulator Likely' THEN 1 ELSE 0 END) AS manipulator_count,
    ROUND(
        100.0 * SUM(CASE WHEN beneish_flag = 'Manipulator Likely' THEN 1 ELSE 0 END)
        / NULLIF(SUM(CASE WHEN beneish_m_score IS NOT NULL THEN 1 ELSE 0 END), 0),
        2
    ) AS manipulator_rate_pct,
    SUM(CASE WHEN altman_zone = 'Distress' THEN 1 ELSE 0 END) AS distress_count,
    ROUND(100.0 * SUM(CASE WHEN altman_zone = 'Distress' THEN 1 ELSE 0 END) / COUNT(*), 2) AS distress_rate_pct,
    SUM(CASE WHEN forensic_risk_tier = 'Dual Red Flag' THEN 1 ELSE 0 END) AS dual_red_flag_count,
    ROUND(MEDIAN(beneish_m_score), 3) AS median_m_score,
    ROUND(MEDIAN(altman_z_score), 3) AS median_z_score,
    ROUND(AVG(dsri), 3) AS avg_dsri,
    ROUND(AVG(tata), 4) AS avg_tata
FROM mart_forensic_scores
GROUP BY sector, fiscal_year
ORDER BY fiscal_year, sector;

CREATE OR REPLACE TABLE mart_gaap_tag_usage AS
SELECT
    canonical_line_item,
    tag,
    version,
    stmt,
    COUNT(*) AS fact_count,
    COUNT(DISTINCT cik) AS distinct_companies
FROM fct_xbrl_facts
GROUP BY canonical_line_item, tag, version, stmt
ORDER BY canonical_line_item, fact_count DESC;
