# FilersKeepers - Production Web Crawling System

[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/release/python-312/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.104.1-green.svg)](https://fastapi.tiangolo.com/)
[![MongoDB](https://img.shields.io/badge/MongoDB-7.0-green.svg)](https://www.mongodb.com/)
[![Docker](https://img.shields.io/badge/Docker-compose-blue.svg)](https://docs.docker.com/compose/)
[![Redis](https://img.shields.io/badge/Redis-7.2-red.svg)](https://redis.io/)

A production-ready, scalable web crawling system designed for monitoring book data from [books.toscrape.com](https://books.toscrape.com). This comprehensive solution provides fault-tolerant crawling, intelligent change detection, and a secure REST API with authentication and rate limiting.

## 🏗️ System Architecture

The system consists of five main components:

- **🕷️ Crawler**: Async web crawler with retry logic, resume capability, and raw HTML storage
- **📅 Scheduler**: APScheduler-based daily change detection with email notifications
- **🚀 API**: Secure FastAPI REST service with authentication, rate limiting, and comprehensive filtering
- **🗄️ Database**: MongoDB for efficient data storage with optimized schemas and indexes
- **⚡ Cache/Rate Limiting**: Redis for high-performance rate limiting and caching

## 🎯 Key Features

### ✅ Part 1: Robust & Scalable Crawler
- **Async Programming**: Built with `aiohttp` for high-performance concurrent crawling
- **Retry Logic**: Exponential backoff with configurable retry attempts and delays
- **Resume Capability**: Intelligent resumption from last successful crawl point
- **Pydantic Schemas**: Type-safe data validation and serialization
- **MongoDB Storage**: Optimized schemas with efficient querying and deduplication
- **Raw HTML Storage**: Fallback HTML snapshots for each book page
- **Metadata Tracking**: Comprehensive crawl timestamps, status, and source URLs

### ✅ Part 2: Intelligent Scheduler & Change Detection
- **APScheduler**: Production-ready scheduling with cron-like triggers
- **Change Detection**: Content hash comparison for efficient change identification
- **Change Logging**: Detailed change tracking with timestamps and descriptions
- **Email Notifications**: SMTP-based alerts for new books and significant changes
- **Daily Reports**: Automated JSON/CSV reports with change summaries
- **Logging & Monitoring**: Structured logging with health checks

### ✅ Part 3: Secure REST API
- **FastAPI Framework**: Modern, high-performance API with automatic OpenAPI documentation
- **Authentication**: API key-based authentication with role-based access control
- **Rate Limiting**: Redis-powered rate limiting (configurable requests/hour)
- **Comprehensive Filtering**: Category, price range, rating (case-insensitive), availability, and sorting
- **Pagination**: Efficient pagination with configurable page sizes
- **Error Handling**: Proper HTTP status codes with detailed error messages
- **OpenAPI/Swagger**: Auto-generated interactive API documentation at `/docs`

## 📁 Project Structure

```
filerskeepers-task/
├── src/
│   ├── api/                    # FastAPI REST API
│   │   ├── admin.py           # Admin management endpoints
│   │   ├── auth.py            # Authentication & API key management
│   │   ├── auth_admin.py      # Admin authentication
│   │   ├── books.py           # Book endpoints with filtering
│   │   ├── changes.py         # Change log endpoints
│   │   ├── health.py          # Health check endpoints
│   │   ├── main.py            # FastAPI application
│   │   └── rate_limiting.py   # Redis-based rate limiting
│   ├── crawler/               # Web crawler system
│   │   ├── main.py            # Crawler entry point
│   │   ├── repository.py      # Database operations
│   │   └── web_crawler.py     # Core crawling logic
│   ├── scheduler/             # Task scheduler
│   │   ├── main.py            # Scheduler entry point
│   │   ├── change_detector.py # Change detection logic
│   │   └── notifications.py   # Email notification system
│   └── utilities/             # Shared utilities
│       ├── config.py          # Configuration management
│       ├── create_admin.py    # Admin user creation
│       ├── create_api_key.py  # API key generation
│       ├── database.py        # Database connection
│       ├── database_init.py   # Database initialization
│       ├── helpers.py         # Utility functions
│       ├── logging.py         # Structured logging
│       └── models.py          # Pydantic models
├── tests/                     # Comprehensive test suite
│   ├── conftest.py           # Test configuration
│   ├── test_api.py           # API endpoint tests
│   ├── test_crawler.py       # Crawler functionality tests
│   └── test_models.py        # Model validation tests
├── docker/                   # Docker configuration
│   ├── Dockerfile.api        # API service container
│   ├── Dockerfile.crawler    # Crawler service container
│   ├── Dockerfile.init       # Database initialization
│   └── Dockerfile.scheduler  # Scheduler service container
├── logs/                     # Application logs
├── data/                     # Data storage
├── docker-compose.yml        # Service orchestration
├── requirements.txt          # Python dependencies
├── pyproject.toml           # Project configuration
├── .env                     # Environment variables
├── README.md                 # This documentation
```

## 🚀 Quick Start

### Prerequisites
- Python 3.12+
- Docker & Docker Compose
- Git

### Installation

1. **Clone the repository**
```bash
git clone <repository-url>
cd filerskeepers-task
```

2. **Create environment configuration**
```bash
# Create .env file copying from .env.example
cp .env.example .env
```

3. **Start the system**
```bash
docker-compose up --build -d
```

4. **Verify installation**
```bash
# Check health
curl http://localhost:8000/health

# View API documentation
# Open: http://localhost:8000/docs
```

5. **Create API key**
```bash
# Create an API key for accessing the API using following endpoint in swagger UI:
POST /api/v1/auth/demo-api-key
```

## 🔧 Environment Configuration

Create a `.env` file in the root directory. Choose the appropriate configuration.
use debug=true for development and debug=false for production.
debug=true starts crawling on startup.



## 📊 API Usage Examples

### Using Swagger UI (Recommended)
1. Go to http://localhost:8000/docs
2. For **regular endpoints** (books, changes, health):
   - Click "Authorize" button
   - Use the demo API key endpoint: `POST /api/v1/auth/demo-api-key`
   - Copy the generated API key
   - Paste it in the authorization field

3. For **admin endpoints**:
   - Use the login endpoint to get a bearer token
   - Login with admin credentials from `.env` file
   - Use the bearer token for admin operations

### API Endpoints
- `GET /api/v1/books` - List books with filtering
- `GET /api/v1/books/{book_id}` - Get specific book  
- `GET /api/v1/changes` - View recent changes
- `GET /health` - System health (no auth required)
- `POST /api/v1/auth/demo-api-key` - Generate demo API key
- `POST /api/v1/auth/admin/login` - Login for admin token

### Example Filters
Test these in Swagger UI or use with curl:
```bash
# Books by category
/api/v1/books?category=Fiction

# Price range
/api/v1/books?min_price=10&max_price=25

# Rating (case insensitive: 1-5 or One-Five)
/api/v1/books?rating=five
/api/v1/books?rating=5
/api/v1/books?rating=FOUR

# Combined filters
/api/v1/books?category=Fiction&rating=four&in_stock=true&sort_by=price&sort_order=desc
```

## 🧪 Testing

### Run Test Suite
```bash
# Run all tests
docker exec filerskeepers_api python -m pytest tests/ -v

# Run specific tests
docker exec filerskeepers_api python -m pytest tests/test_api.py -v
docker exec filerskeepers_api python -m pytest tests/test_crawler.py -v

# Run with coverage
docker exec filerskeepers_api python -m pytest tests/ --cov=src --cov-report=html
```

## 📅 Operations

### Automatic Schedule
- **Daily Crawl**: 20:10 UTC
- **Change Detection**: After each crawl
- **Health Checks**: Every hour

### Manual Operations
```bash
# Manual crawl
docker exec filerskeepers_crawler python -m src.crawler.main

# Check logs
docker logs filerskeepers_api --tail=50
docker logs filerskeepers_scheduler --tail=50
docker logs filerskeepers_crawler --tail=50

```

## 🗄️ Database Schema

### Books Collection
```json
{
  "_id": "ObjectId",
  "name": "Book Title",
  "description": "Book description",
  "category": "Fiction",
  "price_including_tax": 25.99,
  "price_excluding_tax": 23.99,
  "availability": {
    "in_stock": true,
    "quantity": 15,
    "status_text": "In stock (15 available)"
  },
  "number_of_reviews": 42,
  "image_url": "https://books.toscrape.com/media/cache/...",
  "rating": "Four",
  "url": "https://books.toscrape.com/catalogue/book-title_123/index.html",
  "content_hash": "sha256_hash",
  "raw_html": "<html>...</html>",
  "metadata": {
    "crawl_timestamp": "2024-01-01T12:00:00Z",
    "last_modified": "2024-01-01T12:00:00Z",
    "source_url": "https://books.toscrape.com/catalogue/book-title_123/index.html"
  }
}
```

## 🔐 Security Features

- **API Key Authentication**: Secure key-based access control
- **Rate Limiting**: Redis-powered request throttling
- **Input Validation**: Comprehensive Pydantic validation
- **Error Handling**: Secure error responses
- **Password Hashing**: Bcrypt for admin passwords
- **Environment Variables**: Secure configuration management

### Database Operations
```bash
# Initialize database
docker exec filerskeepers_api python -m src.utilities.database_init

# Database access
docker exec -it filerskeepers_mongodb mongosh filerskeepers

# Check statistics
docker exec -it filerskeepers_mongodb mongosh filerskeepers --eval "
db.books.countDocuments();
db.change_logs.countDocuments();
db.api_keys.countDocuments();
"
```

## 🐛 Troubleshooting

### Common Issues

1. **MongoDB Connection Failed**
   ```bash
   # Check MongoDB status
   docker logs filerskeepers_mongodb
   docker-compose ps
   ```

2. **Redis Connection Failed**
   ```bash
   # Check Redis status
   docker logs filerskeepers_redis
   docker exec filerskeepers_redis redis-cli ping
   ```

3. **API Key Not Working**
   ```bash
   # Recreate API key
   docker exec filerskeepers_api python -m src.utilities.create_api_key \
     --username admin --description "New Key"
   ```

4. **Crawler Errors**
   ```bash
   # Check logs and reduce concurrency
   docker logs filerskeepers_crawler
   # Reduce CONCURRENT_REQUESTS in .env
   ```

5. **Rate Limiting Issues**
   ```bash
   # Increase limits in .env
   RATE_LIMIT_REQUESTS=1000
   docker-compose restart
   ```

### Debug Mode
```bash
# Enable debug in .env
DEBUG=true
LOG_LEVEL=DEBUG

# Restart services
docker-compose restart
```

