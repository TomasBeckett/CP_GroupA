from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

import pytest

from backend import reset_user_credentials as reset_module


def test_reset_updates_only_selected_user_and_preserves_role():
    executed = []
    user = {
        "user_id": "USR-ANA-001",
        "name": "Analyst User",
        "email": "analyst@fcip.id",
        "role": "analyst",
    }

    class Cursor:
        def execute(self, query, params=None):
            executed.append((query, params))

        def fetchone(self):
            return user

    @contextmanager
    def cursor_context(commit=False):
        assert commit is True
        yield Cursor()

    with patch.object(reset_module, "get_db_cursor", side_effect=cursor_context), patch.object(
        reset_module, "generate_password_hash", return_value="hashed-password"
    ):
        result = reset_module.reset_user_credentials(" ANALYST@FCIP.ID ", "a-secure-password")

    assert result["role"] == "analyst"
    assert executed[0][1] == ("analyst@fcip.id",)
    assert "WHERE user_id = %s" in executed[1][0]
    assert "role =" not in executed[1][0]
    assert executed[1][1] == ("hashed-password", "USR-ANA-001")


def test_reset_rejects_short_password_before_database_access():
    with patch.object(reset_module, "get_db_cursor") as get_db_cursor:
        with pytest.raises(ValueError, match="at least 14"):
            reset_module.reset_user_credentials("analyst@fcip.id", "short")

    get_db_cursor.assert_not_called()


def test_reset_rejects_unknown_user_without_updating():
    updates = []

    class Cursor:
        def execute(self, query, params=None):
            if query.startswith("UPDATE"):
                updates.append((query, params))

        def fetchone(self):
            return None

    @contextmanager
    def cursor_context(commit=False):
        yield Cursor()

    with patch.object(reset_module, "get_db_cursor", side_effect=cursor_context), patch.object(
        reset_module, "generate_password_hash", return_value="hashed-password"
    ):
        with pytest.raises(ValueError, match="No user found"):
            reset_module.reset_user_credentials("unknown@fcip.id", "a-secure-password")

    assert updates == []
