"""
API endpoints for change log operations.
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from src.utilities.models import PaginationParams, PaginatedResponse
from src.utilities.logging import LoggerMixin
from src.crawler.repository import ChangeLogRepository
from src.api.auth import get_current_api_key_dual, APIKey
from src.api.rate_limiting import rate_limit_middleware, RateLimitHeaders


class ChangesAPI(LoggerMixin):
    """Changes API endpoints."""

    def __init__(self):
        self.change_repo = ChangeLogRepository()
        self.router = APIRouter(prefix="/changes", tags=["changes"])
        self._setup_routes()

    def _setup_routes(self) -> None:
        """Setup API routes."""

        @self.router.get(
            "",
            response_model=PaginatedResponse,
            summary="Get recent changes",
            description="Retrieve recent changes to books with pagination",
        )
        async def get_changes(
            request: Request,
            response: Response,
            days: int = Query(7, ge=1, le=30, description="Number of days to look back"),
            page: int = Query(1, ge=1, description="Page number"),
            size: int = Query(20, ge=1, le=100, description="Page size"),
            api_key: APIKey = Depends(get_current_api_key_dual),
        ):
            # Apply rate limiting
            rate_info = await rate_limit_middleware(request, api_key.key)
            RateLimitHeaders.add_headers(response, rate_info)

            try:
                pagination = PaginationParams(page=page, size=size)
                result = await self.change_repo.get_recent_changes(days, pagination)

                # Convert change logs to dict format for JSON serialization
                changes_data = []
                for change in result.items:
                    change_data = {
                        "id": str(change.id),
                        "book_id": change.book_id,
                        "book_url": change.book_url,
                        "change_type": str(change.change_type),
                        "old_value": change.old_value,
                        "new_value": change.new_value,
                        "timestamp": change.timestamp.isoformat(),
                        "description": change.description,
                    }
                    changes_data.append(change_data)

                return PaginatedResponse(
                    items=changes_data,
                    total=result.total,
                    page=result.page,
                    limit=result.limit,
                    pages=result.pages,
                )

            except Exception as e:
                self.log_error("Failed to get changes", error=str(e))
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to retrieve changes",
                )

        @self.router.get(
            "/book/{book_id}",
            response_model=List[dict],
            summary="Get changes for a specific book",
            description="Retrieve all changes for a specific book",
        )
        async def get_book_changes(
            book_id: str,
            request: Request,
            response: Response,
            api_key: APIKey = Depends(get_current_api_key_dual),
        ):
            # Apply rate limiting
            rate_info = await rate_limit_middleware(request, api_key.key)
            RateLimitHeaders.add_headers(response, rate_info)

            try:
                changes = await self.change_repo.get_changes_for_book(book_id)

                # Convert to dict format
                changes_data = []
                for change in changes:
                    change_data = {
                        "id": str(change.id),
                        "book_id": change.book_id,
                        "book_url": change.book_url,
                        "change_type": str(change.change_type),
                        "old_value": change.old_value,
                        "new_value": change.new_value,
                        "timestamp": change.timestamp.isoformat(),
                        "description": change.description,
                    }
                    changes_data.append(change_data)

                return changes_data

            except Exception as e:
                self.log_error("Failed to get book changes", book_id=book_id, error=str(e))
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to retrieve book changes",
                )


# Create router instance
changes_api = ChangesAPI()
router = changes_api.router
