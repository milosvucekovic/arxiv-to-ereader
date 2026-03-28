"""Paper source registry and auto-detection dispatcher.

Usage::

    from arxiv_to_ereader.sources import get_source, fetch_papers_batch

    source = get_source("2402.08954")            # → ArxivSource
    source = get_source("10.1101/2024.01.01.1")  # → BiorxivSource
    source = get_source("PMC12345")              # → PmcSource

    paper_id, html = source.fetch("2402.08954")
    paper = source.parse(html, paper_id)
"""

import asyncio

from arxiv_to_ereader.sources.arxiv import ArxivSource
from arxiv_to_ereader.sources.base import FetchError, HTMLNotAvailable, Source
from arxiv_to_ereader.sources.biorxiv import BiorxivSource
from arxiv_to_ereader.sources.pmc import PmcSource

__all__ = [
    "SOURCES",
    "get_source",
    "fetch_papers_batch",
    "Source",
    "FetchError",
    "HTMLNotAvailable",
    "ArxivSource",
    "BiorxivSource",
    "PmcSource",
]

# Order matters: more-specific URL matchers first; ArxivSource is last because
# it also accepts bare IDs (potential false positives).
SOURCES: list[Source] = [
    BiorxivSource(),
    PmcSource(),
    ArxivSource(),
]


def get_source(input_str: str) -> Source:
    """Return the first source that can handle *input_str*.

    Raises:
        ValueError: If no registered source recognises the input.
    """
    for source in SOURCES:
        if source.can_handle(input_str):
            return source
    raise ValueError(
        f"Cannot determine source for {input_str!r}. "
        "Supported inputs: arXiv IDs/URLs (e.g. 2402.08954), "
        "bioRxiv/medRxiv URLs or DOIs (e.g. 10.1101/2024.01.01.123456), "
        "PubMed Central IDs/URLs (e.g. PMC12345)."
    )


async def fetch_papers_batch(
    inputs: list[str], timeout: float = 30.0
) -> list[tuple[str, "str | Exception"]]:
    """Fetch multiple papers concurrently, auto-detecting each source.

    Returns:
        List of ``(paper_id, html_content)`` or ``(paper_id, Exception)``
        tuples, in the same order as *inputs*.
    """

    async def _fetch_one(input_str: str) -> tuple[str, "str | Exception"]:
        try:
            source = get_source(input_str)
            return await source.fetch_async(input_str, timeout)
        except Exception as e:
            # Best-effort ID for error reporting
            try:
                paper_id = get_source(input_str).normalize_id(input_str)
            except Exception:
                paper_id = input_str
            return paper_id, e

    return list(await asyncio.gather(*[_fetch_one(inp) for inp in inputs]))
