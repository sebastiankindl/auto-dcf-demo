"""
Unit tests for AutoDCF valuation engine.

Tests cover:
  - UFCF calculation
  - Discounting / discount factors
  - Terminal value formulas (perpetuity growth + exit multiple)
  - EV to Equity bridge
  - Sensitivity grid
  - Validation guardrails
"""
import pytest
import math
from autodcf.core.valuation import (
    discount_factor,
    terminal_value_perpetuity,
    terminal_value_exit_multiple,
    compute_dcf,
    sensitivity_table,
)
from autodcf.core.forecast import (
    ForecastAssumptions,
    ForecastYear,
    build_forecast,
    compute_historical_metrics,
    _compute_cagr,
)
from autodcf.core.validate import validate_dcf_inputs, validate_forecast
from autodcf.models import FinancialStatement, SourceFact
from datetime import date


# ── Fixtures ─────────────────────────────────────────────────

def make_source(value: float, concept: str = "TestConcept") -> SourceFact:
    return SourceFact(value=value, source="test-accn", concept=concept)


def make_forecast_year(
    year: int = 2026,
    revenue: float = 100_000,
    ebit: float = 25_000,
    tax_rate: float = 0.21,
    da: float = 5_000,
    capex: float = 6_000,
    delta_nwc: float = 2_000,
) -> ForecastYear:
    nopat = ebit * (1 - tax_rate)
    ufcf = nopat + da - capex - delta_nwc
    return ForecastYear(
        year=year,
        revenue=revenue,
        revenue_growth=0.10,
        ebit=ebit,
        ebit_margin=ebit / revenue,
        tax_rate=tax_rate,
        nopat=nopat,
        da=da,
        capex=capex,
        delta_nwc=delta_nwc,
        ufcf=ufcf,
        ebitda=ebit + da,
    )


def make_simple_forecast(n: int = 5) -> list:
    """Create a simple 5-year forecast for testing."""
    years = []
    for i in range(n):
        years.append(make_forecast_year(year=2026 + i))
    return years


# ── Discount Factor Tests ────────────────────────────────────

class TestDiscountFactor:
    def test_year_zero(self):
        assert discount_factor(0.10, 0) == 1.0

    def test_year_one(self):
        assert abs(discount_factor(0.10, 1) - 1 / 1.10) < 1e-10

    def test_year_five(self):
        expected = 1.0 / (1.10 ** 5)
        assert abs(discount_factor(0.10, 5) - expected) < 1e-10

    def test_higher_wacc_lower_factor(self):
        assert discount_factor(0.15, 3) < discount_factor(0.10, 3)


# ── Terminal Value Tests ─────────────────────────────────────

class TestTerminalValue:
    def test_perpetuity_growth_basic(self):
        # TV = 100 * (1 + 0.02) / (0.10 - 0.02) = 102 / 0.08 = 1275
        tv = terminal_value_perpetuity(100, 0.02, 0.10)
        assert abs(tv - 1275.0) < 0.01

    def test_perpetuity_growth_zero_growth(self):
        # TV = 100 * 1.0 / 0.10 = 1000
        tv = terminal_value_perpetuity(100, 0.0, 0.10)
        assert abs(tv - 1000.0) < 0.01

    def test_perpetuity_growth_wacc_equals_g_raises(self):
        with pytest.raises(ValueError, match="WACC"):
            terminal_value_perpetuity(100, 0.10, 0.10)

    def test_perpetuity_growth_wacc_less_than_g_raises(self):
        with pytest.raises(ValueError, match="WACC"):
            terminal_value_perpetuity(100, 0.12, 0.10)

    def test_exit_multiple_basic(self):
        # TV = 30000 * 12 = 360000
        tv = terminal_value_exit_multiple(30_000, 12.0)
        assert abs(tv - 360_000) < 0.01

    def test_exit_multiple_negative_raises(self):
        with pytest.raises(ValueError, match="positive"):
            terminal_value_exit_multiple(30000, -5.0)


# ── DCF Computation Tests ───────────────────────────────────

class TestComputeDCF:
    def test_basic_perpetuity_growth(self):
        forecast = make_simple_forecast(5)
        result = compute_dcf(
            forecast=forecast,
            wacc=0.10,
            terminal_growth_rate=0.02,
            terminal_method="perpetuity_growth",
            total_debt=50_000,
            cash_and_equivalents=20_000,
            diluted_shares=1_000,
            current_price=100.0,
        )
        # Check EV > 0
        assert result.enterprise_value > 0
        # Check equity bridge math
        assert abs(result.net_debt - 30_000) < 0.01
        assert abs(result.equity_value - (result.enterprise_value - 30_000)) < 0.01
        # Check fair value
        assert abs(result.fair_value_per_share - result.equity_value / 1_000) < 0.01
        # Check TV as % of EV is between 0 and 100
        assert 0 < result.tv_pct_of_ev < 100

    def test_exit_multiple(self):
        forecast = make_simple_forecast(5)
        result = compute_dcf(
            forecast=forecast,
            wacc=0.10,
            terminal_method="exit_multiple",
            exit_multiple=10.0,
            diluted_shares=1_000,
        )
        assert result.enterprise_value > 0
        assert result.terminal_method == "exit_multiple"

    def test_upside_positive(self):
        forecast = make_simple_forecast(1)
        result = compute_dcf(
            forecast=forecast,
            wacc=0.05,
            terminal_growth_rate=0.02,
            diluted_shares=1,
            current_price=1.0,
        )
        # With very low WACC, fair value should be high -> upside positive
        assert result.upside_pct > 0

    def test_pv_fcfs_sum(self):
        forecast = make_simple_forecast(3)
        result = compute_dcf(
            forecast=forecast,
            wacc=0.10,
            terminal_growth_rate=0.02,
            diluted_shares=1,
        )
        # PV of FCFs should equal sum of individual PVs
        assert abs(result.pv_fcfs - sum(result.pv_each_fcf)) < 0.01

    def test_ev_equals_pv_fcf_plus_pv_tv(self):
        forecast = make_simple_forecast(5)
        result = compute_dcf(
            forecast=forecast,
            wacc=0.10,
            terminal_growth_rate=0.02,
            diluted_shares=1,
        )
        assert abs(result.enterprise_value - (result.pv_fcfs + result.pv_terminal_value)) < 0.01


