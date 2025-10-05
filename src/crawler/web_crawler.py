"""
Web crawler for extracting book information from books.toscrape.com
"""

import asyncio
import uuid
from typing import List, Optional, Dict, Any, Set
from urllib.parse import urljoin, urlparse
from datetime import datetime

import aiohttp
from bs4 import BeautifulSoup

from src.utilities.config import settings
from src.utilities.logging import LoggerMixin
from src.utilities.helpers import (
    generate_content_hash,
    sanitize_text,
    parse_price,
    parse_availability,
    parse_rating,
    get_utc_now,
    async_retry,
    RateLimiter,
    AsyncContextManager,
)
from src.utilities.models import (
    BookCreate,
    StarRating,
    AvailabilityStatus,
    BookMetadata,
    CrawlSession,
    CrawlSessionStatus,
)


class BookExtractor:
    """Extracts book information from HTML content."""

    def extract_book_data(self, html: str, url: str) -> Optional[Dict[str, Any]]:
        """Extract book data from HTML."""
        try:
            soup = BeautifulSoup(html, "lxml")

            # Extract book name
            name_elem = soup.find("h1")
            if not name_elem:
                return None
            name = sanitize_text(name_elem.get_text())

            # Extract description (may not exist for all books)
            description = None
            desc_elem = soup.find("div", {"id": "product_description"})
            if desc_elem:
                desc_p = desc_elem.find_next("p")
                if desc_p:
                    description = sanitize_text(desc_p.get_text())

            # Extract category from breadcrumb
            category = "Unknown"
            breadcrumb = soup.find("ul", class_="breadcrumb")
            if breadcrumb:
                links = breadcrumb.find_all("a")
                if len(links) >= 3:  # Home > Books > Category > Book
                    category = sanitize_text(links[2].get_text())

            # Extract prices
            price_including_tax = 0.0
            price_excluding_tax = 0.0

            product_info = soup.find("table", class_="table table-striped")
            if product_info:
                rows = product_info.find_all("tr")
                for row in rows:
                    th = row.find("th")
                    td = row.find("td")
                    if th and td:
                        label = th.get_text().strip()
                        value = td.get_text().strip()

                        if "Price (incl. tax)" in label:
                            price_including_tax = parse_price(value)
                        elif "Price (excl. tax)" in label:
                            price_excluding_tax = parse_price(value)

            # Extract availability
            availability_elem = soup.find("p", class_="instock availability")
            if not availability_elem:
                availability_elem = soup.find("p", class_="availability")

            availability_text = "Out of stock"
            if availability_elem:
                availability_text = sanitize_text(availability_elem.get_text()) or "Out of stock"

            availability = AvailabilityStatus(**parse_availability(availability_text))

            # Extract number of reviews
            number_of_reviews = 0
            review_elem = soup.find("table", class_="table table-striped")
            if review_elem:
                rows = review_elem.find_all("tr")
                for row in rows:
                    th = row.find("th")
                    td = row.find("td")
                    if th and td and "Number of reviews" in th.get_text():
                        try:
                            number_of_reviews = int(td.get_text().strip())
                        except ValueError:
                            pass

            # Extract image URL
            image_url = None
            img_elem = soup.find("div", {"id": "product_gallery"})
            if img_elem:
                img = img_elem.find("img")
                if img and img.get("src"):
                    image_url = urljoin(url, img["src"])

            # Extract rating
            rating = StarRating.ONE
            rating_elem = soup.find("p", class_="star-rating")
            if rating_elem:
                rating_class = " ".join(rating_elem.get("class", []))
                rating_value = parse_rating(rating_class)
                rating = StarRating(rating_value)

            # Create book data
            book_data = {
                "name": name,
                "description": description,
                "category": category,
                "price_including_tax": price_including_tax,
                "price_excluding_tax": price_excluding_tax,
                "availability": availability.dict(),
                "number_of_reviews": number_of_reviews,
                "image_url": image_url,
                "rating": rating,
                "url": url,
            }

            return book_data

        except Exception as e:
            raise ValueError(f"Failed to extract book data: {e}")


