"""
Forecast Engine.

Produces 5-year explicit forecasts for UFCF components based on
historical financial statements and user-supplied assumption overrides.

All assumptions are transparent and deterministic – no AI/ML.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Dict
import numpy as np

from autodcf.models import FinancialStatement


@dataclass
class ForecastAssumptions:
    """User-configurable forecast assumptions."""

    # Revenue
    revenue_growth_rate: Optional[float] = None          # Override CAGR
    revenue_growth_fade_years: int = 5                   # Fade growth to terminal over N years

    # Margins
    ebit_margin: Optional[float] = None                  # Override EBIT margin
    da_pct_revenue: Optional[float] = None               # D&A as % of revenue
    capex_pct_revenue: Optional[float] = None            # CapEx as % of revenue
    nwc_pct_revenue: Optional[float] = None              # NWC as % of revenue

    # Tax
    tax_rate: Optional[float] = None                     # Override effective tax rate

    # Terminal
    terminal_growth_rate: float = 0.025                  # Long-run GDP growth
    forecast_years: int = 5


@dataclass
class ForecastYear:
    """Single year of forecast output."""
    year: int
    revenue: float
    revenue_growth: float
    ebit: float
    ebit_margin: float
    tax_rate: float
    nopat: float          # EBIT * (1 - tax_rate)
    da: float             # Depreciation & Amortization
    capex: float
    delta_nwc: float      # Change in Net Working Capital
    ufcf: float           # Unlevered Free Cash Flow
    ebitda: float


def _safe_div(a: float, b: float, default: float = 0.0) -> float:
    return a / b if b != 0 else default


def _compute_cagr(start: float, end: float, years: int) -> float:
    """Compute Compound Annual Growth Rate."""
    if start <= 0 or end <= 0 or years <= 0:
        return 0.0
    return (end / start) ** (1.0 / years) - 1.0


def compute_historical_metrics(
    statements: List[FinancialStatement],
) -> Dict[str, float]:
    """
    Derive historical averages for forecast assumptions.
    
    Returns dict with keys:
        revenue_cagr, ebit_margin_avg, tax_rate_avg,
        da_pct_rev_avg, capex_pct_rev_avg, nwc_pct_rev_avg
    """
    n = len(statements)
    if n < 2:
        return {
            "revenue_cagr": 0.05,
            "ebit_margin_avg": 0.15,
            "tax_rate_avg": 0.21,
            "da_pct_rev_avg": 0.03,
            "capex_pct_rev_avg": 0.04,
            "nwc_pct_rev_avg": 0.05,
        }

    revenues = [s.revenue.value for s in statements]
    ebit_margins = [
        _safe_div(s.operating_income.value, s.revenue.value)
        for s in statements
        if s.operating_income and s.revenue.value > 0
    ]
    
    # Tax rate from pretax income and tax expense
    tax_rates = []
    for s in statements:
        if s.pretax_income and s.income_tax and s.pretax_income.value > 0:
            tr = _safe_div(s.income_tax.value, s.pretax_income.value)
            if 0 < tr < 0.5:
                tax_rates.append(tr)
    
    # D&A as % of revenue
    da_pcts = []
    for s in statements:
        if s.depreciation_amortization and s.revenue.value > 0:
            da_pcts.append(_safe_div(s.depreciation_amortization.value, s.revenue.value))

    # CapEx as % of revenue
    capex_pcts = []
    for s in statements:
        if s.capex and s.revenue.value > 0:
            capex_pcts.append(_safe_div(abs(s.capex.value), s.revenue.value))

    # NWC change as % of revenue (approximation)
    nwc_pcts = []
    for i in range(1, n):
        curr = statements[i]
        prev = statements[i - 1]
        if curr.current_assets and curr.current_liabilities and prev.current_assets and prev.current_liabilities:
            nwc_curr = curr.current_assets.value - curr.current_liabilities.value
            nwc_prev = prev.current_assets.value - prev.current_liabilities.value
            delta = nwc_curr - nwc_prev
            if curr.revenue.value > 0:
                nwc_pcts.append(_safe_div(delta, curr.revenue.value))

    cagr = _compute_cagr(revenues[0], revenues[-1], n - 1)
    # Clamp CAGR to sensible bounds
    cagr = max(-0.10, min(cagr, 0.30))

    return {
        "revenue_cagr": cagr,
        "ebit_margin_avg": float(np.mean(ebit_margins)) if ebit_margins else 0.15,
        "tax_rate_avg": float(np.mean(tax_rates)) if tax_rates else 0.21,
        "da_pct_rev_avg": float(np.mean(da_pcts)) if da_pcts else 0.03,
        "capex_pct_rev_avg": float(np.mean(capex_pcts)) if capex_pcts else 0.04,
        "nwc_pct_rev_avg": float(np.mean(nwc_pcts)) if nwc_pcts else 0.02,
    }


def build_forecast(
    statements: List[FinancialStatement],
    assumptions: ForecastAssumptions,
) -> List[ForecastYear]:
    """
    Build explicit N-year forecast from historical statements + assumptions.

    Steps:
        1. Compute historical metrics.
        2. Apply user overrides.
        3. Project each year.
    """
    hist = compute_historical_metrics(statements)
    latest = statements[-1]
    base_revenue = latest.revenue.value
    base_fy = latest.fiscal_year

    # Resolve final assumptions
    growth = assumptions.revenue_growth_rate if assumptions.revenue_growth_rate is not None else hist["revenue_cagr"]
    ebit_margin = assumptions.ebit_margin if assumptions.ebit_margin is not None else hist["ebit_margin_avg"]
    tax_rate = assumptions.tax_rate if assumptions.tax_rate is not None else hist["tax_rate_avg"]
    da_pct = assumptions.da_pct_revenue if assumptions.da_pct_revenue is not None else hist["da_pct_rev_avg"]
    capex_pct = assumptions.capex_pct_revenue if assumptions.capex_pct_revenue is not None else hist["capex_pct_rev_avg"]
    nwc_pct = assumptions.nwc_pct_revenue if assumptions.nwc_pct_revenue is not None else hist["nwc_pct_rev_avg"]

    forecast: List[ForecastYear] = []
    prev_revenue = base_revenue

    # Optionally compute prev NWC from latest statement
    prev_nwc = 0.0
    if latest.current_assets and latest.current_liabilities:
        prev_nwc = latest.current_assets.value - latest.current_liabilities.value

    for i in range(1, assumptions.forecast_years + 1):
        # Optional: fade growth toward terminal rate
        year_growth = growth  # Simplified: constant growth; can add fade later

        revenue = prev_revenue * (1 + year_growth)
        ebit = revenue * ebit_margin
        nopat = ebit * (1 - tax_rate)
        da = revenue * da_pct
        capex = revenue * capex_pct
        nwc_curr = revenue * nwc_pct
        delta_nwc = nwc_curr - prev_nwc if i == 1 else revenue * nwc_pct - prev_revenue * nwc_pct
        ebitda = ebit + da

        ufcf = nopat + da - capex - delta_nwc

        fy = ForecastYear(
            year=base_fy + i,
            revenue=revenue,
            revenue_growth=year_growth,
            ebit=ebit,
            ebit_margin=ebit_margin,
            tax_rate=tax_rate,
            nopat=nopat,
            da=da,
            capex=capex,
            delta_nwc=delta_nwc,
            ufcf=ufcf,
            ebitda=ebitda,
        )
        forecast.append(fy)
        prev_revenue = revenue

    return forecast
