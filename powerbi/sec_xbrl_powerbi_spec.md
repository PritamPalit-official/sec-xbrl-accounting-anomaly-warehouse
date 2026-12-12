# Power BI Enterprise Semantic Model & Forensic Dashboard Specification
## SEC XBRL Corporate Financial Ratio & Accounting-Anomaly Warehouse

### 1. Data Source & Ingestion Layer
- **Warehouse Backend**: DuckDB (`data/sec_xbrl_warehouse.duckdb` via ODBC) or CSV exports in `data/export/` (or Google BigQuery dataset `sec_xbrl_warehouse`).
- **Tables Loaded**:
  - `dim_companies` (150 unique `cik` issuers across 5 sectors)
  - `dim_taxonomy_tags` (US-GAAP & DEI taxonomy metadata + canonical line-item mapping)
  - `mart_standardized_financials` (1 row per `cik` × `fiscal_year`, coalesced 10-K statement items)
  - `mart_forensic_scores` (1 row per `cik` × `fiscal_year`, 8 Beneish indices, M-Score, 5 Altman ratios, Z-Score, risk tiers)
  - `mart_sector_anomaly_summary` (pre-aggregated sector × year surveillance metrics)
  - `mart_gaap_tag_usage` (GAAP tag variant lineage & normalization audit)

---

### 2. Star-Schema Relationships
| From Table | From Column | To Table | To Column | Cardinality | Cross-Filter |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `mart_forensic_scores` | `cik` | `dim_companies` | `cik` | Many-to-One (`*:1`) | Single |
| `mart_standardized_financials` | `cik` | `dim_companies` | `cik` | Many-to-One (`*:1`) | Single |
| `mart_forensic_scores` | `adsh` | `mart_standardized_financials` | `adsh` | One-to-One (`1:1`) | Both |
| `mart_gaap_tag_usage` | `tag` | `dim_taxonomy_tags` | `tag` | Many-to-One (`*:1`) | Single |

*(Recommended: add a calculated Calendar/Fiscal Year dimension `dim_fiscal_year = DISTINCT(mart_forensic_scores[fiscal_year])` connected `1:*` to both `mart_forensic_scores[fiscal_year]` and `mart_sector_anomaly_summary[fiscal_year]`.)*

---

### 3. Core DAX Measures

```dax
// 1. Evaluable Filings (excluding baseline FY2021 where LAG() prior year is absent)
Beneish Evaluable Filings =
CALCULATE(
    COUNTROWS(mart_forensic_scores),
    NOT(ISBLANK(mart_forensic_scores[beneish_m_score]))
)

// 2. Earnings Manipulation Alerts (Beneish M-Score > -1.78)
Manipulation Alert Count =
CALCULATE(
    COUNTROWS(mart_forensic_scores),
    mart_forensic_scores[beneish_m_score] > -1.78
)

// 3. Manipulation Alert Rate (%)
Manipulation Alert Rate % =
DIVIDE([Manipulation Alert Count], [Beneish Evaluable Filings], 0)

// 4. Altman Distress Filings (Z-Score < 1.81)
Altman Distress Count =
CALCULATE(
    COUNTROWS(mart_forensic_scores),
    mart_forensic_scores[altman_zone] = "Distress"
)

// 5. Dual Red Flag Filings (M > -1.78 AND Z < 1.81)
Dual Red Flag Count =
CALCULATE(
    COUNTROWS(mart_forensic_scores),
    mart_forensic_scores[forensic_risk_tier] = "Dual Red Flag"
)

// 6. Median Beneish M-Score & Altman Z-Score
Median Beneish M-Score = MEDIAN(mart_forensic_scores[beneish_m_score])
Median Altman Z-Score  = MEDIAN(mart_forensic_scores[altman_z_score])

// 7. Accruals Divergence (TATA) & Receivables Bloat (DSRI)
Avg DSRI = AVERAGE(mart_forensic_scores[dsri])
Avg TATA = AVERAGE(mart_forensic_scores[tata])

// 8. XBRL Balance Sheet Accounting Identity Pass Rate
BS Identity Pass Rate % =
DIVIDE(
    CALCULATE(
        COUNTROWS(mart_standardized_financials),
        mart_standardized_financials[balance_identity_ok] = TRUE()
    ),
    COUNTROWS(mart_standardized_financials),
    0
)
```

---

### 4. Four-Page Executive Report Layout

1. **Page 1 — Forensic Surveillance Overview**
   - **Slicers**: `dim_companies[sector]`, `mart_forensic_scores[fiscal_year]`, `mart_forensic_scores[forensic_risk_tier]`.
   - **KPI Cards**: Evaluable Filings, Manipulation Alert Count & Rate %, Altman Distress Count, Dual Red Flag Count, BS Identity Pass Rate %.
   - **Primary Visuals**:
     - Scatter Plot (`Altman Z-Score` on X vs `Beneish M-Score` on Y, colored by `forensic_risk_tier`, constant lines at `X = 1.81`, `X = 2.99`, `Y = -1.78`).
     - Ranked Watchlist Table (sorted by `beneish_m_score` DESC, conditional formatting red fill when `M > -1.78` or `Z < 1.81`).

2. **Page 2 — Beneish 8-Factor Anomaly Decomposer**
   - **Visuals**:
     - Clustered Bar Chart comparing average `DSRI`, `GMI`, `AQI`, `SGI`, `DEPI`, `SGAI`, `LVGI` between `Manipulator Likely` and `Normal`.
     - Waterfall/Bar decomposition of `TATA` (`(Net Income - Operating Cash Flow) / Total Assets`) across sectors.
     - Multi-year Line Chart tracking company `beneish_m_score` trajectory across `2022–2025`.

3. **Page 3 — Altman Credit & Solvency Monitor**
   - **Visuals**:
     - 100% Stacked Column Chart of `Safe` (`> 2.99`), `Grey` (`1.81–2.99`), and `Distress` (`< 1.81`) shares by sector and fiscal year.
     - Decomposition Tree or Matrix of the 5 Altman Z components (`WC/TA`, `RE/TA`, `EBIT/TA`, `MVE/TL`, `Sales/TA`) for Distress Watch issuers.

4. **Page 4 — XBRL Normalization & GAAP Lineage Audit**
   - **Visuals**:
     - Stacked Bar Chart from `mart_gaap_tag_usage` showing US-GAAP variant tags (`Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`, `SalesRevenueNet`, etc.) coalesced into standardized items.
     - Audit Table confirming `qtrs=0` (BS) / `qtrs=4` (IS/CF) enforcement and `0` balance-sheet identity discrepancies.
