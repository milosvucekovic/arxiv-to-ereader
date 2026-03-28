"""bioRxiv and medRxiv source."""

import re
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, NavigableString, Tag

from arxiv_to_ereader.parser import Figure, Footnote, Paper, Section, _clean_text
from arxiv_to_ereader.sources.base import FetchError, HTMLNotAvailable

# bioRxiv/medRxiv DOIs always have the prefix 10.1101/
# New format: 10.1101/YYYY.MM.DD.NNNNNN
# Legacy format: 10.1101/NNNNNN
_DOI_PATTERN = re.compile(
    r"10\.1101/(\d{4}\.\d{2}\.\d{2}\.\d+|\d+)",
    re.IGNORECASE,
)

_MEDRXIV_HOSTS = {"medrxiv.org", "www.medrxiv.org"}
_BIORXIV_HOSTS = {"biorxiv.org", "www.biorxiv.org"}


class BiorxivSource:
    """Fetch and parse papers from bioRxiv or medRxiv."""

    name = "biorxiv"

    # ------------------------------------------------------------------ #
    # Protocol methods                                                     #
    # ------------------------------------------------------------------ #

    def can_handle(self, input_str: str) -> bool:
        s = input_str.strip()
        parsed = urlparse(s)
        if parsed.scheme:
            host = parsed.netloc.lower()
            return host in _BIORXIV_HOSTS | _MEDRXIV_HOSTS
        # Bare DOI
        return s.startswith("10.1101/")

    def normalize_id(self, input_str: str) -> str:
        """Return the full DOI, e.g. ``10.1101/2024.01.01.123456``."""
        m = _DOI_PATTERN.search(input_str)
        if m:
            return f"10.1101/{m.group(1)}"
        raise ValueError(
            f"Could not extract bioRxiv/medRxiv DOI from: {input_str!r}"
        )

    def fetch(self, input_str: str, timeout: float = 30.0) -> tuple[str, str]:
        paper_id = self.normalize_id(input_str)
        url = self._html_url(paper_id, input_str)
        try:
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                response = client.get(url, headers=_HEADERS)
                if response.status_code == 404:
                    raise HTMLNotAvailable(
                        f"Paper not found: {paper_id}. "
                        "Check that the DOI is correct."
                    )
                response.raise_for_status()
                return paper_id, response.text
        except HTMLNotAvailable:
            raise
        except httpx.HTTPStatusError as e:
            raise FetchError(f"HTTP error fetching {paper_id}: {e}") from e
        except httpx.RequestError as e:
            raise FetchError(f"Error fetching {paper_id}: {e}") from e

    async def fetch_async(
        self, input_str: str, timeout: float = 30.0
    ) -> tuple[str, str]:
        paper_id = self.normalize_id(input_str)
        url = self._html_url(paper_id, input_str)
        try:
            async with httpx.AsyncClient(
                timeout=timeout, follow_redirects=True
            ) as client:
                response = await client.get(url, headers=_HEADERS)
                if response.status_code == 404:
                    raise HTMLNotAvailable(
                        f"Paper not found: {paper_id}. "
                        "Check that the DOI is correct."
                    )
                response.raise_for_status()
                return paper_id, response.text
        except HTMLNotAvailable:
            raise
        except httpx.HTTPStatusError as e:
            raise FetchError(f"HTTP error fetching {paper_id}: {e}") from e
        except httpx.RequestError as e:
            raise FetchError(f"Error fetching {paper_id}: {e}") from e

    def parse(self, html: str, paper_id: str) -> Paper:
        base_url = self._base_url(paper_id, html)
        soup = BeautifulSoup(html, "lxml")

        figures = self._extract_figures(soup, base_url)
        all_images = self._extract_all_images(soup, base_url)
        sections, footnotes = self._extract_sections(soup)

        return Paper(
            id=paper_id,
            title=self._extract_title(soup),
            authors=self._extract_authors(soup),
            abstract=self._extract_abstract(soup),
            date=self._extract_date(soup),
            sections=sections,
            figures=figures,
            footnotes=footnotes,
            references_html=self._extract_references(soup),
            base_url=base_url,
            all_images=all_images,
        )

    # ------------------------------------------------------------------ #
    # Internal helpers                                                     #
    # ------------------------------------------------------------------ #

    def _html_url(self, paper_id: str, original_input: str) -> str:
        """Return the full-text HTML URL, choosing biorxiv vs medrxiv."""
        parsed = urlparse(original_input)
        if parsed.netloc.lower() in _MEDRXIV_HOSTS:
            return f"https://www.medrxiv.org/content/{paper_id}.full"
        return f"https://www.biorxiv.org/content/{paper_id}.full"

    def _base_url(self, paper_id: str, html: str) -> str:
        # Sniff the host from the first 2 KB of HTML
        if "medrxiv" in html[:2048].lower():
            return f"https://www.medrxiv.org/content/{paper_id}.full"
        return f"https://www.biorxiv.org/content/{paper_id}.full"

    def _extract_title(self, soup: BeautifulSoup) -> str:
        for sel in [
            "h1#page-title",
            "h1.highwire-cite-title",
            ".article-title",
            "h1",
        ]:
            el = soup.select_one(sel)
            if el:
                return _clean_text(el.get_text())
        title_tag = soup.find("title")
        if title_tag:
            return _clean_text(title_tag.get_text())
        return "Untitled Paper"

    def _extract_authors(self, soup: BeautifulSoup) -> list[str]:
        for sel in [
            ".highwire-citation-author",
            ".contributor-line a",
            ".author-name",
            ".authors a",
            'meta[name="citation_author"]',
        ]:
            if sel.startswith("meta"):
                metas = soup.select(sel)
                names = [m.get("content", "") for m in metas if m.get("content")]
                if names:
                    return names
            else:
                elems = soup.select(sel)
                names = [
                    _clean_text(e.get_text())
                    for e in elems
                    if _clean_text(e.get_text()) and "@" not in e.get_text()
                ]
                if names:
                    return list(dict.fromkeys(names))  # deduplicate, preserve order
        return []

    def _extract_abstract(self, soup: BeautifulSoup) -> str:
        for sel in [
            "div.section.abstract",
            "#abstract",
            ".abstract-content",
            ".abstract",
        ]:
            el = soup.select_one(sel)
            if el:
                # Remove any "Abstract" heading inside
                for h in el.find_all(["h2", "h3", "strong"]):
                    if h.get_text(strip=True).lower() in {"abstract", "summary"}:
                        h.decompose()
                return _clean_text(el.get_text())
        return ""

    def _extract_date(self, soup: BeautifulSoup) -> str | None:
        for attr in ["citation_date", "DC.Date", "article:published_time"]:
            meta = soup.select_one(f'meta[name="{attr}"], meta[property="{attr}"]')
            if meta:
                return meta.get("content")
        return None

    def _extract_sections(
        self, soup: BeautifulSoup
    ) -> tuple[list[Section], list[Footnote]]:
        sections: list[Section] = []

        # bioRxiv wraps each section in a <div class="section">
        section_elems = soup.select("div.section:not(.abstract):not(.ref-list)")

        for i, elem in enumerate(section_elems):
            heading = elem.select_one("h2, h3, h4")
            if heading:
                level = max(1, min(3, int(heading.name[1]) - 1))
                title = _clean_text(heading.get_text())
            else:
                level = 1
                title = f"Section {i + 1}"

            section_id = elem.get("id", f"section-{i}")

            content_parts: list[str] = []
            for child in elem.children:
                if isinstance(child, Tag):
                    if child.name in ("h2", "h3", "h4"):
                        continue  # already used as title
                    # Skip nested subsections — they appear separately
                    if "section" in child.get("class", []):
                        continue
                    content_parts.append(str(child))

            sections.append(
                Section(
                    id=section_id,
                    title=title,
                    level=level,
                    content="".join(content_parts),
                )
            )

        # Fallback: grab the whole article body as one section
        if not sections:
            body = soup.select_one("article, .article, main, #content-block")
            if body:
                sections.append(
                    Section(
                        id="main-content",
                        title="Content",
                        level=1,
                        content=str(body),
                    )
                )

        return sections, []  # bioRxiv footnotes are inline; skip for now

    def _extract_figures(
        self, soup: BeautifulSoup, base_url: str
    ) -> list[Figure]:
        figures: list[Figure] = []
        for i, fig in enumerate(soup.select("div.fig, figure")):
            fig_id = fig.get("id", f"figure-{i}")
            caption_el = fig.select_one(
                ".fig-caption, figcaption, p.caption, .caption"
            )
            caption = _clean_text(caption_el.get_text()) if caption_el else ""
            img = fig.select_one("img")
            image_url: str | None = None
            if img:
                src = img.get("src", "")
                if src:
                    image_url = urljoin(base_url, src)
            figures.append(Figure(id=fig_id, caption=caption, image_url=image_url))
        return figures

    def _extract_all_images(
        self, soup: BeautifulSoup, base_url: str
    ) -> dict[str, str]:
        return {
            src: urljoin(base_url, src)
            for img in soup.find_all("img")
            if (src := img.get("src", "")) and not src.startswith("data:")
        }

    def _extract_references(self, soup: BeautifulSoup) -> str | None:
        refs = soup.select_one("ol.cit-list, .ref-list, #references, .references")
        return str(refs) if refs else None


_HEADERS = {
    "User-Agent": "arxiv-to-ereader/0.2.0 (academic paper reader)",
    "Accept": "text/html,application/xhtml+xml",
}
