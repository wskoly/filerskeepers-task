"""
Test configuration and fixtures.
"""

import pytest
import asyncio
from typing import AsyncGenerator
import os
import sys
from pathlib import Path

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from utilities.database import db_manager
from utilities.config import settings
from utilities.logging import setup_logging


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session", autouse=True)
async def setup_test_environment():
    """Setup test environment."""
    # Setup logging
    setup_logging()

    # Override database name for testing
    os.environ["MONGODB_DATABASE"] = "filerskeepers_test"

    yield

    # Cleanup after all tests
    try:
        await db_manager.database.drop_database("filerskeepers_test")
    except:
        pass


@pytest.fixture
async def db_session():
    """Database session for tests."""
    await db_manager.connect()
    yield db_manager.database

    # Clean up collections after each test
    collections = await db_manager.database.list_collection_names()
    for collection_name in collections:
        await db_manager.database[collection_name].delete_many({})


@pytest.fixture
def sample_book_data():
    """Sample book data for testing."""
    from datetime import datetime

    return {
        "name": "Test Book",
        "description": "A test book description",
        "category": "Fiction",
        "price_including_tax": 25.99,
        "price_excluding_tax": 21.66,
        "availability": {
            "in_stock": True,
            "quantity": 10,
            "status_text": "In stock (10 available)",
        },
        "number_of_reviews": 5,
        "image_url": "https://example.com/image.jpg",
        "rating": "Four",
        "url": "https://books.toscrape.com/catalogue/test-book_1/index.html",
        "content_hash": "a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8s9t0u1v2w3x4y5z6a7b8c9d0e1f2",
        "metadata": {
            "crawl_timestamp": datetime.now(),
            "source_url": "https://books.toscrape.com/catalogue/test-book_1/index.html",
            "last_modified": datetime.now(),
            "crawl_session_id": "test_session_123",
            "status": "active",
        },
    }


@pytest.fixture
def sample_html():
    """Sample HTML content for testing."""
    return """
    <html>
        <head><title>Test Book</title></head>
        <body>
            <div class="container-fluid page">
                <div class="page_inner">
                    <section>
                        <div class="col-sm-6 product_main">
                            <h1>Test Book</h1>
                            <p class="star-rating Four">
                                <i class="icon-star"></i>
                            </p>
                            <p class="price_color">£25.99</p>
                            <p class="instock availability">
                                <i class="icon-ok"></i>
                                In stock (10 available)
                            </p>
                            <table class="table table-striped">
                                <tr>
                                    <th>Price (excl. tax)</th>
                                    <td>£21.66</td>
                                </tr>
                                <tr>
                                    <th>Price (incl. tax)</th>
                                    <td>£25.99</td>
                                </tr>
                                <tr>
                                    <th>Number of reviews</th>
                                    <td>5</td>
                                </tr>
                            </table>
                        </div>
                        <div id="product_description" class="col-sm-6">
                            <p>A test book description</p>
                        </div>
                        <div id="product_gallery">
                            <img src="../../media/cache/test.jpg" alt="Test Book">
                        </div>
                    </section>
                </div>
            </div>
        </body>
    </html>
    """
