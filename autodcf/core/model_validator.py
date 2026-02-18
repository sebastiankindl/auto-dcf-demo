"""
Deep Model Validator.

Goes beyond input-range guardrails to verify the *internal consistency*
of every stage of the DCF model.  Designed to be run automatically
across many tickers so that calculation bugs, sign errors,
unit mis-matches, and financially unrealistic outputs are caught early.

Categories of checks
====================
1. **Calculation identities** -- algebraic relationships that must hold
   exactly (within floating-point tolerance).
2. **Sign & direction checks** -- values that must be positive, negative,
   or monotonic.
3. **Unit / magnitude plausibility** -- values in sensible ranges for a
   real US public company.
4. **Historical → Forecast consistency** -- forecast assumptions should
   reasonably relate to historical data.
5. **Cross-field coherence** -- relationships between different model
   fields (e.g., EBITDA >= EBIT).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Dict

from autodcf.models import FinancialStatement
from autodcf.core.forecast import ForecastYear
from autodcf.core.valuation import DCFResult


# ─── Result types ────────────────────────────────────────────

@dataclass
class Finding:
    """A single model-validation finding."""
    category: str       # calculation | sign | magnitude | consistency | coherence
    severity: str       # error | warning | info
    location: str       # e.g. "forecast.year_2026" or "dcf.equity_bridge"
    check: str          # short machine-readable id, e.g. "ufcf_identity"
    message: str        # human-readable description
    expected: Optional[float] = None
    actual: Optional[float] = None
    tolerance: Optional[float] = None


@dataclass
class ModelValidationReport:
    """Aggregated report for one valuation run."""
    ticker: str
    findings: List[Finding] = field(default_factory=list)

    # ── helpers ──────────────────────────────────────────────
    def add(self, **kwargs):
        self.findings.append(Finding(**kwargs))

    @property
    def errors(self) -> List[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> List[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    @property
    def passed(self) -> bool:
        return len(self.errors) == 0

    def summary_counts(self) -> Dict[str, int]:
        out: Dict[str, int] = {"error": 0, "warning": 0, "info": 0}
        for f in self.findings:
            out[f.severity] = out.get(f.severity, 0) + 1
        return out

    def pretty(self) -> str:
        """Human-readable multi-line summary."""
        lines = [f"=== Model Validation: {self.ticker} ==="]
        counts = self.summary_counts()
        lines.append(f"  Errors: {counts['error']}  Warnings: {counts['warning']}  Info: {counts['info']}")
        for f in self.findings:
            tag = f"[{f.severity.upper():7s}]"
            loc = f"({f.location})"
            detail = ""
            if f.expected is not None and f.actual is not None:
                detail = f" | expected={f.expected:.4g} actual={f.actual:.4g}"
            lines.append(f"  {tag} {f.check:30s} {loc:35s} {f.message}{detail}")
        if not self.findings:
            lines.append("  All checks passed.")
        return "\n".join(lines)


# ─── Tolerance helpers ───────────────────────────────────────

_ABS_TOL = 1.0        # $1 absolute tolerance (raw USD)
_REL_TOL = 1e-6       # relative tolerance for identity checks


def _close(a: float, b: float, rel: float = _REL_TOL, abs_tol: float = _ABS_TOL) -> bool:
    return math.isclose(a, b, rel_tol=rel, abs_tol=abs_tol)


# ═══════════════════════════════════════════════════════════════
# 1. HISTORICAL STATEMENT CHECKS
# ═══════════════════════════════════════════════════════════════

def validate_historical(stmts: List[FinancialStatement], report: ModelValidationReport):
    """Check historical financial statements for consistency."""
    for stmt in stmts:
        loc = f"historical.FY{stmt.fiscal_year}"

        # --- Sign checks ---
        if stmt.revenue.value <= 0:
            report.add(category="sign", severity="error", location=loc,
                       check="revenue_positive",
                       message=f"Revenue is non-positive: ${stmt.revenue.value:,.0f}",
                       actual=stmt.revenue.value)

        # Net income can be negative (loss year), but flag it
        if stmt.net_income and stmt.net_income.value < 0:
            report.add(category="sign", severity="warning", location=loc,
                       check="net_income_negative",
                       message=f"Net loss of ${stmt.net_income.value:,.0f}")

        # --- Magnitude: Revenue should be > $1M for a public company ---
        if 0 < stmt.revenue.value < 1_000_000:
            report.add(category="magnitude", severity="warning", location=loc,
                       check="revenue_too_small",
                       message=f"Revenue ${stmt.revenue.value:,.0f} seems too small for a public company (< $1M). Possible unit issue.",
                       actual=stmt.revenue.value)

        # --- Coherence: EBITDA >= EBIT ---
        if stmt.ebitda is not None and stmt.operating_income:
            if stmt.ebitda < stmt.operating_income.value - _ABS_TOL:
                report.add(category="coherence", severity="error", location=loc,
                           check="ebitda_gte_ebit",
                           message="EBITDA < EBIT (D&A should be non-negative)",
                           expected=stmt.operating_income.value,
                           actual=stmt.ebitda)

        # --- Coherence: EBIT margin in [-100%, +100%] ---
        if stmt.operating_income and stmt.revenue.value > 0:
            margin = stmt.operating_income.value / stmt.revenue.value
            if abs(margin) > 1.0:
                report.add(category="magnitude", severity="warning", location=loc,
                           check="ebit_margin_range",
                           message=f"EBIT margin {margin:.1%} is outside [-100%, 100%]",
                           actual=margin)

        # --- Sign: CapEx should be positive (outflow) or zero ---
        if stmt.capex and stmt.capex.value < 0:
            # SEC sometimes reports CapEx as negative (cash outflow convention)
            # This is actually CORRECT in cash flow statements, but warn so normalizer
            # can be checked.
            report.add(category="sign", severity="info", location=loc,
                       check="capex_sign",
                       message=f"CapEx is negative (${stmt.capex.value:,.0f}); verify sign convention",
                       actual=stmt.capex.value)

        # --- Magnitude: D&A should not exceed revenue ---
        if stmt.depreciation_amortization and stmt.revenue.value > 0:
            da_pct = stmt.depreciation_amortization.value / stmt.revenue.value
            if da_pct > 0.50:
                report.add(category="magnitude", severity="warning", location=loc,
                           check="da_pct_too_high",
                           message=f"D&A is {da_pct:.1%} of revenue (> 50%)",
                           actual=da_pct)

    # --- Cross-year: Revenue should not swing > 80% YoY ---
    for i in range(1, len(stmts)):
        prev_rev = stmts[i - 1].revenue.value
        curr_rev = stmts[i].revenue.value
        if prev_rev > 0:
            yoy = (curr_rev / prev_rev) - 1.0
            loc = f"historical.FY{stmts[i].fiscal_year}"
            if abs(yoy) > 0.80:
                report.add(category="magnitude", severity="warning", location=loc,
                           check="revenue_yoy_swing",
                           message=f"Revenue YoY change of {yoy:+.1%} is extreme",
                           actual=yoy)


# ═══════════════════════════════════════════════════════════════
# 2. FORECAST CHECKS
# ═══════════════════════════════════════════════════════════════

def validate_forecast_model(forecast: List[ForecastYear], report: ModelValidationReport):
    """Validate forecast outputs for algebraic and financial consistency."""
    for fy in forecast:
        loc = f"forecast.FY{fy.year}E"

        # --- Calculation identity: NOPAT = EBIT * (1 - tax_rate) ---
        expected_nopat = fy.ebit * (1.0 - fy.tax_rate)
        if not _close(fy.nopat, expected_nopat):
            report.add(category="calculation", severity="error", location=loc,
                       check="nopat_identity",
                       message="NOPAT != EBIT * (1 - tax_rate)",
                       expected=expected_nopat, actual=fy.nopat)

        # --- Calculation identity: UFCF = NOPAT + D&A - CapEx - dNWC ---
        expected_ufcf = fy.nopat + fy.da - fy.capex - fy.delta_nwc
        if not _close(fy.ufcf, expected_ufcf):
            report.add(category="calculation", severity="error", location=loc,
                       check="ufcf_identity",
                       message="UFCF != NOPAT + D&A - CapEx - dNWC",
                       expected=expected_ufcf, actual=fy.ufcf)

        # --- Calculation identity: EBITDA = EBIT + D&A ---
        expected_ebitda = fy.ebit + fy.da
        if not _close(fy.ebitda, expected_ebitda):
            report.add(category="calculation", severity="error", location=loc,
                       check="ebitda_identity",
                       message="EBITDA != EBIT + D&A",
                       expected=expected_ebitda, actual=fy.ebitda)

        # --- Calculation identity: EBIT = Revenue * EBIT Margin ---
        expected_ebit = fy.revenue * fy.ebit_margin
        if not _close(fy.ebit, expected_ebit):
            report.add(category="calculation", severity="error", location=loc,
                       check="ebit_margin_identity",
                       message="EBIT != Revenue * EBIT Margin",
                       expected=expected_ebit, actual=fy.ebit)

        # --- Sign: Revenue must be positive ---
        if fy.revenue <= 0:
            report.add(category="sign", severity="error", location=loc,
                       check="forecast_revenue_positive",
                       message=f"Forecast revenue is non-positive: ${fy.revenue:,.0f}",
                       actual=fy.revenue)

        # --- Sign: D&A and CapEx should be non-negative ---
        if fy.da < 0:
            report.add(category="sign", severity="error", location=loc,
                       check="forecast_da_positive",
                       message=f"Forecast D&A is negative: ${fy.da:,.0f}",
                       actual=fy.da)
        if fy.capex < 0:
            report.add(category="sign", severity="error", location=loc,
                       check="forecast_capex_positive",
                       message=f"Forecast CapEx is negative: ${fy.capex:,.0f}",
                       actual=fy.capex)

        # --- Magnitude: Tax rate in [0, 50%] ---
        if not (0.0 <= fy.tax_rate <= 0.50):
            report.add(category="magnitude", severity="warning", location=loc,
                       check="forecast_tax_rate_range",
                       message=f"Tax rate {fy.tax_rate:.1%} outside [0%, 50%]",
                       actual=fy.tax_rate)

        # --- Magnitude: EBIT margin in [-50%, 80%] ---
        if not (-0.50 <= fy.ebit_margin <= 0.80):
            report.add(category="magnitude", severity="warning", location=loc,
                       check="forecast_ebit_margin_range",
                       message=f"EBIT margin {fy.ebit_margin:.1%} outside [-50%, 80%]",
                       actual=fy.ebit_margin)

        # --- Magnitude: Revenue growth in [-30%, 50%] ---
        if not (-0.30 <= fy.revenue_growth <= 0.50):
            report.add(category="magnitude", severity="warning", location=loc,
                       check="forecast_growth_range",
                       message=f"Revenue growth {fy.revenue_growth:.1%} outside [-30%, 50%]",
                       actual=fy.revenue_growth)

    # --- Monotonicity: With constant growth > 0, revenue should be increasing ---
    if len(forecast) >= 2:
        growths = [fy.revenue_growth for fy in forecast]
        if all(g > 0 for g in growths):
            revs = [fy.revenue for fy in forecast]
            for i in range(1, len(revs)):
                if revs[i] <= revs[i - 1]:
                    report.add(category="sign", severity="error",
                               location=f"forecast.FY{forecast[i].year}E",
                               check="revenue_monotonic",
                               message="Revenue decreased despite positive growth rate",
                               expected=revs[i - 1], actual=revs[i])


# ═══════════════════════════════════════════════════════════════
# 3. DCF RESULT CHECKS
# ═══════════════════════════════════════════════════════════════

def validate_dcf_result(dcf: DCFResult, forecast: List[ForecastYear], report: ModelValidationReport):
    """Validate the DCF output for algebraic and financial consistency."""
    loc = "dcf"

    # --- Calculation identity: EV = PV(FCFs) + PV(TV) ---
    expected_ev = dcf.pv_fcfs + dcf.pv_terminal_value
    if not _close(dcf.enterprise_value, expected_ev):
        report.add(category="calculation", severity="error", location=loc,
                   check="ev_identity",
                   message="EV != PV(FCFs) + PV(Terminal Value)",
                   expected=expected_ev, actual=dcf.enterprise_value)

    # --- Calculation identity: Net Debt = Total Debt - Cash ---
    expected_nd = dcf.total_debt - dcf.cash_and_equivalents
    if not _close(dcf.net_debt, expected_nd):
        report.add(category="calculation", severity="error", location=loc,
                   check="net_debt_identity",
                   message="Net Debt != Total Debt - Cash",
                   expected=expected_nd, actual=dcf.net_debt)

    # --- Calculation identity: Equity Value = EV - Net Debt ---
    expected_eq = dcf.enterprise_value - dcf.net_debt
    if not _close(dcf.equity_value, expected_eq):
        report.add(category="calculation", severity="error", location=loc,
                   check="equity_value_identity",
                   message="Equity Value != EV - Net Debt",
                   expected=expected_eq, actual=dcf.equity_value)

    # --- Calculation identity: Fair Value = Equity Value / Shares ---
    if dcf.diluted_shares > 0:
        expected_fv = dcf.equity_value / dcf.diluted_shares
        if not _close(dcf.fair_value_per_share, expected_fv):
            report.add(category="calculation", severity="error", location=loc,
                       check="fair_value_identity",
                       message="Fair Value != Equity Value / Diluted Shares",
                       expected=expected_fv, actual=dcf.fair_value_per_share)

    # --- Calculation identity: Upside = (FV / Price - 1) * 100 ---
    if dcf.current_price and dcf.current_price > 0 and dcf.upside_pct is not None:
        expected_up = (dcf.fair_value_per_share / dcf.current_price - 1.0) * 100.0
        if not _close(dcf.upside_pct, expected_up, rel=1e-4):
            report.add(category="calculation", severity="error", location=loc,
                       check="upside_identity",
                       message="Upside % != (FV/Price - 1)*100",
                       expected=expected_up, actual=dcf.upside_pct)

    # --- Calculation identity: PV(FCFs) = sum of individual PVs ---
    if dcf.pv_each_fcf:
        expected_pv_sum = sum(dcf.pv_each_fcf)
        if not _close(dcf.pv_fcfs, expected_pv_sum):
            report.add(category="calculation", severity="error", location=loc,
                       check="pv_fcf_sum_identity",
                       message="PV(FCFs) != sum of individual PV(UFCF_i)",
                       expected=expected_pv_sum, actual=dcf.pv_fcfs)

    # --- Calculation identity: Each PV(UFCF_i) = UFCF_i * DF_i ---
    if dcf.pv_each_fcf and dcf.discount_factors:
        for i, fy in enumerate(forecast):
            expected_pv = fy.ufcf * dcf.discount_factors[i]
            if not _close(dcf.pv_each_fcf[i], expected_pv):
                report.add(category="calculation", severity="error",
                           location=f"dcf.year_{i+1}",
                           check="pv_fcf_individual_identity",
                           message=f"PV(UFCF_{i+1}) != UFCF * DF",
                           expected=expected_pv, actual=dcf.pv_each_fcf[i])

    # --- Calculation identity: Discount factors = 1/(1+WACC)^t ---
    if dcf.discount_factors:
        for i, df_val in enumerate(dcf.discount_factors):
            expected_df = 1.0 / (1.0 + dcf.wacc) ** (i + 1)
            if not _close(df_val, expected_df, rel=1e-10):
                report.add(category="calculation", severity="error",
                           location=f"dcf.df_{i+1}",
                           check="discount_factor_identity",
                           message=f"DF_{i+1} != 1/(1+WACC)^{i+1}",
                           expected=expected_df, actual=df_val)

    # --- Sign: EV should be positive ---
    if dcf.enterprise_value <= 0:
        report.add(category="sign", severity="error", location=loc,
                   check="ev_positive",
                   message=f"Enterprise Value is non-positive: ${dcf.enterprise_value:,.0f}",
                   actual=dcf.enterprise_value)

    # --- Sign: Diluted shares must be positive ---
    if dcf.diluted_shares <= 0:
        report.add(category="sign", severity="error", location=loc,
                   check="shares_positive",
                   message="Diluted shares is non-positive",
                   actual=dcf.diluted_shares)

    # --- Magnitude: TV should not exceed 95% of EV ---
    if dcf.tv_pct_of_ev is not None and dcf.tv_pct_of_ev > 95.0:
        report.add(category="magnitude", severity="warning", location=loc,
                   check="tv_pct_too_high",
                   message=f"Terminal value is {dcf.tv_pct_of_ev:.1f}% of EV (> 95%); forecast may be too short or WACC too close to g",
                   actual=dcf.tv_pct_of_ev)

    # --- Magnitude: Fair value per share should be > $0 and < $100,000 ---
    if dcf.fair_value_per_share < 0:
        report.add(category="sign", severity="error", location=loc,
                   check="fair_value_positive",
                   message=f"Fair value per share is negative: ${dcf.fair_value_per_share:.2f}",
                   actual=dcf.fair_value_per_share)
    elif dcf.fair_value_per_share > 100_000:
        report.add(category="magnitude", severity="warning", location=loc,
                   check="fair_value_too_high",
                   message=f"Fair value ${dcf.fair_value_per_share:,.0f} seems unreasonably high",
                   actual=dcf.fair_value_per_share)

    # --- Magnitude: WACC must be > terminal growth ---
    if dcf.wacc <= dcf.terminal_growth_rate:
        report.add(category="calculation", severity="error", location=loc,
                   check="wacc_gt_growth",
                   message=f"WACC ({dcf.wacc:.2%}) <= terminal growth ({dcf.terminal_growth_rate:.2%})",
                   expected=dcf.wacc, actual=dcf.terminal_growth_rate)

    # --- Coherence: Total Debt and Cash should be non-negative ---
    if dcf.total_debt < 0:
        report.add(category="sign", severity="warning", location=loc,
                   check="debt_non_negative",
                   message=f"Total debt is negative: ${dcf.total_debt:,.0f}",
                   actual=dcf.total_debt)
    if dcf.cash_and_equivalents < 0:
        report.add(category="sign", severity="warning", location=loc,
                   check="cash_non_negative",
                   message=f"Cash is negative: ${dcf.cash_and_equivalents:,.0f}",
                   actual=dcf.cash_and_equivalents)


# ═══════════════════════════════════════════════════════════════
# 4. HISTORICAL → FORECAST CONSISTENCY
# ═══════════════════════════════════════════════════════════════

def validate_historical_forecast_consistency(
    stmts: List[FinancialStatement],
    forecast: List[ForecastYear],
    hist_metrics: Dict[str, float],
    report: ModelValidationReport,
):
    """Check that forecast assumptions are consistent with historical data."""
    loc = "consistency"

    if not stmts or not forecast:
        return

    latest = stmts[-1]
    first_fc = forecast[0]

    # --- Revenue continuity: first forecast year should follow from last historical ---
    expected_first_rev = latest.revenue.value * (1 + first_fc.revenue_growth)
    if not _close(first_fc.revenue, expected_first_rev, rel=0.01):
        report.add(category="consistency", severity="warning", location=loc,
                   check="revenue_continuity",
                   message="First forecast revenue doesn't follow from last historical + growth",
                   expected=expected_first_rev, actual=first_fc.revenue)

    # --- Margin plausibility: forecast margin shouldn't deviate > 20pp from history ---
    hist_margin = hist_metrics.get("ebit_margin_avg")
    fc_margin = first_fc.ebit_margin
    if hist_margin is not None:
        diff = abs(fc_margin - hist_margin)
        if diff > 0.20:
            report.add(category="consistency", severity="warning", location=loc,
                       check="margin_deviation",
                       message=f"Forecast EBIT margin ({fc_margin:.1%}) deviates > 20pp from historical avg ({hist_margin:.1%})",
                       expected=hist_margin, actual=fc_margin)

    # --- Tax rate plausibility ---
    hist_tax = hist_metrics.get("tax_rate_avg")
    fc_tax = first_fc.tax_rate
    if hist_tax is not None:
        diff = abs(fc_tax - hist_tax)
        if diff > 0.15:
            report.add(category="consistency", severity="warning", location=loc,
                       check="tax_rate_deviation",
                       message=f"Forecast tax rate ({fc_tax:.1%}) deviates > 15pp from historical avg ({hist_tax:.1%})",
                       expected=hist_tax, actual=fc_tax)


# ═══════════════════════════════════════════════════════════════
# 5. PUBLIC ENTRY POINT
# ═══════════════════════════════════════════════════════════════

def run_model_validation(
    ticker: str,
    historical: List[FinancialStatement],
    forecast: List[ForecastYear],
    dcf: DCFResult,
    hist_metrics: Dict[str, float],
) -> ModelValidationReport:
    """
    Run the full suite of model-validation checks.

    Returns a ModelValidationReport with all findings.
    """
    report = ModelValidationReport(ticker=ticker)

    validate_historical(historical, report)
    validate_forecast_model(forecast, report)
    validate_dcf_result(dcf, forecast, report)
    validate_historical_forecast_consistency(historical, forecast, hist_metrics, report)

    return report
