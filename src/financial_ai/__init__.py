"""Financial AI layer — case/scenario reasoning.

The public build ships only `case_layer`, which carries the *structure* of the
crisis canon. See that module for what is and is not included.
"""

from .case_layer import HISTORICAL_CASES, HistoricalCase

__all__ = ["HistoricalCase", "HISTORICAL_CASES"]