# ── Equity Bridge Tests ─────────────────────────────────────

class TestEquityBridge:
    def test_net_debt_calculation(self):
        forecast = make_simple_forecast(1)
        result = compute_dcf(
            forecast=forecast,
            wacc=0.10,
            terminal_growth_rate=0.02,
            total_debt=100_000,
            cash_and_equivalents=30_000,
            diluted_shares=1_000,
        )
        assert abs(result.net_debt - 70_000) < 0.01

    def test_equity_value_with_zero_debt(self):
        forecast = make_simple_forecast(1)
        result = compute_dcf(
            forecast=forecast,
            wacc=0.10,
            terminal_growth_rate=0.02,
            total_debt=0,
            cash_and_equivalents=50_000,
            diluted_shares=1,
        )
        # Equity should be EV + cash (negative net debt)
        assert result.equity_value > result.enterprise_value


# ── Sensitivity Table Tests ──────────────────────────────────

class TestSensitivity:
    def test_table_shape(self):
        forecast = make_simple_forecast(3)
        waccs = [0.08, 0.10, 0.12]
        growths = [0.01, 0.02, 0.03]
        table = sensitivity_table(
            forecast=forecast,
            wacc_range=waccs,
            growth_range=growths,
            diluted_shares=1,
        )
        assert len(table) == 3
        assert all(len(row) == 3 for row in table)

    def test_higher_wacc_lower_value(self):
        forecast = make_simple_forecast(3)
        waccs = [0.08, 0.12]
        growths = [0.02]
        table = sensitivity_table(
            forecast=forecast,
            wacc_range=waccs,
            growth_range=growths,
            diluted_shares=1,
        )
        # Higher WACC -> lower fair value
        assert table[0][0] > table[1][0]

    def test_wacc_equals_growth_is_nan(self):
        forecast = make_simple_forecast(3)
        table = sensitivity_table(
            forecast=forecast,
            wacc_range=[0.02],
            growth_range=[0.02],
            diluted_shares=1,
        )
        assert math.isnan(table[0][0])


# ── Forecast Tests ───────────────────────────────────────────

class TestForecast:
    def test_cagr_positive(self):
        assert abs(_compute_cagr(100, 200, 5) - (2 ** 0.2 - 1)) < 1e-6

    def test_cagr_negative_start(self):
        assert _compute_cagr(-100, 200, 5) == 0.0

    def test_ufcf_formula(self):
        """Verify UFCF = NOPAT + D&A - CapEx - dNWC"""
        fy = make_forecast_year(
            ebit=25000, tax_rate=0.20, da=5000, capex=6000, delta_nwc=2000
        )
        expected_nopat = 25000 * 0.80  # 20000
        expected_ufcf = 20000 + 5000 - 6000 - 2000  # 17000
        assert abs(fy.nopat - expected_nopat) < 0.01
        assert abs(fy.ufcf - expected_ufcf) < 0.01


# ── Validation Tests ─────────────────────────────────────────

class TestValidation:
    def test_valid_inputs(self):
        result = validate_dcf_inputs(
            wacc=0.10, terminal_growth_rate=0.025,
            tax_rate=0.21, diluted_shares=1e9,
        )
        assert result.is_valid

    def test_wacc_less_than_growth_is_error(self):
        result = validate_dcf_inputs(
            wacc=0.02, terminal_growth_rate=0.03,
            tax_rate=0.21, diluted_shares=1e9,
        )
        assert not result.is_valid
        assert any("WACC" in i.message for i in result.errors)

    def test_negative_shares_is_error(self):
        result = validate_dcf_inputs(
            wacc=0.10, terminal_growth_rate=0.025,
            tax_rate=0.21, diluted_shares=-100,
        )
        assert not result.is_valid

    def test_high_wacc_warning(self):
        result = validate_dcf_inputs(
            wacc=0.30, terminal_growth_rate=0.025,
            tax_rate=0.21, diluted_shares=1e9,
        )
        assert any(i.level == "warning" and "high" in i.message.lower() for i in result.issues)

    def test_negative_tax_rate_error(self):
        result = validate_dcf_inputs(
            wacc=0.10, terminal_growth_rate=0.025,
            tax_rate=-0.05, diluted_shares=1e9,
        )
        assert not result.is_valid
