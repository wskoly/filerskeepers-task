"""
Rate limiting middleware using Redis.
"""

import time
import asyncio
from typing import Optional, Dict, Any
import redis.asyncio as redis

from fastapi import Request, HTTPException, status
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from src.utilities.config import settings
from src.utilities.logging import LoggerMixin


class RedisRateLimiter(LoggerMixin):
    """Redis-based rate limiter."""

    def __init__(self):
        self.redis_client: Optional[redis.Redis] = None
        self.enabled = bool(settings.redis_url)

    async def init_redis(self) -> None:
        """Initialize Redis connection."""
        if self.enabled:
            try:
                self.redis_client = redis.from_url(
                    settings.redis_url, encoding="utf-8", decode_responses=True
                )
                # Test connection
                await self.redis_client.ping()
                self.log_info("Redis rate limiter initialized")
            except Exception as e:
                self.log_error("Failed to initialize Redis", error=str(e))
                self.enabled = False

    async def close_redis(self) -> None:
        """Close Redis connection."""
        if self.redis_client:
            await self.redis_client.close()

    async def is_rate_limited(
        self, key: str, limit: int = None, window: int = None
    ) -> tuple[bool, Dict[str, Any]]:
        """Check if a key is rate limited."""
        limit = limit or settings.rate_limit_requests
        window = window or settings.rate_limit_window

        if not self.enabled or not self.redis_client:
            # If Redis is not available, allow all requests
            return False, {
                "limit": limit,
                "remaining": limit,
                "reset_time": int(time.time()) + window,
            }

        try:
            current_time = int(time.time())
            window_start = current_time - window

            # Use a sliding window counter
            pipe = self.redis_client.pipeline()

            # Remove old entries
            pipe.zremrangebyscore(key, 0, window_start)

            # Count current entries
            pipe.zcard(key)

            # Add current request
            pipe.zadd(key, {str(current_time): current_time})

            # Set expiration
            pipe.expire(key, window)

            results = await pipe.execute()
            current_count = results[1]

            # Calculate remaining requests
            remaining = max(0, limit - current_count - 1)
            reset_time = current_time + window

            is_limited = current_count >= limit

            return is_limited, {
                "limit": limit,
                "remaining": remaining,
                "reset_time": reset_time,
                "current_count": current_count,
            }

        except Exception as e:
            self.log_error("Rate limit check failed", key=key, error=str(e))
            # On error, allow the request
            return False, {
                "limit": limit,
                "remaining": limit,
                "reset_time": int(time.time()) + window,
            }

    def get_rate_limit_key(self, request: Request, api_key: Optional[str] = None) -> str:
        """Generate rate limit key based on API key or IP address."""
        if api_key:
            return f"rate_limit:api_key:{api_key}"
        else:
            # Use IP address as fallback
            client_ip = get_remote_address(request)
            return f"rate_limit:ip:{client_ip}"


# Global rate limiter instance
redis_rate_limiter = RedisRateLimiter()


# Slowapi limiter for simple rate limiting
def get_limiter_key(request: Request):
    """Get identifier for rate limiting."""
    # Try to get API key from headers
    auth_header = request.headers.get("authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header.split(" ")[1]
        if token.startswith("fk_"):
            return f"api_key:{token[:10]}..."  # Use first 10 chars for privacy

    # Fallback to IP address
    return get_remote_address(request)


# Create limiter with default rate
limiter = Limiter(key_func=get_limiter_key, default_limits=[f"{settings.rate_limit_requests}/hour"])


async def rate_limit_middleware(request: Request, api_key: Optional[str] = None) -> Dict[str, Any]:
    """Advanced rate limiting middleware using Redis."""
    if not redis_rate_limiter.enabled:
        return {
            "limit": settings.rate_limit_requests,
            "remaining": settings.rate_limit_requests,
            "reset_time": int(time.time()) + settings.rate_limit_window,
        }

    # Generate rate limit key
    rate_limit_key = redis_rate_limiter.get_rate_limit_key(request, api_key)

    # Check rate limit
    is_limited, rate_info = await redis_rate_limiter.is_rate_limited(rate_limit_key)

    if is_limited:
        redis_rate_limiter.log_warning(
            "Rate limit exceeded",
            key=rate_limit_key,
            current_count=rate_info.get("current_count"),
            limit=rate_info.get("limit"),
        )

        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded. Limit: {rate_info['limit']} requests per hour",
            headers={
                "X-RateLimit-Limit": str(rate_info["limit"]),
                "X-RateLimit-Remaining": str(rate_info["remaining"]),
                "X-RateLimit-Reset": str(rate_info["reset_time"]),
                "Retry-After": str(settings.rate_limit_window),
            },
        )

    return rate_info


class RateLimitHeaders:
    """Helper class to add rate limit headers to responses."""

    @staticmethod
    def add_headers(response, rate_info: Dict[str, Any]) -> None:
        """Add rate limit headers to response."""
        response.headers["X-RateLimit-Limit"] = str(rate_info.get("limit", 0))
        response.headers["X-RateLimit-Remaining"] = str(rate_info.get("remaining", 0))
        response.headers["X-RateLimit-Reset"] = str(rate_info.get("reset_time", 0))
