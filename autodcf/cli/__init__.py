"""
AutoDCF CLI Interface.

Usage:
    python -m autodcf.cli run AAPL --wacc 0.09 --g 0.025
"""
import argparse
import sys
import os

from autodcf.pipeline import run_valuation, export_to_excel
from autodcf.core.forecast import ForecastAssumptions


def main():
    parser = argparse.ArgumentParser(
        prog="autodcf",
        description="AutoDCF — Enterprise Valuation via Unlevered DCF",
    )
    subparsers = parser.add_subparsers(dest="command")

    # Run command
    run_parser = subparsers.add_parser("run", help="Run DCF valuation for a ticker")
    run_parser.add_argument("ticker", type=str, help="US stock ticker (e.g. AAPL)")
    run_parser.add_argument("--wacc", type=float, default=0.10, help="WACC (default: 0.10)")
    run_parser.add_argument("--g", type=float, default=0.025, help="Terminal growth rate (default: 0.025)")
    run_parser.add_argument("--method", type=str, default="perpetuity_growth",
                            choices=["perpetuity_growth", "exit_multiple"],
                            help="Terminal value method")
    run_parser.add_argument("--exit-multiple", type=float, default=12.0, help="Exit EV/EBITDA multiple")
    run_parser.add_argument("--price", type=float, default=None, help="Current stock price")
    run_parser.add_argument("--export", type=str, default=None, help="Excel export path")
    run_parser.add_argument("--revenue-growth", type=float, default=None, help="Override revenue growth rate")
    run_parser.add_argument("--ebit-margin", type=float, default=None, help="Override EBIT margin")
    run_parser.add_argument("--tax-rate", type=float, default=None, help="Override tax rate")

    args = parser.parse_args()

    if args.command != "run":
        parser.print_help()
        sys.exit(1)

    # Build assumptions
    assumptions = ForecastAssumptions()
    if args.revenue_growth is not None:
        assumptions.revenue_growth_rate = args.revenue_growth
    if args.ebit_margin is not None:
        assumptions.ebit_margin = args.ebit_margin
    if args.tax_rate is not None:
        assumptions.tax_rate = args.tax_rate

    print(f"{'='*60}")
    print(f"AutoDCF Valuation: {args.ticker.upper()}")
    print(f"{'='*60}")

    try:
        result = run_valuation(
            ticker=args.ticker,
            wacc=args.wacc,
            terminal_growth_rate=args.g,
            terminal_method=args.method,
            exit_multiple=args.exit_multiple,
            current_price=args.price,
            assumptions=assumptions,
        )
    except Exception as e:
        print(f"\n[ERROR] {e}")
        sys.exit(1)

    d = result.dcf

    print(f"\nCompany: {result.company_name}")
    print(f"CIK: {result.cik}")

    print(f"\n--- Historical Metrics ---")
    for k, v in result.historical_metrics.items():
        print(f"  {k}: {v:.4f}")

    print(f"\n--- Forecast ({len(result.forecast)} years) ---")
    print(f"  {'Year':<10} {'Revenue':>14} {'EBIT':>14} {'UFCF':>14}")
    print(f"  {'-'*52}")
    for fy in result.forecast:
        print(f"  FY{fy.year:<7} ${fy.revenue/1e9:>12.1f}B ${fy.ebit/1e9:>12.1f}B ${fy.ufcf/1e9:>12.1f}B")

    print(f"\n--- DCF Result ---")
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

    # Validation
    all_issues = result.input_validation.issues + result.forecast_validation.issues
    if all_issues:
        print(f"\n--- Validation ---")
        for issue in all_issues:
            print(f"  [{issue.level.upper()}] {issue.field}: {issue.message}")

    # Export
    if args.export:
        export_to_excel(result, args.export)
        print(f"\nExcel exported to: {os.path.abspath(args.export)}")
    else:
        default_path = os.path.join("reports", f"{result.ticker}_valuation.xlsx")
        export_to_excel(result, default_path)
        print(f"\nExcel exported to: {os.path.abspath(default_path)}")


if __name__ == "__main__":
    main()
