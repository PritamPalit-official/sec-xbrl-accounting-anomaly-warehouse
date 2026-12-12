"""End-to-end CLI entrypoint for the SEC XBRL Accounting-Anomaly Warehouse."""

from __future__ import annotations

import json

from .charts import generate_all_charts
from .warehouse import (
    build_duckdb_warehouse,
    compute_readout_snapshot,
    export_warehouse_csvs,
    write_readout_snapshot,
)


def run_pipeline() -> dict:
    """Build DuckDB warehouse, export CSV marts, render charts, and save snapshot."""
    con, source_mode, raw_counts = build_duckdb_warehouse()
    try:
        export_counts = export_warehouse_csvs(con)
        chart_paths = generate_all_charts(con)
        snapshot = compute_readout_snapshot(con, source_mode, raw_counts, export_counts)
        snapshot["chart_files"] = [str(p.name) for p in chart_paths]
        write_readout_snapshot(snapshot)
        return snapshot
    finally:
        con.close()


if __name__ == "__main__":
    result = run_pipeline()
    print(json.dumps(result, indent=2))
