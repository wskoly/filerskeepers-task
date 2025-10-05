"""
Authentication and security utilities for the API.
"""

import secrets
import hashlib
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List

from fastapi import HTTPException, Security, Depends, status, Request
from fastapi.security import (
    HTTPBearer,
    HTTPAuthorizationCredentials,
    APIKeyHeader,
)
from jose import JWTError, jwt
from passlib.context import CryptContext
from bson import ObjectId
from pymongo import ASCENDING

from src.utilities.config import settings
from src.utilities.logging import LoggerMixin
from src.utilities.models import APIKey, APIKeyRole, AdminUser
from src.utilities.database import get_database


# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Bearer token security with OAuth2 scheme for proper Swagger integration
security = HTTPBearer(auto_error=False)

# X-API-Key header security for Swagger UI integration
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def get_api_key_from_header(request: Request) -> Optional[str]:
    """Extract API key from X-API-Key header or Authorization header."""
    # Try X-API-Key header first
    api_key = request.headers.get("X-API-Key")
    if api_key:
        return api_key

    # Try Authorization header with Bearer token
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        return auth_header[7:]  # Remove "Bearer " prefix

    return None


class AuthManager(LoggerMixin):
    """Manages authentication and API keys."""

    def __init__(self, database=None):
        super().__init__()
        self.database = database
        self.secret_key = settings.secret_key
        self.algorithm = settings.algorithm
        self.access_token_expire_minutes = settings.access_token_expire_minutes

    async def _get_collection(self):
        """Get the API keys collection."""
        if self.database is None:
            self.database = get_database()
        return self.database.api_keys

    def create_access_token(self, data: dict, expires_delta: Optional[timedelta] = None) -> str:
        """Create a JWT access token."""
        to_encode = data.copy()
        if expires_delta:
            expire = datetime.utcnow() + expires_delta
        else:
            expire = datetime.utcnow() + timedelta(minutes=self.access_token_expire_minutes)

        to_encode.update({"exp": expire})
        encoded_jwt = jwt.encode(to_encode, self.secret_key, algorithm=self.algorithm)
        return encoded_jwt

    def verify_token(self, token: str) -> Optional[Dict[str, Any]]:
        """Verify and decode a JWT token."""
        try:
            payload = jwt.decode(token, self.secret_key, algorithms=[self.algorithm])
            return payload
        except JWTError as e:
            self.log_error("Token verification failed", error=str(e))
            return None

    @staticmethod
    def hash_password(password: str) -> str:
        """Hash a password for storage."""
        return pwd_context.hash(password)

    @staticmethod
    def verify_password(plain_password: str, hashed_password: str) -> bool:
        """Verify a password against its hash."""
        return pwd_context.verify(plain_password, hashed_password)

    async def create_admin_user(
        self,
        username: str,
        email: str,
        password: str,
        full_name: Optional[str] = None,
        is_superuser: bool = False,
    ) -> AdminUser:
        """Create a new admin user."""
        try:
            collection = await self._get_admin_collection()

            # Check if username already exists
            existing_user = await collection.find_one({"username": username})
            if existing_user:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail="Username already exists"
                )

            # Check if email already exists
            existing_email = await collection.find_one({"email": email})
            if existing_email:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail="Email already exists"
                )

            password_hash = self.hash_password(password)

            admin_doc = {
                "username": username,
                "email": email,
                "password_hash": password_hash,
                "full_name": full_name,
                "is_active": True,
                "is_superuser": is_superuser,
                "created_at": datetime.utcnow(),
                "last_login": None,
                "created_by": "system",
            }

            result = await collection.insert_one(admin_doc)
            admin_doc["_id"] = result.inserted_id

            self.log_info(
                "Admin user created", username=username, email=email, is_superuser=is_superuser
            )

            return AdminUser(**admin_doc)

        except Exception as e:
            self.log_error("Failed to create admin user", username=username, error=str(e))
            raise

    async def authenticate_admin(self, username: str, password: str) -> Optional[AdminUser]:
        """Authenticate an admin user by username and password."""
        try:
            collection = await self._get_admin_collection()

            admin_doc = await collection.find_one({"username": username, "is_active": True})

            if not admin_doc:
                return None

            if not self.verify_password(password, admin_doc["password_hash"]):
                return None

            # Update last login
            await collection.update_one(
                {"_id": admin_doc["_id"]}, {"$set": {"last_login": datetime.utcnow()}}
            )

            self.log_info("Admin user authenticated", username=username)
            return AdminUser(**admin_doc)

        except Exception as e:
            self.log_error("Failed to authenticate admin", username=username, error=str(e))
            return None

    async def create_admin_token(self, admin_user: AdminUser) -> str:
        """Create a JWT token for an admin user."""
        token_data = {
            "sub": str(admin_user.id),
            "username": admin_user.username,
            "email": admin_user.email,
            "is_superuser": admin_user.is_superuser,
            "type": "admin",
        }
        return self.create_access_token(token_data)

    async def _get_admin_collection(self):
        """Get the admin users collection."""
        if self.database is None:
            self.database = get_database()
        return self.database.admin_users

    @staticmethod
    def generate_api_key() -> str:
        """Generate a new API key."""
        # Generate a secure random key
        key = secrets.token_urlsafe(32)
        return f"fk_{key}"

    @staticmethod
    def hash_api_key(api_key: str) -> str:
        """Hash an API key for storage."""
        return hashlib.sha256(api_key.encode()).hexdigest()

    async def create_api_key(
        self,
        name: str,
        role: APIKeyRole = APIKeyRole.USER,
        permissions: List[str] = None,
        expires_in_days: Optional[int] = None,
    ) -> APIKey:
        """Create a new API key with role and permissions."""
        try:
            collection = await self._get_collection()

            api_key = self.generate_api_key()
            key_hash = self.hash_api_key(api_key)

            expires_at = None
            if expires_in_days:
                expires_at = datetime.utcnow() + timedelta(days=expires_in_days)

            api_key_doc = {
                "key": key_hash,
                "name": name,
                "role": role.value,
                "permissions": permissions or [],
                "is_active": True,
                "created_at": datetime.utcnow(),
                "last_used": None,
                "usage_count": 0,
                "expires_at": expires_at,
                "created_by": "system",
            }

            result = await collection.insert_one(api_key_doc)
            api_key_doc["_id"] = result.inserted_id

            self.log_info("API key created", name=name, key_id=str(result.inserted_id))

            # Return APIKey object with the unhashed key for the user
            api_key_obj = APIKey(**api_key_doc)
            api_key_obj.key = api_key  # Set unhashed key for return
            return api_key_obj

        except Exception as e:
            self.log_error("Failed to create API key", name=name, error=str(e))
            raise

    async def verify_api_key(self, api_key: str) -> Optional[APIKey]:
        """Verify an API key and return the key document if valid."""
        try:
            collection = await self._get_collection()
            key_hash = self.hash_api_key(api_key)

            # Find the API key in database
            api_key_doc = await collection.find_one({"key": key_hash, "is_active": True})

            if api_key_doc:
                # Update last used timestamp and usage count
                await collection.update_one(
                    {"_id": api_key_doc["_id"]},
                    {"$set": {"last_used": datetime.utcnow()}, "$inc": {"usage_count": 1}},
                )

                self.log_debug("API key verified", key_id=str(api_key_doc["_id"]))
                return APIKey(**api_key_doc)

            self.log_warning("Invalid API key attempted", key_prefix=api_key[:10])
            return None

        except Exception as e:
            self.log_error("Failed to verify API key", error=str(e))
            return None

    async def revoke_api_key(self, key_id: str) -> bool:
        """Revoke an API key."""
        try:
            collection = await self._get_collection()

            result = await collection.update_one(
                {"_id": ObjectId(key_id)}, {"$set": {"is_active": False}}
            )

            if result.modified_count > 0:
                self.log_info("API key revoked", key_id=key_id)
                return True
            else:
                self.log_warning("API key not found for revocation", key_id=key_id)
                return False

        except Exception as e:
            self.log_error("Failed to revoke API key", key_id=key_id, error=str(e))
            return False

    def check_permission(self, api_key: APIKey, required_permission: str) -> bool:
        """Check if an API key has a specific permission."""
        if not api_key.is_active:
            return False

        # Check if key is expired
        if api_key.expires_at and api_key.expires_at < datetime.utcnow():
            return False

        # Admin role has all permissions
        if api_key.role == APIKeyRole.ADMIN:
            return True

        # Check specific permissions
        if required_permission in api_key.permissions:
            return True

        # Role-based default permissions
        role_permissions = {
            APIKeyRole.USER: ["books:read", "changes:read"],
            APIKeyRole.READ_ONLY: ["books:read", "changes:read"],
            APIKeyRole.CRAWLER: ["books:read", "books:write", "crawl:manage"],
            APIKeyRole.ADMIN: ["*"],  # All permissions
        }

        default_permissions = role_permissions.get(api_key.role, [])
        return required_permission in default_permissions or "*" in default_permissions

    def require_permission(self, required_permission: str):
        """Decorator factory for requiring specific permissions."""

        def decorator(func):
            async def wrapper(*args, **kwargs):
                # Extract API key from kwargs (dependency injection)
                api_key = kwargs.get("api_key")
                if not api_key or not self.check_permission(api_key, required_permission):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Permission required: {required_permission}",
                    )
                return await func(*args, **kwargs)

            return wrapper

        return decorator


