#!/usr/bin/env python3
"""
Script to create initial admin user for the FilersKeepers application.
This should be run once during initial setup.
"""

import asyncio
import sys
import getpass
from typing import Optional

from src.utilities.database import get_database, init_database
from src.api.auth import AuthManager


async def create_initial_admin(
    username: str = None, email: str = None, password: str = None, full_name: str = None
):
    """Create the initial admin user."""
    try:
        # Initialize database connection
        await init_database()
        database = get_database()

        auth_manager = AuthManager(database)

        # Get admin details if not provided
        if not username:
            username = input("Admin username: ").strip()

        if not email:
            email = input("Admin email: ").strip()

        if not password:
            password = getpass.getpass("Admin password: ").strip()
            confirm_password = getpass.getpass("Confirm password: ").strip()

            if password != confirm_password:
                print("❌ Passwords do not match!")
                return False

        if not full_name:
            full_name = input("Full name (optional): ").strip() or None

        # Create the admin user
        admin_user = await auth_manager.create_admin_user(
            username=username,
            email=email,
            password=password,
            full_name=full_name,
            is_superuser=True,  # First admin is always superuser
        )

        print(f"✅ Initial admin user created successfully!")
        print(f"Username: {admin_user.username}")
        print(f"Email: {admin_user.email}")
        print(f"Full Name: {admin_user.full_name}")
        print(f"Superuser: {admin_user.is_superuser}")
        print()
        print("🔐 You can now login to the admin interface using these credentials.")
        print("📝 Use the /auth/admin/login endpoint to get an access token.")

        return True

    except Exception as e:
        print(f"❌ Error creating admin user: {e}")
        return False


async def main():
    """Main function for CLI usage."""
    if len(sys.argv) > 1:
        if sys.argv[1] == "--help":
            print(
                "Usage: python -m src.utilities.create_admin [username] [email] [password] [full_name]"
            )
            print("Creates an initial admin user for the FilersKeepers application.")
            return

        username = sys.argv[1] if len(sys.argv) > 1 else None
        email = sys.argv[2] if len(sys.argv) > 2 else None
        password = sys.argv[3] if len(sys.argv) > 3 else None
        full_name = sys.argv[4] if len(sys.argv) > 4 else None

        success = await create_initial_admin(username, email, password, full_name)
    else:
        success = await create_initial_admin()

    if not success:
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
