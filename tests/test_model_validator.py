"""
Unit tests for the deep model validator (model_validator.py).

These tests use synthetic data so they run fast with no network calls.
"""
import pytest
import math
from autodcf.core.model_validator import (
    run_model_validation,
    validate_historical,
    validate_forecast_model,
    validate_dcf_result,
    validate_historical_forecast_consistency,
    ModelValidationReport,
)
from autodcf.core.forecast import ForecastYear
from autodcf.core.valuation import DCFResult
from autodcf.models import FinancialStatement, SourceFact


# ── Helpers ──────────────────────────────────────────────────

def sf(val: float, concept: str = "TestTag") -> SourceFact:
    return SourceFact(value=val, source="0000000000-00-000000", concept=concept)


def _make_stmt(
    fy: int = 2024,
    revenue: float = 100e9,
    op_income: float = 25e9,
    net_income: float = 20e9,
    da: float = 5e9,
    capex: float = 6e9,
    pretax: float = 24e9,
    tax: float = 4e9,
    cur_assets: float = 50e9,
    cur_liab: float = 40e9,
) -> FinancialStatement:
    from datetime import date
    return FinancialStatement(
        fiscal_year=fy,
        fiscal_period="FY",
        period_curr=date(fy, 9, 30),
        revenue=sf(revenue, "Revenue"),
        operating_income=sf(op_income, "OperatingIncome"),
        net_income=sf(net_income, "NetIncome"),
        depreciation_amortization=sf(da, "DepreciationAmortization"),
        capex=sf(capex, "CapitalExpenditure"),
        pretax_income=sf(pretax, "PreTaxIncome"),
        income_tax=sf(tax, "IncomeTax"),
        current_assets=sf(cur_assets, "CurrentAssets"),
        current_liabilities=sf(cur_liab, "CurrentLiabilities"),
    )


def _make_fy(
    year: int = 2026,
    revenue: float = 100_000,
    growth: float = 0.10,
    ebit_margin: float = 0.25,
    tax_rate: float = 0.21,
    da_pct: float = 0.03,
    capex_pct: float = 0.04,
    dnwc: float = 2000,
) -> ForecastYear:
    ebit = revenue * ebit_margin
    nopat = ebit * (1 - tax_rate)
    da = revenue * da_pct
    capex = revenue * capex_pct
    ufcf = nopat + da - capex - dnwc
    return ForecastYear(
        year=year, revenue=revenue, revenue_growth=growth,
        ebit=ebit, ebit_margin=ebit_margin, tax_rate=tax_rate,
        nopat=nopat, da=da, capex=capex, delta_nwc=dnwc,
        ufcf=ufcf, ebitda=ebit + da,
    )


def _make_dcf(
    forecast: list,
    wacc: float = 0.10,
    g: float = 0.025,
    total_debt: float = 50000,
    cash: float = 20000,
    shares: float = 1000,
    price: float = 100.0,
) -> DCFResult:
    """Build a *correct* DCFResult from forecast so identity checks pass."""
    from autodcf.core.valuation import compute_dcf
    return compute_dcf(
        forecast=forecast, wacc=wacc, terminal_growth_rate=g,
        total_debt=total_debt, cash_and_equivalents=cash,
        diluted_shares=shares, current_price=price,
    )


# ═══════════════════════════════════════════════════════════════
# Test: Correct inputs produce zero errors
# ═══════════════════════════════════════════════════════════════

class TestCleanPass:
    def test_clean_model_no_errors(self):
        stmts = [_make_stmt(fy=2020 + i, revenue=(80 + i * 5) * 1e9) for i in range(5)]
        fc = [_make_fy(year=2026 + i, revenue=110_000 + i * 10_000) for i in range(5)]
        dcf = _make_dcf(fc)
        hist = {"revenue_cagr": 0.10, "ebit_margin_avg": 0.25, "tax_rate_avg": 0.21,
                "da_pct_rev_avg": 0.03, "capex_pct_rev_avg": 0.04, "nwc_pct_rev_avg": 0.02}

        report = run_model_validation("TEST", stmts, fc, dcf, hist)
        assert report.passed, f"Unexpected errors: {[f.message for f in report.errors]}"


# ═══════════════════════════════════════════════════════════════
# Test: Calculation identities detect deliberate errors
# ═══════════════════════════════════════════════════════════════

