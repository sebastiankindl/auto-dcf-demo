"""
AutoDCF Pipeline Orchestrator.

Ties together all modules into a single end-to-end valuation pipeline:
  Ticker → SEC Data → Normalize → Forecast → DCF → Result

This is the main entry point used by both the CLI and the Streamlit app.
"""
from dataclasses import dataclass
from typing import Optional, List, Dict, Any

from autodcf.data.sec_client import SECClient
from autodcf.data.ticker_resolver import resolve_cik
from autodcf.core.normalize import SECNormalizer
from autodcf.core.forecast import (
    ForecastAssumptions,
    ForecastYear,
    build_forecast,
    compute_historical_metrics,
)
from autodcf.core.valuation import (
    DCFResult,
    compute_dcf,
    sensitivity_table,
)
from autodcf.core.validate import validate_dcf_inputs, validate_forecast, ValidationResult
from autodcf.models import FinancialStatement
from autodcf.utils.excel_export import export_dcf_workbook


@dataclass
class ValuationResult:
    """Complete valuation output from the pipeline."""
    ticker: str
    company_name: str
    cik: str

    # Data
    historical: List[FinancialStatement]
    historical_metrics: Dict[str, float]

    # Model
    forecast: List[ForecastYear]
    assumptions: ForecastAssumptions
    dcf: DCFResult

    # Validation
    input_validation: ValidationResult
    forecast_validation: ValidationResult

    # Sensitivity
    sensitivity_table: Optional[List[List[float]]] = None
    wacc_range: Optional[List[float]] = None
    growth_range: Optional[List[float]] = None


def run_valuation(
    ticker: str,
    wacc: float = 0.10,
    terminal_growth_rate: float = 0.025,
    terminal_method: str = "perpetuity_growth",
    exit_multiple: float = 12.0,
    current_price: Optional[float] = None,
    assumptions: Optional[ForecastAssumptions] = None,
    num_historical_years: int = 5,
    generate_sensitivity: bool = True,
) -> ValuationResult:
    """
    Run the full AutoDCF valuation pipeline.

    Args:
        ticker: US stock ticker symbol.
        wacc: Weighted average cost of capital.
        terminal_growth_rate: Long-run growth rate.
        terminal_method: "perpetuity_growth" or "exit_multiple".
        exit_multiple: EV/EBITDA exit multiple (if method is exit_multiple).
        current_price: Current stock price for upside/downside calc.
        assumptions: ForecastAssumptions overrides.
        num_historical_years: Number of historical years to retrieve.
        generate_sensitivity: Whether to compute sensitivity table.

    Returns:
        ValuationResult with all components.
    """
    # ── Step 1: Resolve Ticker → CIK ────────────────────────
    cik = resolve_cik(ticker)
    if not cik:
        raise ValueError(f"Could not resolve CIK for ticker '{ticker}'. "
                         "Please check the ticker symbol or add it to the fallback map.")

    # ── Step 2: Fetch SEC Data ───────────────────────────────
    client = SECClient()
    raw_facts = client.get_company_facts(cik)
    company_name = raw_facts.get("entityName", ticker)

    # ── Step 3: Normalize ────────────────────────────────────
    normalizer = SECNormalizer(raw_facts)
    historical = normalizer.normalize_financials(num_years=num_historical_years)

    if not historical:
        raise ValueError(f"No historical financial data found for {ticker} (CIK: {cik}).")

    # ── Step 4: Historical Metrics ───────────────────────────
    hist_metrics = compute_historical_metrics(historical)

    # ── Step 5: Resolve Assumptions ──────────────────────────
    if assumptions is None:
        assumptions = ForecastAssumptions()
    assumptions.terminal_growth_rate = terminal_growth_rate

    # Get tax rate for validation
    tax_rate = assumptions.tax_rate if assumptions.tax_rate is not None else hist_metrics["tax_rate_avg"]

    # ── Step 6: Validate Inputs ──────────────────────────────
    input_val = validate_dcf_inputs(
        wacc=wacc,
        terminal_growth_rate=terminal_growth_rate,
        tax_rate=tax_rate,
        diluted_shares=normalizer.get_latest_shares() or 1.0,
        revenue_growth=assumptions.revenue_growth_rate or hist_metrics["revenue_cagr"],
        ebit_margin=assumptions.ebit_margin or hist_metrics["ebit_margin_avg"],
    )

    # ── Step 7: Build Forecast ───────────────────────────────
    forecast = build_forecast(historical, assumptions)

    # ── Step 8: Validate Forecast ────────────────────────────
    forecast_val = validate_forecast(forecast)

    # ── Step 9: Get Debt/Cash/Shares ─────────────────────────
    debt_cash = normalizer.get_latest_debt_and_cash()
    total_debt = debt_cash.get("total_debt") or 0.0
    cash = debt_cash.get("cash") or 0.0
    shares = normalizer.get_latest_shares() or 1.0

    # ── Step 10: Run DCF ─────────────────────────────────────
    dcf_result = compute_dcf(
        forecast=forecast,
        wacc=wacc,
        terminal_growth_rate=terminal_growth_rate,
        terminal_method=terminal_method,
        exit_multiple=exit_multiple,
        total_debt=total_debt,
        cash_and_equivalents=cash,
        diluted_shares=shares,
        current_price=current_price,
    )

    # ── Step 11: Sensitivity Table ───────────────────────────
    sens_table = None
    wacc_range_list = None
    growth_range_list = None

    if generate_sensitivity:
        wacc_range_list = [
            round(wacc + delta, 4)
            for delta in [-0.03, -0.02, -0.01, 0.0, 0.01, 0.02, 0.03]
            if wacc + delta > 0
        ]
        growth_range_list = [
            round(terminal_growth_rate + delta, 4)
            for delta in [-0.015, -0.01, -0.005, 0.0, 0.005, 0.01, 0.015]
        ]
        sens_table = sensitivity_table(
            forecast=forecast,
            wacc_range=wacc_range_list,
            growth_range=growth_range_list,
            total_debt=total_debt,
            cash_and_equivalents=cash,
            diluted_shares=shares,
        )

    return ValuationResult(
        ticker=ticker,
        company_name=company_name,
        cik=cik,
        historical=historical,
        historical_metrics=hist_metrics,
        forecast=forecast,
        assumptions=assumptions,
        dcf=dcf_result,
        input_validation=input_val,
        forecast_validation=forecast_val,
        sensitivity_table=sens_table,
        wacc_range=wacc_range_list,
        growth_range=growth_range_list,
    )


def export_to_excel(result: ValuationResult, filepath: str) -> str:
    """Export a ValuationResult to an Excel workbook."""
    return export_dcf_workbook(
        filepath=filepath,
        ticker=result.ticker,
        historical=result.historical,
        forecast=result.forecast,
        dcf=result.dcf,
        sensitivity_data=result.sensitivity_table,
        wacc_range=result.wacc_range,
        growth_range=result.growth_range,
    )
