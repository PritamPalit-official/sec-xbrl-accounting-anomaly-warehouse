"""DuckDB XBRL warehouse builder, exporter, and forensic snapshot generator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Tuple

import duckdb
import pandas as pd

from .config import (
    ALTMAN_DISTRESS_THRESHOLD,
    ALTMAN_SAFE_THRESHOLD,
    BENEISH_THRESHOLD,
    DB_PATH,
    EXPORT_DIR,
    RAW_DIR,
    SNAPSHOT_PATH,
    SQL_DIR,
)
from .generator import load_or_generate_sec_edgar_data

EXPORT_TABLES = (
    "dim_companies",
    "dim_taxonomy_tags",
    "fct_xbrl_facts",
    "mart_standardized_financials",
    "mart_forensic_scores",
    "mart_sector_anomaly_summary",
    "mart_gaap_tag_usage",
)


def build_duckdb_warehouse(
    raw_tables: Dict[str, pd.DataFrame] | None = None,
    db_path: Path | str = DB_PATH,
    sql_path: Path = SQL_DIR / "duckdb_xbrl_marts.sql",
    raw_dir: Path = RAW_DIR,
) -> Tuple[duckdb.DuckDBPyConnection, str, Dict[str, int]]:
    """Build DuckDB relational XBRL warehouse and return (connection, source_mode, raw_counts)."""
    if raw_tables is None:
        raw_tables, source_mode = load_or_generate_sec_edgar_data(raw_dir)
    else:
        source_mode = "provided_frames"

    db_str = str(db_path)
    if db_str != ":memory:":
        Path(db_str).parent.mkdir(parents=True, exist_ok=True)
        if Path(db_str).exists():
            Path(db_str).unlink()

    con = duckdb.connect(db_str)
    for name in ("sub", "tag", "pre", "num"):
        df = raw_tables[name]
        con.register(f"_tmp_{name}", df)
        con.execute(f"CREATE OR REPLACE TABLE raw_{name} AS SELECT * FROM _tmp_{name}")
        con.unregister(f"_tmp_{name}")

    sql_text = sql_path.read_text(encoding="utf-8")
    con.execute(sql_text)

    raw_counts = {name: int(len(raw_tables[name])) for name in ("sub", "tag", "pre", "num")}
    return con, source_mode, raw_counts


def export_warehouse_csvs(con: duckdb.DuckDBPyConnection, export_dir: Path = EXPORT_DIR) -> Dict[str, int]:
    """Export all dimensional and mart tables to CSV files."""
    export_dir.mkdir(parents=True, exist_ok=True)
    row_counts: Dict[str, int] = {}
    for table in EXPORT_TABLES:
        out_path = export_dir / f"{table}.csv"
        df = con.execute(f"SELECT * FROM {table}").df()
        df.to_csv(out_path, index=False)
        row_counts[table] = int(len(df))
    return row_counts


def compute_readout_snapshot(
    con: duckdb.DuckDBPyConnection,
    source_mode: str,
    raw_counts: Dict[str, int],
    export_counts: Dict[str, int] | None = None,
) -> Dict[str, Any]:
    """Compute exact warehouse & forensic verification metrics from DuckDB."""
    scores = con.execute("SELECT * FROM mart_forensic_scores").df()
    std_fin = con.execute("SELECT * FROM mart_standardized_financials").df()
    companies = con.execute("SELECT * FROM dim_companies").df()
    facts = con.execute("SELECT * FROM fct_xbrl_facts").df()
    tag_usage = con.execute("SELECT * FROM mart_gaap_tag_usage").df()
    sector_summary = con.execute("SELECT * FROM mart_sector_anomaly_summary").df()

    evaluable = scores.dropna(subset=["beneish_m_score"]).copy()
    manipulators = evaluable[evaluable["beneish_m_score"] > BENEISH_THRESHOLD]
    normal_evaluable = evaluable[evaluable["beneish_m_score"] <= BENEISH_THRESHOLD]

    altman_counts = scores["altman_zone"].value_counts().to_dict()
    tier_counts = scores["forensic_risk_tier"].value_counts().to_dict()

    # Latest year (2025 or max fiscal_year) snapshot
    max_fy = int(scores["fiscal_year"].max())
    latest = scores[scores["fiscal_year"] == max_fy]
    latest_altman = latest["altman_zone"].value_counts().to_dict()

    # Clean joined raw num count check (how many raw_num rows cleanly join across sub, pre, tag)
    joined_raw_num_count = int(
        con.execute(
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
    )

    rev_tag_counts = (
        tag_usage[tag_usage["canonical_line_item"] == "revenue"]
        .set_index("tag")["fact_count"]
        .to_dict()
    )

    top_manipulators = (
        manipulators.sort_values("beneish_m_score", ascending=False)
        .head(10)[
            [
                "ticker",
                "company_name",
                "sector",
                "fiscal_year",
                "beneish_m_score",
                "dsri",
                "gmi",
                "aqi",
                "tata",
                "altman_z_score",
                "altman_zone",
                "primary_anomaly_driver",
            ]
        ]
        .to_dict(orient="records")
    )

    balance_ok_count = int(std_fin["balance_identity_ok"].sum())
    max_balance_diff = float(std_fin["balance_identity_diff"].max())

    snapshot = {
        "source_mode": source_mode,
        "thresholds": {
            "beneish_m_score_cutoff": BENEISH_THRESHOLD,
            "altman_safe_cutoff": ALTMAN_SAFE_THRESHOLD,
            "altman_distress_cutoff": ALTMAN_DISTRESS_THRESHOLD,
        },
        "warehouse_counts": {
            "raw_sub_filings": raw_counts["sub"],
            "raw_tag_elements": raw_counts["tag"],
            "raw_pre_rows": raw_counts["pre"],
            "raw_num_facts": raw_counts["num"],
            "raw_num_cleanly_joined": joined_raw_num_count,
            "dim_companies": int(len(companies)),
            "fct_xbrl_facts_normalized": int(len(facts)),
            "mart_standardized_financials_rows": int(len(std_fin)),
            "mart_forensic_scores_rows": int(len(scores)),
            "fiscal_years": sorted([int(y) for y in scores["fiscal_year"].unique()]),
            "sectors": sorted([str(s) for s in companies["sector"].unique()]),
        },
        "xbrl_normalization_checks": {
            "balance_identity_passed_rows": balance_ok_count,
            "balance_identity_total_rows": int(len(std_fin)),
            "balance_identity_pass_rate_pct": round(100.0 * balance_ok_count / len(std_fin), 2),
            "max_balance_identity_diff_usd": round(max_balance_diff, 4),
            "revenue_gaap_tag_variants_coalesced": {str(k): int(v) for k, v in rev_tag_counts.items()},
        },
        "beneish_detection_stats": {
            "evaluable_company_years": int(len(evaluable)),
            "flagged_manipulator_company_years": int(len(manipulators)),
            "distinct_flagged_companies": int(manipulators["cik"].nunique()),
            "manipulation_flag_rate_pct": round(100.0 * len(manipulators) / max(1, len(evaluable)), 2),
            "flagged_mean_m_score": round(float(manipulators["beneish_m_score"].mean()), 3) if len(manipulators) else None,
            "flagged_median_m_score": round(float(manipulators["beneish_m_score"].median()), 3) if len(manipulators) else None,
            "flagged_max_m_score": round(float(manipulators["beneish_m_score"].max()), 3) if len(manipulators) else None,
            "normal_mean_m_score": round(float(normal_evaluable["beneish_m_score"].mean()), 3) if len(normal_evaluable) else None,
            "normal_median_m_score": round(float(normal_evaluable["beneish_m_score"].median()), 3) if len(normal_evaluable) else None,
            "flagged_mean_dsri": round(float(manipulators["dsri"].mean()), 3) if len(manipulators) else None,
            "normal_mean_dsri": round(float(normal_evaluable["dsri"].mean()), 3) if len(normal_evaluable) else None,
            "flagged_mean_tata": round(float(manipulators["tata"].mean()), 4) if len(manipulators) else None,
            "normal_mean_tata": round(float(normal_evaluable["tata"].mean()), 4) if len(normal_evaluable) else None,
        },
        "altman_z_stats": {
            "all_company_years": int(len(scores)),
            "zone_counts_all_years": {str(k): int(v) for k, v in altman_counts.items()},
            "latest_fiscal_year": max_fy,
            "zone_counts_latest_year": {str(k): int(v) for k, v in latest_altman.items()},
            "distinct_distress_companies": int(scores[scores["altman_zone"] == "Distress"]["cik"].nunique()),
            "median_z_score_safe": round(float(scores[scores["altman_zone"] == "Safe"]["altman_z_score"].median()), 3),
            "median_z_score_grey": round(float(scores[scores["altman_zone"] == "Grey"]["altman_z_score"].median()), 3),
            "median_z_score_distress": round(float(scores[scores["altman_zone"] == "Distress"]["altman_z_score"].median()), 3),
        },
        "forensic_risk_tier_counts": {str(k): int(v) for k, v in tier_counts.items()},
        "top_flagged_filings": top_manipulators,
        "sector_summary_latest_year": sector_summary[sector_summary["fiscal_year"] == max_fy].to_dict(orient="records"),
        "export_row_counts": export_counts or {},
    }
    return snapshot


def write_readout_snapshot(snapshot: Dict[str, Any], snapshot_path: Path = SNAPSHOT_PATH) -> None:
    """Persist forensic readout snapshot to JSON."""
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
