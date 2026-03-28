"""arxiv-ereader: Convert academic papers to PDF optimized for e-readers.

Supported sources: arXiv, bioRxiv, medRxiv, PubMed Central.
"""

__version__ = "0.2.0"

from arxiv_to_ereader.converter import convert_to_pdf
from arxiv_to_ereader.fetcher import fetch_paper, normalize_arxiv_id  # backward compat
from arxiv_to_ereader.parser import Paper, parse_paper
from arxiv_to_ereader.screen_presets import SCREEN_PRESETS, ScreenPreset, get_preset
from arxiv_to_ereader.sources import (
    ArxivSource,
    BiorxivSource,
    FetchError,
    HTMLNotAvailable,
    PmcSource,
    Source,
    get_source,
)

__all__ = [
    "__version__",
    # PDF conversion
    "convert_to_pdf",
    # Source dispatch (new multi-source API)
    "get_source",
    "Source",
    "FetchError",
    "HTMLNotAvailable",
    "ArxivSource",
    "BiorxivSource",
    "PmcSource",
    # Backward-compatible arXiv helpers
    "fetch_paper",
    "normalize_arxiv_id",
    # Paper data model
    "Paper",
    "parse_paper",
    # Screen presets
    "SCREEN_PRESETS",
    "ScreenPreset",
    "get_preset",
]
