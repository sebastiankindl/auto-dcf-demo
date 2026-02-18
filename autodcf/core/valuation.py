"""
DCF Valuation Engine.

Computes Enterprise Value via Unlevered DCF:
  EV = PV(Explicit UFCFs) + PV(Terminal Value)

Supports two terminal value methods:
  1. Perpetuity Growth Model
  2. Exit Multiple Method

Then bridges to Equity Value and Fair Value per Share.
"""
from dataclasses import dataclass
from typing import List, Optional
import numpy as np

from autodcf.core.forecast import ForecastYear


@dataclass
class TerminalValueResult:
    """Terminal value computation result."""
    method: str                   # "perpetuity_growth" or "exit_multiple"
    terminal_value: float         # Undiscounted TV
    pv_terminal_value: float      # PV of TV
    implied_exit_multiple: Optional[float] = None
    implied_perpetuity_growth: Optional[float] = None


@dataclass
class DCFResult:
    """Complete DCF valuation output."""
    # Inputs echo
    wacc: float
    terminal_growth_rate: float
    terminal_method: str

    # Core result
    pv_fcfs: float                    # PV of explicit forecast FCFs
    terminal_value: float             # Undiscounted terminal value
    pv_terminal_value: float          # PV of terminal value
    enterprise_value: float           # EV = PV(FCFs) + PV(TV)

    # Equity bridge
    total_debt: float
    cash_and_equivalents: float
    net_debt: float
    equity_value: float               # EV - Net Debt
    diluted_shares: float
    fair_value_per_share: float       # Equity Value / Diluted Shares

    # Market comparison
    current_price: Optional[float] = None
    upside_pct: Optional[float] = None

    # Diagnostics
    discount_factors: Optional[List[float]] = None
    pv_each_fcf: Optional[List[float]] = None
    implied_exit_multiple: Optional[float] = None
    implied_perpetuity_growth: Optional[float] = None
    tv_pct_of_ev: Optional[float] = None


def discount_factor(wacc: float, year: int) -> float:
    """Compute discount factor for a given year: 1 / (1 + WACC)^year."""
    return 1.0 / (1.0 + wacc) ** year


def terminal_value_perpetuity(
    final_ufcf: float, growth_rate: float, wacc: float
) -> float:
    """
    Perpetuity Growth Model:
        TV = UFCF_final * (1 + g) / (WACC - g)
    """
    if wacc <= growth_rate:
        raise ValueError(
            f"WACC ({wacc:.4f}) must be greater than terminal growth rate ({growth_rate:.4f})"
        )
    return final_ufcf * (1 + growth_rate) / (wacc - growth_rate)


def terminal_value_exit_multiple(
    final_ebitda: float, exit_multiple: float
) -> float:
    """
    Exit Multiple Method:
        TV = EBITDA_final * Exit Multiple
    """
    if exit_multiple <= 0:
        raise ValueError(f"Exit multiple must be positive, got {exit_multiple}")
    return final_ebitda * exit_multiple


