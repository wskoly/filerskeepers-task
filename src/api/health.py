"""
Health monitoring system for the FilersKeepers API.
Provides comprehensive health checks for all system components.
"""

import asyncio
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from enum import Enum

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from src.utilities.logging import LoggerMixin
from src.utilities.database import get_database
from src.utilities.config import settings


class HealthStatus(str, Enum):
    """Health check status enumeration."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


class ComponentHealth(BaseModel):
    """Health status for a system component."""

    name: str = Field(description="Component name")
    status: HealthStatus = Field(description="Health status")
    message: Optional[str] = Field(default=None, description="Status message")
    response_time_ms: Optional[float] = Field(
        default=None, description="Response time in milliseconds"
    )
    last_checked: datetime = Field(description="Last check timestamp")
    details: Optional[Dict[str, Any]] = Field(default=None, description="Additional details")


class SystemHealth(BaseModel):
    """Overall system health status."""

    status: HealthStatus = Field(description="Overall system status")
    version: str = Field(description="Application version")
    timestamp: datetime = Field(description="Health check timestamp")
    uptime_seconds: float = Field(description="Application uptime")
    components: List[ComponentHealth] = Field(description="Component health statuses")
    summary: Dict[str, int] = Field(description="Summary of component statuses")


class HealthMonitor(LoggerMixin):
    """Health monitoring service."""

    def __init__(self):
        self.start_time = datetime.utcnow()

    async def check_database_health(self) -> ComponentHealth:
        """Check database connectivity and performance."""
        start_time = datetime.utcnow()

        try:
            db = get_database()

            # Test basic connectivity
            result = await db.command("ping")

            # Test read operation
            books_count = await db.books.count_documents({})

            # Test write operation (safe test)
            health_doc = {
                "health_check": True,
                "timestamp": datetime.utcnow(),
                "test_id": f"health_{int(datetime.utcnow().timestamp())}",
            }
            await db.health_checks.insert_one(health_doc)

            # Clean up old health check documents
            cutoff = datetime.utcnow() - timedelta(hours=1)
            await db.health_checks.delete_many({"timestamp": {"$lt": cutoff}})

            response_time = (datetime.utcnow() - start_time).total_seconds() * 1000

            return ComponentHealth(
                name="database",
                status=HealthStatus.HEALTHY,
                message=f"Connected, {books_count} books in database",
                response_time_ms=response_time,
                last_checked=datetime.utcnow(),
                details={"books_count": books_count, "ping_result": result},
            )

        except Exception as e:
            response_time = (datetime.utcnow() - start_time).total_seconds() * 1000
            self.log_error("Database health check failed", error=str(e))

            return ComponentHealth(
                name="database",
                status=HealthStatus.UNHEALTHY,
                message=f"Database error: {str(e)}",
                response_time_ms=response_time,
                last_checked=datetime.utcnow(),
            )

    async def check_redis_health(self) -> ComponentHealth:
        """Check Redis connectivity and performance."""
        start_time = datetime.utcnow()

        try:
            import redis.asyncio as redis

            redis_client = redis.from_url(settings.redis_url, decode_responses=True)

            # Test ping
            ping_result = await redis_client.ping()

            # Test basic operations
            test_key = f"health_check:{int(datetime.utcnow().timestamp())}"
            await redis_client.set(test_key, "test_value", ex=60)
            test_value = await redis_client.get(test_key)
            await redis_client.delete(test_key)

            # Get Redis info
            info = await redis_client.info()

            await redis_client.close()

            response_time = (datetime.utcnow() - start_time).total_seconds() * 1000

            return ComponentHealth(
                name="redis",
                status=HealthStatus.HEALTHY,
                message="Redis operational",
                response_time_ms=response_time,
                last_checked=datetime.utcnow(),
                details={
                    "ping": ping_result,
                    "test_successful": test_value == "test_value",
                    "redis_version": info.get("redis_version"),
                    "connected_clients": info.get("connected_clients"),
                },
            )

        except Exception as e:
            response_time = (datetime.utcnow() - start_time).total_seconds() * 1000
            self.log_error("Redis health check failed", error=str(e))

            return ComponentHealth(
                name="redis",
                status=HealthStatus.UNHEALTHY,
                message=f"Redis error: {str(e)}",
                response_time_ms=response_time,
                last_checked=datetime.utcnow(),
            )

    async def check_external_dependencies(self) -> ComponentHealth:
        """Check external website availability."""
        start_time = datetime.utcnow()

        try:
            import aiohttp

            async with aiohttp.ClientSession() as session:
                # Check the target website
                async with session.get("https://books.toscrape.com/", timeout=10) as response:
                    response_time = (datetime.utcnow() - start_time).total_seconds() * 1000

                    if response.status == 200:
                        return ComponentHealth(
                            name="external_site",
                            status=HealthStatus.HEALTHY,
                            message="Target website accessible",
                            response_time_ms=response_time,
                            last_checked=datetime.utcnow(),
                            details={
                                "status_code": response.status,
                                "content_length": response.headers.get("Content-Length"),
                            },
                        )
                    else:
                        return ComponentHealth(
                            name="external_site",
                            status=HealthStatus.DEGRADED,
                            message=f"Website returned status {response.status}",
                            response_time_ms=response_time,
                            last_checked=datetime.utcnow(),
                            details={"status_code": response.status},
                        )

        except Exception as e:
            response_time = (datetime.utcnow() - start_time).total_seconds() * 1000
            self.log_error("External site health check failed", error=str(e))

            return ComponentHealth(
                name="external_site",
                status=HealthStatus.UNHEALTHY,
                message=f"Cannot reach target website: {str(e)}",
                response_time_ms=response_time,
                last_checked=datetime.utcnow(),
            )

    async def check_scheduler_health(self) -> ComponentHealth:
        """Check scheduler service health by looking at recent activity."""
        start_time = datetime.utcnow()

        try:
            db = get_database()

            # Check for recent crawl sessions
            recent_cutoff = datetime.utcnow() - timedelta(hours=24)
            recent_sessions = await db.crawl_sessions.count_documents(
                {"start_time": {"$gte": recent_cutoff}}
            )

            # Check for recent change logs
            recent_changes = await db.change_logs.count_documents(
                {"created_at": {"$gte": recent_cutoff}}
            )

            response_time = (datetime.utcnow() - start_time).total_seconds() * 1000

            if recent_sessions > 0:
                status = HealthStatus.HEALTHY
                message = f"Scheduler active, {recent_sessions} sessions in 24h"
            else:
                status = HealthStatus.DEGRADED
                message = "No recent scheduler activity detected"

            return ComponentHealth(
                name="scheduler",
                status=status,
                message=message,
                response_time_ms=response_time,
                last_checked=datetime.utcnow(),
                details={"recent_sessions": recent_sessions, "recent_changes": recent_changes},
            )

        except Exception as e:
            response_time = (datetime.utcnow() - start_time).total_seconds() * 1000
            self.log_error("Scheduler health check failed", error=str(e))

            return ComponentHealth(
                name="scheduler",
                status=HealthStatus.UNHEALTHY,
                message=f"Cannot check scheduler status: {str(e)}",
                response_time_ms=response_time,
                last_checked=datetime.utcnow(),
            )

    async def get_system_health(self) -> SystemHealth:
        """Get comprehensive system health status."""
        start_time = datetime.utcnow()

        # Run all health checks concurrently
        health_checks = await asyncio.gather(
            self.check_database_health(),
            self.check_redis_health(),
            self.check_external_dependencies(),
            self.check_scheduler_health(),
            return_exceptions=True,
        )

        # Process results
        components = []
        for check in health_checks:
            if isinstance(check, ComponentHealth):
                components.append(check)
            else:
                # Handle unexpected exceptions
                self.log_error("Health check failed with exception", error=str(check))
                components.append(
                    ComponentHealth(
                        name="unknown",
                        status=HealthStatus.UNHEALTHY,
                        message=f"Health check failed: {str(check)}",
                        last_checked=datetime.utcnow(),
                    )
                )

        # Calculate overall system status
        status_counts = {status.value: 0 for status in HealthStatus}
        for component in components:
            status_counts[component.status.value] += 1

        # Determine overall status
        if status_counts[HealthStatus.UNHEALTHY.value] > 0:
            overall_status = HealthStatus.UNHEALTHY
        elif status_counts[HealthStatus.DEGRADED.value] > 0:
            overall_status = HealthStatus.DEGRADED
        else:
            overall_status = HealthStatus.HEALTHY

        uptime = (datetime.utcnow() - self.start_time).total_seconds()

        return SystemHealth(
            status=overall_status,
            version="1.0.0",
            timestamp=datetime.utcnow(),
            uptime_seconds=uptime,
            components=components,
            summary=status_counts,
        )


# Create global health monitor instance
health_monitor = HealthMonitor()

# Create router
router = APIRouter(prefix="/health", tags=["health"])


@router.get("", response_model=SystemHealth)
async def get_system_health():
    """Get comprehensive system health status."""
    return await health_monitor.get_system_health()


@router.get("/quick")
async def quick_health():
    """Quick health check endpoint (legacy compatibility)."""
    return {"status": "healthy", "service": "filerskeepers-api", "version": "1.0.0"}


@router.get("/database")
async def database_health():
    """Database-specific health check."""
    health = await health_monitor.check_database_health()
    if health.status == HealthStatus.UNHEALTHY:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=health.message)
    return health


@router.get("/redis")
async def redis_health():
    """Redis-specific health check."""
    health = await health_monitor.check_redis_health()
    if health.status == HealthStatus.UNHEALTHY:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=health.message)
    return health


@router.get("/external")
async def external_health():
    """External dependencies health check."""
    health = await health_monitor.check_external_dependencies()
    if health.status == HealthStatus.UNHEALTHY:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=health.message)
    return health


@router.get("/scheduler")
async def scheduler_health():
    """Scheduler service health check."""
    health = await health_monitor.check_scheduler_health()
    if health.status == HealthStatus.UNHEALTHY:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=health.message)
    return health
