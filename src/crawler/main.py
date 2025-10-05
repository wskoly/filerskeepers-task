"""
Main crawler application entry point.
"""

import asyncio
import signal
import sys
from pathlib import Path
from typing import Optional

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from utilities.config import settings
from utilities.logging import setup_logging, get_logger
from utilities.database import init_database, close_database, get_database
from crawler.web_crawler import WebCrawler
from crawler.repository import BookRepository, CrawlSessionRepository


class CrawlerApp:
    """Main crawler application."""

    def __init__(self):
        self.logger = get_logger(__name__)
        self.crawler: Optional[WebCrawler] = None
        self.book_repo = None
        self.session_repo = None
        self.shutdown_event = asyncio.Event()

    async def setup(self) -> None:
        """Setup the application."""
        self.logger.info("Setting up crawler application")

        # Initialize database
        await init_database()

        # Initialize repositories with database instance
        database = get_database()
        self.book_repo = BookRepository(database)
        self.session_repo = CrawlSessionRepository(database)

        # Setup signal handlers
        if sys.platform != "win32":
            loop = asyncio.get_running_loop()
            for sig in (signal.SIGTERM, signal.SIGINT):
                loop.add_signal_handler(sig, self.signal_handler)

    def signal_handler(self) -> None:
        """Handle shutdown signals."""
        self.logger.info("Shutdown signal received")
        self.shutdown_event.set()

    async def run_crawl(self, resume_from_url: str = None) -> None:
        """Run a complete crawl session."""
        try:
            self.logger.info("Starting crawl session")

            # Create and start crawler
            self.crawler = WebCrawler()
            await self.crawler.start()

            # Save crawl session to database
            if self.crawler.crawl_session:
                await self.session_repo.create_session(self.crawler.crawl_session.session_id)

            # Crawl all books
            books = await self.crawler.crawl_all_books(resume_from_url)

            # Save books to database
            if books:
                self.logger.info(f"Saving {len(books)} books to database")
                stats = await self.book_repo.bulk_upsert_books(books)
                self.logger.info("Books saved", **stats)

            # Update crawl session stats
            if self.crawler.crawl_session:
                self.crawler.crawl_session.books_new = stats.get("created", 0)
                self.crawler.crawl_session.books_updated = stats.get("updated", 0)
                await self.session_repo.update_session(self.crawler.crawl_session)

            # Get and log final stats
            crawl_stats = self.crawler.get_crawl_stats()
            self.logger.info("Crawl completed successfully", **crawl_stats)

        except Exception as e:
            self.logger.error("Crawl failed", error=str(e))
            if self.crawler and self.crawler.crawl_session:
                from utilities.models import CrawlSessionStatus

                self.crawler.crawl_session.status = CrawlSessionStatus.FAILED
                self.crawler.crawl_session.errors.append(str(e))
                await self.session_repo.update_session(self.crawler.crawl_session)
            raise
        finally:
            if self.crawler:
                await self.crawler.stop()

    async def run(self) -> None:
        """Run the main application."""
        try:
            await self.setup()

            # Check if we should resume from last session
            resume_url = None
            if settings.debug:
                last_session = await self.session_repo.get_latest_session()
                if last_session is not None and last_session.last_crawled_url is not None:
                    from utilities.models import CrawlSessionStatus

                    if last_session.status in [
                        CrawlSessionStatus.FAILED,
                        CrawlSessionStatus.CANCELLED,
                    ]:
                        resume_url = last_session.last_crawled_url
                        self.logger.info("Resuming from last failed session", url=resume_url)

            # Run crawl
            await self.run_crawl(resume_url)

        except KeyboardInterrupt:
            self.logger.info("Crawl interrupted by user")
        except Exception as e:
            self.logger.error("Application failed", error=str(e))
            sys.exit(1)
        finally:
            await close_database()

    async def health_check(self) -> bool:
        """Perform a health check."""
        try:
            from utilities.database import db_manager

            return await db_manager.health_check()
        except Exception:
            return False


async def main():
    """Main entry point."""
    # Setup logging
    setup_logging()
    logger = get_logger(__name__)

    logger.info("Starting FilersKeepers Crawler", version="1.0.0")

    # Create and run app
    app = CrawlerApp()
    await app.run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nCrawler interrupted by user")
        sys.exit(0)
    except Exception as e:
        print(f"Failed to start crawler: {e}")
        sys.exit(1)
