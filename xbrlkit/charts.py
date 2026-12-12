"""Publication-grade forensic accounting visualizations for the SEC XBRL warehouse."""

from __future__ import annotations

from pathlib import Path
from typing import List

import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .config import (
    ALTMAN_DISTRESS_THRESHOLD,
    ALTMAN_SAFE_THRESHOLD,
    BENEISH_THRESHOLD,
    IMAGES_DIR,
)

# Enforce plain text rendering (no accidental mathtext parsing on $ or underscores)
plt.rcParams["text.parse_math"] = False
plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "Helvetica"]
plt.rcParams["axes.edgecolor"] = "#CBD5E1"
plt.rcParams["axes.linewidth"] = 0.9

TIER_COLORS = {
    "Dual Red Flag": "#B91C1C",
    "Manipulation Alert": "#EA580C",
    "Distress Watch": "#D97706",
    "Grey Monitor": "#64748B",
    "Clean": "#0D9488",
}

ZONE_COLORS = {
    "Safe": "#0D9488",
    "Grey": "#F59E0B",
    "Distress": "#DC2626",
}


def generate_all_charts(con: duckdb.DuckDBPyConnection, images_dir: Path = IMAGES_DIR) -> List[Path]:
    """Generate all 4 forensic PNG charts from DuckDB marts and return saved paths."""
    images_dir.mkdir(parents=True, exist_ok=True)
    scores = con.execute("SELECT * FROM mart_forensic_scores").df()
    tag_usage = con.execute("SELECT * FROM mart_gaap_tag_usage").df()

    paths = [
        _plot_beneish_vs_altman_quadrant(scores, images_dir / "01_beneish_vs_altman_quadrant.png"),
        _plot_beneish_8_indices(scores, images_dir / "02_beneish_8_indices_fingerprint.png"),
        _plot_sector_anomaly_rates(scores, images_dir / "03_sector_anomaly_and_distress_rates.png"),
        _plot_tag_coalescing_and_trajectory(scores, tag_usage, images_dir / "04_xbrl_gaap_tag_coalescing_and_trajectory.png"),
    ]
    return paths