def compute_dcf(
    forecast: List[ForecastYear],
    wacc: float,
    terminal_growth_rate: float = 0.025,
    terminal_method: str = "perpetuity_growth",
    exit_multiple: float = 10.0,
    total_debt: float = 0.0,
    cash_and_equivalents: float = 0.0,
    diluted_shares: float = 1.0,
    current_price: Optional[float] = None,
) -> DCFResult:
    """
    Full DCF valuation.

    Args:
        forecast: List of ForecastYear objects.
        wacc: Weighted average cost of capital.
        terminal_growth_rate: Long-run growth rate for perpetuity model.
        terminal_method: "perpetuity_growth" or "exit_multiple".
        exit_multiple: EV/EBITDA multiple (used if method is exit_multiple).
        total_debt: Total debt for equity bridge.
        cash_and_equivalents: Cash for equity bridge.
        diluted_shares: Diluted shares outstanding.
        current_price: Current market price per share (for upside calc).

    Returns:
        DCFResult with all valuation components.
    """
    n = len(forecast)
    if n == 0:
        raise ValueError("Forecast must contain at least one year.")

    # --- PV of explicit FCFs ---
    dfs = [discount_factor(wacc, i + 1) for i in range(n)]
    pv_fcfs_each = [forecast[i].ufcf * dfs[i] for i in range(n)]
    pv_fcfs_total = sum(pv_fcfs_each)

    # --- Terminal Value ---
    final_year = forecast[-1]

    if terminal_method == "perpetuity_growth":
        tv_undiscounted = terminal_value_perpetuity(
            final_year.ufcf, terminal_growth_rate, wacc
        )
    elif terminal_method == "exit_multiple":
        tv_undiscounted = terminal_value_exit_multiple(
            final_year.ebitda, exit_multiple
        )
    else:
        raise ValueError(f"Unknown terminal method: {terminal_method}")

    # Discount TV back to present (it occurs at end of forecast period)
    pv_tv = tv_undiscounted * dfs[-1]

    # --- Enterprise Value ---
    ev = pv_fcfs_total + pv_tv

    # --- Equity Bridge ---
    net_debt = total_debt - cash_and_equivalents
    equity_value = ev - net_debt
    fair_value = equity_value / diluted_shares if diluted_shares > 0 else 0.0

    # --- Upside ---
    upside = None
    if current_price and current_price > 0:
        upside = (fair_value / current_price - 1.0) * 100.0

    # --- Implied metrics ---
    implied_exit_mult = None
    implied_perp_growth = None

    if terminal_method == "perpetuity_growth" and final_year.ebitda > 0:
        implied_exit_mult = tv_undiscounted / final_year.ebitda

    if terminal_method == "exit_multiple" and final_year.ufcf > 0:
        # Solve: TV = UFCF*(1+g)/(WACC-g) for g
        # g = (TV*WACC - UFCF) / (TV + UFCF)
        try:
            implied_perp_growth = (
                tv_undiscounted * wacc - final_year.ufcf
            ) / (tv_undiscounted + final_year.ufcf)
        except ZeroDivisionError:
            pass

    tv_pct = (pv_tv / ev * 100.0) if ev > 0 else None

    return DCFResult(
        wacc=wacc,
        terminal_growth_rate=terminal_growth_rate,
        terminal_method=terminal_method,
        pv_fcfs=pv_fcfs_total,
        terminal_value=tv_undiscounted,
        pv_terminal_value=pv_tv,
        enterprise_value=ev,
        total_debt=total_debt,
        cash_and_equivalents=cash_and_equivalents,
        net_debt=net_debt,
        equity_value=equity_value,
        diluted_shares=diluted_shares,
        fair_value_per_share=fair_value,
        current_price=current_price,
        upside_pct=upside,
        discount_factors=dfs,
        pv_each_fcf=pv_fcfs_each,
        implied_exit_multiple=implied_exit_mult,
        implied_perpetuity_growth=implied_perp_growth,
        tv_pct_of_ev=tv_pct,
    )


def sensitivity_table(
    forecast: List[ForecastYear],
    wacc_range: List[float],
    growth_range: List[float],
    total_debt: float = 0.0,
    cash_and_equivalents: float = 0.0,
    diluted_shares: float = 1.0,
) -> List[List[float]]:
    """
    Build a sensitivity table of Fair Value per Share
    across WACC and terminal growth rate ranges.

    Returns a 2D list: rows = WACC values, cols = growth values.
    """
    table = []
    for w in wacc_range:
        row = []
        for g in growth_range:
            if w <= g:
                row.append(float("nan"))
                continue
            try:
                result = compute_dcf(
                    forecast=forecast,
                    wacc=w,
                    terminal_growth_rate=g,
                    terminal_method="perpetuity_growth",
                    total_debt=total_debt,
                    cash_and_equivalents=cash_and_equivalents,
                    diluted_shares=diluted_shares,
                )
                row.append(result.fair_value_per_share)
            except Exception:
                row.append(float("nan"))
        table.append(row)
    return table
