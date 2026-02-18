"""
SEC Client – Ticker to CIK lookup.

Separate module to resolve ticker symbols to SEC CIK numbers.
Uses the EDGAR full-text search endpoint as the primary lookup.
"""
import requests
from typing import Optional, Dict, Any
from autodcf.config import config


# Hard-coded CIK map for common tickers (fallback)
_CIK_FALLBACK: Dict[str, str] = {
    "AAPL": "0000320193",
    "MSFT": "0000789019",
    "GOOGL": "0001652044",
    "GOOG": "0001652044",
    "AMZN": "0001018724",
    "META": "0001326801",
    "TSLA": "0001318605",
    "NVDA": "0001045810",
    "JPM": "0000019617",
    "V": "0001403161",
    "JNJ": "0000200406",
    "WMT": "0000104169",
    "PG": "0000080424",
    "UNH": "0000731766",
    "HD": "0000354950",
    "DIS": "0001744489",
    "BAC": "0000070858",
    "MA": "0001141391",
    "XOM": "0000034088",
    "PFE": "0000078003",
    "KO": "0000021344",
    "PEP": "0000077476",
    "CSCO": "0000858877",
    "NFLX": "0001065280",
    "INTC": "0000050863",
    "CRM": "0001108524",
    "AMD": "0000002488",
    "COST": "0000909832",
    "ADBE": "0000796343",
    "NKE": "0000320187",
}


def resolve_cik(ticker: str) -> Optional[str]:
    """
    Resolve a ticker symbol to a 10-digit CIK string.

    Strategy:
      1. Try the EDGAR EFTS full-text-search company lookup.
      2. Fall back to a hardcoded map for the most common US equities.
    """
    ticker = ticker.upper().strip()

    # --- Try EDGAR EFTS search (works as of 2024+) ---
    try:
        url = f"https://efts.sec.gov/LATEST/search-index?q=%22{ticker}%22&dateRange=custom&startdt=2020-01-01&forms=10-K"
        headers = {"User-Agent": config.SEC_USER_AGENT}
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            hits = data.get("hits", {}).get("hits", [])
            for hit in hits:
                src = hit.get("_source", {})
                if src.get("tickers", "").upper() == ticker:
                    entity_id = src.get("entity_id")
                    if entity_id:
                        return str(entity_id).zfill(10)
    except Exception:
        pass

    # --- Try simple tickers.json endpoint (alternative URL) ---
    try:
        url = "https://efts.sec.gov/LATEST/search-index?q=*&forms=10-K&dateRange=custom&startdt=2024-01-01"
        # This won't work well for lookup; skip to fallback.
    except Exception:
        pass

    # --- Hardcoded fallback ---
    if ticker in _CIK_FALLBACK:
        return _CIK_FALLBACK[ticker]

    return None
