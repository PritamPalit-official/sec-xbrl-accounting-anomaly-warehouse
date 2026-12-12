"""Unit and integration tests for the SEC XBRL Accounting-Anomaly Warehouse."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from xbrlkit.config import (
    ALTMAN_DISTRESS_THRESHOLD,
    ALTMAN_SAFE_THRESHOLD,
    BENEISH_THRESHOLD,
    FISCAL_YEARS,
    NUM_COMPANIES,
    SECTORS,
)
from xbrlkit.generator import generate_synthetic_edgar_data, load_or_generate_sec_edgar_data
from xbrlkit.warehouse import build_duckdb_warehouse


@pytest.fixture(scope="module")
def warehouse_con():
    raw_tables, source_mode = load_or_generate_sec_edgar_data()
    con, mode, raw_counts = build_duckdb_warehouse(raw_tables=raw_tables, db_path=":memory:")
    yield con, raw_tables, raw_counts, mode
    con.close()


def test_edgar_scale_and_clean_relational_joins(warehouse_con):
    con, raw_tables, raw_counts, _ = warehouse_con

    assert raw_counts["num"] >= 65000, f"Expected >= 65,000 num facts, got {raw_counts['num']}"
    assert raw_counts["sub"] == NUM_COMPANIES * len(FISCAL_YEARS)

    companies = con.execute("SELECT * FROM dim_companies").df()
    assert len(companies) == NUM_COMPANIES
    assert set(companies["sector"].unique()) == {s for s, _ in SECTORS}

    # Every raw_num row must join cleanly across sub, pre, and tag without orphan keys
    joined_count = con.execute(
        """
        SELECT COUNT(*)
        FROM raw_num n
        INNER JOIN raw_sub s ON n.adsh = s.adsh
        INNER JOIN (SELECT DISTINCT adsh, tag, version FROM raw_pre) p
            ON n.adsh = p.adsh AND n.tag = p.tag AND n.version = p.version
        INNER JOIN raw_tag t
            ON n.tag = t.tag AND n.version = t.version
        """
    ).fetchone()[0]
    assert joined_count == raw_counts["num"]


def test_qtrs_zero_vs_four_isolation(warehouse_con):
    con, raw_tables, _, _ = warehouse_con

    # 1. Verify normalized warehouse strictly isolates BS (qtrs=0) vs IS/CF (qtrs=4)
    bs_bad = con.execute("SELECT COUNT(*) FROM fct_xbrl_facts WHERE stmt = 'BS' AND qtrs <> 0").fetchone()[0]
    flow_bad = con.execute("SELECT COUNT(*) FROM fct_xbrl_facts WHERE stmt IN ('IS', 'CF') AND qtrs <> 4").fetchone()[0]
    assert bs_bad == 0
    assert flow_bad == 0

    # 2. Adversarial check: inject invalid qtrs=4 on Assets (BS) and qtrs=1 on Revenues (IS)
    sub_mini = raw_tables["sub"].head(1).copy()
    adsh = sub_mini["adsh"].iloc[0]
    period = sub_mini["period"].iloc[0]
    pre_mini = raw_tables["pre"][raw_tables["pre"]["adsh"] == adsh].copy()
    tag_mini = raw_tables["tag"].copy()
    num_mini = raw_tables["num"][raw_tables["num"]["adsh"] == adsh].copy()

    # Add bogus qtrs=4 Assets row with huge wrong value & bogus qtrs=1 Revenues row
    bogus_rows = pd.DataFrame(
        [
            {
                "adsh": adsh,
                "tag": "Assets",
                "version": "us-gaap/2024",
                "ddate": period,
                "qtrs": 4,
                "uom": "USD",
                "coreg": "",
                "value": 9.99e15,
                "footnote": "bogus",
            },
            {
                "adsh": adsh,
                "tag": "Revenues",
                "version": "us-gaap/2024",
                "ddate": period,
                "qtrs": 1,
                "uom": "USD",
                "coreg": "",
                "value": 1.0,
                "footnote": "bogus",
            },
        ]
    )
    num_mini = pd.concat([num_mini, bogus_rows], ignore_index=True)

    mini_con, _, _ = build_duckdb_warehouse(
        raw_tables={"sub": sub_mini, "tag": tag_mini, "pre": pre_mini, "num": num_mini},
        db_path=":memory:",
    )
    try:
        assets_val = mini_con.execute(
            "SELECT total_assets FROM mart_standardized_financials"
        ).fetchone()[0]
        assert assets_val < 1e14, "qtrs=4 BS fact leaked into Balance Sheet!"
    finally:
        mini_con.close()


def test_gaap_tag_coalescing_completeness(warehouse_con):
    con, _, _, _ = warehouse_con

    rev_tags = con.execute(
        "SELECT tag, fact_count FROM mart_gaap_tag_usage WHERE canonical_line_item = 'revenue'"
    ).df()
    assert set(rev_tags["tag"]) == {
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "SalesRevenueNet",
    }
    assert rev_tags["fact_count"].sum() == NUM_COMPANIES * len(FISCAL_YEARS)

    std_fin = con.execute("SELECT * FROM mart_standardized_financials").df()
    required_cols = [
        "revenue",
        "cogs",
        "sga_expense",
        "depreciation_amortization",
        "operating_income_ebit",
        "net_income",
        "operating_cash_flow",
        "accounts_receivable",
        "current_assets",
        "ppe_net",
        "total_assets",
        "current_liabilities",
        "long_term_debt",
        "total_liabilities",
        "retained_earnings",
        "stockholders_equity",
        "market_value_equity",
    ]
    for col in required_cols:
        assert std_fin[col].isna().sum() == 0, f"Null values found in coalesced column {col}"


def test_balance_sheet_identity(warehouse_con):
    con, _, _, _ = warehouse_con
    std_fin = con.execute("SELECT balance_identity_ok, balance_identity_diff FROM mart_standardized_financials").df()
    assert bool(std_fin["balance_identity_ok"].all())
    assert float(std_fin["balance_identity_diff"].max()) <= 1.0


def test_lag_beneish_m_score_catches_planted_manipulators(warehouse_con):
    con, _, _, _ = warehouse_con
    scores = con.execute("SELECT * FROM mart_forensic_scores").df()

    # Baseline year 2021 has no prior year for LAG()
    fy2021 = scores[scores["fiscal_year"] == 2021]
    assert fy2021["beneish_m_score"].isna().all()
    assert (fy2021["beneish_flag"] == "Insufficient History").all()

    eval_df = scores[scores["fiscal_year"] > 2021].copy()
    assert eval_df["beneish_m_score"].notna().all()

    # Planted manipulators correspond to first 18 deterministic CIKs in generator
    planted_ciks = {f"{1000000 + idx * 137 + 11:010d}" for idx in range(18)}
    planted_rows = eval_df[eval_df["cik"].isin(planted_ciks)]
    caught_ciks = set(planted_rows[planted_rows["beneish_m_score"] > BENEISH_THRESHOLD]["cik"])
    assert caught_ciks == planted_ciks, f"Missed planted manipulators: {planted_ciks - caught_ciks}"

    # Verify clean healthy cohort (indices 60..149) stays below -1.78
    safe_ciks = {f"{1000000 + idx * 137 + 11:010d}" for idx in range(60, NUM_COMPANIES)}
    safe_rows = eval_df[eval_df["cik"].isin(safe_ciks)]
    assert (safe_rows["beneish_m_score"] <= BENEISH_THRESHOLD).all()

    # Verify component separation on manipulators vs normal
    manip = eval_df[eval_df["beneish_m_score"] > BENEISH_THRESHOLD]
    normal = eval_df[eval_df["beneish_m_score"] <= BENEISH_THRESHOLD]
    assert manip["dsri"].mean() > normal["dsri"].mean() + 0.35
    assert manip["tata"].mean() > normal["tata"].mean() + 0.10


def test_altman_z_score_separation(warehouse_con):
    con, _, _, _ = warehouse_con
    scores = con.execute("SELECT * FROM mart_forensic_scores").df()

    distress = scores[scores["altman_zone"] == "Distress"]
    grey = scores[scores["altman_zone"] == "Grey"]
    safe = scores[scores["altman_zone"] == "Safe"]

    assert len(distress) >= 50
    assert len(grey) >= 50
    assert len(safe) >= 300

    assert (distress["altman_z_score"] < ALTMAN_DISTRESS_THRESHOLD).all()
    assert ((grey["altman_z_score"] >= ALTMAN_DISTRESS_THRESHOLD) & (grey["altman_z_score"] <= ALTMAN_SAFE_THRESHOLD)).all()
    assert (safe["altman_z_score"] > ALTMAN_SAFE_THRESHOLD).all()

    # Pure distress cohort (indices 18..34) must fall into Distress zone
    distress_ciks = {f"{1000000 + idx * 137 + 11:010d}" for idx in range(18, 35)}
    distress_cohort = scores[scores["cik"].isin(distress_ciks)]
    assert (distress_cohort["altman_zone"] == "Distress").all()


def test_raw_edgar_txt_autoloader(tmp_path: Path):
    # Write a small subset of synthetic data as tab-separated SEC EDGAR .txt files
    tables = generate_synthetic_edgar_data(seed=42, num_companies=5, fiscal_years=[2022, 2023])
    for name, df in tables.items():
        df.to_csv(tmp_path / f"{name}.txt", sep="\t", index=False)

    loaded, mode = load_or_generate_sec_edgar_data(raw_dir=tmp_path)
    assert mode == "sec_edgar_raw"
    assert len(loaded["sub"]) == 10
    con, _, _ = build_duckdb_warehouse(raw_tables=loaded, db_path=":memory:")
    try:
        rows = con.execute("SELECT COUNT(*) FROM mart_forensic_scores WHERE fiscal_year = 2023 AND beneish_m_score IS NOT NULL").fetchone()[0]
        assert rows == 5
    finally:
        con.close()
