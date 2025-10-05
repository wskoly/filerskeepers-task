"""
API endpoints for book-related operations.
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import ValidationError

from src.utilities.models import BookResponse, BookFilter, PaginationParams, PaginatedResponse
from src.utilities.logging import LoggerMixin
from src.crawler.repository import BookRepository
from src.api.auth import get_current_api_key_dual, APIKey
from src.api.rate_limiting import rate_limit_middleware, RateLimitHeaders


class BookAPI(LoggerMixin):
    """Book API endpoints."""

    def __init__(self):
        self.book_repo = BookRepository()
        self.router = APIRouter(prefix="/books", tags=["books"])
        self._setup_routes()

    def _convert_rating_input(self, rating: str) -> str:
        """Convert rating input to proper format and handle case insensitivity."""
        if not rating:
            return rating

        # Clean the input
        rating_clean = rating.strip().lower()

        # Map numeric strings to word format
        rating_map = {
            "1": "One",
            "2": "Two",
            "3": "Three",
            "4": "Four",
            "5": "Five",
            "one": "One",
            "two": "Two",
            "three": "Three",
            "four": "Four",
            "five": "Five",
        }

        if rating_clean in rating_map:
            return rating_map[rating_clean]

        # If it's already in proper format, capitalize first letter
        return rating.strip().capitalize()

    def _setup_routes(self) -> None:
        """Setup API routes."""

        @self.router.get(
            "",
            response_model=PaginatedResponse,
            summary="Get books with filtering and pagination",
            description="Retrieve books with optional filtering by category, price range, rating, and availability",
        )
        async def get_books(
            request: Request,
            response: Response,
            category: Optional[str] = Query(None, description="Filter by category"),
            min_price: Optional[float] = Query(None, ge=0, description="Minimum price filter"),
            max_price: Optional[float] = Query(None, ge=0, description="Maximum price filter"),
            rating: Optional[str] = Query(
                None, description="Filter by rating (1-5, One-Five, case insensitive)"
            ),
            in_stock: Optional[bool] = Query(None, description="Filter by availability"),
            sort_by: Optional[str] = Query(
                None, description="Sort field (rating, price, reviews, name)"
            ),
            sort_order: Optional[str] = Query("asc", description="Sort order (asc, desc)"),
            page: int = Query(1, ge=1, description="Page number"),
            size: int = Query(20, ge=1, le=100, description="Page size"),
            api_key: APIKey = Depends(get_current_api_key_dual),
        ):
            # Apply rate limiting
            rate_info = await rate_limit_middleware(request, api_key.key)
            RateLimitHeaders.add_headers(response, rate_info)

            try:
                # Validate and convert rating input
                converted_rating = None
                if rating:
                    try:
                        converted_rating = self._convert_rating_input(rating)
                        # Validate it's a valid rating
                        if converted_rating not in ["One", "Two", "Three", "Four", "Five"]:
                            raise HTTPException(
                                status_code=status.HTTP_400_BAD_REQUEST,
                                detail=f"Invalid rating '{rating}'. Must be 1-5 or One-Five (case insensitive)",
                            )
                    except Exception as rating_error:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Invalid rating format: {str(rating_error)}",
                        )

                # Validate price range
                if min_price is not None and max_price is not None and min_price > max_price:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="min_price cannot be greater than max_price",
                    )

                # Create filters
                try:
                    filters = BookFilter(
                        category=category,
                        min_price=min_price,
                        max_price=max_price,
                        rating=converted_rating,
                        in_stock=in_stock,
                        sort_by=sort_by,
                        sort_order=sort_order,
                    )
                except ValidationError as ve:
                    self.log_warning("Invalid filter parameters", validation_errors=str(ve))
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Invalid filter parameters: {ve}",
                    )

                pagination = PaginationParams(page=page, size=size)

                # Get books
                try:
                    result = await self.book_repo.list_books(filters, pagination)
                except Exception as db_error:
                    self.log_error("Database error while fetching books", error=str(db_error))
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Database service temporarily unavailable",
                    )

                if not result:
                    return PaginatedResponse(
                        items=[],
                        total=0,
                        page=page,
                        limit=size,
                        pages=0,
                    )

                # Convert to response format
                book_responses = []
                for book in result.items:
                    try:
                        book_response = BookResponse(
                            id=str(book.id),
                            name=book.name,
                            description=book.description,
                            category=book.category,
                            price_including_tax=book.price_including_tax,
                            price_excluding_tax=book.price_excluding_tax,
                            availability=book.availability,
                            number_of_reviews=book.number_of_reviews,
                            image_url=str(book.image_url) if book.image_url else None,
                            rating=book.rating,
                            url=book.url,
                            last_updated=book.metadata.last_modified,
                        )
                        book_responses.append(book_response)
                    except Exception as conversion_error:
                        self.log_warning(
                            "Failed to convert book to response format",
                            book_id=str(book.id),
                            error=str(conversion_error),
                        )
                        # Skip this book and continue with others
                        continue

                return PaginatedResponse(
                    items=book_responses,
                    total=result.total,
                    page=result.page,
                    limit=result.limit,
                    pages=result.pages,
                )

            except HTTPException:
                # Re-raise HTTP exceptions (they already have proper status codes)
                raise
            except ValidationError as ve:
                self.log_warning("Request validation error", validation_errors=str(ve))
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invalid request parameters: {ve}",
                )
            except Exception as e:
                self.log_error("Unexpected error in get_books", error=str(e))
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="An unexpected error occurred while retrieving books",
                )

        @self.router.get(
            "/{book_id}",
            response_model=BookResponse,
            summary="Get book by ID",
            description="Retrieve detailed information about a specific book",
        )
        async def get_book(
            book_id: str,
            request: Request,
            response: Response,
            api_key: APIKey = Depends(get_current_api_key_dual),
        ):
            # Apply rate limiting
            rate_info = await rate_limit_middleware(request, api_key.key)
            RateLimitHeaders.add_headers(response, rate_info)

            # Validate book_id format
            if not book_id or len(book_id.strip()) == 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail="book_id cannot be empty"
                )

            try:
                book = await self.book_repo.get_book_by_id(book_id.strip())

                if not book:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Book with ID '{book_id}' not found",
                    )

                try:
                    return BookResponse(
                        id=str(book.id),
                        name=book.name,
                        description=book.description,
                        category=book.category,
                        price_including_tax=book.price_including_tax,
                        price_excluding_tax=book.price_excluding_tax,
                        availability=book.availability,
                        number_of_reviews=book.number_of_reviews,
                        image_url=str(book.image_url) if book.image_url else None,
                        rating=book.rating,
                        url=book.url,
                        last_updated=book.metadata.last_modified,
                    )
                except Exception as conversion_error:
                    self.log_error(
                        "Failed to convert book to response format",
                        book_id=book_id,
                        error=str(conversion_error),
                    )
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="Error processing book data",
                    )

            except HTTPException:
                # Re-raise HTTP exceptions
                raise
            except Exception as e:
                self.log_error("Unexpected error in get_book", book_id=book_id, error=str(e))
                # Check if it's a database connection issue
                if "database" in str(e).lower() or "connection" in str(e).lower():
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Database service temporarily unavailable",
                    )
                else:
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="An unexpected error occurred while retrieving the book",
                    )


# Create router instance
book_api = BookAPI()
router = book_api.router
