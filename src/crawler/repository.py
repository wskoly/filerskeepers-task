"""
Repository classes for database operations using Motor directly.
"""

import asyncio
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime, timedelta
from bson import ObjectId
from pymongo import ASCENDING, DESCENDING

from src.utilities.models import (
    Book,
    BookCreate,
    BookUpdate,
    BookFilter,
    ChangeLog,
    CrawlSession,
    ChangeType,
    PaginatedResponse,
    PaginationParams,
    AvailabilityStatus,
    BookMetadata,
)
from src.utilities.database import get_database
from src.utilities.logging import LoggerMixin
from src.utilities.helpers import generate_content_hash, get_utc_now


class BookRepository(LoggerMixin):
    """Repository for book database operations."""

    def __init__(self, database=None):
        super().__init__()
        self.database = database

    async def _get_collection(self):
        """Get the books collection."""
        if self.database is None:
            self.database = get_database()
        return self.database.books

    async def create_book(self, book_data: BookCreate) -> Book:
        """Create a new book."""
        try:
            collection = await self._get_collection()  # Generate content hash
            availability_dict = (
                book_data.availability.model_dump()
                if hasattr(book_data.availability, "model_dump")
                else (
                    book_data.availability.dict()
                    if hasattr(book_data.availability, "dict")
                    else (
                        book_data.availability
                        if isinstance(book_data.availability, dict)
                        else {
                            "in_stock": getattr(book_data.availability, "in_stock", False),
                            "quantity": getattr(book_data.availability, "quantity", None),
                            "status_text": getattr(
                                book_data.availability,
                                "status_text",
                                str(book_data.availability),
                            ),
                        }
                    )
                )
            )

            # Create data dict for hash generation
            hash_data = {
                "name": book_data.name,
                "description": book_data.description,
                "category": book_data.category,
                "price_including_tax": book_data.price_including_tax,
                "price_excluding_tax": book_data.price_excluding_tax,
                "availability": availability_dict,
                "number_of_reviews": book_data.number_of_reviews,
                "rating": book_data.rating.value if book_data.rating else None,
            }
            content_hash = generate_content_hash(hash_data)

            # Create book document
            book_doc = {
                "name": book_data.name,
                "url": book_data.url,
                "category": book_data.category,
                "rating": book_data.rating.value if book_data.rating else None,
                "price_including_tax": book_data.price_including_tax,
                "price_excluding_tax": book_data.price_excluding_tax,
                "availability": availability_dict,
                "description": book_data.description,
                "number_of_reviews": book_data.number_of_reviews,
                "image_url": str(book_data.image_url) if book_data.image_url else None,
                "content_hash": content_hash,
                "raw_html": book_data.raw_html,
                "metadata": {
                    "crawl_timestamp": get_utc_now(),
                    "source_url": book_data.url,
                    "last_modified": get_utc_now(),
                    "crawl_session_id": None,
                    "status": "active",
                },
            }

            # Insert the book
            result = await collection.insert_one(book_doc)
            book_doc["_id"] = result.inserted_id

            # Convert metadata dict to BookMetadata object for Book model
            metadata_obj = BookMetadata(**book_doc["metadata"])
            book_doc["metadata"] = metadata_obj

            # Convert availability dict to AvailabilityStatus object for Book model
            availability_obj = AvailabilityStatus(**book_doc["availability"])
            book_doc["availability"] = availability_obj

            # Convert to Book model
            book = Book(**book_doc)

            self.log_info("Book created", book_id=str(result.inserted_id), url=book_data.url)
            return book

        except Exception as e:
            self.log_error("Failed to create book", url=book_data.url, error=str(e))
            raise

    async def get_book_by_id(self, book_id: str) -> Optional[Book]:
        """Get a book by its ID."""
        try:
            collection = await self._get_collection()
            book_doc = await collection.find_one({"_id": ObjectId(book_id)})

            if book_doc:
                return Book(**book_doc)
            return None

        except Exception as e:
            self.log_error("Failed to get book by ID", book_id=book_id, error=str(e))
            return None

    async def get_book_by_url(self, url: str) -> Optional[Book]:
        """Get a book by its URL."""
        try:
            collection = await self._get_collection()
            book_doc = await collection.find_one({"url": url})

            if book_doc:
                return Book(**book_doc)
            return None

        except Exception as e:
            self.log_error("Failed to get book by URL", url=url, error=str(e))
            return None

    async def update_book(self, book_id: str, update_data: BookUpdate) -> Optional[Book]:
        """Update a book."""
        try:
            collection = await self._get_collection()

            # Build update document
            update_doc = {}
            if update_data.title is not None:
                update_doc["title"] = update_data.title
            if update_data.price_including_tax is not None:
                update_doc["price_including_tax"] = update_data.price_including_tax
            if update_data.price_excluding_tax is not None:
                update_doc["price_excluding_tax"] = update_data.price_excluding_tax
            if update_data.availability is not None:
                update_doc["availability"] = {
                    "status": update_data.availability.status.value,
                    "in_stock": update_data.availability.in_stock,
                    "quantity": update_data.availability.quantity,
                }
            if update_data.product_description is not None:
                update_doc["product_description"] = update_data.product_description
            if update_data.image_urls is not None:
                update_doc["image_urls"] = update_data.image_urls

            # Update metadata
            update_doc["metadata.last_updated"] = get_utc_now()

            # Update content hash if data changed
            if any([update_data.title, update_data.price_including_tax, update_data.availability]):
                # Get current book to calculate new hash
                current_book = await self.get_book_by_id(book_id)
                if current_book:
                    new_title = update_data.title or current_book.title
                    new_price = update_data.price_including_tax or current_book.price_including_tax
                    new_availability = update_data.availability or current_book.availability
                    update_doc["content_hash"] = generate_content_hash(
                        f"{new_title}{new_price}{new_availability.in_stock}"
                    )

            # Perform update
            result = await collection.update_one({"_id": ObjectId(book_id)}, {"$set": update_doc})

            if result.modified_count > 0:
                return await self.get_book_by_id(book_id)
            return None

        except Exception as e:
            self.log_error("Failed to update book", book_id=book_id, error=str(e))
            raise

    async def list_books(
        self, filters: Optional[BookFilter] = None, pagination: Optional[PaginationParams] = None
    ) -> PaginatedResponse[Book]:
        """List books with optional filtering and pagination."""
        try:
            collection = await self._get_collection()

            # Build query
            query = {}
            if filters:
                if filters.category:
                    query["category"] = {"$regex": filters.category, "$options": "i"}
                if filters.rating is not None:
                    query["rating"] = {"$gte": filters.rating.value}
                if filters.min_price is not None:
                    query["price_including_tax"] = {"$gte": filters.min_price}
                if filters.max_price is not None:
                    if "price_including_tax" in query:
                        query["price_including_tax"]["$lte"] = filters.max_price
                    else:
                        query["price_including_tax"] = {"$lte": filters.max_price}
                if filters.in_stock is not None:
                    query["availability.in_stock"] = filters.in_stock

            # Get total count
            total = await collection.count_documents(query)

            # Apply pagination
            skip = 0
            limit = 50
            if pagination:
                skip = (pagination.page - 1) * pagination.size
                limit = pagination.size

            # Execute query
            if filters and filters.sort_by:
                sort_direction = ASCENDING if filters.sort_order == "asc" else DESCENDING

                # Special handling for rating - need to convert text to numeric order
                if filters.sort_by == "rating":
                    # Use aggregation pipeline for custom rating sort
                    pipeline = [
                        {"$match": query},
                        {
                            "$addFields": {
                                "rating_numeric": {
                                    "$switch": {
                                        "branches": [
                                            {"case": {"$eq": ["$rating", "One"]}, "then": 1},
                                            {"case": {"$eq": ["$rating", "Two"]}, "then": 2},
                                            {"case": {"$eq": ["$rating", "Three"]}, "then": 3},
                                            {"case": {"$eq": ["$rating", "Four"]}, "then": 4},
                                            {"case": {"$eq": ["$rating", "Five"]}, "then": 5},
                                        ],
                                        "default": 0,
                                    }
                                }
                            }
                        },
                        {"$sort": {"rating_numeric": sort_direction}},
                        {"$skip": skip},
                        {"$limit": limit},
                    ]

                    cursor = collection.aggregate(pipeline)
                    books = []
                    async for book_doc in cursor:
                        # Remove the temporary rating_numeric field
                        book_doc.pop("rating_numeric", None)
                        books.append(Book(**book_doc))
                else:
                    # Regular sorting for other fields
                    cursor = collection.find(query).skip(skip).limit(limit)

                    # Map API sort field names to database field names
                    sort_field_mapping = {
                        "price": "price_including_tax",
                        "reviews": "number_of_reviews",
                        "name": "name",  # Name sorts lexicographically by default
                    }

                    db_sort_field = sort_field_mapping.get(filters.sort_by, filters.sort_by)
                    cursor = cursor.sort(db_sort_field, sort_direction)

                    books = []
                    async for book_doc in cursor:
                        books.append(Book(**book_doc))
            else:
                # No sorting - regular query
                cursor = collection.find(query).skip(skip).limit(limit)
                books = []
                async for book_doc in cursor:
                    books.append(Book(**book_doc))

            return PaginatedResponse(
                items=books,
                total=total,
                page=pagination.page if pagination else 1,
                limit=limit,
                pages=(total + limit - 1) // limit,
            )

        except Exception as e:
            self.log_error("Failed to list books", error=str(e))
            raise

    async def delete_book(self, book_id: str) -> bool:
        """Delete a book."""
        try:
            collection = await self._get_collection()
            result = await collection.delete_one({"_id": ObjectId(book_id)})
            return result.deleted_count > 0

        except Exception as e:
            self.log_error("Failed to delete book", book_id=book_id, error=str(e))
            return False

    async def get_all_book_urls(self) -> List[str]:
        """Get all book URLs from the database."""
        try:
            collection = await self._get_collection()
            cursor = collection.find({}, {"url": 1, "_id": 0})
            urls = []
            async for doc in cursor:
                urls.append(doc["url"])
            return urls

        except Exception as e:
            self.log_error("Failed to get all book URLs", error=str(e))
            return []

    async def bulk_upsert_books(self, books: List[BookCreate]) -> Dict[str, int]:
        """Bulk upsert books (insert new, update existing)."""
        try:
            collection = await self._get_collection()
            created = 0
            updated = 0

            for book_data in books:  # Check if book exists by URL
                existing = await collection.find_one({"url": book_data.url})

                if existing:
                    # Update existing book
                    availability_dict = (
                        book_data.availability.model_dump()
                        if hasattr(book_data.availability, "model_dump")
                        else (
                            book_data.availability.dict()
                            if hasattr(book_data.availability, "dict")
                            else (
                                book_data.availability
                                if isinstance(book_data.availability, dict)
                                else {
                                    "in_stock": getattr(book_data.availability, "in_stock", False),
                                    "quantity": getattr(book_data.availability, "quantity", None),
                                    "status_text": getattr(
                                        book_data.availability,
                                        "status_text",
                                        str(book_data.availability),
                                    ),
                                }
                            )
                        )
                    )

                    # Create data dict for hash generation
                    hash_data = {
                        "name": book_data.name,
                        "description": book_data.description,
                        "category": book_data.category,
                        "price_including_tax": book_data.price_including_tax,
                        "price_excluding_tax": book_data.price_excluding_tax,
                        "availability": availability_dict,
                        "number_of_reviews": book_data.number_of_reviews,
                        "rating": book_data.rating.value if book_data.rating else None,
                    }
                    content_hash = generate_content_hash(hash_data)

                    update_doc = {
                        "name": book_data.name,
                        "price_including_tax": book_data.price_including_tax,
                        "price_excluding_tax": book_data.price_excluding_tax,
                        "availability": availability_dict,
                        "description": book_data.description,
                        "number_of_reviews": book_data.number_of_reviews,
                        "image_url": str(book_data.image_url) if book_data.image_url else None,
                        "content_hash": content_hash,
                        "raw_html": book_data.raw_html,
                        "metadata.last_updated": get_utc_now(),
                    }

                    result = await collection.update_one(
                        {"_id": existing["_id"]}, {"$set": update_doc}
                    )

                    if result.modified_count > 0:
                        updated += 1
                else:
                    # Create new book
                    await self.create_book(book_data)
                    created += 1

            return {"created": created, "updated": updated}

        except Exception as e:
            self.log_error("Failed to bulk upsert books", error=str(e))
            return {"created": 0, "updated": 0}


