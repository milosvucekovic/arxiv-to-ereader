"""arXiv source — wraps the existing fetcher and parser modules."""

from urllib.parse import urlparse

from arxiv_to_ereader.fetcher import (
    ARXIV_ID_PATTERN,
    ArxivFetchError,
    ArxivHTMLNotAvailable,
    fetch_paper,
    fetch_paper_async,
    normalize_arxiv_id,
)
from arxiv_to_ereader.parser import Paper, parse_paper
from arxiv_to_ereader.sources.base import FetchError, HTMLNotAvailable


class ArxivSource:
    """Fetch and parse papers from arXiv."""

    name = "arxiv"

    def can_handle(self, input_str: str) -> bool:
        s = input_str.strip()
        parsed = urlparse(s)
        if parsed.scheme and "arxiv.org" in (parsed.netloc or ""):
            return True
        # Bare arXiv IDs have no scheme
        if not parsed.scheme:
            return bool(ARXIV_ID_PATTERN.search(s))
        return False

    def normalize_id(self, input_str: str) -> str:
        return normalize_arxiv_id(input_str)

    def fetch(self, input_str: str, timeout: float = 30.0) -> tuple[str, str]:
        try:
            return fetch_paper(input_str, timeout)
        except ArxivHTMLNotAvailable as e:
            raise HTMLNotAvailable(str(e)) from e
        except ArxivFetchError as e:
            raise FetchError(str(e)) from e

    async def fetch_async(
        self, input_str: str, timeout: float = 30.0
    ) -> tuple[str, str]:
        try:
            return await fetch_paper_async(input_str, timeout)
        except ArxivHTMLNotAvailable as e:
            raise HTMLNotAvailable(str(e)) from e
        except ArxivFetchError as e:
            raise FetchError(str(e)) from e

    def parse(self, html: str, paper_id: str) -> Paper:
        return parse_paper(html, paper_id)