def _plot_beneish_vs_altman_quadrant(scores: pd.DataFrame, out_path: Path) -> Path:
    eval_df = scores.dropna(subset=["beneish_m_score", "altman_z_score"]).copy()
    # Clip extreme display outliers smoothly only for visual bounds while annotating exact values
    eval_df["z_clip"] = eval_df["altman_z_score"].clip(-0.5, 9.5)
    eval_df["m_clip"] = eval_df["beneish_m_score"].clip(-4.5, 2.5)

    fig, ax = plt.subplots(figsize=(12, 7.2), dpi=160)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#F8FAFC")

    # Background quadrant shading
    ax.axhspan(BENEISH_THRESHOLD, 2.5, xmin=0, xmax=(ALTMAN_DISTRESS_THRESHOLD - (-0.5)) / 10.0, color="#FEE2E2", alpha=0.45, zorder=0)
    ax.axhspan(BENEISH_THRESHOLD, 2.5, color="#FFEDD5", alpha=0.22, zorder=0)
    ax.axvspan(-0.5, ALTMAN_DISTRESS_THRESHOLD, color="#FEF2F2", alpha=0.25, zorder=0)

    tier_order = ["Clean", "Grey Monitor", "Distress Watch", "Manipulation Alert", "Dual Red Flag"]
    for tier in tier_order:
        sub = eval_df[eval_df["forensic_risk_tier"] == tier]
        if sub.empty:
            continue
        size = 38 if tier in ("Clean", "Grey Monitor") else 72
        alpha = 0.55 if tier == "Clean" else 0.90
        edge = "none" if tier == "Clean" else "#1E293B"
        ax.scatter(
            sub["z_clip"],
            sub["m_clip"],
            c=TIER_COLORS[tier],
            label=f"{tier} (n={len(sub)})",
            s=size,
            alpha=alpha,
            edgecolors=edge,
            linewidths=0.7,
            zorder=3 if tier in ("Dual Red Flag", "Manipulation Alert") else 2,
        )

    ax.axhline(BENEISH_THRESHOLD, color="#B91C1C", linestyle="--", linewidth=1.4, zorder=4)
    ax.axvline(ALTMAN_DISTRESS_THRESHOLD, color="#DC2626", linestyle=":", linewidth=1.4, zorder=4)
    ax.axvline(ALTMAN_SAFE_THRESHOLD, color="#0D9488", linestyle=":", linewidth=1.4, zorder=4)

    # Quadrant labels placed cleanly near borders
    ax.text(-0.35, 2.28, "DUAL RED FLAG ZONE\n(M > -1.78 & Z < 1.81)", fontsize=8.5, fontweight="bold", color="#991B1B", va="top")
    ax.text(3.15, 2.28, "EARNINGS MANIPULATION ALERT\n(M > -1.78)", fontsize=8.5, fontweight="bold", color="#C2410C", va="top")
    ax.text(6.60, -4.30, "SAFE & CLEAN ZONE\n(M <= -1.78 & Z > 2.99)", fontsize=8.5, fontweight="bold", color="#0F766E", va="bottom")

    # Annotate 4 well-separated flagged filings (2 Dual Red Flag, 2 Manipulation Alert)
    top_alerts = eval_df[eval_df["beneish_m_score"] > BENEISH_THRESHOLD].sort_values("beneish_m_score", ascending=False)
    dual_sorted = top_alerts[top_alerts["altman_zone"] == "Distress"].sort_values("altman_z_score")
    dual_top = pd.concat([dual_sorted.head(1), dual_sorted.tail(1)]) if len(dual_sorted) >= 2 else dual_sorted
    other_sorted = top_alerts[top_alerts["altman_zone"] != "Distress"].sort_values("altman_z_score")
    other_top = pd.concat([other_sorted.head(1), other_sorted.tail(1)]) if len(other_sorted) >= 2 else other_sorted
    annotate_rows = pd.concat([dual_top, other_top]).drop_duplicates(subset=["cik", "fiscal_year"])

    offsets = [(-15, -52), (-95, 42), (18, -56), (36, 22)]
    for i, (_, row) in enumerate(annotate_rows.iterrows()):
        dx, dy = offsets[i % len(offsets)]
        label = f"{row['ticker']} ({int(row['fiscal_year'])})\nM={row['beneish_m_score']:.2f}, Z={row['altman_z_score']:.2f}"
        ax.annotate(
            label,
            xy=(row["z_clip"], row["m_clip"]),
            xytext=(dx, dy),
            textcoords="offset points",
            fontsize=8,
            fontweight="bold",
            color="#0F172A",
            bbox=dict(boxstyle="round,pad=0.25", fc="#FFFFFF", ec="#94A3B8", alpha=0.92),
            arrowprops=dict(arrowstyle="->", color="#475569", lw=0.9),
            zorder=5,
        )

    ax.set_xlim(-0.5, 9.5)
    ax.set_ylim(-4.5, 2.5)
    ax.set_xlabel("Altman Z-Score  (Distress < 1.81  |  Grey 1.81-2.99  |  Safe > 2.99)", fontsize=10.5, fontweight="bold", labelpad=8)
    ax.set_ylabel("Beneish M-Score  (Manipulation Cutoff > -1.78)", fontsize=10.5, fontweight="bold", labelpad=8)
    ax.grid(True, linestyle="-", alpha=0.35, color="#CBD5E1")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, 1.11),
        ncol=5,
        frameon=True,
        facecolor="#FFFFFF",
        edgecolor="#E2E8F0",
        fontsize=8.5,
    )
    fig.suptitle(
        "SEC XBRL Forensic Risk Matrix: Beneish M-Score vs. Altman Z-Score (2022-2025 Filings)",
        fontsize=13.5,
        fontweight="bold",
        color="#0F172A",
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0.01, 1, 0.90])
    fig.savefig(out_path, dpi=160)
    plt.close(fig)
    return out_path


