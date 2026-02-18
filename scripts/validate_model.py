"""
Multi-Ticker Model Validation Harness.

Runs the full AutoDCF pipeline across a list of tickers and applies
the deep model-validation suite.  Produces per-ticker and aggregate
reports so that calculation bugs, sign errors, unit mismatches, and
unrealistic outputs are surfaced automatically.

Usage:
    python scripts/validate_model.py                    # default 5 tickers
    python scripts/validate_model.py AAPL MSFT GOOG     # specific tickers
    python scripts/validate_model.py --all               # extended list
"""
from __future__ import annotations

import argparse
import sys
import os
import time
import traceback
from dataclasses import dataclass, field
from typing import List, Dict, Optional

# Add project root to sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from autodcf.pipeline import run_valuation, ValuationResult
from autodcf.core.model_validator import (
    run_model_validation,
    ModelValidationReport,
)


# ── Ticker lists ────────────────────────────────────────────

DEFAULT_TICKERS = ["AAPL", "MSFT", "GOOG", "AMZN", "META"]

EXTENDED_TICKERS = DEFAULT_TICKERS + [
    "TSLA", "NVDA", "JPM", "JNJ", "V",
    "PG", "UNH", "HD", "MA", "DIS",
    "NFLX", "INTC", "CSCO", "PFE", "KO",
]


# ── Per-ticker result ───────────────────────────────────────

@dataclass
class TickerResult:
    ticker: str
    status: str              # "pass" | "warn" | "fail" | "error"
    error_message: Optional[str] = None
    report: Optional[ModelValidationReport] = None
    elapsed_sec: float = 0.0


# ── Aggregate report ────────────────────────────────────────

@dataclass
class AggregateReport:
    results: List[TickerResult] = field(default_factory=list)
    total_elapsed_sec: float = 0.0

    @property
    def num_passed(self) -> int:
        return sum(1 for r in self.results if r.status == "pass")

    @property
    def num_warned(self) -> int:
        return sum(1 for r in self.results if r.status == "warn")

    @property
    def num_failed(self) -> int:
        return sum(1 for r in self.results if r.status in ("fail", "error"))

    def pretty(self) -> str:
        lines: List[str] = []
        lines.append("")
        lines.append("=" * 72)
        lines.append("  AUTODCF MODEL VALIDATION REPORT")
        lines.append("=" * 72)
        lines.append("")

        # Per-ticker summaries
        lines.append(f"  {'Ticker':<8} {'Status':<8} {'Errors':<8} {'Warnings':<10} {'Time':>8}")
        lines.append(f"  {'-'*8} {'-'*8} {'-'*8} {'-'*10} {'-'*8}")

        for r in self.results:
            if r.status == "error":
                lines.append(f"  {r.ticker:<8} {'ERROR':<8} {'--':<8} {'--':<10} {r.elapsed_sec:>7.1f}s")
            else:
                c = r.report.summary_counts() if r.report else {}
                lines.append(
                    f"  {r.ticker:<8} {r.status.upper():<8} "
                    f"{c.get('error', 0):<8} {c.get('warning', 0):<10} "
                    f"{r.elapsed_sec:>7.1f}s"
                )

        lines.append("")

        # Aggregate
        lines.append(f"  Total tickers:   {len(self.results)}")
        lines.append(f"  Passed (clean):  {self.num_passed}")
        lines.append(f"  Warnings only:   {self.num_warned}")
        lines.append(f"  Failed/Error:    {self.num_failed}")
        lines.append(f"  Total time:      {self.total_elapsed_sec:.1f}s")
        lines.append("")

        # Detailed findings for non-pass tickers
        has_findings = [r for r in self.results if r.report and r.report.findings]
        if has_findings:
            lines.append("-" * 72)
            lines.append("  DETAILED FINDINGS")
            lines.append("-" * 72)
            for r in has_findings:
                lines.append("")
                lines.append(r.report.pretty())

        # Pipeline errors
        errored = [r for r in self.results if r.status == "error"]
        if errored:
            lines.append("")
            lines.append("-" * 72)
            lines.append("  PIPELINE ERRORS")
            lines.append("-" * 72)
            for r in errored:
                lines.append(f"  {r.ticker}: {r.error_message}")

        lines.append("")
        lines.append("=" * 72)
        return "\n".join(lines)


# ── Runner ──────────────────────────────────────────────────

def validate_ticker(
    ticker: str,
    wacc: float = 0.10,
    terminal_growth_rate: float = 0.025,
) -> TickerResult:
    """Run the pipeline + model validation for a single ticker."""
    t0 = time.time()
    try:
        result: ValuationResult = run_valuation(
            ticker=ticker,
            wacc=wacc,
            terminal_growth_rate=terminal_growth_rate,
            generate_sensitivity=False,     # skip to save time
        )

        report = run_model_validation(
            ticker=ticker,
            historical=result.historical,
            forecast=result.forecast,
            dcf=result.dcf,
            hist_metrics=result.historical_metrics,
        )

        elapsed = time.time() - t0

        if report.errors:
            status = "fail"
        elif report.warnings:
            status = "warn"
        else:
            status = "pass"

        return TickerResult(
            ticker=ticker,
            status=status,
            report=report,
            elapsed_sec=elapsed,
        )

    except Exception as e:
        elapsed = time.time() - t0
        return TickerResult(
            ticker=ticker,
            status="error",
            error_message=f"{type(e).__name__}: {e}",
            elapsed_sec=elapsed,
        )


def run_validation_suite(
    tickers: List[str],
    wacc: float = 0.10,
    terminal_growth_rate: float = 0.025,
) -> AggregateReport:
    """Run validation across all tickers and produce an aggregate report."""
    agg = AggregateReport()
    t_start = time.time()

    for i, ticker in enumerate(tickers):
        print(f"  [{i+1}/{len(tickers)}] Validating {ticker}...", end=" ", flush=True)
        result = validate_ticker(ticker, wacc, terminal_growth_rate)
        print(f"{result.status.upper()} ({result.elapsed_sec:.1f}s)")
        agg.results.append(result)

    agg.total_elapsed_sec = time.time() - t_start
    return agg


# ── CLI ─────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="AutoDCF Model Validation Harness"
    )
    parser.add_argument(
        "tickers", nargs="*", default=None,
        help="Ticker symbols to validate (default: AAPL MSFT GOOG AMZN META)"
    )
    parser.add_argument(
        "--all", action="store_true", dest="use_extended",
        help="Use extended ticker list (20 tickers)"
    )
    parser.add_argument("--wacc", type=float, default=0.10, help="WACC")
    parser.add_argument("--g", type=float, default=0.025, help="Terminal growth")

    args = parser.parse_args()

    if args.tickers:
        tickers = [t.upper() for t in args.tickers]
    elif args.use_extended:
        tickers = EXTENDED_TICKERS
    else:
        tickers = DEFAULT_TICKERS

    print(f"\nAutoDCF Model Validation")
    print(f"Tickers: {', '.join(tickers)}")
    print(f"WACC: {args.wacc:.1%}  |  g: {args.g:.1%}\n")

    agg = run_validation_suite(tickers, wacc=args.wacc, terminal_growth_rate=args.g)
    print(agg.pretty())

    # Exit code: 0 if all pass/warn, 1 if any fail/error
    sys.exit(0 if agg.num_failed == 0 else 1)


if __name__ == "__main__":
    main()
