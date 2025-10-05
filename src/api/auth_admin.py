"""
Admin authentication API endpoints.
Provides admin login and API key management functionality.
"""

from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, EmailStr

from src.api.auth import auth_manager, get_current_admin_user, get_superuser_admin, AuthManager
from src.utilities.models import APIKey, APIKeyRole, AdminUser
from src.utilities.database import get_database


router = APIRouter(prefix="/auth", tags=["authentication"])


class AdminLoginRequest(BaseModel):
    """Request model for admin login."""

    username: str = Field(description="Admin username")
    password: str = Field(description="Admin password")


class AdminLoginResponse(BaseModel):
    """Response model for admin login."""

    access_token: str = Field(description="JWT access token")
    token_type: str = Field(default="bearer", description="Token type")
    admin_info: dict = Field(description="Admin user information")


class CreateAdminRequest(BaseModel):
    """Request model for creating admin users."""

    username: str = Field(description="Admin username")
    email: EmailStr = Field(description="Admin email")
    password: str = Field(min_length=8, description="Admin password")
    full_name: Optional[str] = Field(default=None, description="Full name")
    is_superuser: bool = Field(default=False, description="Superuser privileges")


class CreateAPIKeyRequest(BaseModel):
    """Request model for creating API keys."""

    name: str = Field(description="Name/description of the API key")
    role: APIKeyRole = Field(default=APIKeyRole.USER, description="Role for the API key")
    permissions: Optional[List[str]] = Field(default=None, description="Specific permissions")
    expires_in_days: Optional[int] = Field(default=None, description="Expiration in days")


class APIKeyResponse(BaseModel):
    """Response model for API key information."""

    id: str = Field(description="API key ID")
    name: str = Field(description="Name/description")
    role: str = Field(description="Role")
    permissions: List[str] = Field(description="Permissions")
    is_active: bool = Field(description="Active status")
    created_at: datetime = Field(description="Creation timestamp")
    last_used: Optional[datetime] = Field(description="Last used timestamp")
    usage_count: int = Field(description="Usage count")
    expires_at: Optional[datetime] = Field(description="Expiration timestamp")
    created_by: Optional[str] = Field(description="Creator")


@router.post("/admin/login", response_model=AdminLoginResponse)
async def admin_login(request: AdminLoginRequest):
    """Admin login endpoint."""
    try:
        # Authenticate admin user
        admin_user = await auth_manager.authenticate_admin(request.username, request.password)

        if not admin_user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password"
            )

        # Create JWT token
        access_token = await auth_manager.create_admin_token(admin_user)

        return AdminLoginResponse(
            access_token=access_token,
            admin_info={
                "username": admin_user.username,
                "email": admin_user.email,
                "full_name": admin_user.full_name,
                "is_superuser": admin_user.is_superuser,
            },
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Login failed: {str(e)}"
        )


@router.post("/admin/create", response_model=dict)
async def create_admin_user(
    request: CreateAdminRequest, current_admin: AdminUser = Depends(get_superuser_admin)
):
    """Create a new admin user (Superuser only)."""
    try:
        admin_user = await auth_manager.create_admin_user(
            username=request.username,
            email=request.email,
            password=request.password,
            full_name=request.full_name,
            is_superuser=request.is_superuser,
        )

        return {
            "message": "Admin user created successfully",
            "username": admin_user.username,
            "email": admin_user.email,
            "is_superuser": admin_user.is_superuser,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create admin user: {str(e)}",
        )


