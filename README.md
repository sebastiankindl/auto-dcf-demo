# AutoDCF

**Production-quality, audit-ready Enterprise Valuation via Unlevered DCF.**

AutoDCF automatically computes Enterprise Value (EV) using a standard Discounted Cash Flow model powered by real financial data from SEC EDGAR. Every number is traceable to its source filing.

---

## Features

| Feature | Description |
|---------|-------------|
| **Automated Data** | Fetches 10-K financials from SEC EDGAR (XBRL) |
| **Full DCF Model** | 5-year forecast + terminal value (perpetuity growth or exit multiple) |
| **Equity Bridge** | EV -> Net Debt -> Equity Value -> Fair Value per Share |
| **Sensitivity Analysis** | WACC vs Terminal Growth heatmap |
| **Audit Trail** | Every number links to its SEC filing, XBRL tag, and date |
| **Excel Export** | Investment-banking-style multi-sheet workbook |
| **CLI & Web UI** | Command-line interface + Streamlit dashboard |
| **Validation** | Guardrails for WACC, growth, margins, shares |

---

## Quick Start

### Installation

```bash
cd autodcf
pip install -e .
```

### CLI Usage

```bash
# Basic valuation
python -m autodcf.cli run AAPL --wacc 0.09 --g 0.025

# With current price for upside calculation
python -m autodcf.cli run AAPL --wacc 0.10 --g 0.025 --price 230

# With custom assumptions
python -m autodcf.cli run MSFT --wacc 0.09 --revenue-growth 0.12 --ebit-margin 0.40

# Exit multiple method
python -m autodcf.cli run AAPL --method exit_multiple --exit-multiple 15
```

### Web Dashboard

```bash
streamlit run app/main.py
```

### Run Tests

```bash
pytest tests/ -v
```

---

## Architecture

```
autodcf/
  pyproject.toml            # Project configuration
  .env.example              # Environment variables template
  Makefile                  # Common commands
  autodcf/                  # Core package
    config.py               # Settings (SEC User-Agent, API keys)
    models.py               # Pydantic schemas (SourceFact, FinancialStatement, DCFInput/Output)
    pipeline.py             # End-to-end orchestrator
    data/
      sec_client.py         # SEC EDGAR API client (rate-limited, cached)
      ticker_resolver.py    # Ticker -> CIK resolution
    core/
      normalize.py          # XBRL -> standardized statements
      forecast.py           # Revenue/margin/UFCF projections
      valuation.py          # DCF engine (PV, TV, equity bridge, sensitivity)
      validate.py           # Input/output guardrails
    utils/
      excel_export.py       # IB-style Excel workbook generator
    cli/
      __init__.py           # CLI entry point
  app/
    main.py                 # Streamlit dashboard
  tests/
    test_valuation.py       # 28 unit tests
```

---

## Methodology

### Unlevered DCF Model

**Free Cash Flow:**
```
UFCF = EBIT x (1 - Tax Rate) + D&A - CapEx - Change in NWC
```

**Enterprise Value:**
```
EV = Sum[ UFCF_t / (1 + WACC)^t ] + TV / (1 + WACC)^n
```

**Terminal Value (Perpetuity Growth):**
```
TV = UFCF_n x (1 + g) / (WACC - g)
```

**Terminal Value (Exit Multiple):**
```
TV = EBITDA_n x Exit Multiple
```

**Equity Bridge:**
```
Equity Value = EV - Total Debt + Cash
Fair Value / Share = Equity Value / Diluted Shares
```

### Forecast Assumptions

All assumptions are derived from historical data with sensible bounds:

| Assumption | Derivation |
|-----------|------------|
| Revenue Growth | Historical CAGR (3-5 years), clamped to [-10%, +30%] |
| EBIT Margin | Historical average |
| Tax Rate | Effective tax rate average |
| D&A % Revenue | Historical average |
| CapEx % Revenue | Historical average |
| NWC % Revenue | Historical average |

All assumptions can be overridden by the user.

---

## Data Sources

### Primary: SEC EDGAR

- Endpoint: `https://data.sec.gov/api/xbrl/companyfacts/`
- Parses US-GAAP XBRL facts from 10-K filings
- Caches responses locally to minimize API calls
- User-Agent header required (configurable via `SEC_USER_AGENT` env var)

### Data Provenance

Every extracted value carries:
- **XBRL Concept** (e.g., `RevenueFromContractWithCustomerExcludingAssessedTax`)
- **Filing Accession Number** (e.g., `0000320193-25-000079`)
- **Date Filed**
- **Unit** (USD, shares)

---

## Example Output (AAPL)

```
Company: Apple Inc.
CIK: 0000320193

--- Historical Metrics ---
  revenue_cagr: 0.1017
  ebit_margin_avg: 0.2772
  tax_rate_avg: 0.1492

--- Forecast (5 years) ---
  FY2026: Rev=$422.3B | EBIT=$117.1B | UFCF=$98.9B
  FY2027: Rev=$465.2B | EBIT=$129.0B | UFCF=$114.1B
  FY2028: Rev=$512.5B | EBIT=$142.1B | UFCF=$125.7B
  FY2029: Rev=$564.7B | EBIT=$156.5B | UFCF=$138.5B
  FY2030: Rev=$622.1B | EBIT=$172.5B | UFCF=$152.6B

--- DCF Result (WACC=9%, g=2.5%) ---
  Enterprise Value:    $2,045.0B
  (-) Net Debt:        $66.7B
  Equity Value:        $1,978.3B
  Fair Value/Share:    $125.11
```

---

## Limitations

> **Important**: DCF valuation is inherently sensitive to assumptions.

- Terminal value typically represents 70-80% of enterprise value
- Small changes in WACC or growth rate produce large changes in fair value
- Historical metrics may not predict future performance
- SEC XBRL data may have inconsistencies across filers
- This tool provides a *financial model*, not investment advice
- Share count uses weighted average diluted shares (may differ from current outstanding)

---

## Configuration

Copy `.env.example` to `.env` and configure:

```bash
# Required: SEC EDGAR User-Agent
SEC_USER_AGENT="YourName your.email@example.com"

# Optional: Financial Modeling Prep API key
FMP_API_KEY=your_key_here
```

---

## License

MIT
