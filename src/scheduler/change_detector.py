"""
Change detection system for monitoring book updates.
"""

import asyncio
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime, timedelta

from src.utilities.logging import LoggerMixin
from src.utilities.helpers import generate_content_hash, get_utc_now
from src.utilities.models import (
    Book,
    BookCreate,
    ChangeType,
    ChangeLog,
    BookMetadata,
    AvailabilityStatus,
)
from src.crawler.repository import BookRepository, ChangeLogRepository
from src.crawler.web_crawler import WebCrawler


class ChangeDetector(LoggerMixin):
    """Detects changes in book data and logs them."""

    def __init__(self):
        self.book_repo = None
        self.change_repo = None

    async def _ensure_repos(self):
        """Ensure repositories are initialized with database connection."""
        if self.book_repo is None:
            from src.utilities.database import db_manager

            if db_manager.database is None:
                await db_manager.connect()
            self.book_repo = BookRepository(db_manager.database)
            self.change_repo = ChangeLogRepository(db_manager.database)

    def compare_books(self, old_book: Book, new_book_data: BookCreate) -> List[Dict[str, Any]]:
        """Compare old and new book data and return list of changes."""
        changes = []

        # Compare name
        if old_book.name != new_book_data.name:
            changes.append(
                {
                    "field": "name",
                    "change_type": ChangeType.OTHER_CHANGE,
                    "old_value": old_book.name,
                    "new_value": new_book_data.name,
                    "description": f"Book name changed from '{old_book.name}' to '{new_book_data.name}'",
                }
            )

        # Compare description
        if old_book.description != new_book_data.description:
            changes.append(
                {
                    "field": "description",
                    "change_type": ChangeType.DESCRIPTION_CHANGE,
                    "old_value": old_book.description,
                    "new_value": new_book_data.description,
                    "description": "Book description changed",
                }
            )

        # Compare category
        if old_book.category != new_book_data.category:
            changes.append(
                {
                    "field": "category",
                    "change_type": ChangeType.OTHER_CHANGE,
                    "old_value": old_book.category,
                    "new_value": new_book_data.category,
                    "description": f"Category changed from '{old_book.category}' to '{new_book_data.category}'",
                }
            )

        # Compare prices
        if abs(old_book.price_including_tax - new_book_data.price_including_tax) > 0.01:
            changes.append(
                {
                    "field": "price_including_tax",
                    "change_type": ChangeType.PRICE_CHANGE,
                    "old_value": old_book.price_including_tax,
                    "new_value": new_book_data.price_including_tax,
                    "description": f"Price (incl. tax) changed from £{old_book.price_including_tax:.2f} to £{new_book_data.price_including_tax:.2f}",
                }
            )

        if abs(old_book.price_excluding_tax - new_book_data.price_excluding_tax) > 0.01:
            changes.append(
                {
                    "field": "price_excluding_tax",
                    "change_type": ChangeType.PRICE_CHANGE,
                    "old_value": old_book.price_excluding_tax,
                    "new_value": new_book_data.price_excluding_tax,
                    "description": f"Price (excl. tax) changed from £{old_book.price_excluding_tax:.2f} to £{new_book_data.price_excluding_tax:.2f}",
                }
            )

        # Compare availability
        if (
            old_book.availability.in_stock != new_book_data.availability.in_stock
            or old_book.availability.quantity != new_book_data.availability.quantity
        ):
            changes.append(
                {
                    "field": "availability",
                    "change_type": ChangeType.AVAILABILITY_CHANGE,
                    "old_value": old_book.availability.dict(),
                    "new_value": new_book_data.availability.dict(),
                    "description": f"Availability changed from '{old_book.availability.status_text}' to '{new_book_data.availability.status_text}'",
                }
            )

        # Compare number of reviews
        if old_book.number_of_reviews != new_book_data.number_of_reviews:
            changes.append(
                {
                    "field": "number_of_reviews",
                    "change_type": ChangeType.OTHER_CHANGE,
                    "old_value": old_book.number_of_reviews,
                    "new_value": new_book_data.number_of_reviews,
                    "description": f"Number of reviews changed from {old_book.number_of_reviews} to {new_book_data.number_of_reviews}",
                }
            )

        # Compare rating
        if old_book.rating != new_book_data.rating:
            changes.append(
                {
                    "field": "rating",
                    "change_type": ChangeType.RATING_CHANGE,
                    "old_value": old_book.rating,
                    "new_value": new_book_data.rating,
                    "description": f"Rating changed from {old_book.rating} to {new_book_data.rating}",
                }
            )

        # Compare image URL
        if old_book.image_url != new_book_data.image_url:
            changes.append(
                {
                    "field": "image_url",
                    "change_type": ChangeType.OTHER_CHANGE,
                    "old_value": old_book.image_url,
                    "new_value": new_book_data.image_url,
                    "description": "Book cover image URL changed",
                }
            )

        return changes

    async def detect_changes(self, new_books_data: List[BookCreate]) -> Dict[str, Any]:
        """Detect changes between current and new book data."""
        await self._ensure_repos()

        stats = {
            "new_books": 0,
            "updated_books": 0,
            "removed_books": 0,
            "total_changes": 0,
            "changes_by_type": {},
        }

        try:
            # Get existing book URLs
            existing_urls = set(await self.book_repo.get_all_book_urls())
            new_urls = set([book.url for book in new_books_data])

            # Detect removed books
            removed_urls = existing_urls - new_urls
            for url in removed_urls:
                old_book = await self.book_repo.get_book_by_url(url)
                if old_book:
                    await self.change_repo.create_change_log(
                        book_id=str(old_book.id),
                        book_url=url,
                        change_type=ChangeType.BOOK_REMOVED,
                        field_name="status",
                        old_value="available",
                        new_value="removed",
                        description=f"Book '{old_book.name}' was removed from the site",
                    )
                    stats["removed_books"] += 1
                    stats["total_changes"] += 1

            # Process new and updated books
            for book_data in new_books_data:
                existing_book = await self.book_repo.get_book_by_url(book_data.url)

                if not existing_book:
                    # New book
                    stats["new_books"] += 1
                    await self.change_repo.create_change_log(
                        book_id="new",
                        book_url=book_data.url,
                        change_type=ChangeType.NEW_BOOK,
                        field_name="book",
                        new_value={"name": book_data.name, "category": book_data.category},
                        description=f"New book '{book_data.name}' added in category '{book_data.category}'",
                    )
                    stats["total_changes"] += 1

                    # Update stats by type
                    if ChangeType.NEW_BOOK not in stats["changes_by_type"]:
                        stats["changes_by_type"][ChangeType.NEW_BOOK] = 0
                    stats["changes_by_type"][ChangeType.NEW_BOOK] += 1

                else:
                    # Check if book content changed
                    new_hash = generate_content_hash(book_data.dict())
                    if new_hash != existing_book.content_hash:
                        # Book updated
                        stats["updated_books"] += 1

                        # Detect specific changes
                        changes = self.compare_books(existing_book, book_data)

                        for change in changes:
                            await self.change_repo.create_change_log(
                                book_id=str(existing_book.id),
                                book_url=book_data.url,
                                change_type=change["change_type"],
                                field_name=change["field"],
                                old_value=change["old_value"],
                                new_value=change["new_value"],
                                description=change["description"],
                            )
                            stats["total_changes"] += 1

                            # Update stats by type
                            change_type = change["change_type"]
                            if change_type not in stats["changes_by_type"]:
                                stats["changes_by_type"][change_type] = 0
                            stats["changes_by_type"][change_type] += 1

            self.log_info("Change detection completed", **stats)
            return stats

        except Exception as e:
            self.log_error("Change detection failed", error=str(e))
            raise

    async def generate_change_report(self, days: int = 1) -> Dict[str, Any]:
        """Generate a change report for the specified number of days."""
        try:
            # Ensure repositories are initialized
            await self._ensure_repos()

            from src.utilities.models import PaginationParams

            # Get recent changes
            pagination = PaginationParams(page=1, size=100)  # Get up to 100 changes (max allowed)
            changes_response = await self.change_repo.get_recent_changes(days, pagination)
            changes = changes_response.items

            # Group changes by type
            changes_by_type = {}
            changes_by_book = {}

            for change in changes:
                # By type
                change_type = change.change_type
                if change_type not in changes_by_type:
                    changes_by_type[change_type] = []
                changes_by_type[change_type].append(change)

                # By book
                book_id = change.book_id
                if book_id not in changes_by_book:
                    changes_by_book[book_id] = []
                changes_by_book[book_id].append(change)

            report = {
                "period_days": days,
                "report_generated": get_utc_now().isoformat(),
                "total_changes": len(changes),
                "changes_by_type": {
                    str(change_type): len(change_list)
                    for change_type, change_list in changes_by_type.items()
                },
                "books_affected": len(changes_by_book),
                "recent_changes": [
                    {
                        "timestamp": change.timestamp.isoformat(),
                        "book_url": change.book_url,
                        "change_type": str(change.change_type),
                        "description": change.description,
                    }
                    for change in changes[:50]  # Limit to 50 most recent
                ],
            }

            self.log_info("Change report generated", period_days=days, total_changes=len(changes))

            return report

        except Exception as e:
            self.log_error("Failed to generate change report", error=str(e))
            raise

    async def generate_daily_report(self, days: int = 1) -> Dict[str, Any]:
        """Generate daily report - alias for generate_change_report."""
        return await self.generate_change_report(days)


