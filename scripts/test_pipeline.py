"""End-to-end pipeline test."""
import sys
import os
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from autodcf.pipeline import run_valuation, export_to_excel

def main():
    print("=" * 60)
    print("AutoDCF End-to-End Pipeline Test (AAPL)")
    print("=" * 60)

    result = run_valuation(
        ticker="AAPL",
        wacc=0.10,
        terminal_growth_rate=0.025,
        terminal_method="perpetuity_growth",
        current_price=230.0,  # Approximate
    )

    print(f"\nCompany: {result.company_name} ({result.ticker})")
    print(f"CIK: {result.cik}")
    print(f"\n--- Historical Metrics ---")
    for k, v in result.historical_metrics.items():
        print(f"  {k}: {v:.4f}")

    print(f"\n--- Forecast ({len(result.forecast)} years) ---")
    for fy in result.forecast:
        print(f"  FY{fy.year}: Rev=${fy.revenue/1e9:.1f}B | EBIT=${fy.ebit/1e9:.1f}B | UFCF=${fy.ufcf/1e9:.1f}B")

    print(f"\n--- DCF Result ---")
    d = result.dcf
    print(f"  Enterprise Value:    ${d.enterprise_value/1e9:.1f}B")
    print(f"  (-) Net Debt:        ${d.net_debt/1e9:.1f}B")
    print(f"  Equity Value:        ${d.equity_value/1e9:.1f}B")
    print(f"  Diluted Shares:      {d.diluted_shares/1e9:.2f}B")
    print(f"  Fair Value/Share:    ${d.fair_value_per_share:.2f}")
    if d.current_price:
        print(f"  Current Price:       ${d.current_price:.2f}")
        print(f"  Upside/Downside:     {d.upside_pct:+.1f}%")
    if d.tv_pct_of_ev:
        print(f"  TV % of EV:          {d.tv_pct_of_ev:.1f}%")

    print(f"\n--- Validation ---")
    for issue in result.input_validation.issues:
        print(f"  [{issue.level.upper()}] {issue.field}: {issue.message}")
    for issue in result.forecast_validation.issues:
        print(f"  [{issue.level.upper()}] {issue.field}: {issue.message}")
    if not result.input_validation.issues and not result.forecast_validation.issues:
        print("  All validations passed.")

    # Export Excel
    excel_path = os.path.join(os.path.dirname(__file__), "..", "reports", f"{result.ticker}_valuation.xlsx")
    export_to_excel(result, excel_path)
    print(f"\nExcel exported to: {os.path.abspath(excel_path)}")

    print("\n[OK] Pipeline test complete!")

if __name__ == "__main__":
    main()
