"""
Pydantic models for data validation and serialization.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any, Annotated, TypeVar, Generic
from enum import Enum
from pydantic import BaseModel, Field, HttpUrl, field_validator, ConfigDict
from pydantic_core import CoreSchema
from pydantic import GetCoreSchemaHandler
from bson import ObjectId

T = TypeVar("T")


class PyObjectId(ObjectId):
    """Custom ObjectId type for Pydantic v2."""

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        from pydantic_core import core_schema

        return core_schema.no_info_before_validator_function(
            cls.validate,
            core_schema.union_schema(
                [
                    core_schema.is_instance_schema(ObjectId),
                    core_schema.str_schema(),
                ]
            ),
            serialization=core_schema.plain_serializer_function_ser_schema(
                lambda x: str(x), when_used="json"
            ),
        )

    @classmethod
    def validate(cls, v):
        if isinstance(v, ObjectId):
            return v
        if isinstance(v, str) and ObjectId.is_valid(v):
            return ObjectId(v)
        raise ValueError(f"Invalid ObjectId: {v}")

    def __str__(self):
        return str(super())


class StarRating(str, Enum):
    """Book star ratings."""

    ONE = "One"
    TWO = "Two"
    THREE = "Three"
    FOUR = "Four"
    FIVE = "Five"


class AvailabilityStatus(BaseModel):
    """Book availability information."""

    in_stock: bool = Field(description="Whether the book is in stock")
    quantity: Optional[int] = Field(default=None, description="Number of items available")
    status_text: str = Field(description="Raw availability text")


class BookMetadata(BaseModel):
    """Metadata about the crawl."""

    crawl_timestamp: datetime = Field(description="When the book was crawled")
    source_url: str = Field(description="Source URL of the book page")
    last_modified: datetime = Field(description="Last modification timestamp")
    crawl_session_id: Optional[str] = Field(default=None, description="Crawl session identifier")
    status: str = Field(default="active", description="Book status (active, inactive, error)")
    error_message: Optional[str] = Field(default=None, description="Error message if any")


class BookBase(BaseModel):
    """Base book model with core fields."""

    name: str = Field(description="Name of the book")
    description: Optional[str] = Field(default=None, description="Book description")
    category: str = Field(description="Book category")
    price_including_tax: float = Field(description="Price including tax")
    price_excluding_tax: float = Field(description="Price excluding tax")
    availability: AvailabilityStatus = Field(description="Availability information")
    number_of_reviews: int = Field(default=0, description="Number of reviews")
    image_url: Optional[HttpUrl] = Field(default=None, description="URL of book cover image")
    rating: StarRating = Field(description="Star rating of the book")

    @field_validator("price_including_tax", "price_excluding_tax")
    @classmethod
    def validate_price(cls, v):
        if v < 0:
            raise ValueError("Price cannot be negative")
        return v

    @field_validator("number_of_reviews")
    @classmethod
    def validate_reviews(cls, v):
        if v < 0:
            raise ValueError("Number of reviews cannot be negative")
        return v


class BookCreate(BookBase):
    """Model for creating a new book."""

    url: str = Field(description="URL of the book page")
    raw_html: Optional[str] = Field(default=None, description="Raw HTML content")


class Book(BookBase):
    """Complete book model with database fields."""

    id: Optional[PyObjectId] = Field(default_factory=PyObjectId, alias="_id")
    url: str = Field(description="URL of the book page")
    content_hash: str = Field(description="Hash of book content for change detection")
    raw_html: Optional[str] = Field(default=None, description="Raw HTML content")
    metadata: BookMetadata = Field(description="Crawl metadata")

    model_config = ConfigDict(
        populate_by_name=True, arbitrary_types_allowed=True, json_encoders={ObjectId: str}
    )


class BookUpdate(BaseModel):
    """Model for updating book information."""

    name: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    price_including_tax: Optional[float] = None
    price_excluding_tax: Optional[float] = None
    availability: Optional[AvailabilityStatus] = None
    number_of_reviews: Optional[int] = None
    image_url: Optional[HttpUrl] = None
    rating: Optional[StarRating] = None
    content_hash: Optional[str] = None
    raw_html: Optional[str] = None
    metadata: Optional[BookMetadata] = None


class BookResponse(BaseModel):
    """Response model for book API."""

    id: str = Field(description="Book ID")
    name: str = Field(description="Name of the book")
    description: Optional[str] = Field(default=None, description="Book description")
    category: str = Field(description="Book category")
    price_including_tax: float = Field(description="Price including tax")
    price_excluding_tax: float = Field(description="Price excluding tax")
    availability: AvailabilityStatus = Field(description="Availability information")
    number_of_reviews: int = Field(description="Number of reviews")
    image_url: Optional[str] = Field(default=None, description="URL of book cover image")
    rating: StarRating = Field(description="Star rating of the book")
    url: str = Field(description="URL of the book page")
    last_updated: datetime = Field(description="Last update timestamp")


class ChangeType(str, Enum):
    """Types of changes that can be detected."""

    NEW_BOOK = "new_book"
    PRICE_CHANGE = "price_change"
    AVAILABILITY_CHANGE = "availability_change"
    RATING_CHANGE = "rating_change"
    DESCRIPTION_CHANGE = "description_change"
    OTHER_CHANGE = "other_change"
    BOOK_REMOVED = "book_removed"


class ChangeLog(BaseModel):
    """Model for tracking changes to books."""

    id: Optional[PyObjectId] = Field(default_factory=PyObjectId, alias="_id")
    book_id: str = Field(description="ID of the book that changed")
    book_url: str = Field(description="URL of the book")
    change_type: ChangeType = Field(description="Type of change")
    old_value: Optional[Dict[str, Any]] = Field(default=None, description="Previous value")
    new_value: Optional[Dict[str, Any]] = Field(default=None, description="New value")
    timestamp: datetime = Field(default_factory=datetime.utcnow, description="Change timestamp")
    description: str = Field(description="Human-readable description of the change")

    model_config = ConfigDict(
        populate_by_name=True, arbitrary_types_allowed=True, json_encoders={ObjectId: str}
    )


class CrawlSessionStatus(str, Enum):
    """Status of crawl sessions."""

    STARTED = "started"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class APIKeyRole(str, Enum):
    """API key role types."""

    ADMIN = "admin"
    USER = "user"
    READ_ONLY = "read_only"
    CRAWLER = "crawler"


class CrawlSession(BaseModel):
    """Model for tracking crawl sessions."""

    id: Optional[PyObjectId] = Field(default_factory=PyObjectId, alias="_id")
    session_id: str = Field(description="Unique session identifier")
    start_time: datetime = Field(default_factory=datetime.utcnow, description="Session start time")
    end_time: Optional[datetime] = Field(default=None, description="Session end time")
    status: CrawlSessionStatus = Field(
        default=CrawlSessionStatus.STARTED, description="Session status"
    )
    total_pages: Optional[int] = Field(default=None, description="Total pages to crawl")
    pages_crawled: int = Field(default=0, description="Pages successfully crawled")
    books_found: int = Field(default=0, description="Total books found")
    books_new: int = Field(default=0, description="New books added")
    books_updated: int = Field(default=0, description="Books updated")
    errors: List[str] = Field(default_factory=list, description="Error messages")
    last_crawled_url: Optional[str] = Field(
        default=None, description="Last successfully crawled URL"
    )

    model_config = ConfigDict(
        populate_by_name=True, arbitrary_types_allowed=True, json_encoders={ObjectId: str}
    )


class APIKey(BaseModel):
    """Model for API keys with role-based access control."""

    id: Optional[PyObjectId] = Field(default_factory=PyObjectId, alias="_id")
    key: str = Field(description="API key")
    name: str = Field(description="Name/description of the key")
    role: APIKeyRole = Field(default=APIKeyRole.USER, description="API key role")
    permissions: List[str] = Field(default_factory=list, description="Specific permissions")
    is_active: bool = Field(default=True, description="Whether the key is active")
    created_at: datetime = Field(default_factory=datetime.utcnow, description="Creation timestamp")
    last_used: Optional[datetime] = Field(default=None, description="Last used timestamp")
    usage_count: int = Field(default=0, description="Number of times used")
    expires_at: Optional[datetime] = Field(default=None, description="Expiration timestamp")
    created_by: Optional[str] = Field(default=None, description="Who created this key")

    model_config = ConfigDict(
        populate_by_name=True, arbitrary_types_allowed=True, json_encoders={ObjectId: str}
    )


class AdminUser(BaseModel):
    """Model for admin users with username/password authentication."""

    id: Optional[PyObjectId] = Field(default_factory=PyObjectId, alias="_id")
    username: str = Field(description="Admin username")
    email: str = Field(description="Admin email address")
    password_hash: str = Field(description="Hashed password")
    full_name: Optional[str] = Field(default=None, description="Full name")
    is_active: bool = Field(default=True, description="Whether the admin is active")
    is_superuser: bool = Field(default=False, description="Superuser privileges")
    created_at: datetime = Field(default_factory=datetime.utcnow, description="Creation timestamp")
    last_login: Optional[datetime] = Field(default=None, description="Last login timestamp")
    created_by: Optional[str] = Field(default=None, description="Who created this admin")

    model_config = ConfigDict(
        populate_by_name=True, arbitrary_types_allowed=True, json_encoders={ObjectId: str}
    )


class PaginationParams(BaseModel):
    """Pagination parameters."""

    page: int = Field(default=1, ge=1, description="Page number")
    size: int = Field(default=20, ge=1, le=100, description="Page size")


class BookFilter(BaseModel):
    """Filters for book queries."""

    category: Optional[str] = Field(default=None, description="Filter by category")
    min_price: Optional[float] = Field(default=None, ge=0, description="Minimum price")
    max_price: Optional[float] = Field(default=None, ge=0, description="Maximum price")
    rating: Optional[StarRating] = Field(default=None, description="Filter by rating")
    in_stock: Optional[bool] = Field(default=None, description="Filter by availability")
    sort_by: Optional[str] = Field(
        default=None, description="Sort field (rating, price, reviews, name)"
    )
    sort_order: Optional[str] = Field(default="asc", description="Sort order (asc, desc)")

    @field_validator("sort_by")
    @classmethod
    def validate_sort_by(cls, v):
        if v and v not in ["rating", "price", "reviews", "name"]:
            raise ValueError("Invalid sort field")
        return v

    @field_validator("sort_order")
    @classmethod
    def validate_sort_order(cls, v):
        if v not in ["asc", "desc"]:
            raise ValueError("Sort order must be asc or desc")
        return v


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated response."""

    items: List[T] = Field(description="List of items")
    total: int = Field(description="Total number of items")
    page: int = Field(description="Current page number")
    limit: int = Field(description="Page size")
    pages: int = Field(description="Total number of pages")
