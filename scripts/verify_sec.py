import sys
import os

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from autodcf.data.sec_client import SECClient

def main():
    client = SECClient()
    
    print("Fetching AAPL CIK...")
    try:
        cik = client.get_cik_from_ticker("AAPL")
    except Exception as e:
        print(f"Ticker lookup failed: {e}")
        cik = None
        
    if not cik:
        print("Using hardcoded CIK for AAPL (320193)")
        cik = "0000320193"
    else:
        print(f"AAPL CIK: {cik}")

    print("Fetching Company Facts (this might take a moment)...")
    facts = client.get_company_facts(cik)
    
    if facts:
        print(f"Successfully fetched facts for {facts['entityName']}")
        keys = list(facts['facts'].keys())
        print(f"Taxonomies found: {keys}")
    else:
        print("Failed to fetch facts")

if __name__ == "__main__":
    main()