def _plot_beneish_8_indices(scores: pd.DataFrame, out_path: Path) -> Path:
    eval_df = scores.dropna(subset=["beneish_m_score"]).copy()
    manip = eval_df[eval_df["beneish_m_score"] > BENEISH_THRESHOLD]
    norm = eval_df[eval_df["beneish_m_score"] <= BENEISH_THRESHOLD]

    index_cols = ["dsri", "gmi", "aqi", "sgi", "depi", "sgai", "lvgi"]
    index_labels = [
        "DSRI (Receivables)",
        "GMI (Gross Margin)",
        "AQI (Asset Quality)",
        "SGI (Sales Growth)",
        "DEPI (Depreciation)",
        "SGAI (SG&A Burden)",
        "LVGI (Leverage)",
    ]

    manip_means = [float(manip[c].mean()) for c in index_cols]
    norm_means = [float(norm[c].mean()) for c in index_cols]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 6.2), dpi=160, gridspec_kw={"width_ratios": [2.2, 1.1]})
    fig.patch.set_facecolor("#FFFFFF")

    y = np.arange(len(index_cols))
    height = 0.36

    ax1.set_facecolor("#F8FAFC")
    bars_m = ax1.barh(y + height / 2, manip_means, height, color="#DC2626", label=f"Manipulator Likely (M > -1.78, n={len(manip)})")
    bars_n = ax1.barh(y - height / 2, norm_means, height, color="#0D9488", label=f"Normal Filers (M <= -1.78, n={len(norm)})")
    ax1.axvline(1.0, color="#475569", linestyle="--", linewidth=1.1, label="Neutral Baseline (1.00)")

    for bar in bars_m:
        w = bar.get_width()
        ax1.text(w + 0.025, bar.get_y() + bar.get_height() / 2, f"{w:.2f}", va="center", ha="left", fontsize=8.5, fontweight="bold", color="#991B1B")
    for bar in bars_n:
        w = bar.get_width()
        ax1.text(w + 0.025, bar.get_y() + bar.get_height() / 2, f"{w:.2f}", va="center", ha="left", fontsize=8.5, color="#0F766E")

    ax1.set_yticks(y)
    ax1.set_yticklabels(index_labels, fontsize=9.5, fontweight="bold")
    ax1.invert_yaxis()
    ax1.set_xlim(0, max(manip_means) * 1.24)
    ax1.set_xlabel("Mean Index Value (Ratio vs. Prior Fiscal Year)", fontsize=10, fontweight="bold")
    ax1.set_title("7 Growth & Balance-Sheet Anomaly Indices", fontsize=11.5, fontweight="bold", pad=44)
    ax1.grid(axis="x", linestyle="-", alpha=0.35, color="#CBD5E1")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.01),
        ncol=2,
        frameon=True,
        facecolor="#FFFFFF",
        edgecolor="#E2E8F0",
        fontsize=8.2,
    )

    # Panel 2: TATA (Total Accruals to Total Assets) & Composite M-Score comparison
    ax2.set_facecolor("#F8FAFC")
    tata_vals = [float(manip["tata"].mean()), float(norm["tata"].mean())]
    m_vals = [float(manip["beneish_m_score"].mean()), float(norm["beneish_m_score"].mean())]

    x2 = np.arange(2)
    colors2 = ["#DC2626", "#0D9488"]
    bars_t = ax2.bar(x2, tata_vals, width=0.48, color=colors2)
    ax2.axhline(0.0, color="#475569", linewidth=1.0)
    for i, bar in enumerate(bars_t):
        h = bar.get_height()
        va = "bottom" if h >= 0 else "top"
        offset = 0.008 if h >= 0 else -0.008
        ax2.text(
            bar.get_x() + bar.get_width() / 2,
            h + offset,
            f"TATA: {h:+.3f}\n(Mean M: {m_vals[i]:+.2f})",
            ha="center",
            va=va,
            fontsize=9,
            fontweight="bold",
            color="#0F172A",
        )

    ax2.set_xticks(x2)
    ax2.set_xticklabels(["Manipulator\nLikely", "Normal\nFilers"], fontsize=10, fontweight="bold")
    y_min = min(tata_vals) - 0.06
    y_max = max(tata_vals) + 0.07
    ax2.set_ylim(y_min, y_max)
    ax2.set_ylabel("Mean TATA = (Net Income - OCF) / Total Assets", fontsize=9.5, fontweight="bold")
    ax2.set_title("Accruals Quality (TATA) Divergence", fontsize=11.5, fontweight="bold", pad=44)
    ax2.grid(axis="y", linestyle="-", alpha=0.35, color="#CBD5E1")
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    fig.suptitle(
        "Beneish 8-Factor Accounting Anomaly Fingerprint: Flagged vs. Normal Filings",
        fontsize=13.5,
        fontweight="bold",
        color="#0F172A",
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0.01, 1, 0.93])
    fig.savefig(out_path, dpi=160)
    plt.close(fig)
    return out_path


