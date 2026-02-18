"""
Validation & Guardrails Module.

Checks all inputs and intermediate values for financial sanity.
Returns structured warnings and errors with clear messages.
"""
from dataclasses import dataclass, field
from typing import List, Optional

from autodcf.core.forecast import ForecastAssumptions, ForecastYear


@dataclass
class ValidationIssue:
    """A single validation finding."""
    level: str          # "error" | "warning" | "info"
    field: str          # Which parameter / variable
    message: str        # Human-readable description
    value: Optional[float] = None


@dataclass
class ValidationResult:
    """Aggregated validation result."""
    is_valid: bool
    issues: List[ValidationIssue] = field(default_factory=list)

    def add(self, level: str, field_name: str, message: str, value: float = None):
        issue = ValidationIssue(level=level, field=field_name, message=message, value=value)
        self.issues.append(issue)
        if level == "error":
            self.is_valid = False

    @property
    def errors(self) -> List[ValidationIssue]:
        return [i for i in self.issues if i.level == "error"]

    @property
    def warnings(self) -> List[ValidationIssue]:
        return [i for i in self.issues if i.level == "warning"]


def validate_dcf_inputs(
    wacc: float,
    terminal_growth_rate: float,
    tax_rate: float,
    diluted_shares: float,
    revenue_growth: Optional[float] = None,
    ebit_margin: Optional[float] = None,
) -> ValidationResult:
    """
    Validate all DCF inputs against financial guardrails.
    """
    result = ValidationResult(is_valid=True)

    # WACC checks
    if wacc <= 0:
        result.add("error", "wacc", "WACC must be positive.", wacc)
    elif wacc > 0.25:
        result.add("warning", "wacc", f"WACC of {wacc:.1%} is unusually high.", wacc)
    elif wacc < 0.04:
        result.add("warning", "wacc", f"WACC of {wacc:.1%} is unusually low.", wacc)

    # Terminal growth checks
    if terminal_growth_rate < 0:
        result.add("warning", "terminal_growth_rate", "Negative terminal growth implies the company shrinks forever.", terminal_growth_rate)
    if terminal_growth_rate > 0.05:
        result.add("warning", "terminal_growth_rate", f"Terminal growth of {terminal_growth_rate:.1%} exceeds long-run GDP growth.", terminal_growth_rate)

    # Critical: WACC must exceed g
    if wacc <= terminal_growth_rate:
        result.add("error", "wacc_vs_growth", f"WACC ({wacc:.2%}) must be greater than terminal growth rate ({terminal_growth_rate:.2%}).", wacc)

    # Tax rate
    if tax_rate < 0:
        result.add("error", "tax_rate", "Tax rate cannot be negative.", tax_rate)
    if tax_rate > 0.45:
        result.add("warning", "tax_rate", f"Tax rate of {tax_rate:.1%} is very high.", tax_rate)

    # Shares
    if diluted_shares <= 0:
        result.add("error", "diluted_shares", "Diluted shares must be positive.", diluted_shares)

    # Revenue growth
    if revenue_growth is not None:
        if revenue_growth > 0.50:
            result.add("warning", "revenue_growth", f"Revenue growth of {revenue_growth:.1%} is very aggressive.", revenue_growth)
        if revenue_growth < -0.20:
            result.add("warning", "revenue_growth", f"Revenue decline of {revenue_growth:.1%} is very severe.", revenue_growth)

    # EBIT margin
    if ebit_margin is not None:
        if ebit_margin > 0.60:
            result.add("warning", "ebit_margin", f"EBIT margin of {ebit_margin:.1%} is extremely high.", ebit_margin)
        if ebit_margin < 0:
            result.add("warning", "ebit_margin", f"Negative EBIT margin implies operating losses.", ebit_margin)

    return result


def validate_forecast(forecast: List[ForecastYear]) -> ValidationResult:
    """Validate forecast outputs for sanity."""
    result = ValidationResult(is_valid=True)

    for fy in forecast:
        if fy.revenue < 0:
            result.add("error", f"forecast_year_{fy.year}", f"Negative revenue in year {fy.year}.", fy.revenue)
        if fy.ufcf < 0:
            result.add("warning", f"forecast_year_{fy.year}", f"Negative UFCF in year {fy.year} (${fy.ufcf:,.0f}).", fy.ufcf)

    return result
