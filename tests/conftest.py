import pytest


@pytest.fixture(autouse=True)
def isolated_history_db(monkeypatch, tmp_path):
    """Ensure every offline test uses an isolated temporary SQLite history DB."""
    monkeypatch.setenv("HISTORY_DB_PATH", str(tmp_path / "test_history.db"))