class ChangeMonitor(LoggerMixin):
    """Monitors the website for changes and updates the database."""

    def __init__(self):
        self.detector = ChangeDetector()
        self.book_repo = None

    async def _ensure_repos(self):
        """Ensure repositories are initialized with database connection."""
        if self.book_repo is None:
            from src.utilities.database import db_manager

            if db_manager.database is None:
                await db_manager.connect()
            self.book_repo = BookRepository(db_manager.database)

    async def run_change_detection(self) -> Dict[str, Any]:
        """Run a complete change detection cycle."""
        try:
            self.log_info("Starting change detection cycle")

            # Ensure repositories are initialized
            await self._ensure_repos()

            # Crawl current site data
            crawler = WebCrawler()
            await crawler.start()

            try:
                # Get current books from the site
                current_books = await crawler.crawl_all_books()

                if not current_books:
                    self.log_warning("No books found during crawl")
                    return {"error": "No books found during crawl"}

                # Detect changes
                change_stats = await self.detector.detect_changes(current_books)

                # Update database with new data
                upsert_stats = await self.book_repo.bulk_upsert_books(current_books)

                # Combine stats
                final_stats = {
                    **change_stats,
                    "database_stats": upsert_stats,
                    "cycle_completed": get_utc_now().isoformat(),
                }

                self.log_info("Change detection cycle completed", **final_stats)
                return final_stats

            finally:
                await crawler.stop()

        except Exception as e:
            self.log_error("Change detection cycle failed", error=str(e))
            raise

    async def run_daily_report(self) -> Dict[str, Any]:
        """Generate and return a daily change report."""
        try:
            self.log_info("Generating daily change report")
            report = await self.detector.generate_change_report(days=1)
            self.log_info("Daily change report generated")
            return report
        except Exception as e:
            self.log_error("Failed to generate daily report", error=str(e))
            raise
