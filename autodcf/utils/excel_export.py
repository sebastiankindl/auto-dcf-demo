"""
Excel Export Module.

Generates investment-banking-style valuation workbooks with:
  - Inputs & Assumptions
  - Historical Financials
  - Forecast
  - DCF Calculation
  - Sensitivity Analysis
  - Summary
"""
import os
from typing import List, Optional
import xlsxwriter
from xlsxwriter.utility import xl_col_to_name

from autodcf.models import FinancialStatement
from autodcf.core.forecast import ForecastYear
from autodcf.core.valuation import DCFResult


def export_dcf_workbook(
    filepath: str,
    ticker: str,
    historical: List[FinancialStatement],
    forecast: List[ForecastYear],
    dcf: DCFResult,
    sensitivity_data: Optional[List[List[float]]] = None,
    wacc_range: Optional[List[float]] = None,
    growth_range: Optional[List[float]] = None,
):
    """
    Export complete DCF valuation to Excel workbook.
    """
    os.makedirs(os.path.dirname(filepath) or ".", exist_ok=True)
    wb = xlsxwriter.Workbook(filepath)

    # ── Formats ──────────────────────────────────────────────
    fmt_header = wb.add_format({
        "bold": True, "bg_color": "#1F4E79", "font_color": "#FFFFFF",
        "border": 1, "font_size": 11,
    })
    fmt_subheader = wb.add_format({
        "bold": True, "bg_color": "#D6E4F0", "border": 1,
    })
    fmt_number = wb.add_format({"num_format": "#,##0", "border": 1})
    fmt_pct = wb.add_format({"num_format": "0.0%", "border": 1})
    fmt_dollar = wb.add_format({"num_format": "$#,##0.00", "border": 1})
    fmt_millions = wb.add_format({"num_format": "#,##0", "border": 1})
    fmt_label = wb.add_format({"bold": True, "border": 1, "bg_color": "#F2F2F2"})
    fmt_title = wb.add_format({
        "bold": True, "font_size": 14, "font_color": "#1F4E79",
    })
    fmt_green = wb.add_format({
        "num_format": "0.0%", "border": 1,
        "font_color": "#006100", "bg_color": "#C6EFCE",
    })
    fmt_red = wb.add_format({
        "num_format": "0.0%", "border": 1,
        "font_color": "#9C0006", "bg_color": "#FFC7CE",
    })

    # ── Summary Sheet ────────────────────────────────────────
    ws = wb.add_worksheet("Summary")
    ws.set_column("A:A", 30)
    ws.set_column("B:B", 20)
    ws.write("A1", f"AutoDCF Valuation – {ticker}", fmt_title)
    
    row = 3
    items = [
        ("Enterprise Value", dcf.enterprise_value / 1e6, "M"),
        ("(-) Net Debt", dcf.net_debt / 1e6, "M"),
        ("Equity Value", dcf.equity_value / 1e6, "M"),
        ("Diluted Shares (M)", dcf.diluted_shares / 1e6, ""),
        ("Fair Value / Share", dcf.fair_value_per_share, "$"),
    ]
    if dcf.current_price:
        items.append(("Current Price", dcf.current_price, "$"))
        items.append(("Upside / Downside", dcf.upside_pct, "%"))

    for label, val, unit in items:
        ws.write(row, 0, label, fmt_label)
        if unit == "%":
            ws.write(row, 1, val / 100 if val else 0, fmt_green if val and val > 0 else fmt_red)
        elif unit == "$":
            ws.write(row, 1, val or 0, fmt_dollar)
        else:
            ws.write(row, 1, val or 0, fmt_millions)
        row += 1

    row += 2
    ws.write(row, 0, "Key Assumptions", fmt_subheader)
    ws.write(row, 1, "", fmt_subheader)
    row += 1
    ws.write(row, 0, "WACC", fmt_label)
    ws.write(row, 1, dcf.wacc, fmt_pct)
    row += 1
    ws.write(row, 0, "Terminal Growth Rate", fmt_label)
    ws.write(row, 1, dcf.terminal_growth_rate, fmt_pct)
    row += 1
    ws.write(row, 0, "Terminal Method", fmt_label)
    ws.write(row, 1, dcf.terminal_method, wb.add_format({"border": 1}))
    row += 1
    if dcf.tv_pct_of_ev:
        ws.write(row, 0, "TV as % of EV", fmt_label)
        ws.write(row, 1, dcf.tv_pct_of_ev / 100, fmt_pct)

    # ── Historical Sheet ─────────────────────────────────────
    ws = wb.add_worksheet("Historical")
    ws.set_column("A:A", 25)
    
    # Headers
    ws.write(0, 0, "Historical Financials ($M)", fmt_title)
    for i, stmt in enumerate(historical):
        ws.write(1, i + 1, f"FY{stmt.fiscal_year}", fmt_header)
        ws.set_column(i + 1, i + 1, 16)

    fields = [
        ("Revenue", lambda s: s.revenue.value / 1e6),
        ("COGS", lambda s: s.cogs.value / 1e6 if s.cogs else None),
        ("Gross Profit", lambda s: s.gross_profit.value / 1e6 if s.gross_profit else None),
        ("EBIT", lambda s: s.operating_income.value / 1e6),
        ("Net Income", lambda s: s.net_income.value / 1e6),
        ("D&A", lambda s: s.depreciation_amortization.value / 1e6 if s.depreciation_amortization else None),
        ("CapEx", lambda s: s.capex.value / 1e6 if s.capex else None),
        ("EBITDA", lambda s: s.ebitda / 1e6 if s.ebitda else None),
    ]
    for r, (label, fn) in enumerate(fields, start=2):
        ws.write(r, 0, label, fmt_label)
        for c, stmt in enumerate(historical):
            val = fn(stmt)
            if val is not None:
                ws.write(r, c + 1, val, fmt_millions)

    # Margins
    row = len(fields) + 3
    ws.write(row, 0, "Margins", fmt_subheader)
    for i in range(len(historical)):
        ws.write(row, i + 1, "", fmt_subheader)
    row += 1
    ws.write(row, 0, "EBIT Margin", fmt_label)
    for c, stmt in enumerate(historical):
        if stmt.revenue.value > 0:
            ws.write(row, c + 1, stmt.operating_income.value / stmt.revenue.value, fmt_pct)

    # ── Forecast Sheet ───────────────────────────────────────
    ws = wb.add_worksheet("Forecast")
    ws.set_column("A:A", 25)
    ws.write(0, 0, "Forecast ($M)", fmt_title)

    for i, fy in enumerate(forecast):
        ws.write(1, i + 1, f"FY{fy.year}E", fmt_header)
        ws.set_column(i + 1, i + 1, 16)

    forecast_fields = [
        ("Revenue", lambda f: f.revenue / 1e6),
        ("Revenue Growth", lambda f: f.revenue_growth),
        ("EBIT", lambda f: f.ebit / 1e6),
        ("EBIT Margin", lambda f: f.ebit_margin),
        ("Tax Rate", lambda f: f.tax_rate),
        ("NOPAT", lambda f: f.nopat / 1e6),
        ("(+) D&A", lambda f: f.da / 1e6),
        ("(-) CapEx", lambda f: f.capex / 1e6),
        ("(-) ΔNWC", lambda f: f.delta_nwc / 1e6),
        ("UFCF", lambda f: f.ufcf / 1e6),
        ("EBITDA", lambda f: f.ebitda / 1e6),
    ]
    for r, (label, fn) in enumerate(forecast_fields, start=2):
        ws.write(r, 0, label, fmt_label)
        for c, fy in enumerate(forecast):
            val = fn(fy)
            if label in ("Revenue Growth", "EBIT Margin", "Tax Rate"):
                ws.write(r, c + 1, val, fmt_pct)
            else:
                ws.write(r, c + 1, val, fmt_millions)

    # ── DCF Sheet ────────────────────────────────────────────
    ws = wb.add_worksheet("DCF")
    ws.set_column("A:A", 30)
    ws.set_column("B:B", 20)
    ws.write(0, 0, "DCF Calculation ($M)", fmt_title)

    row = 2
    dcf_items = [
        ("PV of Forecast FCFs", dcf.pv_fcfs / 1e6),
        ("PV of Terminal Value", dcf.pv_terminal_value / 1e6),
        ("Enterprise Value", dcf.enterprise_value / 1e6),
        ("", ""),
        ("(-) Total Debt", dcf.total_debt / 1e6),
        ("(+) Cash & Equivalents", dcf.cash_and_equivalents / 1e6),
        ("(-) Net Debt", dcf.net_debt / 1e6),
        ("Equity Value", dcf.equity_value / 1e6),
        ("", ""),
        ("Diluted Shares (M)", dcf.diluted_shares / 1e6),
        ("Fair Value / Share", dcf.fair_value_per_share),
    ]
    for label, val in dcf_items:
        if label == "":
            row += 1
            continue
        ws.write(row, 0, label, fmt_label)
        if label == "Fair Value / Share":
            ws.write(row, 1, val, fmt_dollar)
        else:
            ws.write(row, 1, val, fmt_millions)
        row += 1

    # PV of each FCF
    row += 2
    ws.write(row, 0, "Discount Factors & PV of FCFs", fmt_subheader)
    row += 1
    for i, fy in enumerate(forecast):
        ws.write(row, 0, f"Year {i+1} (FY{fy.year}E)", fmt_label)
        ws.write(row, 1, fy.ufcf / 1e6, fmt_millions)
        if dcf.discount_factors:
            ws.write(row, 2, dcf.discount_factors[i], wb.add_format({"num_format": "0.0000", "border": 1}))
        if dcf.pv_each_fcf:
            ws.write(row, 3, dcf.pv_each_fcf[i] / 1e6, fmt_millions)
        row += 1

    # ── Sensitivity Sheet ────────────────────────────────────
    if sensitivity_data and wacc_range and growth_range:
        ws = wb.add_worksheet("Sensitivity")
        ws.set_column("A:A", 18)
        ws.write(0, 0, "Sensitivity: Fair Value / Share ($)", fmt_title)
        ws.write(2, 0, "WACC \\ Growth", fmt_header)

        for j, g in enumerate(growth_range):
            ws.write(2, j + 1, f"{g:.1%}", fmt_header)
            ws.set_column(j + 1, j + 1, 14)

        for i, w in enumerate(wacc_range):
            ws.write(i + 3, 0, f"{w:.1%}", fmt_label)
            for j, val in enumerate(sensitivity_data[i]):
                if val != val:  # NaN check
                    ws.write(i + 3, j + 1, "N/A", wb.add_format({"border": 1, "bg_color": "#D9D9D9"}))
                else:
                    ws.write(i + 3, j + 1, val, fmt_dollar)

    wb.close()
    return filepath
