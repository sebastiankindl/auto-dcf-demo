import requests
import time
import json
import os
from typing import Dict, Any, Optional
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from autodcf.config import config

class SECClient:
    """
    Client for fetching financial data from SEC EDGAR API.
    Ref: https://www.sec.gov/edgar/sec-api-documentation
    """
    
    BASE_URL = "https://data.sec.gov"
    
    def __init__(self):
        self.headers = {
            "User-Agent": config.SEC_USER_AGENT,
            "Accept-Encoding": "gzip, deflate",
            "Host": "data.sec.gov"
        }
        self._ensure_cache_dir()

    def _ensure_cache_dir(self):
        if not os.path.exists(config.CACHE_DIR):
            os.makedirs(config.CACHE_DIR)

    def _get_cache_path(self, ticker: str, endpoint: str) -> str:
        return os.path.join(config.CACHE_DIR, f"{ticker}_{endpoint}.json")

    def _load_from_cache(self, ticker: str, endpoint: str) -> Optional[Dict[str, Any]]:
        path = self._get_cache_path(ticker, endpoint)
        if os.path.exists(path):
            # Check if cache is fresh (e.g., < 24 hours)? 
            # For now, just load it to avoid hitting SEC too hard during dev.
            with open(path, "r") as f:
                return json.load(f)
        return None

    def _save_to_cache(self, ticker: str, endpoint: str, data: Dict[str, Any]):
        path = self._get_cache_path(ticker, endpoint)
        with open(path, "w") as f:
            json.dump(data, f)

    @retry(
        stop=stop_after_attempt(config.MAX_RETRIES),
        wait=wait_exponential(multiplier=config.BACKOFF_FACTOR, min=1, max=10),
        retry=retry_if_exception_type(requests.RequestException)
    )
    def _fetch_url(self, url: str) -> Dict[str, Any]:
        """
        Internal method to fetch URL with rate limiting and retries.
        SEC Limit: ~10 requests per second.
        """
        # Simple rate limiting: Sleep a bit to be safe
        time.sleep(0.15) 
        
        response = requests.get(url, headers=self.headers)
        response.raise_for_status()
        return response.json()

    def get_company_concept(self, cik: str, taxonomy: str, tag: str) -> Dict[str, Any]:
        """
        Returns all facts for a specific taxonomy and tag for a company (CIK).
        Endpoint: /api/xbrl/companyconcept/CIK##########/taxonomy/tag.json
        """
        # Pad CIK to 10 digits
        cik_padded = str(cik).zfill(10)
        url = f"{self.BASE_URL}/api/xbrl/companyconcept/CIK{cik_padded}/{taxonomy}/{tag}.json"
        return self._fetch_url(url)

    def get_company_facts(self, cik: str) -> Dict[str, Any]:
        """
        Returns all XBRL facts for a company.
        Endpoint: /api/xbrl/companyfacts/CIK##########.json
        """
        # Using Ticker as primary key for cache, but CIK for request
        # CIK must be known. We might need a Ticker->CIK mapper.
        pass # To be implemented if needed, but companyconcept might be too granular if we need everything.
        
        cik_padded = str(cik).zfill(10)
        url = f"{self.BASE_URL}/api/xbrl/companyfacts/CIK{cik_padded}.json"
        
        # Cache check (using cik as identifier for facts)
        cached = self._load_from_cache(cik_padded, "facts")
        if cached:
            return cached

        data = self._fetch_url(url)
        self._save_to_cache(cik_padded, "facts", data)
        return data

    def get_tickers_exchange(self) -> Dict[str, Any]:
        """
        Returns a mapping of Ticker -> CIK.
        SEC provides a bulk JSON file for this.
        """
        url = "https://www.sec.gov/files/company_tickers.json"
        # This one is on www.sec.gov, not data.sec.gov, but same User-Agent rules apply.
        
        cached = self._load_from_cache("ALL", "tickers")
        if cached:
            return cached
            
        response = requests.get(url, headers=self.headers)
        response.raise_for_status()
        data = response.json()
        
        self._save_to_cache("ALL", "tickers", data)
        return data

    def get_cik_from_ticker(self, ticker: str) -> Optional[str]:
        """
        Helper to find CIK for a given ticker.
        """
        ticker = ticker.upper()
        data = self.get_tickers_exchange()
        
        # Structure is {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}, ...}
        for _, company in data.items():
            if company["ticker"] == ticker:
                return str(company["cik_str"]).zfill(10)
        return None

