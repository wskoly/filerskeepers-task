"""
Main FastAPI application.
"""

import sys
import time
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.utilities.config import settings
from src.utilities.logging import setup_logging, get_logger
from src.utilities.database import init_database, close_database
from src.api.books import router as books_router
from src.api.changes import router as changes_router
from src.api.admin import router as admin_router
from src.api.auth_admin import router as auth_admin_router
from src.api.health import router as health_router
from src.api.rate_limiting import limiter, redis_rate_limiter


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    logger = get_logger(__name__)

    # Startup
    logger.info("Starting FilersKeepers API", version="1.0.0")

    try:
        # Initialize database
        await init_database()
        logger.info("Database initialized")

        # Initialize Redis rate limiter
        await redis_rate_limiter.init_redis()
        logger.info("Rate limiter initialized")

        yield

    finally:
        # Shutdown
        logger.info("Shutting down FilersKeepers API")

        # Close database
        await close_database()
        logger.info("Database connection closed")

        # Close Redis
        await redis_rate_limiter.close_redis()
        logger.info("Redis connection closed")


# Setup logging
setup_logging()

# Create FastAPI app
app = FastAPI(
    title="FilersKeepers API",
    description="""
    ## REST API for the FilersKeepers book monitoring system
    
    This API provides access to book data crawled from books.toscrape.com with change detection and monitoring capabilities.
    
    ### Authentication
    All endpoints require API key authentication. You can use the API key in two ways:
    - **X-API-Key header**: `X-API-Key: your_api_key_here`
    - **Authorization header**: `Authorization: Bearer your_api_key_here`
    
    ### Getting Started
    1. **Get a demo API key**: POST to `/api/v1/auth/demo-api-key` to generate a demo key (expires in 24 hours)
    2. **Authorize in Swagger**: Click the "Authorize" button below and enter your API key
    3. **Test endpoints**: Try the `/api/v1/books` endpoint to retrieve book data
    
    ### API Key Formats
    - Demo keys: Read-only access, expires in 24 hours
    - Admin keys: Full access, managed by administrators
    
    For production use, contact your administrator to get a permanent API key.
    """,
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)


# Configure OpenAPI security schemes for API documentation
def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema

    from fastapi.openapi.utils import get_openapi

    openapi_schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )

    # Let FastAPI auto-detect security schemes from dependencies
    # Don't override the automatically generated security schemes

    app.openapi_schema = openapi_schema
    return app.openapi_schema


app.openapi = custom_openapi

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add rate limiting middleware
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Include routers
app.include_router(books_router, prefix=settings.api_v1_str)
app.include_router(changes_router, prefix=settings.api_v1_str)
app.include_router(admin_router, prefix=settings.api_v1_str)
app.include_router(auth_admin_router, prefix=settings.api_v1_str)
app.include_router(health_router)  # Health endpoints at root level


@app.get("/")
async def root():
    """Root endpoint with API information and testing instructions."""
    return {
        "name": "FilersKeepers API",
        "description": "Scalable web crawling and monitoring solution",
        "version": "1.0.0",
        "docs": "/docs",
        "redoc": "/redoc",
        "health": "/health",
        "status": "running",
        "authentication": {
            "description": "API requires authentication using API keys",
            "demo_key_endpoint": "/api/v1/auth/demo-api-key",
            "header_formats": [
                "X-API-Key: your_api_key_here",
                "Authorization: Bearer your_api_key_here",
            ],
            "demo_instructions": "Visit /api/v1/auth/demo-api-key to generate a demo API key for testing",
        },
        "testing_steps": [
            "1. Go to /api/v1/auth/demo-api-key to generate a demo API key",
            "2. Copy the generated API key",
            "3. Go to /docs for Swagger UI",
            "4. Click 'Authorize' button",
            "5. Enter your API key in either ApiKeyAuth or BearerAuth",
            "6. Test the API endpoints",
        ],
    }


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """Custom HTTP exception handler."""
    logger = get_logger(__name__)
    logger.warning(
        "HTTP exception", status_code=exc.status_code, detail=exc.detail, path=request.url.path
    )

    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.detail, "status_code": exc.status_code, "path": request.url.path},
    )


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    """General exception handler."""
    logger = get_logger(__name__)
    logger.error("Unhandled exception", error=str(exc), path=request.url.path, exc_info=True)

    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "status_code": 500, "path": request.url.path},
    )


# Add middleware to log requests
@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log all requests."""
    logger = get_logger(__name__)

    start_time = time.time()

    # Log request
    logger.info(
        "Request started",
        method=request.method,
        path=request.url.path,
        client_ip=request.client.host if request.client else None,
    )

    # Process request
    response = await call_next(request)

    # Log response
    process_time = time.time() - start_time
    logger.info(
        "Request completed",
        method=request.method,
        path=request.url.path,
        status_code=response.status_code,
        process_time=round(process_time, 3),
    )

    # Add process time header
    response.headers["X-Process-Time"] = str(round(process_time, 3))

    return response


if __name__ == "__main__":
    import uvicorn
    import time

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.debug,
        log_level=settings.log_level.lower(),
    )
