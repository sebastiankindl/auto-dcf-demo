"""
SEC EDGAR XBRL Normalizer.

Transforms raw SEC Company Facts JSON into standardized FinancialStatement objects
with full data provenance tracking.
"""
from datetime import datetime, date
from typing import Dict, Any, List, Optional, Tuple
import pandas as pd

from autodcf.models import FinancialStatement, SourceFact


class SECNormalizer:
    """
    Normalizes raw SEC XBRL data into standardized FinancialStatement objects.
    
    The SEC companyfacts endpoint returns all XBRL facts ever filed by a company,
    organized by taxonomy (us-gaap, dei) and tag. Each tag contains units (USD, shares, etc.)
    and each unit contains an array of fact objects with val, start, end, fy, fp, form, accn, filed.
    """

    # Mapping of standardized field -> list of XBRL tags in priority order
    TAG_MAPPINGS: Dict[str, List[str]] = {
        "revenue": [
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "Revenues",
            "SalesRevenueNet",
            "SalesRevenueGoodsNet",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
        ],
        "cogs": [
            "CostOfGoodsAndServicesSold",
            "CostOfRevenue",
            "CostOfGoodsSold",
        ],
        "gross_profit": ["GrossProfit"],
        "operating_income": [
            "OperatingIncomeLoss",
        ],
        "interest_expense": [
            "InterestExpense",
            "InterestExpenseDebt",
        ],
        "pretax_income": [
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        ],
        "income_tax": [
            "IncomeTaxExpenseBenefit",
        ],
        "net_income": [
            "NetIncomeLoss",
            "ProfitLoss",
        ],
        "depreciation_amortization": [
            "DepreciationDepletionAndAmortization",
            "DepreciationAndAmortization",
            "Depreciation",
        ],
        "capex": [
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
        ],
        "stock_based_compensation": [
            "ShareBasedCompensation",
            "AllocatedShareBasedCompensationExpense",
        ],
        "cash_and_equivalents": [
            "CashAndCashEquivalentsAtCarryingValue",
            "CashCashEquivalentsAndShortTermInvestments",
        ],
        "short_term_investments": [
            "ShortTermInvestments",
            "MarketableSecuritiesCurrent",
        ],
        "total_current_assets": [
            "AssetsCurrent",
        ],
        "total_current_liabilities": [
            "LiabilitiesCurrent",
        ],
        "long_term_debt": [
            "LongTermDebtNoncurrent",
            "LongTermDebt",
        ],
        "short_term_debt": [
            "LongTermDebtCurrent",
            "ShortTermBorrowings",
            "CommercialPaper",
        ],
        "total_debt": [
            "DebtAndCapitalLeaseObligations",
            "LongTermDebtAndCapitalLeaseObligations",
        ],
        "total_assets": ["Assets"],
        "total_liabilities": ["Liabilities"],
        "stockholders_equity": [
            "StockholdersEquity",
            "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        ],
        "shares_outstanding": [
            "EntityCommonStockSharesOutstanding",
            "CommonStockSharesOutstanding",
        ],
        "diluted_shares": [
            "WeightedAverageNumberOfDilutedSharesOutstanding",
        ],
    }

    # Tags that are "instant" (balance sheet) vs "duration" (income/cash flow)
    INSTANT_TAGS = {
        "cash_and_equivalents", "short_term_investments",
        "total_current_assets", "total_current_liabilities",
        "long_term_debt", "short_term_debt", "total_debt",
        "total_assets", "total_liabilities", "stockholders_equity",
        "shares_outstanding",
    }

    def __init__(self, raw_facts: Dict[str, Any]):
        self.raw = raw_facts
        self.gaap = raw_facts.get("facts", {}).get("us-gaap", {})
        self.dei = raw_facts.get("facts", {}).get("dei", {})
        self.entity_name = raw_facts.get("entityName", "Unknown")

    def _extract_series(self, field: str) -> pd.DataFrame:
        """
        Extract a time series for the first matching tag.
        Returns DataFrame with columns: val, start, end, fy, fp, form, accn, filed, tag
        """
        tags = self.TAG_MAPPINGS.get(field, [])
        source = self.gaap
        
        # Some tags (like EntityCommonStockSharesOutstanding) are in DEI
        if field in ("shares_outstanding",):
            source = self.dei

        for tag in tags:
            if tag not in source:
                continue

            units = source[tag].get("units", {})
            # Try USD first, then shares, then pure
            for unit_key in ["USD", "shares", "pure"]:
                if unit_key in units:
                    records = units[unit_key]
                    df = pd.DataFrame(records)
                    df["tag"] = tag
                    df["unit"] = unit_key
                    return df

        return pd.DataFrame()

    def _get_annual_value(
        self, field: str, fy: int, form: str = "10-K"
    ) -> Optional[SourceFact]:
        """
        Get a single annual value for a field and fiscal year.
        """
        df = self._extract_series(field)
        if df.empty:
            return None

        # Filter by form and fiscal year
        mask = (df["fy"] == fy) & (df["form"] == form)
        
        # For duration items, also filter fp == "FY" to get full-year values
        if field not in self.INSTANT_TAGS:
            mask = mask & (df["fp"] == "FY")
        else:
            # For instant items, fp might be "FY" or "Q4" at year-end
            pass

        matched = df[mask]
        if matched.empty:
            return None

        # Take latest filed to get most recent revision
        matched = matched.copy()
        matched["filed_dt"] = pd.to_datetime(matched["filed"])
        matched = matched.sort_values("filed_dt", ascending=False)
        row = matched.iloc[0]

        return SourceFact(
            value=float(row["val"]),
            source=str(row["accn"]),
            concept=str(row["tag"]),
            unit=str(row.get("unit", "USD")),
            date_filed=row["filed_dt"].date(),
        )

    def get_available_fiscal_years(self) -> List[int]:
        """
        Determine which fiscal years have annual (10-K) data.
        """
        # Use revenue as the anchor
        df = self._extract_series("revenue")
        if df.empty:
            return []

        annuals = df[(df["form"] == "10-K") & (df["fp"] == "FY")]
        years = sorted(annuals["fy"].unique().tolist())
        return years

    def normalize_financials(self, num_years: int = 5) -> List[FinancialStatement]:
        """
        Produce a list of standardized annual FinancialStatements.
        
        Args:
            num_years: Number of most recent fiscal years to return.
        
        Returns:
            List of FinancialStatement objects, ordered by fiscal year ascending.
        """
        all_years = self.get_available_fiscal_years()
        if not all_years:
            return []

        # Take most recent N years
        years = all_years[-num_years:]
        statements: List[FinancialStatement] = []

        for fy in years:
            revenue = self._get_annual_value("revenue", fy)
            if revenue is None:
                continue

            net_income = self._get_annual_value("net_income", fy)
            operating_income = self._get_annual_value("operating_income", fy)

            # Build statement  
            stmt = FinancialStatement(
                period_curr=date(int(fy), 12, 31),  # Approximate; real end date from filing
                fiscal_year=int(fy),
                fiscal_period="FY",
                revenue=revenue,
                net_income=net_income or SourceFact(value=0, source="N/A", concept="Missing"),
                operating_income=operating_income or SourceFact(value=0, source="N/A", concept="Missing"),
                cogs=self._get_annual_value("cogs", fy),
                gross_profit=self._get_annual_value("gross_profit", fy),
                interest_expense=self._get_annual_value("interest_expense", fy),
                pretax_income=self._get_annual_value("pretax_income", fy),
                income_tax=self._get_annual_value("income_tax", fy),
                depreciation_amortization=self._get_annual_value("depreciation_amortization", fy),
                capex=self._get_annual_value("capex", fy),
                stock_based_compensation=self._get_annual_value("stock_based_compensation", fy),
                cash_and_equivalents=self._get_annual_value("cash_and_equivalents", fy),
                total_debt=self._get_annual_value("total_debt", fy),
                current_assets=self._get_annual_value("total_current_assets", fy),
                current_liabilities=self._get_annual_value("total_current_liabilities", fy),
            )

            # Compute EBITDA if possible
            if operating_income and stmt.depreciation_amortization:
                stmt.ebitda = operating_income.value + stmt.depreciation_amortization.value

            statements.append(stmt)

        return statements

    def get_latest_shares(self) -> Optional[float]:
        """Get latest diluted shares outstanding."""
        fact = self._get_annual_value("diluted_shares", self.get_available_fiscal_years()[-1])
        if fact:
            return fact.value
            
        # Fallback to DEI shares
        df = self._extract_series("shares_outstanding")
        if df.empty:
            return None
        df["filed_dt"] = pd.to_datetime(df["filed"])
        df = df.sort_values("filed_dt", ascending=False)
        return float(df.iloc[0]["val"])

    def get_latest_debt_and_cash(self) -> Dict[str, Optional[float]]:
        """Get latest total debt and cash values."""
        years = self.get_available_fiscal_years()
        if not years:
            return {"total_debt": None, "cash": None}

        latest_fy = years[-1]
        debt_fact = self._get_annual_value("total_debt", latest_fy)
        
        # If total_debt tag not found, try sum of long + short term
        if debt_fact is None:
            lt = self._get_annual_value("long_term_debt", latest_fy)
            st = self._get_annual_value("short_term_debt", latest_fy)
            total = 0.0
            if lt:
                total += lt.value
            if st:
                total += st.value
            debt_val = total if (lt or st) else None
        else:
            debt_val = debt_fact.value

        cash_fact = self._get_annual_value("cash_and_equivalents", latest_fy)
        cash_val = cash_fact.value if cash_fact else None

        return {"total_debt": debt_val, "cash": cash_val}