class ChangeLogRepository(LoggerMixin):
    """Repository for change log operations."""

    def __init__(self, database=None):
        super().__init__()
        self.database = database

    async def _get_collection(self):
        """Get the change_logs collection."""
        if self.database is None:
            self.database = get_database()
        return self.database.change_logs

    async def create_change_log(
        self,
        book_id: str,
        change_type: ChangeType,
        book_url: str,
        description: str,
        old_value: Any = None,
        new_value: Any = None,
        field_name: str = None,
    ) -> ChangeLog:
        """Create a new change log entry."""
        try:
            collection = await self._get_collection()

            change_doc = {
                "book_id": book_id,
                "book_url": book_url,
                "change_type": change_type.value,
                "field_name": field_name,
                "old_value": old_value,
                "new_value": new_value,
                "description": description,
                "timestamp": get_utc_now(),
            }

            result = await collection.insert_one(change_doc)
            change_doc["_id"] = result.inserted_id

            return ChangeLog(**change_doc)

        except Exception as e:
            self.log_error("Failed to create change log", book_id=book_id, error=str(e))
            raise

    async def get_changes_for_book(self, book_id: str, limit: int = 100) -> List[ChangeLog]:
        """Get change history for a book."""
        try:
            collection = await self._get_collection()

            cursor = (
                collection.find({"book_id": book_id}).sort("timestamp", DESCENDING).limit(limit)
            )
            changes = []

            async for change_doc in cursor:
                changes.append(ChangeLog(**change_doc))

            return changes

        except Exception as e:
            self.log_error("Failed to get changes for book", book_id=book_id, error=str(e))
            return []

    async def get_recent_changes(
        self, days: int, pagination: Optional[PaginationParams] = None
    ) -> PaginatedResponse[ChangeLog]:
        """Get recent changes within the specified number of days."""
        try:
            from datetime import datetime, timedelta
            from ..utilities.models import PaginatedResponse

            collection = await self._get_collection()

            # Calculate date threshold
            now = datetime.utcnow()
            start_date = now - timedelta(days=days)

            # Build query for recent changes
            query = {"timestamp": {"$gte": start_date}}

            # Get total count
            total = await collection.count_documents(query)

            # Apply pagination
            skip = 0
            limit = 50
            if pagination:
                skip = (pagination.page - 1) * pagination.size
                limit = pagination.size

            # Execute query with sorting by timestamp (most recent first)
            cursor = collection.find(query).sort("timestamp", DESCENDING).skip(skip).limit(limit)

            changes = []
            async for change_doc in cursor:
                changes.append(ChangeLog(**change_doc))

            # Calculate total pages
            pages = (total + limit - 1) // limit if total > 0 else 0

            return PaginatedResponse[ChangeLog](
                items=changes,
                total=total,
                page=pagination.page if pagination else 1,
                limit=limit,
                pages=pages,
            )

        except Exception as e:
            self.log_error("Failed to get recent changes", days=days, error=str(e))
            # Return empty response on error
            return PaginatedResponse[ChangeLog](
                items=[],
                total=0,
                page=pagination.page if pagination else 1,
                limit=pagination.size if pagination else 50,
                pages=0,
            )


