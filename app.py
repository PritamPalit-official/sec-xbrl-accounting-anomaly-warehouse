"""Streamlit Financial Forensics UI for the SEC XBRL Accounting-Anomaly Warehouse."""

from __future__ import annotations

import duckdb
import pandas as pd
import streamlit as st

from xbrlkit.config import (
    ALTMAN_DISTRESS_THRESHOLD,
    ALTMAN_SAFE_THRESHOLD,
    BENEISH_THRESHOLD,
    DB_PATH,
)
from xbrlkit.pipeline import run_pipeline

st.set_page_config(
    page_title="SEC XBRL Forensic Accounting Warehouse",
    page_icon="📊",
    layout="wide",
)


@st.cache_resource
def get_connection() -> duckdb.DuckDBPyConnection:
    if not DB_PATH.exists():
        run_pipeline()
    return duckdb.connect(str(DB_PATH), read_only=True)


@st.cache_data
def load_warehouse_frames():
    con = get_connection()
    scores = con.execute("SELECT * FROM mart_forensic_scores ORDER BY fiscal_year DESC, beneish_m_score DESC NULLS LAST").df()
    std_fin = con.execute("SELECT * FROM mart_standardized_financials ORDER BY cik, fiscal_year").df()
    tag_usage = con.execute("SELECT * FROM mart_gaap_tag_usage").df()
    sector_summary = con.execute("SELECT * FROM mart_sector_anomaly_summary ORDER BY fiscal_year DESC, sector").df()
    return scores, std_fin, tag_usage, sector_summary


def main() -> None:
    st.title("SEC EDGAR XBRL Financial Forensics & Anomaly Warehouse")
    st.caption(
        "Relational 10-K XBRL Normalization (qtrs=0 BS vs qtrs=4 IS/CF, GAAP Tag Coalescing) | "
        "SQL LAG() Beneish M-Score & Altman Z-Score Surveillance"
    )

    scores, std_fin, tag_usage, sector_summary = load_warehouse_frames()

    with st.sidebar:
        st.header("Surveillance Filters")
        years = sorted(scores["fiscal_year"].unique().tolist(), reverse=True)
        selected_years = st.multiselect("Fiscal Years", years, default=years)
        sectors = sorted(scores["sector"].unique().tolist())
        selected_sectors = st.multiselect("Sectors", sectors, default=sectors)
        tiers = ["Dual Red Flag", "Manipulation Alert", "Distress Watch", "Grey Monitor", "Clean"]
        selected_tiers = st.multiselect("Forensic Risk Tiers", tiers, default=tiers)

    filtered = scores[
        scores["fiscal_year"].isin(selected_years)
        & scores["sector"].isin(selected_sectors)
        & scores["forensic_risk_tier"].isin(selected_tiers)
    ].copy()

    evaluable = filtered.dropna(subset=["beneish_m_score"])
    manip_cnt = int((evaluable["beneish_m_score"] > BENEISH_THRESHOLD).sum())
    distress_cnt = int((filtered["altman_zone"] == "Distress").sum())
    dual_cnt = int((filtered["forensic_risk_tier"] == "Dual Red Flag").sum())
    bs_pass_pct = 100.0 * float(std_fin["balance_identity_ok"].mean())

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Filings in Scope", f"{len(filtered):,}")
    c2.metric("Beneish Alerts (M > -1.78)", f"{manip_cnt:,}", f"{(100.0 * manip_cnt / max(1, len(evaluable))):.1f}% of evaluable")
    c3.metric("Altman Distress (Z < 1.81)", f"{distress_cnt:,}")
    c4.metric("Dual Red Flags", f"{dual_cnt:,}")
    c5.metric("BS Identity Pass Rate", f"{bs_pass_pct:.1f}%")

    tab1, tab2, tab3 = st.tabs(["Forensic Watchlist", "Company Dossier & Tag Lineage", "Sector & XBRL Normalization Audit"])

    with tab1:
        st.subheader("Flagged Filings & Forensic Risk Ranking")
        display_cols = [
            "ticker",
            "company_name",
            "sector",
            "fiscal_year",
            "forensic_risk_tier",
            "beneish_m_score",
            "dsri",
            "gmi",
            "aqi",
            "tata",
            "altman_z_score",
            "altman_zone",
            "primary_anomaly_driver",
        ]
        st.dataframe(
            filtered[display_cols].sort_values(
                by=["beneish_m_score", "altman_z_score"],
                ascending=[False, True],
                na_position="last",
            ),
            use_container_width=True,
            hide_index=True,
        )

    with tab2:
        st.subheader("Single-Issuer 5-Year XBRL & Forensic Dossier")
        tickers = sorted(scores["ticker"].unique().tolist())
        default_idx = 0
        flagged_tickers = scores[scores["beneish_m_score"] > BENEISH_THRESHOLD]["ticker"].tolist()
        if flagged_tickers:
            default_idx = tickers.index(flagged_tickers[0])
        chosen_ticker = st.selectbox("Select Ticker", tickers, index=default_idx)

        comp_scores = scores[scores["ticker"] == chosen_ticker].sort_values("fiscal_year")
        comp_fin = std_fin[std_fin["ticker"] == chosen_ticker].sort_values("fiscal_year")

        st.markdown(f"**{comp_scores['company_name'].iloc[0]}** (`CIK {comp_scores['cik'].iloc[0]}` | Sector: `{comp_scores['sector'].iloc[0]}`)")
        st.markdown(
            f"Coalesced GAAP Tags Used: Revenue = `{comp_fin['revenue_tag_used'].iloc[-1]}`, "
            f"PP&E = `{comp_fin['ppe_tag_used'].iloc[-1]}`"
        )

        col_a, col_b = st.columns(2)
        with col_a:
            st.write("Beneish M-Score & 8 Indices")
            st.dataframe(
                comp_scores[
                    ["fiscal_year", "beneish_m_score", "beneish_flag", "dsri", "gmi", "aqi", "sgi", "depi", "sgai", "lvgi", "tata"]
                ],
                use_container_width=True,
                hide_index=True,
            )
        with col_b:
            st.write("Altman Z-Score & Statement Fundamentals ($M)")
            fin_view = comp_fin[
                ["fiscal_year", "revenue", "gross_profit", "operating_income_ebit", "net_income", "operating_cash_flow", "total_assets", "total_liabilities", "stockholders_equity"]
            ].copy()
            for col in fin_view.columns[1:]:
                fin_view[col] = (fin_view[col] / 1e6).round(1)
            st.dataframe(fin_view, use_container_width=True, hide_index=True)

    with tab3:
        st.subheader("Sector Anomaly Summary & XBRL GAAP Tag Normalization")
        st.dataframe(sector_summary, use_container_width=True, hide_index=True)
        st.write("GAAP Variant Tag Coalescing Audit (`mart_gaap_tag_usage`)")
        st.dataframe(tag_usage, use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
