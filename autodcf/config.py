import os
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

class Config:
    # SEC EDGAR requires a User-Agent in the format: "Name email@domain.com"
    SEC_USER_AGENT: str = os.getenv("SEC_USER_AGENT", "AutoDCF_User contact@autodcf.com")
    
    # Financial Modeling Prep API Key (Optional Fallback)
    FMP_API_KEY: Optional[str] = os.getenv("FMP_API_KEY")
    
    # Cache Directory
    CACHE_DIR: str = os.getenv("AUTODCF_CACHE_DIR", os.path.join(os.getcwd(), "data", "cache"))
    
    # Retry settings
    MAX_RETRIES: int = 3
    BACKOFF_FACTOR: int = 1

config = Config()
