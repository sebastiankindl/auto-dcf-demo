from datetime import date
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field

class SourceFact(BaseModel):
    """
    Represents a single data point with provenance.
    """
    value: float
    source: str = Field(..., description="SEC Filing Accession Number or API source")
    concept: str = Field(..., description="XBRL Tag or original line item name")
    unit: str = Field("USD", description="Currency or unit")
    date_filed: Optional[date] = None

class FinancialStatement(BaseModel):
    """
    Standardized financial statement for a specific period.
    All values are in raw units (e.g., USD), not millions.
    """
    period_curr: date = Field(..., description="Period End Date")
    period_start: Optional[date] = Field(None, description="Period Start Date")
    fiscal_year: int
    fiscal_period: str = Field(..., description="FY, Q1, Q2, Q3, Q4")
    
    # Income Statement
    revenue: SourceFact
    cogs: Optional[SourceFact] = None
    gross_profit: Optional[SourceFact] = None
    operating_expenses: Optional[SourceFact] = None
    operating_income: SourceFact  # EBIT
    interest_expense: Optional[SourceFact] = None
    pretax_income: Optional[SourceFact] = None
    income_tax: Optional[SourceFact] = None
    net_income: SourceFact
    
    # Cash Flow
    depreciation_amortization: Optional[SourceFact] = None
    capex: Optional[SourceFact] = None
    stock_based_compensation: Optional[SourceFact] = None
    
    # Balance Sheet (for NWC and Net Debt)
    cash_and_equivalents: Optional[SourceFact] = None
    total_debt: Optional[SourceFact] = None
    current_assets: Optional[SourceFact] = None
    current_liabilities: Optional[SourceFact] = None
    
    # Computed fields (no source)
    ebitda: Optional[float] = None
    fcf: Optional[float] = None

class DCFInput(BaseModel):
    """
    Inputs for the DCF model.
    """
    company_name: str
    ticker: str
    valuation_date: date
    
    # Assumptions
    wacc: float = Field(..., gt=0, le=0.5, description="Weighted Average Cost of Capital")
    tax_rate: float = Field(..., ge=0, le=0.5, description="Marginal Tax Rate")
    terminal_growth_rate: float = Field(0.02, ge=0, le=0.05, description="Perpetuity Growth Rate")
    
    # Forecast Assumptions (Optional overrides)
    revenue_growth_cagr: Optional[float] = None
    target_ebit_margin: Optional[float] = None

class DCFOutput(BaseModel):
    """
    Results of the DCF valuation.
    """
    enterprise_value: float
    equity_value: float
    share_price: float
    upside: float
    
    implied_perpetuity_growth: Optional[float] = None
    implied_exit_multiple: Optional[float] = None