class WebCrawler(LoggerMixin, AsyncContextManager):
    """Async web crawler for books.toscrape.com"""

    def __init__(self, session_id: Optional[str] = None):
        self.session_id = session_id or str(uuid.uuid4())
        self.session: Optional[aiohttp.ClientSession] = None
        self.extractor = BookExtractor()
        self.rate_limiter = RateLimiter(
            max_requests=settings.concurrent_requests, time_window=60.0  # 1 minute window
        )
        self.crawled_urls: Set[str] = set()
        self.failed_urls: List[str] = []
        self.crawl_session: Optional[CrawlSession] = None

    async def start(self) -> None:
        """Initialize the crawler session."""
        timeout = aiohttp.ClientTimeout(total=30)
        connector = aiohttp.TCPConnector(limit=settings.concurrent_requests)

        self.session = aiohttp.ClientSession(
            timeout=timeout,
            connector=connector,
            headers={"User-Agent": "FilersKeepers-Crawler/1.0 (Python/3.12)"},
        )

        # Initialize crawl session
        self.crawl_session = CrawlSession(
            session_id=self.session_id, start_time=get_utc_now(), status=CrawlSessionStatus.STARTED
        )

        self.log_info("Crawler session started", session_id=self.session_id)

    async def stop(self) -> None:
        """Close the crawler session."""
        if self.session:
            await self.session.close()

        if self.crawl_session:
            self.crawl_session.end_time = get_utc_now()
            self.crawl_session.status = CrawlSessionStatus.COMPLETED

        self.log_info("Crawler session ended", session_id=self.session_id)

    @async_retry(max_attempts=settings.retry_attempts, delay=settings.retry_delay)
    async def fetch_page(self, url: str) -> Optional[str]:
        """Fetch a single page with retry logic."""
        await self.rate_limiter.acquire()

        try:
            self.log_debug("Fetching page", url=url)

            async with self.session.get(url) as response:
                response.raise_for_status()
                content = await response.text()

                self.log_debug("Page fetched successfully", url=url, size=len(content))
                return content

        except aiohttp.ClientError as e:
            self.log_error("Failed to fetch page", url=url, error=str(e))
            self.failed_urls.append(url)
            raise

    def extract_book_urls(self, html: str, base_url: str) -> List[str]:
        """Extract book URLs from a catalog page."""
        soup = BeautifulSoup(html, "lxml")
        book_urls = []

        # Find all book links
        book_links = soup.find_all("h3")
        for h3 in book_links:
            link = h3.find("a")
            if link and link.get("href"):
                book_url = urljoin(base_url, link["href"])
                book_urls.append(book_url)

        return book_urls

    def extract_next_page_url(self, html: str, base_url: str) -> Optional[str]:
        """Extract next page URL from pagination."""
        soup = BeautifulSoup(html, "lxml")

        next_link = soup.find("li", class_="next")
        if next_link:
            link = next_link.find("a")
            if link and link.get("href"):
                return urljoin(base_url, link["href"])

        return None

    async def crawl_book_page(self, url: str) -> Optional[BookCreate]:
        """Crawl a single book page."""
        try:
            html = await self.fetch_page(url)
            if not html:
                return None

            book_data = self.extractor.extract_book_data(html, url)
            if not book_data:
                self.log_warning("No book data extracted", url=url)
                return None

            # Create metadata
            metadata = BookMetadata(
                crawl_timestamp=get_utc_now(),
                source_url=url,
                last_modified=get_utc_now(),
                crawl_session_id=self.session_id,
                status="active",
            )

            # Create book with content hash
            book_create = BookCreate(
                **book_data,
                raw_html=html,
            )

            self.crawled_urls.add(url)

            if self.crawl_session:
                self.crawl_session.books_found += 1
                self.crawl_session.last_crawled_url = url

            self.log_info("Book extracted successfully", url=url, title=book_data.get("name"))
            return book_create

        except Exception as e:
            self.log_error("Failed to crawl book page", url=url, error=str(e))
            self.failed_urls.append(url)
            return None

    async def discover_book_urls(self, start_url: Optional[str] = None) -> List[str]:
        """Discover all book URLs by crawling catalog pages."""
        if not start_url:
            start_url = f"{settings.base_url}/catalogue/page-1.html"

        all_book_urls = []
        current_url = start_url
        page_num = 1

        self.log_info("Starting book URL discovery", start_url=start_url)

        while current_url:
            try:
                self.log_info("Crawling catalog page", page=page_num, url=current_url)

                html = await self.fetch_page(current_url)
                if not html:
                    break

                # Extract book URLs from this page
                book_urls = self.extract_book_urls(html, current_url)
                all_book_urls.extend(book_urls)

                self.log_info("Found books on page", page=page_num, count=len(book_urls))

                # Find next page URL
                next_url = self.extract_next_page_url(html, current_url)
                if next_url and next_url != current_url:
                    current_url = next_url
                    page_num += 1

                    # Add delay between pages
                    await asyncio.sleep(settings.request_delay)
                else:
                    break

            except Exception as e:
                self.log_error("Failed to crawl catalog page", page=page_num, error=str(e))
                break

        if self.crawl_session:
            self.crawl_session.total_pages = page_num
            self.crawl_session.pages_crawled = page_num

        self.log_info("Book URL discovery completed", total_urls=len(all_book_urls))
        return all_book_urls

    async def crawl_books_batch(
        self, book_urls: List[str], batch_size: int = 10
    ) -> List[BookCreate]:
        """Crawl books in batches to control concurrency."""
        all_books = []

        for i in range(0, len(book_urls), batch_size):
            batch = book_urls[i : i + batch_size]
            self.log_info(
                "Processing batch", batch_start=i + 1, batch_end=min(i + batch_size, len(book_urls))
            )

            # Create tasks for this batch
            tasks = [self.crawl_book_page(url) for url in batch]

            # Execute batch with concurrency control
            batch_results = await asyncio.gather(*tasks, return_exceptions=True)

            # Process results
            for result in batch_results:
                if isinstance(result, BookCreate):
                    all_books.append(result)
                elif isinstance(result, Exception):
                    self.log_error("Batch task failed", error=str(result))

            # Add delay between batches
            if i + batch_size < len(book_urls):
                await asyncio.sleep(settings.request_delay)

        self.log_info("Batch crawling completed", total_books=len(all_books))
        return all_books

    async def crawl_all_books(self, resume_from_url: Optional[str] = None) -> List[BookCreate]:
        """Main method to crawl all books from the site."""
        try:
            if self.crawl_session:
                self.crawl_session.status = CrawlSessionStatus.RUNNING

            # Discover all book URLs
            book_urls = await self.discover_book_urls(resume_from_url)

            if not book_urls:
                self.log_warning("No book URLs discovered")
                return []

            # Crawl all books in batches
            books = await self.crawl_books_batch(book_urls, settings.concurrent_requests)

            if self.crawl_session:
                self.crawl_session.books_found = len(books)
                self.crawl_session.status = CrawlSessionStatus.COMPLETED

            self.log_info(
                "Crawling completed successfully",
                total_books=len(books),
                failed_urls=len(self.failed_urls),
            )

            return books

        except Exception as e:
            self.log_error("Crawling failed", error=str(e))
            if self.crawl_session:
                self.crawl_session.status = CrawlSessionStatus.FAILED
                self.crawl_session.errors.append(str(e))
            raise

    def get_crawl_stats(self) -> Dict[str, Any]:
        """Get crawling statistics."""
        return {
            "session_id": self.session_id,
            "crawled_urls": len(self.crawled_urls),
            "failed_urls": len(self.failed_urls),
            "crawl_session": self.crawl_session.dict() if self.crawl_session else None,
        }
