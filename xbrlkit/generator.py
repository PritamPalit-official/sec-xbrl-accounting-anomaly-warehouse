"""SEC EDGAR XBRL Financial Statement Data Sets (FSDS) loader & synthetic generator.

Auto-loads official SEC EDGAR FSDS files (sub.txt, num.txt, tag.txt, pre.txt) from
data/raw/ if all four files are present; otherwise deterministically generates
multi-year 10-K filings (2021-2025, 150 public companies across 5 sectors) with
realistic GAAP variant tags, quarterly/annual qtrs nuances, and planted accounting
anomalies & distress regimes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Tuple

import numpy as np
import pandas as pd

from .config import (
    FISCAL_YEARS,
    NUM_COMPANIES,
    RAW_DIR,
    SECTORS,
    SEED,
    TAG_CATALOG,
)

SECTOR_SIC_RANGES = [
    ("Technology", lambda sic: 3570 <= sic <= 3579 or 7370 <= sic <= 7379 or 3670 <= sic <= 3679),
    ("Healthcare", lambda sic: 2830 <= sic <= 2836 or 3840 <= sic <= 3851 or 8000 <= sic <= 8099),
    ("Energy", lambda sic: 1300 <= sic <= 1389 or 2911 <= sic <= 2999 or 4900 <= sic <= 4939),
    ("Consumer", lambda sic: 2000 <= sic <= 2399 or 5200 <= sic <= 5999),
]

US_STATES = ["CA", "NY", "TX", "MA", "IL", "WA", "NJ", "PA", "OH", "FL", "NC", "GA"]

COMPANY_PREFIXES = [
    "Apex", "Vertex", "Nexus", "Vanguard", "Stratos", "Meridian", "Quantum", "Aegis",
    "Cascade", "Pinnacle", "Beacon", "Horizon", "Titan", "Cobalt", "Helios", "Atlas",
    "Orion", "Nova", "Catalyst", "Summit", "Ironclad", "Crestview", "Pacific", "Northstar",
    "Keystone", "Sterling", "Vector", "Pulse", "Solstice", "Synergy",
]

SECTOR_SUFFIXES = {
    "Technology": ["Systems Inc.", "Software Corp.", "Cloud Technologies", "Semiconductor Corp.", "AI Labs Inc.", "Data Platforms"],
    "Healthcare": ["Biopharma Inc.", "Therapeutics Corp.", "MedTech Group", "Diagnostics Inc.", "Health Sciences", "Biosystems Corp."],
    "Industrials": ["Industries Inc.", "Manufacturing Corp.", "Aerospace Holdings", "Automation Group", "Engineering Co.", "Machinery Corp."],
    "Consumer": ["Retail Group", "Consumer Brands", "Foods & Beverage Co.", "Apparel Corp.", "Commerce Inc.", "Direct Holdings"],
    "Energy": ["Energy Partners", "Resources Corp.", "Power & Grid Inc.", "Petroleum Group", "Renewables Corp.", "Midstream Holdings"],
}


def map_sic_to_sector(sic: int | float | None) -> str:
    """Map an SEC SIC code into one of the five canonical warehouse sectors."""
    if sic is None or pd.isna(sic):
        return "Industrials"
    sic_int = int(sic)
    for sector, pred in SECTOR_SIC_RANGES:
        if pred(sic_int):
            return sector
    return "Industrials"


def raw_edgar_files_present(raw_dir: Path = RAW_DIR) -> bool:
    """Return True when all four official SEC EDGAR FSDS files exist in raw_dir."""
    return all((raw_dir / fname).exists() for fname in ("sub.txt", "tag.txt", "pre.txt", "num.txt"))


def load_raw_edgar_files(raw_dir: Path = RAW_DIR) -> Dict[str, pd.DataFrame]:
    """Load official tab-separated SEC EDGAR FSDS files from raw_dir."""
    sub = pd.read_csv(raw_dir / "sub.txt", sep="\t", dtype={"adsh": str, "cik": str, "fye": str, "period": str, "filed": str}, low_memory=False)
    tag = pd.read_csv(raw_dir / "tag.txt", sep="\t", dtype={"tag": str, "version": str}, low_memory=False)
    pre = pd.read_csv(raw_dir / "pre.txt", sep="\t", dtype={"adsh": str, "tag": str, "version": str, "stmt": str}, low_memory=False)
    num = pd.read_csv(raw_dir / "num.txt", sep="\t", dtype={"adsh": str, "tag": str, "version": str, "ddate": str, "uom": str, "coreg": str}, low_memory=False)

    sub = sub[sub["form"].isin(["10-K", "10-K/A"])].copy()
    sub["sector"] = sub["sic"].apply(map_sic_to_sector)
    if "ticker" not in sub.columns:
        sub["ticker"] = sub["cik"].astype(str).str.zfill(6).apply(lambda c: f"CIK{c[-4:]}")
    sub["fy"] = pd.to_numeric(sub["fy"], errors="coerce").astype("Int64")
    sub = sub.dropna(subset=["fy"]).copy()
    sub["fy"] = sub["fy"].astype(int)

    num["qtrs"] = pd.to_numeric(num["qtrs"], errors="coerce").fillna(-1).astype(int)
    num["value"] = pd.to_numeric(num["value"], errors="coerce")
    num = num[num["adsh"].isin(set(sub["adsh"]))].copy()

    pre = pre[pre["adsh"].isin(set(sub["adsh"]))].copy()

    return {"sub": sub, "tag": tag, "pre": pre, "num": num}


def _pick_variant(rng: np.random.Generator, options: Tuple[str, ...], probs: Tuple[float, ...]) -> str:
    return str(rng.choice(options, p=probs))


def generate_synthetic_edgar_data(
    seed: int = SEED,
    num_companies: int = NUM_COMPANIES,
    fiscal_years: list[int] = FISCAL_YEARS,
) -> Dict[str, pd.DataFrame]:
    """Deterministically generate SEC EDGAR FSDS tables with planted anomalies."""
    rng = np.random.default_rng(seed)

    # Assign 30 companies per sector across 5 sectors = 150 companies
    company_specs = []
    used_tickers = set()
    for idx in range(num_companies):
        sector, base_sic = SECTORS[idx % len(SECTORS)]
        cik = f"{1000000 + idx * 137 + 11:010d}"
        prefix = COMPANY_PREFIXES[idx % len(COMPANY_PREFIXES)]
        suffix = SECTOR_SUFFIXES[sector][(idx // len(COMPANY_PREFIXES)) % len(SECTOR_SUFFIXES[sector])]
        variant_num = idx // (len(COMPANY_PREFIXES) * len(SECTORS))
        name = f"{prefix} {suffix}" if variant_num == 0 else f"{prefix} {['Global', 'Holdings', 'Partners'][variant_num % 3]} {suffix}"

        raw_ticker = (prefix[:2] + sector[:1] + chr(65 + (idx % 26))).upper()
        while raw_ticker in used_tickers:
            raw_ticker = (prefix[:1] + chr(65 + ((idx * 7) % 26)) + sector[:1] + chr(65 + ((idx * 3 + 1) % 26))).upper()
        used_tickers.add(raw_ticker)

        # Deterministic regime assignment across sectors:
        # 18 manipulators (indices 0..17, 6 of which also enter distress),
        # 17 pure distress (indices 18..34),
        # 25 grey zone (indices 35..59),
        # 90 safe healthy (indices 60..149).
        if idx < 18:
            regime = "manipulator_distress" if idx < 6 else "manipulator"
            manip_year = 2023 if idx % 2 == 0 else 2024
        elif idx < 35:
            regime = "distress"
            manip_year = None
        elif idx < 60:
            regime = "grey"
            manip_year = None
        else:
            regime = "safe"
            manip_year = None

        # Choose GAAP tag variants per company so tag coalescing is heavily exercised
        rev_tag = _pick_variant(
            rng,
            ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"),
            (0.38, 0.44, 0.18),
        )
        cogs_tag = _pick_variant(
            rng,
            ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"),
            (0.45, 0.35, 0.20),
        )
        ar_tag = _pick_variant(rng, ("AccountsReceivableNetCurrent", "ReceivablesNetCurrent"), (0.72, 0.28))
        ppe_tag = _pick_variant(
            rng,
            (
                "PropertyPlantAndEquipmentNet",
                "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization",
            ),
            (0.75, 0.25),
        )
        ltd_tag = _pick_variant(rng, ("LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"), (0.65, 0.35))
        cfo_tag = _pick_variant(
            rng,
            ("NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
            (0.78, 0.22),
        )
        sga_tag = _pick_variant(rng, ("SellingGeneralAndAdministrativeExpense", "GeneralAndAdministrativeExpense"), (0.80, 0.20))
        dep_tag = _pick_variant(rng, ("DepreciationDepletionAndAmortization", "DepreciationAndAmortization"), (0.68, 0.32))

        base_revenue = float(rng.uniform(450e6, 9500e6))
        company_specs.append(
            {
                "idx": idx,
                "cik": cik,
                "name": name.upper(),
                "ticker": raw_ticker,
                "sic": base_sic + (idx % 5),
                "sector": sector,
                "state": US_STATES[idx % len(US_STATES)],
                "regime": regime,
                "manip_year": manip_year,
                "base_revenue": base_revenue,
                "tags": {
                    "revenue": rev_tag,
                    "cogs": cogs_tag,
                    "sga": sga_tag,
                    "dep": dep_tag,
                    "ar": ar_tag,
                    "ppe": ppe_tag,
                    "ltd": ltd_tag,
                    "cfo": cfo_tag,
                },
            }
        )

    sub_rows = []
    pre_rows = []
    num_rows = []

    # Build tag dictionary table (tag.txt schema)
    tag_rows = []
    for tag_name, (stmt, iord, crdr, tlabel, version) in TAG_CATALOG.items():
        tag_rows.append(
            {
                "tag": tag_name,
                "version": version,
                "custom": 0,
                "abstract": 0,
                "datatype": "monetary",
                "iord": iord,
                "crdr": crdr,
                "tlabel": tlabel,
                "doc": f"US-GAAP canonical taxonomy element: {tlabel}.",
            }
        )
    tag_df = pd.DataFrame(tag_rows)

    for comp in company_specs:
        # Simulate underlying annual economic state starting 2 years before min(fiscal_years)
        # so comparative prior-year facts (fy-1, fy-2) are always available.
        all_sim_years = list(range(min(fiscal_years) - 2, max(fiscal_years) + 1))
        yearly_fin: Dict[int, Dict[str, float]] = {}

        rev = comp["base_revenue"]
        sector = comp["sector"]
        regime = comp["regime"]

        # Sector baseline margins and asset intensities
        if sector == "Technology":
            gm_base, sga_pct_base, ca_ratio, ppe_ratio, soft_ratio = 0.64, 0.24, 0.44, 0.16, 0.28
        elif sector == "Healthcare":
            gm_base, sga_pct_base, ca_ratio, ppe_ratio, soft_ratio = 0.60, 0.25, 0.38, 0.20, 0.30
        elif sector == "Energy":
            gm_base, sga_pct_base, ca_ratio, ppe_ratio, soft_ratio = 0.38, 0.11, 0.24, 0.56, 0.14
        elif sector == "Consumer":
            gm_base, sga_pct_base, ca_ratio, ppe_ratio, soft_ratio = 0.42, 0.21, 0.36, 0.34, 0.18
        else:  # Industrials
            gm_base, sga_pct_base, ca_ratio, ppe_ratio, soft_ratio = 0.40, 0.16, 0.35, 0.38, 0.17

        # Ensure ca_ratio + ppe_ratio < 0.88 so soft assets ratio (1 - (CA+PPE)/TA) stays cleanly positive
        total_ratio = ca_ratio + ppe_ratio
        if total_ratio > 0.85:
            ca_ratio *= 0.85 / total_ratio
            ppe_ratio *= 0.85 / total_ratio

        re_accum = rev * 0.28 if regime in ("safe", "manipulator") else rev * 0.04

        for yr in all_sim_years:
            is_manip_yr = comp["manip_year"] == yr
            is_post_manip_distress = (
                regime == "manipulator_distress" and comp["manip_year"] is not None and yr >= comp["manip_year"]
            )

            # Growth & operational characteristics
            if is_manip_yr:
                rev_growth = float(rng.uniform(1.26, 1.46))
                gm = max(0.18, gm_base - float(rng.uniform(0.11, 0.17)))  # margin compression => GMI > 1.25
                ar_days_ratio = float(rng.uniform(0.22, 0.30))  # receivables bloat => DSRI ~ 1.55 - 2.05
                sga_pct = sga_pct_base * float(rng.uniform(0.84, 0.94))
                dep_rate_mult = float(rng.uniform(0.72, 0.82))  # slowed depreciation => DEPI ~ 1.20
                soft_boost = float(rng.uniform(1.38, 1.72))  # asset capitalization bloat => AQI ~ 1.40+
            elif regime == "distress" or is_post_manip_distress:
                rev_growth = float(rng.uniform(0.84, 0.96)) if yr >= 2022 else float(rng.uniform(0.95, 1.03))
                gm = max(0.14, gm_base - float(rng.uniform(0.08, 0.14)))
                ar_days_ratio = float(rng.uniform(0.11, 0.14))
                sga_pct = sga_pct_base * float(rng.uniform(1.12, 1.25))
                dep_rate_mult = float(rng.uniform(0.96, 1.04))
                soft_boost = 1.0
            elif regime == "grey":
                rev_growth = float(rng.uniform(0.98, 1.05))
                gm = max(0.20, gm_base - float(rng.uniform(0.03, 0.06)))
                ar_days_ratio = float(rng.uniform(0.12, 0.145))
                sga_pct = sga_pct_base * float(rng.uniform(1.02, 1.08))
                dep_rate_mult = float(rng.uniform(0.97, 1.03))
                soft_boost = 1.0
            else:
                rev_growth = float(rng.uniform(1.03, 1.11))
                gm = gm_base + float(rng.uniform(-0.015, 0.015))
                ar_days_ratio = float(rng.uniform(0.115, 0.135))
                sga_pct = sga_pct_base * float(rng.uniform(0.97, 1.03))
                dep_rate_mult = float(rng.uniform(0.97, 1.03))
                soft_boost = 1.0

            if yr > all_sim_years[0]:
                rev = rev * rev_growth

            cogs = round(rev * (1.0 - gm), 2)
            sga = round(rev * sga_pct, 2)
            accounts_receivable = round(rev * ar_days_ratio, 2)

            # Asset structure
            asset_turnover = 0.95 if regime in ("safe", "manipulator") else (0.62 if regime == "distress" else 0.78)
            base_ta = rev / asset_turnover

            current_assets = round(max(accounts_receivable * 1.65, base_ta * ca_ratio), 2)
            ppe_net = round(base_ta * ppe_ratio, 2)

            if is_manip_yr:
                # Capitalize operating costs onto balance sheet as soft/other non-current assets
                other_noncurrent = round(base_ta * (1.0 - ca_ratio - ppe_ratio) * soft_boost, 2)
                total_assets = round(current_assets + ppe_net + other_noncurrent, 2)
            else:
                total_assets = round(max(current_assets + ppe_net * 1.12, base_ta), 2)

            # Depreciation & EBIT
            base_dep_ratio = 0.11
            dep = round(ppe_net * base_dep_ratio * dep_rate_mult, 2)

            if is_manip_yr:
                # Manipulator reports inflated EBIT/NetIncome while CFO collapses
                ebit = round(max(rev * 0.11, rev - cogs - sga - dep * 0.65), 2)
                net_income = round(ebit * 0.82, 2)
                cfo = round(net_income - total_assets * float(rng.uniform(0.14, 0.21)), 2)
            elif regime == "distress" or is_post_manip_distress:
                ebit = round(rev * float(rng.uniform(-0.07, 0.015)), 2)
                net_income = round(ebit - total_assets * 0.035, 2)
                cfo = round(net_income + dep * 0.70, 2)
            elif regime == "grey":
                ebit = round(rev * float(rng.uniform(0.055, 0.09)), 2)
                net_income = round(ebit * 0.74, 2)
                cfo = round(net_income + dep * 0.85, 2)
            else:
                ebit = round(max(rev * 0.10, rev - cogs - sga - dep * 0.5), 2)
                net_income = round(ebit * 0.78, 2)
                cfo = round(net_income + dep * float(rng.uniform(0.85, 1.15)), 2)

            # Liabilities & Equity calibrated to realistic Altman Z zones and exact BS identity
            if regime == "distress" or is_post_manip_distress:
                current_liabilities = round(current_assets * float(rng.uniform(1.08, 1.32)), 2)
                long_term_debt = round(total_assets * float(rng.uniform(0.42, 0.54)), 2)
                other_liab = round(total_assets * 0.06, 2)
                total_liabilities = round(current_liabilities + long_term_debt + other_liab, 2)
                # Ensure total liabilities < 0.94 * total_assets or slightly positive equity
                if total_liabilities > total_assets * 0.92:
                    scale = (total_assets * 0.90) / total_liabilities
                    current_liabilities = round(current_liabilities * scale, 2)
                    long_term_debt = round(long_term_debt * scale, 2)
                    other_liab = round(other_liab * scale, 2)
                    total_liabilities = round(current_liabilities + long_term_debt + other_liab, 2)
                stockholders_equity = round(total_assets - total_liabilities, 2)
                re_accum = round(-total_assets * float(rng.uniform(0.08, 0.22)), 2)
                market_value_equity = round(total_liabilities * float(rng.uniform(0.32, 0.58)), 2)
            elif regime == "grey":
                current_liabilities = round(current_assets * float(rng.uniform(0.62, 0.78)), 2)
                long_term_debt = round(total_assets * float(rng.uniform(0.28, 0.36)), 2)
                other_liab = round(total_assets * 0.05, 2)
                total_liabilities = round(current_liabilities + long_term_debt + other_liab, 2)
                stockholders_equity = round(total_assets - total_liabilities, 2)
                re_accum = round(total_assets * float(rng.uniform(0.10, 0.18)), 2)
                market_value_equity = round(total_liabilities * float(rng.uniform(1.15, 1.55)), 2)
            else:
                current_liabilities = round(current_assets * float(rng.uniform(0.36, 0.52)), 2)
                long_term_debt = round(total_assets * float(rng.uniform(0.14, 0.22)), 2)
                other_liab = round(total_assets * 0.04, 2)
                total_liabilities = round(current_liabilities + long_term_debt + other_liab, 2)
                stockholders_equity = round(total_assets - total_liabilities, 2)
                re_accum = round(max(total_assets * 0.26, min(stockholders_equity * 0.85, re_accum + net_income * 0.55)), 2)
                market_value_equity = round(total_liabilities * float(rng.uniform(2.60, 4.40)), 2)

            yearly_fin[yr] = {
                "revenue": round(rev, 2),
                "cogs": cogs,
                "sga": sga,
                "dep": dep,
                "ebit": ebit,
                "net_income": net_income,
                "cfo": cfo,
                "ar": accounts_receivable,
                "current_assets": current_assets,
                "ppe_net": ppe_net,
                "total_assets": total_assets,
                "current_liabilities": current_liabilities,
                "long_term_debt": long_term_debt,
                "total_liabilities": total_liabilities,
                "retained_earnings": re_accum,
                "stockholders_equity": stockholders_equity,
                "market_value_equity": market_value_equity,
            }

        # Emit 10-K filings for 2021..2025
        for fy in fiscal_years:
            adsh = f"{comp['cik']}-{str(fy)[2:]}-{comp['idx'] + 100001:06d}"
            period = f"{fy}1231"
            filed = f"{fy + 1}02{15 + (comp['idx'] % 13):02d}"

            sub_rows.append(
                {
                    "adsh": adsh,
                    "cik": comp["cik"],
                    "name": comp["name"],
                    "ticker": comp["ticker"],
                    "sic": comp["sic"],
                    "sector": comp["sector"],
                    "countryba": "US",
                    "stprba": comp["state"],
                    "fye": "1231",
                    "form": "10-K",
                    "period": period,
                    "fy": fy,
                    "fp": "FY",
                    "filed": filed,
                }
            )

            # Active tags used by this filing
            tmap = comp["tags"]
            filing_tags = [
                # BS tags (report=1)
                (1, 1, "BS", tmap["ar"], "Accounts Receivable, Net"),
                (1, 2, "BS", "AssetsCurrent", "Total Current Assets"),
                (1, 3, "BS", tmap["ppe"], "Property, Plant and Equipment, Net"),
                (1, 4, "BS", "Assets", "Total Assets"),
                (1, 5, "BS", "LiabilitiesCurrent", "Total Current Liabilities"),
                (1, 6, "BS", tmap["ltd"], "Long-Term Debt"),
                (1, 7, "BS", "Liabilities", "Total Liabilities"),
                (1, 8, "BS", "RetainedEarningsAccumulatedDeficit", "Retained Earnings"),
                (1, 9, "BS", "StockholdersEquity", "Total Stockholders' Equity"),
                (1, 10, "BS", "EntityPublicFloat", "Public Float (Market Cap)"),
                # IS tags (report=2)
                (2, 1, "IS", tmap["revenue"], "Total Revenues"),
                (2, 2, "IS", tmap["cogs"], "Cost of Revenues"),
                (2, 3, "IS", tmap["sga"], "SG&A Expenses"),
                (2, 4, "IS", tmap["dep"], "Depreciation & Amortization"),
                (2, 5, "IS", "OperatingIncomeLoss", "Operating Income (EBIT)"),
                (2, 6, "IS", "NetIncomeLoss", "Net Income"),
                # CF tags (report=3)
                (3, 1, "CF", tmap["cfo"], "Operating Cash Flow"),
            ]

            for report_num, line_num, stmt, tag_name, plabel in filing_tags:
                _, _, _, _, version = TAG_CATALOG[tag_name]
                pre_rows.append(
                    {
                        "adsh": adsh,
                        "report": report_num,
                        "line": line_num,
                        "stmt": stmt,
                        "inpth": 0,
                        "rfile": "H",
                        "tag": tag_name,
                        "version": version,
                        "plabel": plabel,
                        "negating": 0,
                    }
                )

            # Emit Balance Sheet facts (qtrs=0) for current period and prior period (20 dates -> 20 rows)
            bs_items = [
                (tmap["ar"], "ar"),
                ("AssetsCurrent", "current_assets"),
                (tmap["ppe"], "ppe_net"),
                ("Assets", "total_assets"),
                ("LiabilitiesCurrent", "current_liabilities"),
                (tmap["ltd"], "long_term_debt"),
                ("Liabilities", "total_liabilities"),
                ("RetainedEarningsAccumulatedDeficit", "retained_earnings"),
                ("StockholdersEquity", "stockholders_equity"),
                ("EntityPublicFloat", "market_value_equity"),
            ]
            for ddate_yr in (fy, fy - 1):
                ddate_str = f"{ddate_yr}1231"
                vals = yearly_fin[ddate_yr]
                for tag_name, key in bs_items:
                    _, _, _, _, version = TAG_CATALOG[tag_name]
                    num_rows.append(
                        {
                            "adsh": adsh,
                            "tag": tag_name,
                            "version": version,
                            "ddate": ddate_str,
                            "qtrs": 0,
                            "uom": "USD",
                            "coreg": "",
                            "value": vals[key],
                            "footnote": "",
                        }
                    )

            # Emit Income Statement & Cash Flow facts:
            # - 3 annual comparative periods (qtrs=4): fy, fy-1, fy-2 (7 * 3 = 21 rows)
            # - 4 quarterly sub-periods (qtrs=1) + 2 YTD sub-periods (qtrs=2, qtrs=3) for current fy (7 * 6 = 42 rows)
            # - Plus 10% subsidiary/coreg or Q4 noise rows? Keep clean consolidated coreg='' so all rows join cleanly!
            # Total per filing: 20 BS + 21 Annual IS/CF + 42 Sub-annual IS/CF + 12 additional BS/IS comparative?
            # Let's check total: 750 filings * (20 + 21 + 42) = 62,250; add Q1-Q4 for prior year (fy-1, qtrs=1, 7*2=14) => 97 rows/filing => 72,750 rows!
            flow_items = [
                (tmap["revenue"], "revenue"),
                (tmap["cogs"], "cogs"),
                (tmap["sga"], "sga"),
                (tmap["dep"], "dep"),
                ("OperatingIncomeLoss", "ebit"),
                ("NetIncomeLoss", "net_income"),
                (tmap["cfo"], "cfo"),
            ]

            for ddate_yr in (fy, fy - 1, fy - 2):
                ddate_str = f"{ddate_yr}1231"
                vals = yearly_fin[ddate_yr]
                for tag_name, key in flow_items:
                    _, _, _, _, version = TAG_CATALOG[tag_name]
                    num_rows.append(
                        {
                            "adsh": adsh,
                            "tag": tag_name,
                            "version": version,
                            "ddate": ddate_str,
                            "qtrs": 4,
                            "uom": "USD",
                            "coreg": "",
                            "value": vals[key],
                            "footnote": "",
                        }
                    )

            # Sub-annual quarterly facts (qtrs=1 for Q1..Q4 of fy, plus qtrs=2 H1 & qtrs=3 9M of fy)
            # AND Q1..Q4 of fy-1 (qtrs=1) to represent realistic SEC 10-K footnote/quarterly tables
            sub_periods = [
                (f"{fy}0331", 1, 0.23, fy),
                (f"{fy}0630", 1, 0.25, fy),
                (f"{fy}0930", 1, 0.25, fy),
                (f"{fy}1231", 1, 0.27, fy),
                (f"{fy}0630", 2, 0.48, fy),
                (f"{fy}0930", 3, 0.73, fy),
                (f"{fy - 1}0630", 1, 0.25, fy - 1),
                (f"{fy - 1}0930", 1, 0.25, fy - 1),
            ]
            for ddate_str, qtrs_val, frac, src_yr in sub_periods:
                vals = yearly_fin[src_yr]
                for tag_name, key in flow_items:
                    _, _, _, _, version = TAG_CATALOG[tag_name]
                    num_rows.append(
                        {
                            "adsh": adsh,
                            "tag": tag_name,
                            "version": version,
                            "ddate": ddate_str,
                            "qtrs": qtrs_val,
                            "uom": "USD",
                            "coreg": "",
                            "value": round(vals[key] * frac, 2),
                            "footnote": "",
                        }
                    )

    sub_df = pd.DataFrame(sub_rows)
    pre_df = pd.DataFrame(pre_rows)
    num_df = pd.DataFrame(num_rows)
    return {"sub": sub_df, "tag": tag_df, "pre": pre_df, "num": num_df}


def load_or_generate_sec_edgar_data(raw_dir: Path = RAW_DIR) -> Tuple[Dict[str, pd.DataFrame], str]:
    """Load official SEC EDGAR FSDS files if available, otherwise generate deterministic data."""
    if raw_edgar_files_present(raw_dir):
        return load_raw_edgar_files(raw_dir), "sec_edgar_raw"
    return generate_synthetic_edgar_data(), "synthetic_edgar_10k"
