"""Reset one existing user's password and activate only that account."""
from __future__ import annotations

from getpass import getpass

from werkzeug.security import generate_password_hash

from backend.utils.db import get_db_cursor


MIN_PASSWORD_LENGTH = 14


def reset_user_credentials(email: str, password: str) -> dict:
    normalized_email = (email or "").strip().lower()
    if not normalized_email:
        raise ValueError("User email is required.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"The password must contain at least {MIN_PASSWORD_LENGTH} characters.")

    with get_db_cursor(commit=True) as cursor:
        cursor.execute(
            "SELECT user_id, name, email, role FROM users WHERE LOWER(TRIM(email)) = %s LIMIT 1",
            (normalized_email,),
        )
        user = cursor.fetchone()
        if not user:
            raise ValueError(f"No user found for {normalized_email}.")

        cursor.execute(
            "UPDATE users SET password_hash = %s, status = 'Active' WHERE user_id = %s",
            (generate_password_hash(password), user["user_id"]),
        )

    return user


def main() -> None:
    email = input("Account email to reset: ").strip().lower()
    password = getpass("New password (minimum 14 characters): ")
    confirmation = getpass("Confirm new password: ")
    if password != confirmation:
        raise ValueError("Passwords do not match.")

    print(f"This resets and activates only {email}; the account's role and other users are unchanged.")
    if input('Type "RESET" to continue: ').strip() != "RESET":
        print("No changes made.")
        return

    user = reset_user_credentials(email, password)
    print(f"Password reset for {user['email']} (role: {user['role']}); account is Active.")


if __name__ == "__main__":
    main()