class TestCalculationIdentities:
    def test_broken_nopat(self):
        fy = _make_fy()
        fy.nopat = 999999.0  # break the identity
        report = ModelValidationReport(ticker="X")
        validate_forecast_model([fy], report)
        assert any(f.check == "nopat_identity" for f in report.errors)

    def test_broken_ufcf(self):
        fy = _make_fy()
        fy.ufcf = 0.0  # wrong
        report = ModelValidationReport(ticker="X")
        validate_forecast_model([fy], report)
        assert any(f.check == "ufcf_identity" for f in report.errors)

    def test_broken_ebitda(self):
        fy = _make_fy()
        fy.ebitda = 0.0  # wrong
        report = ModelValidationReport(ticker="X")
        validate_forecast_model([fy], report)
        assert any(f.check == "ebitda_identity" for f in report.errors)

    def test_broken_ev_identity(self):
        fc = [_make_fy()]
        dcf = _make_dcf(fc)
        dcf.enterprise_value += 1_000_000  # break it
        report = ModelValidationReport(ticker="X")
        validate_dcf_result(dcf, fc, report)
        assert any(f.check == "ev_identity" for f in report.errors)

    def test_broken_net_debt(self):
        fc = [_make_fy()]
        dcf = _make_dcf(fc)
        dcf.net_debt = 0.0  # wrong (should be debt - cash)
        report = ModelValidationReport(ticker="X")
        validate_dcf_result(dcf, fc, report)
        assert any(f.check == "net_debt_identity" for f in report.errors)

    def test_broken_equity_value(self):
        fc = [_make_fy()]
        dcf = _make_dcf(fc)
        dcf.equity_value = 0.0  # wrong
        report = ModelValidationReport(ticker="X")
        validate_dcf_result(dcf, fc, report)
        assert any(f.check == "equity_value_identity" for f in report.errors)

    def test_broken_fair_value(self):
        fc = [_make_fy()]
        dcf = _make_dcf(fc)
        dcf.fair_value_per_share = 0.0  # wrong
        report = ModelValidationReport(ticker="X")
        validate_dcf_result(dcf, fc, report)
        assert any(f.check == "fair_value_identity" for f in report.errors)

    def test_broken_pv_sum(self):
        fc = [_make_fy(year=2026 + i) for i in range(3)]
        dcf = _make_dcf(fc)
        dcf.pv_each_fcf[0] = 0.0  # mess up one PV
        report = ModelValidationReport(ticker="X")
        validate_dcf_result(dcf, fc, report)
        assert any(f.check in ("pv_fcf_sum_identity", "pv_fcf_individual_identity") for f in report.errors)


# ═══════════════════════════════════════════════════════════════
# Test: Sign checks
# ═══════════════════════════════════════════════════════════════

class TestSignChecks:
    def test_negative_revenue_historical(self):
        stmt = _make_stmt(revenue=-100)
        report = ModelValidationReport(ticker="X")
        validate_historical([stmt], report)
        assert any(f.check == "revenue_positive" for f in report.errors)

    def test_negative_forecast_revenue(self):
        fy = _make_fy(revenue=-1000)
        report = ModelValidationReport(ticker="X")
        validate_forecast_model([fy], report)
        assert any(f.check == "forecast_revenue_positive" for f in report.errors)

    def test_negative_ev(self):
        fc = [_make_fy()]
        dcf = _make_dcf(fc)
        dcf.enterprise_value = -100
        report = ModelValidationReport(ticker="X")
        validate_dcf_result(dcf, fc, report)
        assert any(f.check == "ev_positive" for f in report.errors)

    def test_negative_da_forecast(self):
        fy = _make_fy()
        fy.da = -500
        report = ModelValidationReport(ticker="X")
        validate_forecast_model([fy], report)
        assert any(f.check == "forecast_da_positive" for f in report.errors)


# ═══════════════════════════════════════════════════════════════
# Test: Magnitude checks
# ═══════════════════════════════════════════════════════════════

class TestMagnitudeChecks:
    def test_revenue_too_small(self):
        stmt = _make_stmt(revenue=500)  # $500 revenue for a public company
        report = ModelValidationReport(ticker="X")
        validate_historical([stmt], report)
        assert any(f.check == "revenue_too_small" for f in report.warnings)

    def test_tv_pct_too_high(self):
        fc = [_make_fy()]
        dcf = _make_dcf(fc)
        dcf.tv_pct_of_ev = 97.0
        report = ModelValidationReport(ticker="X")
        validate_dcf_result(dcf, fc, report)
        assert any(f.check == "tv_pct_too_high" for f in report.warnings)

    def test_extreme_revenue_yoy(self):
        stmts = [_make_stmt(fy=2023, revenue=100e9), _make_stmt(fy=2024, revenue=10e9)]
        report = ModelValidationReport(ticker="X")
        validate_historical(stmts, report)
        assert any(f.check == "revenue_yoy_swing" for f in report.warnings)

    def test_fair_value_too_high(self):
        fc = [_make_fy()]
        dcf = _make_dcf(fc)
        dcf.fair_value_per_share = 500_000
        report = ModelValidationReport(ticker="X")
        validate_dcf_result(dcf, fc, report)
        assert any(f.check == "fair_value_too_high" for f in report.warnings)


# ═══════════════════════════════════════════════════════════════
# Test: Consistency checks
# ═══════════════════════════════════════════════════════════════

class TestConsistency:
    def test_margin_deviation_warning(self):
        stmts = [_make_stmt(fy=2024)]
        fc = [_make_fy(ebit_margin=0.80)]  # 80% vs historical 25%
        hist = {"ebit_margin_avg": 0.25, "tax_rate_avg": 0.21}
        report = ModelValidationReport(ticker="X")
        validate_historical_forecast_consistency(stmts, fc, hist, report)
        assert any(f.check == "margin_deviation" for f in report.warnings)

    def test_tax_deviation_warning(self):
        stmts = [_make_stmt(fy=2024)]
        fc = [_make_fy(tax_rate=0.50)]  # 50% vs historical 21%
        hist = {"ebit_margin_avg": 0.25, "tax_rate_avg": 0.21}
        report = ModelValidationReport(ticker="X")
        validate_historical_forecast_consistency(stmts, fc, hist, report)
        assert any(f.check == "tax_rate_deviation" for f in report.warnings)
