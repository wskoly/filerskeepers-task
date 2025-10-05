"""
Database connection and management utilities.
"""

import asyncio
from typing import Optional
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
import structlog

from .config import get_settings

logger = structlog.get_logger()


class DatabaseManager:
    """Manages MongoDB connections and operations."""

    def __init__(self):
        self.client: Optional[AsyncIOMotorClient] = None
        self.database: Optional[AsyncIOMotorDatabase] = None
        self.settings = get_settings()

    async def connect(self) -> None:
        """Connect to MongoDB."""
        try:
            self.client = AsyncIOMotorClient(self.settings.mongodb_url)
            self.database = self.client[self.settings.mongodb_database]

            # Test connection
            await self.client.admin.command("ping")
            logger.info(
                "Connected to MongoDB successfully", database=self.settings.mongodb_database
            )
        except Exception as e:
            logger.error("Failed to connect to MongoDB", error=str(e))
            raise

    async def disconnect(self) -> None:
        """Disconnect from MongoDB."""
        if self.client:
            self.client.close()
            logger.info("Disconnected from MongoDB")

    def get_database(self) -> AsyncIOMotorDatabase:
        """Get the database instance."""
        if self.database is None:
            raise RuntimeError("Database not connected. Call connect() first.")
        return self.database


# Global database manager
db_manager = DatabaseManager()


async def init_database() -> None:
    """Initialize database connection."""
    await db_manager.connect()


async def close_database() -> None:
    """Close database connection."""
    await db_manager.disconnect()


def get_database() -> AsyncIOMotorDatabase:
    """Get the database instance."""
    return db_manager.get_database()
