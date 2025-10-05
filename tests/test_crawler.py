"""
Tests for the web crawler module.
"""

import pytest
from unittest.mock import AsyncMock, Mock, patch
import aiohttp

from src.crawler.web_crawler import WebCrawler, BookExtractor
from src.utilities.models import BookCreate, StarRating


class TestBookExtractor:
    """Test book data extraction."""

    def test_extract_book_data_success(self, sample_html):
        """Test successful book data extraction."""
        extractor = BookExtractor()
        url = "https://books.toscrape.com/catalogue/test-book_1/index.html"

        result = extractor.extract_book_data(sample_html, url)

        assert result is not None
        assert result["name"] == "Test Book"
        assert result["price_including_tax"] == 25.99
        assert result["price_excluding_tax"] == 21.66
        assert result["availability"]["in_stock"] is True
        assert result["availability"]["quantity"] == 10
        assert result["number_of_reviews"] == 5
        assert result["rating"] == StarRating.FOUR
        assert result["url"] == url

    def test_extract_book_data_missing_elements(self):
        """Test extraction with missing HTML elements."""
        extractor = BookExtractor()
        html = "<html><body><h1>Test Book</h1></body></html>"
        url = "https://books.toscrape.com/catalogue/test-book_1/index.html"

        result = extractor.extract_book_data(html, url)

        assert result is not None
        assert result["name"] == "Test Book"
        assert result["price_including_tax"] == 0.0  # Default when not found
        assert result["availability"]["in_stock"] is False  # Default

    def test_extract_book_data_invalid_html(self):
        """Test extraction with invalid HTML."""
        extractor = BookExtractor()
        html = "<invalid>html</invalid>"
        url = "https://books.toscrape.com/catalogue/test-book_1/index.html"

        result = extractor.extract_book_data(html, url)

        assert result is None  # Should return None for invalid HTML


class TestWebCrawler:
    """Test web crawler functionality."""

    @pytest.fixture
    async def crawler(self):
        """Create crawler instance for testing."""
        crawler = WebCrawler("test-session")
        await crawler.start()
        yield crawler
        await crawler.stop()

    @pytest.mark.asyncio
    async def test_crawler_initialization(self):
        """Test crawler initialization."""
        crawler = WebCrawler("test-session")
        assert crawler.session_id == "test-session"
        assert crawler.session is None
        assert len(crawler.crawled_urls) == 0
        assert len(crawler.failed_urls) == 0

    @pytest.mark.asyncio
    async def test_crawler_start_stop(self):
        """Test crawler start and stop."""
        crawler = WebCrawler("test-session")

        # Start crawler
        await crawler.start()
        assert crawler.session is not None
        assert crawler.crawl_session is not None

        # Stop crawler
        await crawler.stop()

    @pytest.mark.asyncio
    async def test_fetch_page_success(self, crawler):
        """Test successful page fetch."""
        with patch.object(crawler.session, "get") as mock_get:
            mock_response = AsyncMock()
            mock_response.text.return_value = "<html>Test content</html>"
            mock_response.raise_for_status.return_value = None
            mock_get.return_value.__aenter__.return_value = mock_response

            result = await crawler.fetch_page("https://example.com")

            assert result == "<html>Test content</html>"
            mock_get.assert_called_once_with("https://example.com")

    @pytest.mark.asyncio
    async def test_fetch_page_failure(self, crawler):
        """Test page fetch failure."""
        with patch.object(crawler.session, "get") as mock_get:
            mock_get.side_effect = aiohttp.ClientError("Connection failed")

            with pytest.raises(aiohttp.ClientError):
                await crawler.fetch_page("https://example.com")

            assert "https://example.com" in crawler.failed_urls

    @pytest.mark.asyncio
    async def test_extract_book_urls(self, crawler):
        """Test book URL extraction from catalog page."""
        catalog_html = """
        <html>
            <body>
                <article class="product_pod">
                    <h3><a href="catalogue/book-1_1/index.html">Book 1</a></h3>
                </article>
                <article class="product_pod">
                    <h3><a href="catalogue/book-2_2/index.html">Book 2</a></h3>
                </article>
            </body>
        </html>
        """
        base_url = "https://books.toscrape.com"

        book_urls = crawler.extract_book_urls(catalog_html, base_url)

        assert len(book_urls) == 2
        assert "https://books.toscrape.com/catalogue/book-1_1/index.html" in book_urls
        assert "https://books.toscrape.com/catalogue/book-2_2/index.html" in book_urls

    @pytest.mark.asyncio
    async def test_extract_next_page_url(self, crawler):
        """Test next page URL extraction."""
        pagination_html = """
        <html>
            <body>
                <ul class="pager">
                    <li class="current">Page 1 of 10</li>
                    <li class="next"><a href="catalogue/page-2.html">next</a></li>
                </ul>
            </body>
        </html>
        """
        base_url = "https://books.toscrape.com"

        next_url = crawler.extract_next_page_url(pagination_html, base_url)

        assert next_url == "https://books.toscrape.com/catalogue/page-2.html"

    @pytest.mark.asyncio
    async def test_crawl_book_page_success(self, crawler, sample_html):
        """Test successful book page crawling."""
        url = "https://books.toscrape.com/catalogue/test-book_1/index.html"

        with patch.object(crawler, "fetch_page", return_value=sample_html):
            result = await crawler.crawl_book_page(url)

            assert result is not None
            assert isinstance(result, BookCreate)
            assert result.name == "Test Book"
            assert result.url == url
            assert url in crawler.crawled_urls

    @pytest.mark.asyncio
    async def test_crawl_book_page_failure(self, crawler):
        """Test book page crawling failure."""
        url = "https://books.toscrape.com/catalogue/test-book_1/index.html"

        with patch.object(crawler, "fetch_page", side_effect=Exception("Fetch failed")):
            result = await crawler.crawl_book_page(url)

            assert result is None
            assert url in crawler.failed_urls

    @pytest.mark.asyncio
    async def test_get_crawl_stats(self, crawler):
        """Test crawl statistics retrieval."""
        crawler.crawled_urls.add("url1")
        crawler.crawled_urls.add("url2")
        crawler.failed_urls.append("url3")

        stats = crawler.get_crawl_stats()

        assert stats["session_id"] == "test-session"
        assert stats["crawled_urls"] == 2
        assert stats["failed_urls"] == 1
        assert stats["crawl_session"] is not None


@pytest.mark.asyncio
async def test_rate_limiter():
    """Test rate limiter functionality."""
    from src.crawler.web_crawler import RateLimiter

    rate_limiter = RateLimiter(max_requests=2, time_window=1.0)

    # First two requests should be immediate
    await rate_limiter.acquire()
    await rate_limiter.acquire()

    # Third request should be delayed
    import time

    start_time = time.time()
    await rate_limiter.acquire()
    end_time = time.time()

    # Should have been delayed by at least some time
    assert end_time - start_time >= 0.5