class CrawlSessionRepository(LoggerMixin):
    """Repository for crawl session operations."""

    def __init__(self, database=None):
        super().__init__()
        self.database = database

    async def _get_collection(self):
        """Get the crawl_sessions collection."""
        if self.database is None:
            self.database = get_database()
        return self.database.crawl_sessions

    async def create_session(self, session_id: str) -> CrawlSession:
        """Create a new crawl session."""
        try:
            collection = await self._get_collection()

            session_doc = {
                "session_id": session_id,
                "start_time": get_utc_now(),
                "status": "running",
                "pages_crawled": 0,
                "books_found": 0,
                "books_updated": 0,
                "errors": [],
            }

            result = await collection.insert_one(session_doc)
            session_doc["_id"] = result.inserted_id

            return CrawlSession(**session_doc)

        except Exception as e:
            self.log_error("Failed to create crawl session", session_id=session_id, error=str(e))
            raise

    async def update_session(self, session_id_or_object, **updates) -> Optional[CrawlSession]:
        """Update a crawl session."""
        try:
            collection = await self._get_collection()

            # Handle both session_id string and CrawlSession object
            if isinstance(session_id_or_object, str):
                session_id = session_id_or_object
                update_doc = {k: v for k, v in updates.items() if v is not None}
            else:
                # It's a CrawlSession object
                session_obj = session_id_or_object
                session_id = session_obj.session_id
                update_doc = {
                    "status": (
                        session_obj.status.value
                        if hasattr(session_obj.status, "value")
                        else session_obj.status
                    ),
                    "end_time": session_obj.end_time,
                    "pages_crawled": session_obj.pages_crawled,
                    "books_found": session_obj.books_found,
                    "books_new": getattr(session_obj, "books_new", 0),
                    "books_updated": getattr(session_obj, "books_updated", 0),
                    "errors": session_obj.errors,
                    "last_crawled_url": session_obj.last_crawled_url,
                }
                # Remove None values
                update_doc = {k: v for k, v in update_doc.items() if v is not None}

            if update_doc:
                result = await collection.update_one(
                    {"session_id": session_id}, {"$set": update_doc}
                )

                if result.modified_count > 0:
                    session_doc = await collection.find_one({"session_id": session_id})
                    if session_doc:
                        return CrawlSession(**session_doc)

            return None

        except Exception as e:
            self.log_error(
                "Failed to update crawl session", session_id=session_id_or_object, error=str(e)
            )
            return None

    async def get_session(self, session_id: str) -> Optional[CrawlSession]:
        """Get a crawl session by ID."""
        try:
            collection = await self._get_collection()
            session_doc = await collection.find_one({"session_id": session_id})

            if session_doc:
                return CrawlSession(**session_doc)
            return None

        except Exception as e:
            self.log_error("Failed to get crawl session", session_id=session_id, error=str(e))
            return None

    async def get_latest_session(self) -> Optional[CrawlSession]:
        """Get the most recent crawl session."""
        try:
            collection = await self._get_collection()
            session_doc = await collection.find_one(sort=[("start_time", DESCENDING)])

            if session_doc:
                return CrawlSession(**session_doc)
            return None

        except Exception as e:
            self.log_error("Failed to get latest crawl session", error=str(e))
            return None
