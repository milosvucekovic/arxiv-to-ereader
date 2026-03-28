"""Base protocol and exceptions for paper sources."""

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from arxiv_to_ereader.parser import Paper


class FetchError(Exception):
    """Error fetching a paper from any source."""

    pass


class HTMLNotAvailable(FetchError):
    """HTML version of the paper is not available."""

    pass


@runtime_checkable
class Source(Protocol):
    """Protocol that all paper sources must implement."""

    name: str

    def can_handle(self, input_str: str) -> bool:
        """Return True if this source recognises the given URL or paper ID."""
        ...

    def normalize_id(self, input_str: str) -> str:
        """Return a canonical paper ID string for the given input.

        Raises:
            ValueError: If a valid ID cannot be extracted.
        """
        ...

    def fetch(self, input_str: str, timeout: float = 30.0) -> tuple[str, str]:
        """Fetch the paper HTML.

        Returns:
            (paper_id, html_content)

        Raises:
            HTMLNotAvailable: If no HTML version exists for this paper.
            FetchError: For any other network/HTTP error.
        """
        ...

    async def fetch_async(
        self, input_str: str, timeout: float = 30.0
    ) -> tuple[str, str]:
        """Async version of fetch."""
        ...

    def parse(self, html: str, paper_id: str) -> "Paper":
        """Parse source HTML into a Paper object."""
        ...
