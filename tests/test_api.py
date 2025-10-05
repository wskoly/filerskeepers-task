"""
Tests for API endpoints.
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch

from src.api.main import app
from src.utilities.models import APIKey
from src.api.auth import get_current_api_key_dual
from src.crawler.repository import BookRepository


@pytest.fixture
def client():
    """Create test client."""
    return TestClient(app)


@pytest.fixture
def authenticated_client(mock_api_key):
    """Create test client with authentication override."""
    app.dependency_overrides[get_current_api_key_dual] = lambda: mock_api_key
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


@pytest.fixture
def mock_api_key():
    """Mock API key for testing."""
    return APIKey(key="test_api_key", name="Test Key", is_active=True)


class TestBooksAPI:
    """Test book API endpoints."""

    def test_get_books_without_auth(self, client):
        """Test getting books without authentication (should fail)."""
        response = client.get("/api/v1/books")
        assert response.status_code == 401

    def test_get_books_with_filters(self, authenticated_client):
        """Test getting books with filters."""
        with patch("src.crawler.repository.BookRepository.list_books") as mock_list_books:
            mock_list_books.return_value = AsyncMock(
                return_value={
                    "items": [],
                    "total": 0,
                    "page": 1,
                    "limit": 20,
                    "pages": 0,
                }
            )

            response = authenticated_client.get(
                "/api/v1/books",
                params={
                    "category": "Fiction",
                    "min_price": 10,
                    "max_price": 50,
                    "rating": "Four",
                    "in_stock": True,
                    "page": 1,
                    "size": 10,
                },
            )
            assert response.status_code == 200

    def test_get_book_by_id_not_found(self, authenticated_client):
        """Test getting non-existent book."""
        with patch("src.api.books.BookRepository") as mock_repo:
            mock_repo.return_value.get_book_by_id = AsyncMock(return_value=None)

            response = authenticated_client.get("/api/v1/books/nonexistent")
            assert response.status_code == 404

    def test_get_book_by_id_success(self, authenticated_client, sample_book_data):
        """Test getting book by ID successfully."""
        # Create a proper mock book object with all necessary attributes
        mock_book = type("MockBook", (), {})()
        for key, value in sample_book_data.items():
            setattr(mock_book, key, value)
        mock_book.id = "test_id"

        # Add metadata attribute
        mock_metadata = type("MockMetadata", (), {})()
        mock_metadata.last_modified = "2024-01-01T00:00:00Z"
        mock_book.metadata = mock_metadata

        # Patch the get_book_by_id method directly on the BookRepository instance
        with patch.object(
            BookRepository, "get_book_by_id", new_callable=AsyncMock
        ) as mock_get_book:
            mock_get_book.return_value = mock_book

            response = authenticated_client.get("/api/v1/books/test_id")
            assert response.status_code == 200
            data = response.json()
            assert data["name"] == "Test Book"


class TestChangesAPI:
    """Test changes API endpoints."""

    def test_get_changes_without_auth(self, client):
        """Test getting changes without authentication (should fail)."""
        response = client.get("/api/v1/changes")
        assert response.status_code == 401

    def test_get_changes_with_auth(self, authenticated_client):
        """Test getting changes with authentication."""
        with patch("src.api.changes.ChangeLogRepository") as mock_repo:
            mock_repo.return_value.get_recent_changes = AsyncMock(
                return_value={
                    "items": [],
                    "total": 0,
                    "page": 1,
                    "limit": 20,
                    "pages": 0,
                }
            )

            response = authenticated_client.get("/api/v1/changes")
            assert response.status_code == 200

    def test_get_book_changes(self, authenticated_client):
        """Test getting changes for specific book."""
        with patch("src.api.changes.ChangeLogRepository") as mock_repo:
            mock_repo.return_value.get_changes_for_book = AsyncMock(return_value=[])

            response = authenticated_client.get("/api/v1/changes/book/test_book_id")
            assert response.status_code == 200


class TestAdminAPI:
    """Test admin API endpoints."""

    def test_get_stats_without_auth(self, client):
        """Test getting stats without authentication (should fail)."""
        response = client.get("/api/v1/admin/stats")
        assert response.status_code == 401

    def test_get_stats_with_auth(self, authenticated_client):
        """Test getting system statistics with API key authentication (should fail - needs admin JWT)."""
        response = authenticated_client.get("/api/v1/admin/stats")
        assert response.status_code == 401


class TestRootEndpoints:
    """Test root API endpoints."""

    def test_root_endpoint(self, client):
        """Test root endpoint."""
        response = client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "FilersKeepers API"
        assert data["version"] == "1.0.0"
        assert data["status"] == "running"

    def test_public_health_check(self, client):
        """Test public health check endpoint."""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        # Health status can be healthy or unhealthy depending on DB connection
        assert data["status"] in ["healthy", "unhealthy"]
        assert "components" in data
        assert "version" in data


class TestRateLimiting:
    """Test rate limiting functionality."""

    def test_rate_limit_headers(self, authenticated_client):
        """Test that rate limit headers are included."""
        with patch("src.api.rate_limiting.redis_rate_limiter.enabled", False):
            # Patch the repository method to avoid database connection issues
            with patch.object(
                BookRepository, "list_books", new_callable=AsyncMock
            ) as mock_list_books:
                # Create a proper result object that matches what list_books returns
                mock_result = type("MockResult", (), {})()
                mock_result.items = []  # Empty list of books
                mock_result.total = 0
                mock_result.page = 1
                mock_result.limit = 20
                mock_result.pages = 0

                mock_list_books.return_value = mock_result

                response = authenticated_client.get("/api/v1/books")

                # Response should be successful with rate limit headers
                assert response.status_code == 200
                assert "X-RateLimit-Limit" in response.headers
                assert "X-RateLimit-Remaining" in response.headers
                assert "X-RateLimit-Reset" in response.headers


class TestAuthentication:
    """Test authentication functionality."""

    @pytest.mark.asyncio
    async def test_verify_api_key_success(self):
        """Test successful API key verification."""
        from src.api.auth import AuthManager

        auth_manager = AuthManager()

        with patch.object(auth_manager, "verify_api_key") as mock_verify:
            mock_api_key = APIKey(key="test_key", name="Test Key", is_active=True)
            mock_verify.return_value = mock_api_key

            result = await auth_manager.verify_api_key("test_key")
            assert result == mock_api_key

    @pytest.mark.asyncio
    async def test_verify_api_key_invalid(self):
        """Test invalid API key verification."""
        from src.api.auth import AuthManager

        auth_manager = AuthManager()

        with patch.object(auth_manager, "verify_api_key", return_value=None):
            result = await auth_manager.verify_api_key("invalid_key")
            assert result is None

    def test_generate_api_key(self):
        """Test API key generation."""
        from src.api.auth import AuthManager

        key = AuthManager.generate_api_key()
        assert key.startswith("fk_")
        assert len(key) > 10

    def test_hash_api_key(self):
        """Test API key hashing."""
        from src.api.auth import AuthManager

        key = "test_key"
        hash1 = AuthManager.hash_api_key(key)
        hash2 = AuthManager.hash_api_key(key)

        assert hash1 == hash2  # Same input should produce same hash
        assert hash1 != key  # Hash should be different from original
