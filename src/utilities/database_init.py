"""
Database initialization and setup utilities.
"""

import asyncio
from typing import List

import structlog
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import IndexModel

from src.utilities.config import get_settings

logger = structlog.get_logger()


class DatabaseInitializer:
    """Initialize MongoDB database with proper indexes and collections."""

    def __init__(self, mongodb_url: str, database_name: str):
        self.mongodb_url = mongodb_url
        self.database_name = database_name
        self.client: AsyncIOMotorClient = None
        self.database = None

    async def connect(self) -> None:
        """Connect to MongoDB."""
        try:
            self.client = AsyncIOMotorClient(self.mongodb_url)
            self.database = self.client[self.database_name]

            # Test connection
            await self.client.admin.command("ping")
            logger.info("Connected to MongoDB successfully", database=self.database_name)
        except Exception as e:
            logger.error("Failed to connect to MongoDB", error=str(e))
            raise

    async def disconnect(self) -> None:
        """Disconnect from MongoDB."""
        if self.client:
            self.client.close()
            logger.info("Disconnected from MongoDB")

    async def create_indexes(self) -> None:
        """Create all necessary indexes for efficient querying."""
        logger.info("Creating database indexes...")

        # Books collection indexes
        books_indexes = [
            IndexModel([("url", 1)], unique=True),
            IndexModel([("category", 1)]),
            IndexModel([("rating", 1)]),
            IndexModel([("price_excluding_tax", 1)]),
            IndexModel([("availability.in_stock", 1)]),
            IndexModel([("metadata.crawl_timestamp", 1)]),
            IndexModel([("content_hash", 1)]),
            IndexModel([("name", "text"), ("description", "text")]),  # Text search
        ]

        # Change logs indexes
        change_logs_indexes = [
            IndexModel([("book_id", 1)]),
            IndexModel([("change_type", 1)]),
            IndexModel([("timestamp", 1)]),
            IndexModel([("book_id", 1), ("timestamp", -1)]),  # Compound index
        ]

        # Crawl sessions indexes
        crawl_sessions_indexes = [
            IndexModel([("start_time", 1)]),
            IndexModel([("status", 1)]),
            IndexModel([("session_id", 1)], unique=True),
        ]

        try:
            # Create indexes for each collection
            await self.database.books.create_indexes(books_indexes)
            await self.database.change_logs.create_indexes(change_logs_indexes)
            await self.database.crawl_sessions.create_indexes(crawl_sessions_indexes)

            logger.info("Database indexes created successfully")
        except Exception as e:
            logger.error("Failed to create indexes", error=str(e))
            raise

    async def create_collections(self) -> None:
        """Create collections if they don't exist."""
        collections = ["books", "change_logs", "crawl_sessions"]

        existing_collections = await self.database.list_collection_names()

        for collection in collections:
            if collection not in existing_collections:
                await self.database.create_collection(collection)
                logger.info("Created collection", collection=collection)
            else:
                logger.info("Collection already exists", collection=collection)

    async def initialize(self) -> None:
        """Initialize the database with collections and indexes."""
        try:
            await self.connect()
            await self.create_collections()
            await self.create_indexes()
            await self.create_default_admin()
            logger.info("Database initialization completed successfully")
        except Exception as e:
            logger.error("Database initialization failed", error=str(e))
            raise
        finally:
            await self.disconnect()

    async def create_default_admin(self) -> None:
        """Create default admin user if none exists."""
        try:
            from src.api.auth import AuthManager
            from src.utilities.config import get_settings

            settings = get_settings()
            auth_manager = AuthManager(self.database)

            # Check if any admin users exist
            admin_collection = self.database.admin_users
            existing_admin = await admin_collection.find_one({})

            if not existing_admin:
                logger.info("No admin users found, creating default admin user")

                admin_user = await auth_manager.create_admin_user(
                    username=settings.default_admin_username,
                    email=settings.default_admin_email,
                    password=settings.default_admin_password,
                    full_name=settings.default_admin_fullname,
                    is_superuser=True,
                )

                logger.info(
                    "Default admin user created successfully",
                    username=admin_user.username,
                    email=admin_user.email,
                )
            else:
                logger.info("Admin users already exist, skipping default admin creation")

        except Exception as e:
            logger.error("Failed to create default admin user", error=str(e))
            # Don't raise the error, as this is not critical for database initialization
            pass


async def init_database() -> None:
    """Initialize database with proper setup."""
    settings = get_settings()

    initializer = DatabaseInitializer(
        mongodb_url=settings.mongodb_url, database_name=settings.mongodb_database
    )

    await initializer.initialize()


if __name__ == "__main__":
    asyncio.run(init_database())