@router.post(
    "/admin/api-keys",
    response_model=dict,
    responses={
        201: {"description": "API key created successfully"},
        401: {"description": "Authentication required"},
        403: {"description": "Admin privileges required"},
    },
)
async def create_api_key(
    request: CreateAPIKeyRequest,
    current_admin: AdminUser = Depends(get_current_admin_user),
    database=Depends(get_database),
):
    """Create a new API key (Admin only).
    Use following for permissions:
    ["books:read", "changes:read"]
    """
    try:
        auth_mgr = AuthManager(database)
        api_key_obj = await auth_mgr.create_api_key(
            name=request.name,
            role=request.role,
            permissions=request.permissions,
            expires_in_days=request.expires_in_days,
        )

        return {
            "message": "API key created successfully",
            "api_key": api_key_obj.key,
            "id": str(api_key_obj.id),
            "name": api_key_obj.name,
            "role": api_key_obj.role,
            "expires_at": api_key_obj.expires_at,
        }

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create API key: {str(e)}",
        )


@router.get(
    "/admin/api-keys",
    response_model=List[APIKeyResponse],
    responses={
        200: {"description": "List of API keys"},
        401: {"description": "Authentication required"},
        403: {"description": "Admin privileges required"},
    },
)
async def list_api_keys(
    current_admin: AdminUser = Depends(get_current_admin_user),
    database=Depends(get_database),
    limit: int = 50,
    offset: int = 0,
):
    """List all API keys (Admin only)."""
    try:
        collection = database.api_keys

        # Get API keys with pagination
        cursor = collection.find({}).skip(offset).limit(limit).sort("created_at", -1)
        api_keys = []

        async for doc in cursor:
            api_keys.append(
                APIKeyResponse(
                    id=str(doc["_id"]),
                    name=doc["name"],
                    role=doc.get("role", "user"),
                    permissions=doc.get("permissions", []),
                    is_active=doc["is_active"],
                    created_at=doc["created_at"],
                    last_used=doc.get("last_used"),
                    usage_count=doc.get("usage_count", 0),
                    expires_at=doc.get("expires_at"),
                    created_by=doc.get("created_by"),
                )
            )

        return api_keys

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list API keys: {str(e)}",
        )


@router.delete(
    "/admin/api-keys/{key_id}",
    responses={
        200: {"description": "API key revoked successfully"},
        401: {"description": "Authentication required"},
        403: {"description": "Admin privileges required"},
        404: {"description": "API key not found"},
    },
)
async def revoke_api_key(
    key_id: str,
    current_admin: AdminUser = Depends(get_current_admin_user),
    database=Depends(get_database),
):
    """Revoke/deactivate an API key (Admin only)."""
    try:
        auth_mgr = AuthManager(database)
        success = await auth_mgr.revoke_api_key(key_id)

        if success:
            return {"message": "API key revoked successfully"}
        else:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to revoke API key: {str(e)}",
        )


@router.get("/admin/profile")
async def get_admin_profile(current_admin: AdminUser = Depends(get_current_admin_user)):
    """Get current admin user profile."""
    return {
        "username": current_admin.username,
        "email": current_admin.email,
        "full_name": current_admin.full_name,
        "is_superuser": current_admin.is_superuser,
        "created_at": current_admin.created_at,
        "last_login": current_admin.last_login,
    }


@router.post("/demo-api-key", response_model=dict)
async def create_demo_api_key(database=Depends(get_database)):
    """Create a demo API key for testing (Public endpoint)."""
    try:
        auth_mgr = AuthManager(database)

        # Generate a unique demo key name with timestamp
        demo_name = f"demo-{datetime.now().strftime('%Y%m%d%H%M%S')}"

        api_key_obj = await auth_mgr.create_api_key(
            name=demo_name,
            role=APIKeyRole.READ_ONLY,  # Limited permissions for demo
            permissions=["books:read", "changes:read"],
            expires_in_days=1,  # Expires in 1 day
        )

        return {
            "message": "Demo API key created successfully",
            "api_key": api_key_obj.key,
            "name": api_key_obj.name,
            "role": api_key_obj.role,
            "permissions": api_key_obj.permissions,
            "expires_at": api_key_obj.expires_at,
            "note": "This is a demo API key with read-only access that expires in 24 hours. Use it in the 'X-API-Key' header or as a Bearer token in the 'Authorization' header.",
        }

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create demo API key: {str(e)}",
        )
