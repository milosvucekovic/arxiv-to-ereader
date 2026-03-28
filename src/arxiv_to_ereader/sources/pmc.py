"""PubMed Central (PMC) source."""

import re
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, Tag

from arxiv_to_ereader.parser import Figure, Footnote, Paper, Section, _clean_text
from arxiv_to_ereader.sources.base import FetchError, HTMLNotAvailable

_PMC_ID_PATTERN = re.compile(r"PMC(\d+)", re.IGNORECASE)


class PmcSource:
    """Fetch and parse open-access papers from PubMed Central."""

    name = "pmc"

    # ------------------------------------------------------------------ #
    # Protocol methods                                                     #
    # ------------------------------------------------------------------ #

    def can_handle(self, input_str: str) -> bool:
        s = input_str.strip()
        parsed = urlparse(s)
        if parsed.scheme and "ncbi.nlm.nih.gov" in (parsed.netloc or ""):
            return True
        return bool(_PMC_ID_PATTERN.search(s))

    def normalize_id(self, input_str: str) -> str:
        """Return a canonical PMC ID such as ``PMC12345``."""
        m = _PMC_ID_PATTERN.search(input_str)
        if m:
            return f"PMC{m.group(1)}"
        raise ValueError(f"Could not extract PMC ID from: {input_str!r}")

    def fetch(self, input_str: str, timeout: float = 30.0) -> tuple[str, str]:
        paper_id = self.normalize_id(input_str)
        url = self._html_url(paper_id)
        try:
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                response = client.get(url, headers=_HEADERS)
                if response.status_code == 404:
                    raise HTMLNotAvailable(
                        f"PMC article not found: {paper_id}. "
                        "Check that the PMC ID is correct and the article is open-access."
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
        url = self._html_url(paper_id)
        try:
            async with httpx.AsyncClient(
                timeout=timeout, follow_redirects=True
            ) as client:
                response = await client.get(url, headers=_HEADERS)
                if response.status_code == 404:
                    raise HTMLNotAvailable(
                        f"PMC article not found: {paper_id}. "
                        "Check that the PMC ID is correct and the article is open-access."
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
        base_url = self._html_url(paper_id)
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

    def _html_url(self, paper_id: str) -> str:
        return f"https://www.ncbi.nlm.nih.gov/pmc/articles/{paper_id}/"

    def _extract_title(self, soup: BeautifulSoup) -> str:
        for sel in [
            "h1.content-title",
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
        # PMC renders authors in .contrib-group
        for sel in [
            ".contrib-group .name",
            ".author-names a",
            ".authors .name",
        ]:
            elems = soup.select(sel)
            names = [
                _clean_text(e.get_text())
                for e in elems
                if _clean_text(e.get_text()) and "@" not in e.get_text()
            ]
            if names:
                return list(dict.fromkeys(names))

        # meta tag fallback
        metas = soup.select('meta[name="citation_author"]')
        return [m.get("content", "") for m in metas if m.get("content")]

    def _extract_abstract(self, soup: BeautifulSoup) -> str:
        for sel in ["#abstract", ".abstract", "div[id^='abstract']"]:
            el = soup.select_one(sel)
            if el:
                for h in el.find_all(["h2", "h3", "h4", "strong"]):
                    if h.get_text(strip=True).lower() in {"abstract", "summary"}:
                        h.decompose()
                return _clean_text(el.get_text())
        return ""

    def _extract_date(self, soup: BeautifulSoup) -> str | None:
        for attr in ["citation_date", "DC.Date"]:
            meta = soup.select_one(f'meta[name="{attr}"]')
            if meta:
                return meta.get("content")
        # PMC sometimes puts the date in a <span class="citation-year">
        year_el = soup.select_one(".citation-year, .pub-date")
        if year_el:
            return _clean_text(year_el.get_text())
        return None

    def _extract_sections(
        self, soup: BeautifulSoup
    ) -> tuple[list[Section], list[Footnote]]:
        sections: list[Section] = []
        footnotes: list[Footnote] = []
        footnote_index = [0]

        # PMC wraps sections in <div class="sec"> or <section>
        section_elems = soup.select(
            "div.sec, section.sec, div[id^='S'], div[id^='sec']"
        )

        # Deduplicate: skip elements that are children of already-found sections
        top_level: list[Tag] = []
        for elem in section_elems:
            if not any(elem in list(ancestor.descendants) for ancestor in top_level):
                top_level.append(elem)

        for i, elem in enumerate(top_level):
            heading = elem.select_one("h2, h3, h4")
            if heading:
                level = max(1, min(3, int(heading.name[1]) - 1))
                title = _clean_text(heading.get_text())
            else:
                level = 1
                title = f"Section {i + 1}"

            section_id = elem.get("id", f"section-{i}")

            # Collect content: skip the heading and nested .sec children
            content_parts: list[str] = []
            for child in elem.children:
                if not isinstance(child, Tag):
                    continue
                if child.name in ("h2", "h3", "h4") and child is heading:
                    continue
                child_classes = child.get("class", [])
                if "sec" in child_classes:
                    continue  # nested section handled separately
                # Inline footnotes → extract and link
                content_parts.append(
                    self._process_footnotes(child, footnote_index, footnotes)
                )

            sections.append(
                Section(
                    id=section_id,
                    title=title,
                    level=level,
                    content="".join(content_parts),
                )
            )

        if not sections:
            body = soup.select_one("article, .article-body, main")
            if body:
                sections.append(
                    Section(
                        id="main-content",
                        title="Content",
                        level=1,
                        content=str(body),
                    )
                )

        return sections, footnotes

    def _process_footnotes(
        self,
        elem: Tag,
        counter: list[int],
        collected: list[Footnote],
    ) -> str:
        """Extract PMC inline footnotes and replace with numbered links."""
        for fn in elem.select("a.fn-ref, sup.fn"):
            counter[0] += 1
            idx = counter[0]
            fn_id = f"pmc-fn-{idx}"
            content = _clean_text(fn.get_text())
            collected.append(Footnote(id=fn_id, index=idx, content=content))
            new_sup = BeautifulSoup(
                f'<sup><a href="#{fn_id}" id="fnref-{idx}">{idx}</a></sup>', "lxml"
            ).find("sup")
            fn.replace_with(new_sup)
        return str(elem)

    def _extract_figures(
        self, soup: BeautifulSoup, base_url: str
    ) -> list[Figure]:
        figures: list[Figure] = []
        for i, fig in enumerate(soup.select("div.fig, figure")):
            fig_id = fig.get("id", f"figure-{i}")
            caption_el = fig.select_one(".caption, figcaption, .fig-caption")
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
        refs = soup.select_one(
            "#__ref-listbox, ol.ref-list, .ref-list, #references"
        )
        return str(refs) if refs else None


_HEADERS = {
    "User-Agent": "arxiv-to-ereader/0.2.0 (academic paper reader)",
    "Accept": "text/html,application/xhtml+xml",
}