# Global auth manager instance
auth_manager = AuthManager()


async def get_current_api_key_dual(
    api_key_header: Optional[str] = Security(api_key_header),
    bearer_token: Optional[HTTPAuthorizationCredentials] = Security(security),
) -> APIKey:
    """
    Dependency to get current API key from either X-API-Key header or Authorization Bearer token.
    This supports both authentication methods and is compatible with Swagger UI.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    api_key = None

    # Try X-API-Key header first
    if api_key_header:
        api_key = api_key_header
    # Try Authorization Bearer token
    elif bearer_token and bearer_token.credentials:
        api_key = bearer_token.credentials

    if not api_key:
        raise credentials_exception

    # Check if it's a JWT token or API key
    if api_key.startswith("fk_"):
        # API Key authentication
        api_key_doc = await auth_manager.verify_api_key(api_key)
        if not api_key_doc:
            raise credentials_exception
        return api_key_doc
    else:
        # JWT Token authentication (for future use)
        payload = auth_manager.verify_token(api_key)
        if not payload:
            raise credentials_exception

        # For now, create a temporary API key object for JWT tokens
        temp_api_key = APIKey(
            key="jwt_token", name="JWT Authentication", is_active=True, created_at=datetime.utcnow()
        )
        return temp_api_key


async def get_current_api_key(request: Request) -> APIKey:
    """Dependency to get current API key from request headers."""

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    # Get API key from headers
    api_key = await get_api_key_from_header(request)
    if not api_key:
        raise credentials_exception

    # Check if it's a JWT token or API key
    if api_key.startswith("fk_"):
        # API Key authentication
        api_key_doc = await auth_manager.verify_api_key(api_key)
        if not api_key_doc:
            raise credentials_exception
        return api_key_doc
    else:
        # JWT Token authentication (for future use)
        payload = auth_manager.verify_token(api_key)
        if not payload:
            raise credentials_exception

        # For now, create a temporary API key object for JWT tokens
        temp_api_key = APIKey(
            key="jwt_token", name="JWT Authentication", is_active=True, created_at=datetime.utcnow()
        )
        return temp_api_key


async def get_optional_api_key(request: Request) -> Optional[APIKey]:
    """Optional dependency to get API key (for public endpoints with optional auth)."""
    try:
        return await get_current_api_key(request)
    except HTTPException:
        return None


async def get_admin_api_key(
    current_api_key: APIKey = Depends(get_current_api_key_dual),
) -> APIKey:
    """Dependency to ensure the current API key has admin permissions."""
    if current_api_key.role != APIKeyRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required"
        )
    return current_api_key


async def get_current_admin_user(
    credentials: HTTPAuthorizationCredentials = Security(security),
) -> AdminUser:
    """Dependency to get current admin user from JWT token."""

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid admin credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not credentials or not credentials.credentials:
        raise credentials_exception

    token = credentials.credentials

    # This should be a JWT token for admin users
    if token.startswith("fk_"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Admin login required")

    # Verify JWT token
    payload = auth_manager.verify_token(token)
    if not payload or payload.get("type") != "admin":
        raise credentials_exception

    # Get admin user from database
    try:
        collection = await auth_manager._get_admin_collection()
        admin_doc = await collection.find_one(
            {"_id": ObjectId(payload.get("sub")), "is_active": True}
        )

        if not admin_doc:
            raise credentials_exception

        return AdminUser(**admin_doc)

    except Exception as e:
        auth_manager.log_error("Failed to get admin user from token", error=str(e))
        raise credentials_exception


async def get_superuser_admin(
    current_admin: AdminUser = Depends(get_current_admin_user),
) -> AdminUser:
    """Dependency to ensure the current admin has superuser privileges."""
    if not current_admin.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Superuser privileges required"
        )
    return current_admin


async def require_permission(permission: str):
    """Factory for creating permission-checking dependencies."""

    async def check_permission_dependency(
        current_api_key: APIKey = Depends(get_current_api_key),
    ) -> APIKey:
        if not auth_manager.check_permission(current_api_key, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=f"Permission required: {permission}"
            )
        return current_api_key

    return check_permission_dependency


class RateLimitExceededException(HTTPException):
    """Exception raised when rate limit is exceeded."""

    def __init__(self, detail: str = "Rate limit exceeded"):
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
            headers={"Retry-After": "3600"},  # 1 hour
        )
