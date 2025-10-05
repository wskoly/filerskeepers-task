"""
Tests for the Book data models and validation.
"""

import pytest
from pydantic import ValidationError

from src.utilities.models import Book, AvailabilityStatus, BookMetadata


class TestBookModels:
    """Test Book Pydantic models."""

    def test_book_availability_valid(self):
        """Test valid book availability creation."""
        availability = AvailabilityStatus(
            in_stock=True, quantity=5, status_text="In stock (5 available)"
        )
        assert availability.in_stock is True
        assert availability.quantity == 5
        assert availability.status_text == "In stock (5 available)"

    def test_book_availability_out_of_stock(self):
        """Test out of stock book availability."""
        availability = AvailabilityStatus(in_stock=False, quantity=0, status_text="Out of stock")
        assert availability.in_stock is False
        assert availability.quantity == 0
        assert availability.status_text == "Out of stock"

    def test_book_metadata_creation(self):
        """Test book metadata creation."""
        from datetime import datetime

        timestamp = datetime.now()
        metadata = BookMetadata(
            crawl_timestamp=timestamp,
            source_url="https://example.com/book",
            last_modified=timestamp,
            crawl_session_id="session_123",
            status="success",
        )

        assert metadata.crawl_timestamp == timestamp
        assert metadata.source_url == "https://example.com/book"
        assert metadata.last_modified == timestamp
        assert metadata.crawl_session_id == "session_123"
        assert metadata.status == "success"

    def test_book_valid_creation(self, sample_book_data):
        """Test valid book creation."""
        book = Book(**sample_book_data)

        assert book.name == "Test Book"
        assert book.category == "Fiction"
        assert book.rating == "Four"
        assert book.price_excluding_tax == 21.66

    def test_book_invalid_rating(self, sample_book_data):
        """Test book creation with invalid rating."""
        sample_book_data["rating"] = "Six"  # Invalid rating

        with pytest.raises(ValidationError):
            Book(**sample_book_data)

    def test_book_invalid_price(self, sample_book_data):
        """Test book creation with invalid price."""
        sample_book_data["price_excluding_tax"] = -5.0  # Negative price

        with pytest.raises(ValidationError):
            Book(**sample_book_data)

    def test_book_content_hash_generation(self, sample_book_data):
        """Test that content hash is generated automatically."""
        book = Book(**sample_book_data)

        assert book.content_hash is not None
        assert len(book.content_hash) == 64  # SHA256 hash length

    def test_book_serialization(self, sample_book_data):
        """Test book serialization to dict."""
        book = Book(**sample_book_data)
        book_dict = book.model_dump()

        assert isinstance(book_dict, dict)
        assert book_dict["name"] == "Test Book"
        assert "content_hash" in book_dict