def _plot_sector_anomaly_rates(scores: pd.DataFrame, out_path: Path) -> Path:
    eval_df = scores.dropna(subset=["beneish_m_score"]).copy()
    sectors = sorted(scores["sector"].unique())

    # Panel 1: Altman Z-Score zone shares across all 2021-2025 filings
    zone_ct = pd.crosstab(scores["sector"], scores["altman_zone"], normalize="index").reindex(sectors) * 100.0
    for col in ("Safe", "Grey", "Distress"):
        if col not in zone_ct.columns:
            zone_ct[col] = 0.0
    zone_ct = zone_ct[["Safe", "Grey", "Distress"]]

    # Panel 2: Beneish alert count & rate (2022-2025 evaluable filings)
    sec_stats = (
        eval_df.groupby("sector")
        .agg(
            evaluable=("cik", "count"),
            manipulators=("beneish_flag", lambda s: int((s == "Manipulator Likely").sum())),
            dual_flags=("forensic_risk_tier", lambda s: int((s == "Dual Red Flag").sum())),
        )
        .reindex(sectors)
    )
    sec_stats["manip_rate_pct"] = 100.0 * sec_stats["manipulators"] / sec_stats["evaluable"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 6.0), dpi=160)
    fig.patch.set_facecolor("#FFFFFF")

    x = np.arange(len(sectors))
    ax1.set_facecolor("#F8FAFC")
    bottom = np.zeros(len(sectors))
    for zone in ("Safe", "Grey", "Distress"):
        vals = zone_ct[zone].values
        bars = ax1.bar(x, vals, bottom=bottom, width=0.56, color=ZONE_COLORS[zone], label=zone)
        for i, v in enumerate(vals):
            if v >= 8.0:
                ax1.text(x[i], bottom[i] + v / 2.0, f"{v:.1f}%", ha="center", va="center", fontsize=8.5, fontweight="bold", color="#FFFFFF")
        bottom += vals

    ax1.set_xticks(x)
    ax1.set_xticklabels(sectors, fontsize=9.5, fontweight="bold")
    ax1.set_ylim(0, 108)
    ax1.set_ylabel("Share of 10-K Filings (%)", fontsize=10, fontweight="bold")
    ax1.set_title("Altman Z-Score Credit Zone Mix (2021-2025)", fontsize=11.5, fontweight="bold", pad=10)
    ax1.grid(axis="y", linestyle="-", alpha=0.35, color="#CBD5E1")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.legend(loc="upper center", bbox_to_anchor=(0.5, 1.02), ncol=3, frameon=True, facecolor="#FFFFFF", edgecolor="#E2E8F0", fontsize=8.5)

    ax2.set_facecolor("#F8FAFC")
    w = 0.36
    b1 = ax2.bar(x - w / 2, sec_stats["manipulators"], width=w, color="#EA580C", label="Manipulation Flagged (M > -1.78)")
    b2 = ax2.bar(x + w / 2, sec_stats["dual_flags"], width=w, color="#991B1B", label="Dual Red Flag (M > -1.78 & Z < 1.81)")

    for i, bar in enumerate(b1):
        h = bar.get_height()
        rate = sec_stats["manip_rate_pct"].iloc[i]
        ax2.text(bar.get_x() + bar.get_width() / 2, h + 0.18, f"{int(h)}\n({rate:.1f}%)", ha="center", va="bottom", fontsize=8, fontweight="bold", color="#9A3412")
    for bar in b2:
        h = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width() / 2, h + 0.18, f"{int(h)}", ha="center", va="bottom", fontsize=8.5, fontweight="bold", color="#7F1D1D")

    ax2.set_xticks(x)
    ax2.set_xticklabels(sectors, fontsize=9.5, fontweight="bold")
    ax2.set_ylim(0, max(sec_stats["manipulators"].max(), 3) * 1.32)
    ax2.set_ylabel("Flagged Company-Year Filings (Count)", fontsize=10, fontweight="bold")
    ax2.set_title("Beneish Manipulation & Dual Red Flag Alerts by Sector", fontsize=11.5, fontweight="bold", pad=10)
    ax2.grid(axis="y", linestyle="-", alpha=0.35, color="#CBD5E1")
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="upper right", frameon=True, facecolor="#FFFFFF", edgecolor="#E2E8F0", fontsize=8.5)

    fig.suptitle(
        "Sector Risk Stratification: Insolvency Zones & Aggressive-Accounting Alerts",
        fontsize=13.5,
        fontweight="bold",
        color="#0F172A",
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0.01, 1, 0.93])
    fig.savefig(out_path, dpi=160)
    plt.close(fig)
    return out_path


