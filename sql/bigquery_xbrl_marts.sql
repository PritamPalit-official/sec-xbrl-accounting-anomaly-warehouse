-- ============================================================================
-- SEC EDGAR XBRL Corporate Financial Ratio & Accounting-Anomaly Warehouse
-- Engine: Google BigQuery Standard SQL (Production Mart Equivalent)
-- Target Dataset: `sec_xbrl_warehouse`
-- ============================================================================

CREATE OR REPLACE TABLE `sec_xbrl_warehouse.dim_companies` AS
SELECT
    cik,
    ARRAY_AGG(name ORDER BY fy DESC LIMIT 1)[OFFSET(0)] AS company_name,
    ARRAY_AGG(ticker ORDER BY fy DESC LIMIT 1)[OFFSET(0)] AS ticker,
    CAST(ARRAY_AGG(sic ORDER BY fy DESC LIMIT 1)[OFFSET(0)] AS INT64) AS sic,
    ARRAY_AGG(sector ORDER BY fy DESC LIMIT 1)[OFFSET(0)] AS sector,
    ARRAY_AGG(stprba ORDER BY fy DESC LIMIT 1)[OFFSET(0)] AS state,
    ARRAY_AGG(fye ORDER BY fy DESC LIMIT 1)[OFFSET(0)] AS fye,
    MIN(fy) AS first_fy,
    MAX(fy) AS last_fy,
    COUNT(DISTINCT adsh) AS filings_count
FROM `sec_xbrl_warehouse.raw_sub`
WHERE form IN ('10-K', '10-K/A')
GROUP BY cik;

CREATE OR REPLACE TABLE `sec_xbrl_warehouse.dim_taxonomy_tags` AS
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
FROM `sec_xbrl_warehouse.raw_tag`;

CREATE OR REPLACE TABLE `sec_xbrl_warehouse.fct_xbrl_facts`
PARTITION BY RANGE_BUCKET(fiscal_year, GENERATE_ARRAY(2015, 2030, 1))
CLUSTER BY sector, canonical_line_item, cik AS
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
    FROM `sec_xbrl_warehouse.raw_pre`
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
        CAST(n.value AS FLOAT64) AS value
    FROM `sec_xbrl_warehouse.raw_num` n
    INNER JOIN `sec_xbrl_warehouse.raw_sub` s
        ON n.adsh = s.adsh
    INNER JOIN pre_dedup p
        ON n.adsh = p.adsh
        AND n.tag = p.tag
        AND n.version = p.version
        AND p.rn = 1
    INNER JOIN `sec_xbrl_warehouse.dim_taxonomy_tags` t
        ON n.tag = t.tag
        AND n.version = t.version
    WHERE s.form IN ('10-K', '10-K/A')
      AND n.uom = 'USD'
      AND (n.coreg IS NULL OR TRIM(n.coreg) = '')
      AND CAST(n.ddate AS STRING) = CAST(s.period AS STRING)
      AND (
            (p.stmt = 'BS' AND n.qtrs = 0)
         OR (p.stmt IN ('IS', 'CF') AND n.qtrs = 4)
      )
      AND t.canonical_line_item != 'other'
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

