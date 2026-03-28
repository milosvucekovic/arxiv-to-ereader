"""Tests for the multi-source dispatcher and individual source classes."""

import asyncio

import pytest
import respx
from httpx import Response

from arxiv_to_ereader.sources import (
    FetchError,
    HTMLNotAvailable,
    fetch_papers_batch,
    get_source,
)
from arxiv_to_ereader.sources.arxiv import ArxivSource
from arxiv_to_ereader.sources.biorxiv import BiorxivSource
from arxiv_to_ereader.sources.pmc import PmcSource


# ---------------------------------------------------------------------------
# Dispatcher: get_source
# ---------------------------------------------------------------------------

class TestGetSource:
    def test_bare_arxiv_id(self) -> None:
        assert isinstance(get_source("2402.08954"), ArxivSource)

    def test_arxiv_abs_url(self) -> None:
        assert isinstance(get_source("https://arxiv.org/abs/2402.08954"), ArxivSource)

    def test_arxiv_html_url(self) -> None:
        assert isinstance(get_source("https://arxiv.org/html/2402.08954"), ArxivSource)

    def test_biorxiv_url(self) -> None:
        source = get_source("https://www.biorxiv.org/content/10.1101/2024.01.01.123456v1")
        assert isinstance(source, BiorxivSource)

    def test_medrxiv_url(self) -> None:
        source = get_source("https://www.medrxiv.org/content/10.1101/2024.01.01.123456v1")
        assert isinstance(source, BiorxivSource)

    def test_bare_biorxiv_doi(self) -> None:
        assert isinstance(get_source("10.1101/2024.01.01.123456"), BiorxivSource)

    def test_pmc_url(self) -> None:
        source = get_source("https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12345/")
        assert isinstance(source, PmcSource)

    def test_bare_pmc_id(self) -> None:
        assert isinstance(get_source("PMC12345"), PmcSource)

    def test_pmc_id_case_insensitive(self) -> None:
        assert isinstance(get_source("pmc12345"), PmcSource)

    def test_unknown_input_raises(self) -> None:
        with pytest.raises(ValueError, match="Cannot determine source"):
            get_source("not-a-valid-id")

    def test_unknown_url_raises(self) -> None:
        with pytest.raises(ValueError, match="Cannot determine source"):
            get_source("https://example.com/paper")


# ---------------------------------------------------------------------------
# ArxivSource
# ---------------------------------------------------------------------------

class TestArxivSource:
    source = ArxivSource()

    def test_can_handle_bare_id(self) -> None:
        assert self.source.can_handle("2402.08954")

    def test_can_handle_url(self) -> None:
        assert self.source.can_handle("https://arxiv.org/abs/2402.08954")

    def test_cannot_handle_biorxiv(self) -> None:
        assert not self.source.can_handle("https://www.biorxiv.org/content/10.1101/123")

    def test_normalize_id(self) -> None:
        assert self.source.normalize_id("2402.08954") == "2402.08954"
        assert self.source.normalize_id("https://arxiv.org/abs/2402.08954") == "2402.08954"

    @respx.mock
    def test_fetch_success(self) -> None:
        respx.get("https://arxiv.org/html/2402.08954").mock(
            return_value=Response(200, text="<html><body>paper</body></html>")
        )
        paper_id, html = self.source.fetch("2402.08954")
        assert paper_id == "2402.08954"
        assert "paper" in html

    @respx.mock
    def test_fetch_404_raises_html_not_available(self) -> None:
        respx.get("https://arxiv.org/html/0000.00000").mock(return_value=Response(404))
        with pytest.raises(HTMLNotAvailable):
            self.source.fetch("0000.00000")

    def test_parse_returns_paper(self) -> None:
        from arxiv_to_ereader.parser import Paper

        html = """
        <html><body>
        <article class="ltx_document">
            <h1 class="ltx_title ltx_title_document">My Title</h1>
            <div class="ltx_authors"><span class="ltx_personname">Jane Doe</span></div>
            <div class="ltx_abstract"><p>Abstract text.</p></div>
            <section class="ltx_section" id="S1">
                <h2 class="ltx_title ltx_title_section">1 Intro</h2>
                <p>Content.</p>
            </section>
        </article>
        </body></html>
        """
        paper = self.source.parse(html, "2402.08954")
        assert isinstance(paper, Paper)
        assert paper.title == "My Title"
        assert paper.authors == ["Jane Doe"]
        assert "Abstract text" in paper.abstract


