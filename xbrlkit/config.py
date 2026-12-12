"""Configuration constants, GAAP taxonomy mappings, and forensic thresholds."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
EXPORT_DIR = DATA_DIR / "export"
SQL_DIR = BASE_DIR / "sql"
ASSETS_DIR = BASE_DIR / "assets"
IMAGES_DIR = BASE_DIR / "images"

DB_PATH = DATA_DIR / "sec_xbrl_warehouse.duckdb"
SNAPSHOT_PATH = ASSETS_DIR / "readout_snapshot.json"

SEED = 42
FISCAL_YEARS = [2021, 2022, 2023, 2024, 2025]
NUM_COMPANIES = 150

SECTORS = [
    ("Technology", 3571),
    ("Healthcare", 2834),
    ("Industrials", 3531),
    ("Consumer", 5411),
    ("Energy", 1311),
]

# Beneish M-Score (1999) 8-variable threshold
BENEISH_THRESHOLD = -1.78

# Altman Z-Score (1968) thresholds
ALTMAN_SAFE_THRESHOLD = 2.99
ALTMAN_DISTRESS_THRESHOLD = 1.81

# Canonical GAAP tag coalescing map: canonical_name -> ordered tuple of US-GAAP / DEI tags
CANONICAL_TAG_GROUPS = {
    "revenue": (
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ),
    "cogs": (
        "CostOfRevenue",
        "CostOfGoodsAndServicesSold",
        "CostOfGoodsSold",
    ),
    "sga_expense": (
        "SellingGeneralAndAdministrativeExpense",
        "GeneralAndAdministrativeExpense",
    ),
    "depreciation_amortization": (
        "DepreciationDepletionAndAmortization",
        "DepreciationAndAmortization",
        "Depreciation",
    ),
    "operating_income_ebit": (
        "OperatingIncomeLoss",
    ),
    "net_income": (
        "NetIncomeLoss",
        "ProfitLoss",
    ),
    "operating_cash_flow": (
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ),
    "accounts_receivable": (
        "AccountsReceivableNetCurrent",
        "ReceivablesNetCurrent",
    ),
    "current_assets": (
        "AssetsCurrent",
    ),
    "ppe_net": (
        "PropertyPlantAndEquipmentNet",
        "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization",
    ),
    "total_assets": (
        "Assets",
    ),
    "current_liabilities": (
        "LiabilitiesCurrent",
    ),
    "long_term_debt": (
        "LongTermDebtNoncurrent",
        "LongTermDebtAndCapitalLeaseObligations",
        "LongTermDebt",
    ),
    "total_liabilities": (
        "Liabilities",
    ),
    "retained_earnings": (
        "RetainedEarningsAccumulatedDeficit",
    ),
    "stockholders_equity": (
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ),
    "market_value_equity": (
        "EntityPublicFloat",
    ),
}

# Metadata for synthetic tag dictionary & presentation linkbase
TAG_CATALOG = {
    # Income Statement (IS, iord='D', qtrs=4)
    "Revenues": ("IS", "D", "C", "Revenues", "us-gaap/2024"),
    "RevenueFromContractWithCustomerExcludingAssessedTax": ("IS", "D", "C", "Revenue from Contract with Customer, Excluding Assessed Tax", "us-gaap/2024"),
    "SalesRevenueNet": ("IS", "D", "C", "Sales Revenue, Net", "us-gaap/2022"),
    "CostOfRevenue": ("IS", "D", "D", "Cost of Revenue", "us-gaap/2024"),
    "CostOfGoodsAndServicesSold": ("IS", "D", "D", "Cost of Goods and Services Sold", "us-gaap/2024"),
    "CostOfGoodsSold": ("IS", "D", "D", "Cost of Goods Sold", "us-gaap/2022"),
    "SellingGeneralAndAdministrativeExpense": ("IS", "D", "D", "Selling, General and Administrative Expense", "us-gaap/2024"),
    "GeneralAndAdministrativeExpense": ("IS", "D", "D", "General and Administrative Expense", "us-gaap/2024"),
    "DepreciationDepletionAndAmortization": ("IS", "D", "D", "Depreciation, Depletion and Amortization", "us-gaap/2024"),
    "DepreciationAndAmortization": ("IS", "D", "D", "Depreciation and Amortization", "us-gaap/2024"),
    "OperatingIncomeLoss": ("IS", "D", "C", "Operating Income (Loss)", "us-gaap/2024"),
    "NetIncomeLoss": ("IS", "D", "C", "Net Income (Loss)", "us-gaap/2024"),
    # Cash Flow Statement (CF, iord='D', qtrs=4)
    "NetCashProvidedByUsedInOperatingActivities": ("CF", "D", "D", "Net Cash Provided by (Used in) Operating Activities", "us-gaap/2024"),
    "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations": ("CF", "D", "D", "Net Cash Provided by (Used in) Operating Activities, Continuing Operations", "us-gaap/2024"),
    # Balance Sheet (BS, iord='I', qtrs=0)
    "AccountsReceivableNetCurrent": ("BS", "I", "D", "Accounts Receivable, after Allowance for Credit Loss, Current", "us-gaap/2024"),
    "ReceivablesNetCurrent": ("BS", "I", "D", "Receivables, Net, Current", "us-gaap/2023"),
    "AssetsCurrent": ("BS", "I", "D", "Assets, Current", "us-gaap/2024"),
    "PropertyPlantAndEquipmentNet": ("BS", "I", "D", "Property, Plant and Equipment, Net", "us-gaap/2024"),
    "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization": ("BS", "I", "D", "Property, Plant and Equipment and Finance Lease Right-of-Use Asset, after Accumulated Depreciation and Amortization", "us-gaap/2024"),
    "Assets": ("BS", "I", "D", "Assets", "us-gaap/2024"),
    "LiabilitiesCurrent": ("BS", "I", "C", "Liabilities, Current", "us-gaap/2024"),
    "LongTermDebtNoncurrent": ("BS", "I", "C", "Long-Term Debt, Excluding Current Maturities", "us-gaap/2024"),
    "LongTermDebtAndCapitalLeaseObligations": ("BS", "I", "C", "Long-Term Debt and Capital Lease Obligations", "us-gaap/2023"),
    "RetainedEarningsAccumulatedDeficit": ("BS", "I", "C", "Retained Earnings (Accumulated Deficit)", "us-gaap/2024"),
    "StockholdersEquity": ("BS", "I", "C", "Stockholders' Equity Attributable to Parent", "us-gaap/2024"),
    "Liabilities": ("BS", "I", "C", "Liabilities", "us-gaap/2024"),
    "EntityPublicFloat": ("BS", "I", "C", "Entity Public Float (Market Value of Equity Proxy)", "dei/2024"),
}
