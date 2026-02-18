import sys
import os
import json
from datetime import date

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from autodcf.data.sec_client import SECClient
from autodcf.core.normalize import SECNormalizer

def main():
    client = SECClient()
    
    # We know AAPL CIK works from previous step
    cik = "0000320193" 
    
    print(f"Fetching facts for CIK {cik}...")
    facts = client.get_company_facts(cik)
    
    print("Normalizing data...")
    normalizer = SECNormalizer(facts)
    statements = normalizer.normalize_financials()
    
    print(f"Found {len(statements)} annual statements.")
    
    for stmt in statements:
        print(f"FY {stmt.fiscal_year}: Revenue=${stmt.revenue.value:,.0f} (Source: {stmt.revenue.source})")
        if stmt.net_income:
             print(f"    Net Income=${stmt.net_income.value:,.0f}")
        if stmt.operating_income:
             print(f"    EBIT=${stmt.operating_income.value:,.0f}")

if __name__ == "__main__":
    main()