CREATE OR REPLACE TABLE `sec_xbrl_warehouse.mart_standardized_financials`
CLUSTER BY sector, fiscal_year, cik AS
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
        MAX(IF(canonical_line_item = 'revenue', value, NULL)) AS revenue,
        MAX(IF(canonical_line_item = 'revenue', tag, NULL)) AS revenue_tag_used,
        MAX(IF(canonical_line_item = 'cogs', value, NULL)) AS cogs,
        MAX(IF(canonical_line_item = 'sga_expense', value, NULL)) AS sga_expense,
        MAX(IF(canonical_line_item = 'depreciation_amortization', value, NULL)) AS depreciation_amortization,
        MAX(IF(canonical_line_item = 'operating_income_ebit', value, NULL)) AS operating_income_ebit,
        MAX(IF(canonical_line_item = 'net_income', value, NULL)) AS net_income,
        MAX(IF(canonical_line_item = 'operating_cash_flow', value, NULL)) AS operating_cash_flow,
        MAX(IF(canonical_line_item = 'accounts_receivable', value, NULL)) AS accounts_receivable,
        MAX(IF(canonical_line_item = 'current_assets', value, NULL)) AS current_assets,
        MAX(IF(canonical_line_item = 'ppe_net', value, NULL)) AS ppe_net,
        MAX(IF(canonical_line_item = 'ppe_net', tag, NULL)) AS ppe_tag_used,
        MAX(IF(canonical_line_item = 'total_assets', value, NULL)) AS total_assets,
        MAX(IF(canonical_line_item = 'current_liabilities', value, NULL)) AS current_liabilities,
        MAX(IF(canonical_line_item = 'long_term_debt', value, NULL)) AS long_term_debt,
        MAX(IF(canonical_line_item = 'total_liabilities', value, NULL)) AS total_liabilities,
        MAX(IF(canonical_line_item = 'retained_earnings', value, NULL)) AS retained_earnings,
        MAX(IF(canonical_line_item = 'stockholders_equity', value, NULL)) AS stockholders_equity,
        MAX(IF(canonical_line_item = 'market_value_equity', value, NULL)) AS market_value_equity
    FROM `sec_xbrl_warehouse.fct_xbrl_facts`
    GROUP BY cik, fiscal_year
)
SELECT
    *,
    (revenue - cogs) AS gross_profit,
    (current_assets - current_liabilities) AS working_capital,
    ABS(total_assets - (total_liabilities + stockholders_equity)) AS balance_identity_diff,
    (ABS(total_assets - (total_liabilities + stockholders_equity)) <= GREATEST(1.0, ABS(total_assets) * 1e-4)) AS balance_identity_ok
FROM pivoted;

CREATE OR REPLACE TABLE `sec_xbrl_warehouse.mart_forensic_scores`
CLUSTER BY sector, fiscal_year, forensic_risk_tier AS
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
    FROM `sec_xbrl_warehouse.mart_standardized_financials`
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
        IF(prev_fy = fiscal_year - 1,
            SAFE_DIVIDE(SAFE_DIVIDE(accounts_receivable, revenue), SAFE_DIVIDE(prev_ar, prev_revenue)),
            NULL) AS dsri,
        IF(prev_fy = fiscal_year - 1,
            SAFE_DIVIDE(SAFE_DIVIDE(prev_revenue - prev_cogs, prev_revenue), SAFE_DIVIDE(revenue - cogs, revenue)),
            NULL) AS gmi,
        IF(prev_fy = fiscal_year - 1,
            SAFE_DIVIDE(1.0 - SAFE_DIVIDE(current_assets + ppe_net, total_assets), 1.0 - SAFE_DIVIDE(prev_ca + prev_ppe, prev_ta)),
            NULL) AS aqi,
        IF(prev_fy = fiscal_year - 1,
            SAFE_DIVIDE(revenue, prev_revenue),
            NULL) AS sgi,
        IF(prev_fy = fiscal_year - 1,
            SAFE_DIVIDE(SAFE_DIVIDE(prev_dep, prev_dep + prev_ppe), SAFE_DIVIDE(depreciation_amortization, depreciation_amortization + ppe_net)),
            NULL) AS depi,
        IF(prev_fy = fiscal_year - 1,
            SAFE_DIVIDE(SAFE_DIVIDE(sga_expense, revenue), SAFE_DIVIDE(prev_sga, prev_revenue)),
            NULL) AS sgai,
        IF(prev_fy = fiscal_year - 1,
            SAFE_DIVIDE(SAFE_DIVIDE(long_term_debt + current_liabilities, total_assets), SAFE_DIVIDE(prev_ltd + prev_cl, prev_ta)),
            NULL) AS lvgi,
        SAFE_DIVIDE(net_income - operating_cash_flow, total_assets) AS tata,
        SAFE_DIVIDE(current_assets - current_liabilities, total_assets) AS wc_to_ta,
        SAFE_DIVIDE(retained_earnings, total_assets) AS re_to_ta,
        SAFE_DIVIDE(operating_income_ebit, total_assets) AS ebit_to_ta,
        SAFE_DIVIDE(market_value_equity, total_liabilities) AS mve_to_tl,
        SAFE_DIVIDE(revenue, total_assets) AS sales_to_ta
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
        WHEN beneish_m_score > -1.78 AND altman_z_score < 1.81 THEN 'Dual Red Flag'
        WHEN beneish_m_score > -1.78 THEN 'Manipulation Alert'
        WHEN altman_z_score < 1.81 THEN 'Distress Watch'
        WHEN altman_z_score <= 2.99 THEN 'Grey Monitor'
        ELSE 'Clean'
    END AS forensic_risk_tier
FROM scored;
