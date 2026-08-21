"""Data ingestion — yfinance, FRED, EDGAR, BoJ. All sources behind a unified interface."""

from src.ingestion.market_data import fetch_market_data, fetch_macro_proxies
from src.ingestion.fred_client import fetch_fred_series
from src.ingestion.japan_macro import fetch_japan_macro

# Dual-lane ingestors: payload-routed structured + unstructured pipes
from src.ingestion.structured import StructuredIngestor, StructuredSnapshot
from src.ingestion.unstructured import UnstructuredCorpus, UnstructuredIngestor

__all__ = [
    "fetch_market_data",
    "fetch_macro_proxies",
    "fetch_fred_series",
    "fetch_japan_macro",
    "StructuredIngestor",
    "StructuredSnapshot",
    "UnstructuredIngestor",
    "UnstructuredCorpus",
]