# ---------------------------------------------------------------------------
# BiorxivSource
# ---------------------------------------------------------------------------

class TestBiorxivSource:
    source = BiorxivSource()

    def test_can_handle_biorxiv_url(self) -> None:
        assert self.source.can_handle(
            "https://www.biorxiv.org/content/10.1101/2024.01.01.123456v1"
        )

    def test_can_handle_medrxiv_url(self) -> None:
        assert self.source.can_handle(
            "https://www.medrxiv.org/content/10.1101/2024.01.01.123456v1"
        )

    def test_can_handle_bare_doi(self) -> None:
        assert self.source.can_handle("10.1101/2024.01.01.123456")

    def test_cannot_handle_arxiv(self) -> None:
        assert not self.source.can_handle("2402.08954")

    def test_cannot_handle_pmc(self) -> None:
        assert not self.source.can_handle("PMC12345")

    def test_normalize_id_from_url(self) -> None:
        paper_id = self.source.normalize_id(
            "https://www.biorxiv.org/content/10.1101/2024.01.01.123456v1"
        )
        assert paper_id == "10.1101/2024.01.01.123456"

    def test_normalize_id_from_bare_doi(self) -> None:
        assert self.source.normalize_id("10.1101/2024.01.01.123456") == "10.1101/2024.01.01.123456"

    def test_normalize_id_legacy_format(self) -> None:
        assert self.source.normalize_id("10.1101/123456") == "10.1101/123456"

    def test_normalize_id_invalid_raises(self) -> None:
        with pytest.raises(ValueError):
            self.source.normalize_id("not-a-doi")

    @respx.mock
    def test_fetch_success(self) -> None:
        doi = "10.1101/2024.01.01.123456"
        respx.get(f"https://www.biorxiv.org/content/{doi}.full").mock(
            return_value=Response(200, text="<html><body>biorxiv paper</body></html>")
        )
        paper_id, html = self.source.fetch(doi)
        assert paper_id == doi
        assert "biorxiv paper" in html

    @respx.mock
    def test_fetch_medrxiv_url(self) -> None:
        doi = "10.1101/2024.01.01.999999"
        url_input = f"https://www.medrxiv.org/content/{doi}v1"
        respx.get(f"https://www.medrxiv.org/content/{doi}.full").mock(
            return_value=Response(200, text="<html><body>medrxiv paper</body></html>")
        )
        paper_id, html = self.source.fetch(url_input)
        assert paper_id == doi
        assert "medrxiv paper" in html

    @respx.mock
    def test_fetch_404_raises(self) -> None:
        doi = "10.1101/0000.00.00.000000"
        respx.get(f"https://www.biorxiv.org/content/{doi}.full").mock(
            return_value=Response(404)
        )
        with pytest.raises(HTMLNotAvailable):
            self.source.fetch(doi)

    def test_parse_returns_paper(self) -> None:
        from arxiv_to_ereader.parser import Paper

        html = """
        <html><body>
            <h1 id="page-title">BioRxiv Paper</h1>
            <a class="author-name">Alice Smith</a>
            <div class="section abstract" id="abstract">
                <h2>Abstract</h2>
                <p>This is the abstract.</p>
            </div>
            <div class="section" id="sec-1">
                <h2>Introduction</h2>
                <p>Introduction content.</p>
            </div>
        </body></html>
        """
        paper = self.source.parse(html, "10.1101/2024.01.01.123456")
        assert isinstance(paper, Paper)
        assert paper.title == "BioRxiv Paper"
        assert paper.id == "10.1101/2024.01.01.123456"


# ---------------------------------------------------------------------------
# PmcSource
# ---------------------------------------------------------------------------

