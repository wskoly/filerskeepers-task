"""
Configuration management using Pydantic Settings.
"""

from typing import Optional
from pydantic import Field, ConfigDict
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings."""

    model_config = ConfigDict(env_file=".env", env_file_encoding="utf-8")

    # General
    debug: bool = Field(default=False, description="Debug mode")
    log_level: str = Field(default="INFO", description="Logging level")

    # Database
    mongodb_url: str = Field(
        default="mongodb://mongodb:27017", description="MongoDB connection URL"
    )
    mongodb_database: str = Field(default="filerskeepers", description="MongoDB database name")

    # Redis
    redis_url: str = Field(default="redis://redis:6379/0", description="Redis connection URL")

    # API Configuration
    api_v1_str: str = Field(default="/api/v1", description="API v1 prefix")
    secret_key: str = Field(
        default="your-secret-key-change-this", description="Secret key for JWT tokens"
    )
    algorithm: str = Field(default="HS256", description="JWT algorithm")
    access_token_expire_minutes: int = Field(
        default=30, description="Access token expiration time in minutes"
    )

    # Rate limiting
    rate_limit_requests: int = Field(default=100, description="Rate limit requests per window")
    rate_limit_window: int = Field(default=3600, description="Rate limit window in seconds")

    # Crawler settings
    base_url: str = Field(default="https://books.toscrape.com", description="Base URL to crawl")
    concurrent_requests: int = Field(default=10, description="Number of concurrent requests")
    request_delay: float = Field(default=1.0, description="Delay between requests in seconds")
    retry_attempts: int = Field(default=3, description="Number of retry attempts")
    retry_delay: float = Field(default=5.0, description="Delay between retries in seconds")

    # Scheduler settings
    scheduler_timezone: str = Field(default="UTC", description="Scheduler timezone")
    daily_crawl_hour: int = Field(default=2, description="Hour to run daily crawl (0-23)")
    daily_crawl_minute: int = Field(default=0, description="Minute to run daily crawl (0-59)")

    # Email notifications
    smtp_host: Optional[str] = Field(default=None, description="SMTP host for email notifications")
    smtp_port: Optional[int] = Field(default=587, description="SMTP port")
    smtp_user: Optional[str] = Field(default=None, description="SMTP username")
    smtp_password: Optional[str] = Field(default=None, description="SMTP password")
    notification_email: Optional[str] = Field(
        default=None, description="Email address for notifications"
    )

    # Default Admin User
    default_admin_username: str = Field(default="admin", description="Default admin username")
    default_admin_email: str = Field(
        default="admin@filerskeepers.com", description="Default admin email"
    )
    default_admin_password: str = Field(default="admin123456", description="Default admin password")
    default_admin_fullname: str = Field(
        default="System Administrator", description="Default admin full name"
    )

    # Logging
    log_file_path: str = Field(default="./logs/app.log", description="Log file path")
    log_rotation_size: str = Field(default="10MB", description="Log rotation size")
    log_retention_count: int = Field(default=5, description="Number of log files to retain")


# Global settings instance
settings = Settings()


def get_settings() -> Settings:
    """Get the global settings instance."""
    return settings