def _plot_tag_coalescing_and_trajectory(
    scores: pd.DataFrame,
    tag_usage: pd.DataFrame,
    out_path: Path,
) -> Path:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 6.2), dpi=160, gridspec_kw={"width_ratios": [1.15, 1.15]})
    fig.patch.set_facecolor("#FFFFFF")

    # Left: GAAP tag coalescing across multi-tag canonical items
    multi_items = ["revenue", "cogs", "accounts_receivable", "ppe_net", "long_term_debt", "operating_cash_flow", "sga_expense"]
    pretty_names = {
        "revenue": "Revenue",
        "cogs": "Cost of Goods Sold",
        "accounts_receivable": "Accounts Receivable",
        "ppe_net": "PP&E Net",
        "long_term_debt": "Long-Term Debt",
        "operating_cash_flow": "Operating Cash Flow",
        "sga_expense": "SG&A Expense",
    }
    short_tag = {
        "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization": "PPE + ROU Lease (ASC 842)",
        "RevenueFromContractWithCustomerExcludingAssessedTax": "RevFromContractExclTax (ASC 606)",
        "NetCashProvidedByUsedInOperatingActivities": "NetCashOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations": "NetCashOperating (Cont. Ops)",
        "LongTermDebtAndCapitalLeaseObligations": "LongTermDebt & CapLease",
        "SellingGeneralAndAdministrativeExpense": "SG&A Expense",
        "GeneralAndAdministrativeExpense": "G&A Expense",
    }

    sub_usage = tag_usage[tag_usage["canonical_line_item"].isin(multi_items)].copy()
    sub_usage = sub_usage.sort_values(["canonical_line_item", "fact_count"], ascending=[True, False])

    palette = ["#0F766E", "#2563EB", "#D97706"]
    ax1.set_facecolor("#F8FAFC")
    y_pos = np.arange(len(multi_items))

    for idx, item in enumerate(multi_items):
        rows = sub_usage[sub_usage["canonical_line_item"] == item]
        left = 0
        for rank, (_, r) in enumerate(rows.iterrows()):
            cnt = int(r["fact_count"])
            ax1.barh(idx, cnt, left=left, height=0.56, color=palette[rank % len(palette)], edgecolor="#FFFFFF", linewidth=0.8)
            if cnt >= 140:
                lbl = short_tag.get(r["tag"], r["tag"])
                if len(lbl) > 22:
                    lbl = lbl[:20] + ".."
                ax1.text(left + cnt / 2.0, idx, f"{cnt}", ha="center", va="center", fontsize=8, fontweight="bold", color="#FFFFFF")
            left += cnt

    ax1.set_yticks(y_pos)
    ax1.set_yticklabels([pretty_names[i] for i in multi_items], fontsize=9.5, fontweight="bold")
    ax1.invert_yaxis()
    ax1.set_xlim(0, 840)
    ax1.set_xlabel("Normalized 10-K Company-Year Facts Coalesced (n=750 per Line Item)", fontsize=9.5, fontweight="bold")
    ax1.set_title("GAAP Variant Tag Coalescing into Canonical Items", fontsize=11.5, fontweight="bold", pad=26)
    ax1.grid(axis="x", linestyle="-", alpha=0.35, color="#CBD5E1")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    # Manual legend for tag ranks placed cleanly above subplot
    from matplotlib.patches import Patch
    legend_handles = [
        Patch(facecolor=palette[0], label="Primary GAAP Tag"),
        Patch(facecolor=palette[1], label="Secondary Variant"),
        Patch(facecolor=palette[2], label="Tertiary Variant"),
    ]
    ax1.legend(
        handles=legend_handles,
        loc="lower center",
        bbox_to_anchor=(0.5, 1.01),
        ncol=3,
        frameon=True,
        facecolor="#FFFFFF",
        edgecolor="#E2E8F0",
        fontsize=8,
    )

    # Right: Multi-year Beneish M-Score trajectory for top 5 flagged manipulators vs median normal
    ax2.set_facecolor("#F8FAFC")
    eval_df = scores.dropna(subset=["beneish_m_score"]).copy()
    top_ciks = (
        eval_df[eval_df["beneish_m_score"] > BENEISH_THRESHOLD]
        .sort_values("beneish_m_score", ascending=False)["cik"]
        .drop_duplicates()
        .head(4)
        .tolist()
    )
    line_colors = ["#B91C1C", "#DC2626", "#EA580C", "#D97706"]
    for i, cik in enumerate(top_ciks):
        sub_c = eval_df[eval_df["cik"] == cik].sort_values("fiscal_year")
        ticker = sub_c["ticker"].iloc[0]
        peak = sub_c.loc[sub_c["beneish_m_score"].idxmax()]
        ax2.plot(
            sub_c["fiscal_year"],
            sub_c["beneish_m_score"],
            marker="o",
            linewidth=2.1,
            color=line_colors[i % len(line_colors)],
            label=f"{ticker} (Peak FY{int(peak['fiscal_year'])}: {peak['beneish_m_score']:.2f})",
        )

    norm_ciks = set(eval_df["cik"]) - set(eval_df[eval_df["beneish_m_score"] > BENEISH_THRESHOLD]["cik"])
    norm_median = eval_df[eval_df["cik"].isin(norm_ciks)].groupby("fiscal_year")["beneish_m_score"].median()
    ax2.plot(
        norm_median.index,
        norm_median.values,
        marker="s",
        linestyle="--",
        linewidth=2.0,
        color="#0D9488",
        label="Clean Cohort Median",
    )

    ax2.axhline(BENEISH_THRESHOLD, color="#991B1B", linestyle=":", linewidth=1.6, label="Beneish Cutoff (-1.78)")
    ax2.set_xticks(sorted(eval_df["fiscal_year"].unique()))
    ax2.set_ylim(-3.85, 1.65)
    ax2.set_xlabel("Fiscal Year (10-K Annual Filing)", fontsize=10, fontweight="bold")
    ax2.set_ylabel("Beneish M-Score (SQL LAG() YoY)", fontsize=10, fontweight="bold")
    ax2.set_title("Multi-Year Beneish M-Score Spike Detection", fontsize=11.5, fontweight="bold", pad=26)
    ax2.grid(True, linestyle="-", alpha=0.35, color="#CBD5E1")
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="upper right", ncol=2, frameon=True, facecolor="#FFFFFF", edgecolor="#E2E8F0", fontsize=7.6)

    fig.suptitle(
        "XBRL Taxonomy Coalescing & Longitudinal Manipulation Detection",
        fontsize=13.5,
        fontweight="bold",
        color="#0F172A",
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0.01, 1, 0.93])
    fig.savefig(out_path, dpi=160)
    plt.close(fig)
    return out_path
