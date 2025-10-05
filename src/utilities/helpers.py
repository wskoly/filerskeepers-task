"""
Utility functions for the application.
"""

import hashlib
import json
import asyncio
from typing import Any, Dict, List, Optional, Union, Callable, TypeVar
from functools import wraps
from datetime import datetime, timezone

import aiohttp
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from .logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T")


def generate_content_hash(data: Dict[str, Any]) -> str:
    """Generate a hash of book content for change detection."""
    # Extract fields that matter for change detection
    relevant_fields = {
        "name": data.get("name"),
        "description": data.get("description"),
        "category": data.get("category"),
        "price_including_tax": data.get("price_including_tax"),
        "price_excluding_tax": data.get("price_excluding_tax"),
        "availability": data.get("availability"),
        "number_of_reviews": data.get("number_of_reviews"),
        "rating": data.get("rating"),
    }

    # Sort keys to ensure consistent hashing
    content_str = json.dumps(relevant_fields, sort_keys=True, default=str)
    return hashlib.sha256(content_str.encode()).hexdigest()


def sanitize_text(text: Optional[str]) -> Optional[str]:
    """Clean and sanitize text content."""
    if not text:
        return None

    # Remove extra whitespace and normalize
    cleaned = " ".join(text.strip().split())
    return cleaned if cleaned else None


def parse_price(price_text: str) -> float:
    """Parse price from text format like '£51.77'."""
    try:
        # Remove currency symbols and parse
        cleaned = price_text.replace("£", "").replace("$", "").replace(",", "").strip()
        return float(cleaned)
    except (ValueError, AttributeError):
        logger.warning("Failed to parse price", price_text=price_text)
        return 0.0


def parse_availability(availability_text: str) -> Dict[str, Any]:
    """Parse availability information from text."""
    text = availability_text.strip().lower()

    if "in stock" in text:
        # Try to extract quantity
        quantity = None
        if "(" in text and ")" in text:
            # Extract number from parentheses
            import re

            match = re.search(r"\((\d+)\s+available\)", text)
            if match:
                quantity = int(match.group(1))

        return {"in_stock": True, "quantity": quantity, "status_text": availability_text}
    else:
        return {"in_stock": False, "quantity": 0, "status_text": availability_text}


def parse_rating(rating_class: str) -> str:
    """Parse star rating from CSS class name."""
    # Rating classes are like "star-rating One", "star-rating Two", etc.
    rating_map = {"One": "One", "Two": "Two", "Three": "Three", "Four": "Four", "Five": "Five"}

    for rating in rating_map:
        if rating in rating_class:
            return rating_map[rating]

    logger.warning("Unknown rating class", rating_class=rating_class)
    return "One"  # Default rating


def get_utc_now() -> datetime:
    """Get current UTC datetime."""
    return datetime.now(timezone.utc)


def format_file_size(size_bytes: int) -> str:
    """Format file size in human readable format."""
    for unit in ["B", "KB", "MB", "GB"]:
        if size_bytes < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} TB"


class RetryableError(Exception):
    """Exception that should trigger a retry."""

    pass


class NonRetryableError(Exception):
    """Exception that should not trigger a retry."""

    pass


def async_retry(
    max_attempts: int = 3,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: tuple = (aiohttp.ClientError, asyncio.TimeoutError, RetryableError),
) -> Callable:
    """Decorator for async retry logic."""

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        async def wrapper(*args, **kwargs) -> T:
            last_exception = None

            for attempt in range(max_attempts):
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    if attempt == max_attempts - 1:
                        break

                    wait_time = delay * (backoff**attempt)
                    logger.warning(
                        "Retry attempt failed, retrying",
                        attempt=attempt + 1,
                        max_attempts=max_attempts,
                        wait_time=wait_time,
                        error=str(e),
                    )
                    await asyncio.sleep(wait_time)
                except NonRetryableError:
                    # Don't retry for non-retryable errors
                    raise

            logger.error("All retry attempts failed", error=str(last_exception))
            raise last_exception

        return wrapper

    return decorator


async def safe_request(
    session: aiohttp.ClientSession, method: str, url: str, **kwargs
) -> Optional[aiohttp.ClientResponse]:
    """Make a safe HTTP request with error handling."""
    try:
        async with session.request(method, url, **kwargs) as response:
            response.raise_for_status()
            return response
    except aiohttp.ClientError as e:
        logger.error("HTTP request failed", url=url, error=str(e))
        raise RetryableError(f"HTTP request failed: {e}")
    except Exception as e:
        logger.error("Unexpected error in request", url=url, error=str(e))
        raise NonRetryableError(f"Unexpected error: {e}")


def chunk_list(items: List[T], chunk_size: int) -> List[List[T]]:
    """Split a list into chunks of specified size."""
    return [items[i : i + chunk_size] for i in range(0, len(items), chunk_size)]


def merge_dicts(dict1: Dict[str, Any], dict2: Dict[str, Any]) -> Dict[str, Any]:
    """Merge two dictionaries, with dict2 values taking precedence."""
    result = dict1.copy()
    result.update(dict2)
    return result


class RateLimiter:
    """Simple rate limiter for async operations."""

    def __init__(self, max_requests: int, time_window: float):
        self.max_requests = max_requests
        self.time_window = time_window
        self.requests = []

    async def acquire(self) -> None:
        """Acquire permission to make a request."""
        now = asyncio.get_event_loop().time()

        # Remove old requests outside the time window
        self.requests = [
            req_time for req_time in self.requests if now - req_time < self.time_window
        ]

        # Check if we can make a new request
        if len(self.requests) >= self.max_requests:
            # Calculate how long to wait
            oldest_request = min(self.requests)
            wait_time = self.time_window - (now - oldest_request)
            if wait_time > 0:
                await asyncio.sleep(wait_time)

        # Record this request
        self.requests.append(now)


class AsyncContextManager:
    """Base class for async context managers."""

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.stop()

    async def start(self):
        """Start the context manager."""
        pass

    async def stop(self):
        """Stop the context manager."""
        pass