class TestPmcSource:
    source = PmcSource()

    def test_can_handle_pmc_id(self) -> None:
        assert self.source.can_handle("PMC12345")

    def test_can_handle_pmc_url(self) -> None:
        assert self.source.can_handle(
            "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12345/"
        )

    def test_cannot_handle_arxiv(self) -> None:
        assert not self.source.can_handle("2402.08954")

    def test_cannot_handle_biorxiv(self) -> None:
        assert not self.source.can_handle("10.1101/2024.01.01.123456")

    def test_normalize_id_bare(self) -> None:
        assert self.source.normalize_id("PMC12345") == "PMC12345"

    def test_normalize_id_from_url(self) -> None:
        assert (
            self.source.normalize_id(
                "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12345/"
            )
            == "PMC12345"
        )

    def test_normalize_id_case_insensitive(self) -> None:
        assert self.source.normalize_id("pmc12345") == "PMC12345"

    def test_normalize_id_invalid_raises(self) -> None:
        with pytest.raises(ValueError):
            self.source.normalize_id("not-a-pmc-id")

    @respx.mock
    def test_fetch_success(self) -> None:
        respx.get("https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12345/").mock(
            return_value=Response(200, text="<html><body>pmc paper</body></html>")
        )
        paper_id, html = self.source.fetch("PMC12345")
        assert paper_id == "PMC12345"
        assert "pmc paper" in html

    @respx.mock
    def test_fetch_404_raises(self) -> None:
        respx.get("https://www.ncbi.nlm.nih.gov/pmc/articles/PMC99999999/").mock(
            return_value=Response(404)
        )
        with pytest.raises(HTMLNotAvailable):
            self.source.fetch("PMC99999999")

    def test_parse_returns_paper(self) -> None:
        from arxiv_to_ereader.parser import Paper

        html = """
        <html><body>
            <h1 class="content-title">PMC Paper Title</h1>
            <div class="contrib-group">
                <span class="name">Bob Jones</span>
            </div>
            <div id="abstract">
                <h2>Abstract</h2>
                <p>PMC abstract text.</p>
            </div>
            <div class="sec" id="S1">
                <h2>Methods</h2>
                <p>Methods content.</p>
            </div>
        </body></html>
        """
        paper = self.source.parse(html, "PMC12345")
        assert isinstance(paper, Paper)
        assert paper.title == "PMC Paper Title"
        assert paper.id == "PMC12345"


# ---------------------------------------------------------------------------
# fetch_papers_batch dispatcher
# ---------------------------------------------------------------------------

class TestFetchPapersBatch:
    @respx.mock
    def test_mixed_sources_batch(self) -> None:
        """Batch fetch routes each paper to the correct source."""
        respx.get("https://arxiv.org/html/2402.08954").mock(
            return_value=Response(200, text="<html>arxiv</html>")
        )
        respx.get("https://www.biorxiv.org/content/10.1101/2024.01.01.123456.full").mock(
            return_value=Response(200, text="<html>biorxiv</html>")
        )
        respx.get("https://www.ncbi.nlm.nih.gov/pmc/articles/PMC99999/").mock(
            return_value=Response(200, text="<html>pmc</html>")
        )

        inputs = ["2402.08954", "10.1101/2024.01.01.123456", "PMC99999"]
        results = asyncio.run(fetch_papers_batch(inputs))

        assert len(results) == 3
        ids = [r[0] for r in results]
        assert "2402.08954" in ids
        assert "10.1101/2024.01.01.123456" in ids
        assert "PMC99999" in ids

        for _, result in results:
            assert isinstance(result, str)

    @respx.mock
    def test_batch_with_error(self) -> None:
        """Errors in one paper don't prevent others from succeeding."""
        respx.get("https://arxiv.org/html/2402.08954").mock(
            return_value=Response(200, text="<html>ok</html>")
        )
        respx.get("https://arxiv.org/html/0000.00000").mock(
            return_value=Response(404)
        )

        results = asyncio.run(fetch_papers_batch(["2402.08954", "0000.00000"]))
        assert len(results) == 2

        ok = next(r for r in results if r[0] == "2402.08954")
        err = next(r for r in results if r[0] == "0000.00000")

        assert isinstance(ok[1], str)
        assert isinstance(err[1], Exception)
