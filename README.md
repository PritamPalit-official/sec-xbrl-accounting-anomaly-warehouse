# SEC XBRL Corporate Financial Ratio & Accounting-Anomaly Warehouse

**Live Streamlit App:** [https://pritampalit-official-sec-xbrl-accounting-anomaly-war-app-cb58is.streamlit.app/](https://pritampalit-official-sec-xbrl-accounting-anomaly-war-app-cb58is.streamlit.app/)

An end-to-end SEC EDGAR XBRL financial forensics data warehouse built in **DuckDB** and **BigQuery Standard SQL** that normalizes raw 10-K filings (`sub.txt`, `tag.txt`, `pre.txt`, `num.txt`), enforces point-in-time (`qtrs = 0`) vs. annualized (`qtrs = 4`) period isolation, coalesces US-GAAP tag variants into standardized financial statements, and computes **8-factor Beneish M-Scores** via SQL `LAG()` alongside **Altman Z-Score** insolvency zones.

---

## Executive Readout (`assets/readout_snapshot.json`)

| Warehouse / Forensic Metric | Verified Value |
| :--- | :--- |
| **Issuers & Filings** | `150` public companies across `5` sectors (`Consumer`, `Energy`, `Healthcare`, `Industrials`, `Technology`), `750` annual 10-K filings (`2021–2025`) |
| **Raw XBRL Facts Processed** | `72,750` `num` facts (`72,750` cleanly joined across `sub`, `pre`, `tag`) → `12,750` normalized canonical facts |
| **Balance Sheet Identity (`Assets = Liabilities + Equity`)** | `750 / 750` (`100.0%` pass rate, max diff `$0.00`) |
| **Revenue GAAP Tag Coalescing** | `RevenueFromContractWithCustomerExcludingAssessedTax` (`305`), `Revenues` (`275`), `SalesRevenueNet` (`170`) |
| **Beneish M-Score Surveillance (`M > -1.78`)** | `18 / 600` evaluable filings flagged (`3.0%`), `18` distinct companies caught (Mean `M = -0.097`, Max `M = 0.505` vs. Normal Mean `M = -2.628`) |
| **Key Anomaly Separation (`Flagged` vs. `Normal`)** | Mean `DSRI`: `2.136` vs. `0.986` \| Mean `TATA`: `+0.1742` vs. `-0.0336` |
| **Altman Z-Score Zones (All 750 Filings)** | `Safe (> 2.99)`: `525` (Median Z `4.844`) \| `Grey (1.81–2.99)`: `125` (Median Z `2.097`) \| `Distress (< 1.81)`: `100` (Median Z `0.593`, `23` distinct firms) |
| **Latest Year (`FY2025`) Z-Score Mix** | `102` Safe, `25` Grey, `23` Distress |
| **Dual Red Flag Tier (`M > -1.78` & `Z < 1.81`)** | `6` filings (`Manipulation Alert`: `12`, `Distress Watch`: `94`, `Grey Monitor`: `125`, `Clean`: `513`) |
| **Automated Test Suite** | `7 passed in 1.16s` (`pytest -v`) |

---

## Forensic Visualizations

### 1. Forensic Risk Matrix: Beneish M-Score vs. Altman Z-Score
![Beneish vs Altman Risk Quadrant](images/01_beneish_vs_altman_quadrant.png)

### 2. Beneish 8-Factor Anomaly Fingerprint (`DSRI`, `GMI`, `AQI`, `SGI`, `DEPI`, `SGAI`, `LVGI`, `TATA`)
![Beneish 8-Factor Fingerprint](images/02_beneish_8_indices_fingerprint.png)

### 3. Sector Risk Stratification & Dual Red Flag Alerts
![Sector Risk Stratification](images/03_sector_anomaly_and_distress_rates.png)

### 4. GAAP Tag Coalescing & Multi-Year SQL `LAG()` Detection
![GAAP Tag Coalescing and Multi-Year Trajectory](images/04_xbrl_gaap_tag_coalescing_and_trajectory.png)

---

## Architecture & Repository Layout

```text
sec-xbrl-accounting-anomaly-warehouse/
├── xbrlkit/
│   ├── config.py          # Taxonomy mappings, canonical GAAP tag groups, forensic thresholds
│   ├── generator.py       # Official SEC EDGAR FSDS auto-loader + deterministic 10-K generator (seed=42)
│   ├── warehouse.py       # DuckDB ETL builder, CSV exporter, and readout_snapshot.json generator
│   ├── charts.py          # 4 publication-grade forensic PNG visualizations
│   └── pipeline.py        # End-to-end CLI runner (`python -m xbrlkit.pipeline`)
├── sql/
│   ├── duckdb_xbrl_marts.sql     # Executable DuckDB relational warehouse & forensic SQL marts
│   └── bigquery_xbrl_marts.sql   # Production Google BigQuery Standard SQL equivalent
├── powerbi/
│   └── sec_xbrl_powerbi_spec.md  # Star-schema model, DAX measures, and 4-page Power BI layout
├── tests/
│   └── test_xbrl_warehouse.py    # 7 pytest checks (joins, qtrs isolation, tag coalescing, BS identity, Beneish, Altman)
├── assets/
│   └── readout_snapshot.json     # Verified warehouse & forensic output metrics
├── images/                       # Visual audit charts (inspected overlap-free)
└── app.py                        # Streamlit Financial Forensics Workbench
```

---

## Quickstart

```bash
# 1. Create virtual environment and install dependencies
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 2. Build DuckDB warehouse, export marts to data/export/, render charts & snapshot
python -m xbrlkit.pipeline

# 3. Run unit & SQL warehouse tests
pytest -v

# 4. Launch the interactive Streamlit Financial Forensics UI
streamlit run app.py
```

> **Using Official SEC EDGAR FSDS Files**: Place `sub.txt`, `tag.txt`, `pre.txt`, and `num.txt` from the [SEC EDGAR Financial Statement Data Sets](https://www.sec.gov/dera/data/financial-statement-data-sets) into `data/raw/`. When present, `xbrlkit` automatically ingests those filings instead of generating the synthetic 10-K dataset.
