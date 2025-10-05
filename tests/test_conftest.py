"""
Test configuration and fixtures.
"""

import asyncio
import pytest
import pytest_asyncio
from motor.motor_asyncio import AsyncIOMotorClient
from httpx import AsyncClient

from src.utilities.config import get_settings
from src.api.main import app


@pytest_asyncio.fixture
async def async_client():
    """Create async HTTP client for testing API endpoints."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        yield client


@pytest_asyncio.fixture
async def mongodb_client():
    """Create MongoDB client for testing database operations."""
    settings = get_settings()
    client = AsyncIOMotorClient(settings.MONGODB_URL)
    yield client
    client.close()


@pytest_asyncio.fixture
async def test_database(mongodb_client):
    """Create test database and clean up after tests."""
    test_db_name = "filerskeepers_test"
    database = mongodb_client[test_db_name]

    yield database

    # Cleanup: drop test database after tests
    await mongodb_client.drop_database(test_db_name)


@pytest.fixture
def sample_book_data():
    """Sample book data for testing."""
    return {
        "name": "Test Book",
        "description": "A test book description",
        "category": "Fiction",
        "price_including_tax": 25.99,
        "price_excluding_tax": 23.99,
        "availability": {"in_stock": True, "quantity": 5},
        "reviews_count": 10,
        "image_url": "https://example.com/book.jpg",
        "rating": 4,
        "url": "https://books.toscrape.com/test-book.html",
    }


@pytest.fixture
def api_headers():
    """Headers with valid API key for testing."""
    return {"X-API-Key": "test-api-key-12345"}
