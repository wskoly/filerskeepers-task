#!/usr/bin/env python3
"""
Script to create API keys for the FilersKeepers application.
This can be run as a standalone script or imported for programmatic use.
"""

import asyncio
import sys
from typing import Optional

from src.utilities.database import get_database, init_database
from src.api.auth import AuthManager
from src.utilities.models import APIKeyRole


async def create_api_key(name: str, role: APIKeyRole = APIKeyRole.USER, database=None) -> str:
    """Create a new API key."""
    if database is None:
        await init_database()
        database = get_database()

    auth_manager = AuthManager(database)
    api_key_doc = await auth_manager.create_api_key(name=name, role=role)

    print(f"✅ API Key created successfully!")
    print(f"Name: {name}")
    print(f"Role: {role.value}")
    print(f"Key: {api_key_doc.key}")
    print(f"ID: {api_key_doc.id}")
    print(f"Created: {api_key_doc.created_at}")
    print()
    print("⚠️  Save this key securely - it cannot be retrieved again!")
    print(f"Use in API calls: -H 'Authorization: Bearer {api_key_doc.key}'")

    return api_key_doc.key


async def create_default_keys():
    """Create default API keys for development and testing."""
    try:
        # Initialize database connection
        await init_database()
        database = get_database()

        print("🔑 Creating default API keys...")

        # Create development key
        auth_manager = AuthManager(database)
        dev_key_obj = await auth_manager.create_api_key(
            name="Development Key", role=APIKeyRole.USER
        )

        # Create admin key
        admin_key_obj = await auth_manager.create_api_key(name="Admin Key", role=APIKeyRole.ADMIN)

        # Create crawler key
        crawler_key_obj = await auth_manager.create_api_key(
            name="Crawler Key", role=APIKeyRole.CRAWLER
        )

        print("\n📋 Summary:")
        print(f"Development Key (USER): {dev_key_obj.key}")
        print(f"Admin Key (ADMIN): {admin_key_obj.key}")
        print(f"Crawler Key (CRAWLER): {crawler_key_obj.key}")

        return dev_key_obj.key, admin_key_obj.key, crawler_key_obj.key

    except Exception as e:
        print(f"❌ Error creating API keys: {e}")
        sys.exit(1)


async def main():
    """Main function for CLI usage."""
    if len(sys.argv) > 1:
        name = " ".join(sys.argv[1:])
        await create_api_key(name)
    else:
        await create_default_keys()


if __name__ == "__main__":
    asyncio.run(main())
