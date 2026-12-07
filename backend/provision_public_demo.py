"""Provision one secure admin and deactivate seeded demo accounts."""
from __future__ import annotations

from getpass import getpass
import uuid

from werkzeug.security import generate_password_hash

from backend.utils.db import get_db_cursor


def main() -> None:
    name = input("Admin full name: ").strip()
    email = input("Admin email: ").strip().lower()
    if not name or not email:
        raise ValueError("Admin name and email are required.")

    password = getpass("New admin password (minimum 14 characters): ")
    confirmation = getpass("Confirm new admin password: ")
    if len(password) < 14:
        raise ValueError("The admin password must contain at least 14 characters.")
    if password != confirmation:
        raise ValueError("Passwords do not match.")

    print("This will deactivate every other user in this demo database.")
    if input('Type "RESET" to continue: ').strip() != "RESET":
        print("No changes made.")
        return

    password_hash = generate_password_hash(password)
    with get_db_cursor(commit=True) as cursor:
        cursor.execute("SELECT user_id FROM users WHERE LOWER(email) = %s", (email,))
        existing = cursor.fetchone()
        if existing:
            admin_id = existing["user_id"]
            cursor.execute(
                """
                UPDATE users
                SET name = %s, password_hash = %s, role = 'admin', status = 'Active'
                WHERE user_id = %s
                """,
                (name, password_hash, admin_id),
            )
        else:
            admin_id = f"USR-ADMIN-{uuid.uuid4().hex[:12].upper()}"
            cursor.execute(
                """
                INSERT INTO users (user_id, name, email, password_hash, role, status, mfa_enabled)
                VALUES (%s, %s, %s, %s, 'admin', 'Active', 1)
                """,
                (admin_id, name, email, password_hash),
            )
        cursor.execute("UPDATE users SET status = 'Inactive' WHERE user_id != %s", (admin_id,))

    print(f"Admin {email} is provisioned. Seeded demo accounts are inactive.")


if __name__ == "__main__":
    main()
