"""
Admin API endpoints for system management.
"""

from typing import Dict, Any, List, Optional
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status, Query

from src.utilities.logging import LoggerMixin
from src.utilities.models import AdminUser
from src.crawler.repository import CrawlSessionRepository
from src.api.auth import get_current_admin_user
from src.api.rate_limiting import rate_limit_middleware, RateLimitHeaders
from src.scheduler.change_detector import ChangeDetector


class AdminAPI(LoggerMixin):
    """Admin API endpoints."""

    def __init__(self):
        self.session_repo = CrawlSessionRepository()
        self.change_detector = ChangeDetector()
        self.router = APIRouter(prefix="/admin", tags=["admin"])
        self._setup_routes()

    def _setup_routes(self) -> None:
        """Setup API routes."""

        @self.router.get(
            "/stats",
            response_model=Dict[str, Any],
            summary="Get system statistics",
            description="Retrieve system statistics and metrics",
        )
        async def get_stats(
            request: Request,
            response: Response,
            current_admin: AdminUser = Depends(get_current_admin_user),
        ):
            # Apply rate limiting - use a default key for rate limiting since admin is authenticated via JWT
            rate_info = await rate_limit_middleware(request, f"admin_{current_admin.username}")
            RateLimitHeaders.add_headers(response, rate_info)

            try:
                from src.crawler.repository import BookRepository, ChangeLogRepository
                from datetime import datetime, timedelta

                book_repo = BookRepository()
                change_repo = ChangeLogRepository()

                # Get real book statistics
                books_collection = await book_repo._get_collection()
                total_books = await books_collection.count_documents({})

                # Get books by category (aggregation)
                category_pipeline = [
                    {"$group": {"_id": "$category", "count": {"$sum": 1}}},
                    {"$sort": {"count": -1}},
                    {"$limit": 10},
                ]
                category_cursor = books_collection.aggregate(category_pipeline)
                categories = {}
                async for cat in category_cursor:
                    if cat["_id"]:  # Skip null categories
                        categories[cat["_id"]] = cat["count"]

                # Get real change statistics
                changes_collection = await change_repo._get_collection()
                now = datetime.utcnow()
                yesterday = now - timedelta(days=1)
                week_ago = now - timedelta(days=7)

                changes_24h = await changes_collection.count_documents(
                    {"timestamp": {"$gte": yesterday}}
                )
                changes_7d = await changes_collection.count_documents(
                    {"timestamp": {"$gte": week_ago}}
                )

                # Get crawl session statistics
                session_repo = self.session_repo
                sessions_collection = await session_repo._get_collection()
                total_sessions = await sessions_collection.count_documents({})

                # Get last successful session
                last_session = await session_repo.get_latest_session()
                last_successful = (
                    last_session.end_time.isoformat()
                    if last_session and last_session.end_time
                    else None
                )

                stats = {
                    "books": {
                        "total": total_books,
                        "by_category": categories,
                    },
                    "crawl_sessions": {"total": total_sessions, "last_successful": last_successful},
                    "changes": {"last_24h": changes_24h, "last_7d": changes_7d},
                }

                return stats

            except Exception as e:
                self.log_error("Failed to get stats", error=str(e))
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to retrieve statistics",
                )

        @self.router.get(
            "/reports/daily",
            summary="Generate daily change report",
            description="Generate a daily change report in JSON or CSV format",
        )
        async def generate_daily_report(
            request: Request,
            response: Response,
            format: str = Query("json", description="Report format: json or csv"),
            days: int = Query(1, ge=1, le=30, description="Number of days to include"),
            current_admin: AdminUser = Depends(get_current_admin_user),
        ):
            """Generate daily change report."""
            # Apply rate limiting
            rate_info = await rate_limit_middleware(request, f"admin_{current_admin.username}")
            RateLimitHeaders.add_headers(response, rate_info)

            try:
                # Generate report data
                report = await self.change_detector.generate_daily_report(days)

                if format.lower() == "csv":
                    # Generate CSV format
                    csv_content = await self._generate_csv_report(report)
                    response.headers["Content-Type"] = "text/csv"
                    response.headers["Content-Disposition"] = (
                        f'attachment; filename="daily_report_{datetime.now().strftime("%Y%m%d")}.csv"'
                    )
                    return Response(content=csv_content, media_type="text/csv")

                else:
                    # Return JSON format
                    response.headers["Content-Type"] = "application/json"
                    return report

            except Exception as e:
                self.log_error("Failed to generate daily report", error=str(e))
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to generate daily report",
                )

    async def _generate_csv_report(self, report: Dict[str, Any]) -> str:
        """Generate CSV format report."""
        import csv
        import io

        output = io.StringIO()
        writer = csv.writer(output)

        # Write header
        writer.writerow(["Report Date", "Total Changes", "Books Affected", "Period Days"])

        # Write summary data
        writer.writerow(
            [
                report.get("report_generated", ""),
                report.get("total_changes", 0),
                report.get("books_affected", 0),
                report.get("period_days", 1),
            ]
        )

        # Write changes by type section
        writer.writerow([])  # Empty row
        writer.writerow(["Change Type", "Count"])

        changes_by_type = report.get("changes_by_type", {})
        for change_type, count in changes_by_type.items():
            writer.writerow([change_type, count])

        # Write detailed changes section
        writer.writerow([])  # Empty row
        writer.writerow(["Book URL", "Change Type", "Description", "Timestamp"])

        recent_changes = report.get("recent_changes", [])
        for change in recent_changes:
            writer.writerow(
                [
                    change.get("book_url", ""),
                    change.get("change_type", ""),
                    change.get("description", ""),
                    change.get("timestamp", ""),
                ]
            )

        return output.getvalue()


# Create router instance
admin_api = AdminAPI()
router = admin_api.router
