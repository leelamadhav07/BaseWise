from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import json
from uuid import UUID

import psycopg2
from psycopg2.extras import DateRange, NumericRange
import pytest

from app.services.sql_execution_service import (
    SQLExecutionError,
    SQLExecutionService,
    normalize_cell,
)


class FakeCursor:
    """In-memory fake psycopg2 cursor for offline execution tests."""

    def __init__(self, description=None, rows=None, error_on_execute=None, rowcount: int = -1):
        self.description = description
        self._rows = list(rows or [])
        self._error_on_execute = error_on_execute
        self.rowcount = rowcount
        self.execute_calls: list[str] = []
        self.fetchmany_calls: list[int] = []
        self.closed = False

    def execute(self, sql: str):
        self.execute_calls.append(sql)
        if self._error_on_execute is not None and not sql.startswith("SET LOCAL"):
            raise self._error_on_execute

    def fetchmany(self, size: int):
        self.fetchmany_calls.append(size)
        return self._rows[:size]

    def close(self):
        self.closed = True


class FakeConnection:
    """In-memory fake psycopg2 connection tracking commits and rollbacks."""

    def __init__(self, cursor_obj: FakeCursor, autocommit: bool = False):
        self._cursor = cursor_obj
        self.autocommit = autocommit
        self.committed = 0
        self.rolled_back = 0

    def cursor(self):
        return self._cursor

    def commit(self):
        self.committed += 1

    def rollback(self):
        self.rolled_back += 1


class FakeDatabase:
    """In-memory fake Database wrapper."""

    def __init__(self, connection=None, connected: bool = True):
        self.connection = connection
        self._connected = connected
        self.connect_calls = 0

    def is_connected(self) -> bool:
        return self._connected

    def connect(self):
        self.connect_calls += 1
        self._connected = True
        return self.connection


def test_execute_normal_rows_returns_expected_metadata():
    cursor = FakeCursor(
        description=[("id",), ("name",)],
        rows=[(1, "Alice"), (2, "Bob")],
    )
    conn = FakeConnection(cursor)
    db = FakeDatabase(conn)
    service = SQLExecutionService(max_rows=10, statement_timeout_ms=5000)

    result = service.execute(db, "SELECT id, name FROM customers")

    assert result["columns"] == ["id", "name"]
    assert result["rows"] == [[1, "Alice"], [2, "Bob"]]
    assert result["row_count"] == 2
    assert result["truncated"] is False
    assert isinstance(result["execution_time_ms"], float)
    assert result["execution_time_ms"] >= 0.0
    assert cursor.execute_calls == [
        "SET LOCAL statement_timeout = 5000",
        "SELECT id, name FROM customers",
    ]
    assert cursor.fetchmany_calls == [11]
    assert conn.committed == 1
    assert conn.rolled_back == 0
    assert cursor.closed is True


def test_execute_zero_rows_and_none_description():
    empty_cursor = FakeCursor(description=[("id",)], rows=[])
    empty_conn = FakeConnection(empty_cursor)
    empty_result = SQLExecutionService().execute(FakeDatabase(empty_conn), "SELECT id FROM books WHERE 1=0")
    assert empty_result["columns"] == ["id"]
    assert empty_result["rows"] == []
    assert empty_result["row_count"] == 0
    assert empty_result["truncated"] is False
    assert empty_conn.committed == 1
    assert empty_cursor.closed is True

    no_desc_cursor = FakeCursor(description=None, rows=[])
    no_desc_conn = FakeConnection(no_desc_cursor)
    no_desc_result = SQLExecutionService().execute(FakeDatabase(no_desc_conn), "SELECT 1")
    assert no_desc_result["columns"] == []
    assert no_desc_result["rows"] == []
    assert no_desc_result["row_count"] == 0
    assert no_desc_result["truncated"] is False
    assert no_desc_cursor.fetchmany_calls == []
    assert no_desc_conn.committed == 1
    assert no_desc_cursor.closed is True


def test_execute_row_cap_and_truncation():
    rows = [(i,) for i in range(5)]
    cursor = FakeCursor(description=[("id",)], rows=rows)
    conn = FakeConnection(cursor)
    service = SQLExecutionService(max_rows=3)

    result = service.execute(FakeDatabase(conn), "SELECT id FROM items")

    assert cursor.fetchmany_calls == [4]
    assert result["rows"] == [[0], [1], [2]]
    assert result["row_count"] == 3
    assert result["truncated"] is True

    exact_cursor = FakeCursor(description=[("id",)], rows=[(0,), (1,), (2,)])
    exact_conn = FakeConnection(exact_cursor)
    exact_result = service.execute(FakeDatabase(exact_conn), "SELECT id FROM items")
    assert exact_cursor.fetchmany_calls == [4]
    assert exact_result["row_count"] == 3
    assert exact_result["truncated"] is False


def test_execute_statement_timeout_positive_and_zero():
    cursor_with_timeout = FakeCursor(description=[("ok",)], rows=[(1,)])
    service = SQLExecutionService(statement_timeout_ms=1500)
    service.execute(FakeDatabase(FakeConnection(cursor_with_timeout)), "SELECT 1")
    assert cursor_with_timeout.execute_calls == [
        "SET LOCAL statement_timeout = 1500",
        "SELECT 1",
    ]

    cursor_no_timeout = FakeCursor(description=[("ok",)], rows=[(1,)])
    service.execute(
        FakeDatabase(FakeConnection(cursor_no_timeout)),
        "SELECT 1",
        statement_timeout_ms=0,
    )
    assert cursor_no_timeout.execute_calls == ["SELECT 1"]


def test_execute_auto_connects_and_validates_arguments():
    cursor = FakeCursor(description=[("ok",)], rows=[(1,)])
    conn = FakeConnection(cursor)
    db = FakeDatabase(conn, connected=False)
    service = SQLExecutionService()

    result = service.execute(db, "SELECT 1")
    assert db.connect_calls == 1
    assert result["row_count"] == 1

    with pytest.raises(ValueError, match="max_rows"):
        service.execute(db, "SELECT 1", max_rows=0)

    with pytest.raises(ValueError, match="max_rows"):
        service.execute(db, "SELECT 1", max_rows=True)

    with pytest.raises(ValueError, match="statement_timeout_ms"):
        service.execute(db, "SELECT 1", statement_timeout_ms=-1)

    with pytest.raises(SQLExecutionError, match="not available"):
        service.execute(FakeDatabase(connection=None, connected=True), "SELECT 1")


@pytest.mark.parametrize(
    "raised_exc,expected_prefix",
    [
        (psycopg2.OperationalError("connection terminated"), "Database error executing query:"),
        (RuntimeError("unexpected crash"), "Failed to execute query:"),
    ],
)
def test_execute_errors_rollback_raise_and_close_cursor(raised_exc, expected_prefix):
    cursor = FakeCursor(description=[("id",)], error_on_execute=raised_exc)
    conn = FakeConnection(cursor)
    db = FakeDatabase(conn)

    with pytest.raises(SQLExecutionError) as exc_info:
        SQLExecutionService().execute(db, "SELECT id FROM broken")

    assert expected_prefix in str(exc_info.value)
    assert conn.committed == 0
    assert conn.rolled_back == 1
    assert cursor.closed is True


def test_normalize_cell_and_execute_json_safe_serialization():
    uid = UUID("12345678-1234-5678-1234-567812345678")
    dt = datetime(2026, 5, 1, 14, 30, 0, tzinfo=timezone.utc)
    d = date(2026, 5, 1)
    t = time(14, 30, 0)
    td = timedelta(days=2, seconds=3600)
    num_range = NumericRange(1, 10, "[)")
    date_range = DateRange(date(2026, 1, 1), date(2026, 1, 31), "[]")
    nested = {
        "amount": Decimal("99.95"),
        "bad_float": float("nan"),
        "items": [uid, b"abc", memoryview(b"\xff\x00"), dt],
    }

    row = (
        None,
        True,
        42,
        3.14,
        float("nan"),
        float("inf"),
        float("-inf"),
        Decimal("123.45"),
        dt,
        d,
        t,
        td,
        uid,
        memoryview(b"hello-mv"),
        memoryview(b"\xff\xfe\x00"),
        b"hello-bytes",
        b"\x80\x81",
        num_range,
        date_range,
        [Decimal("1.5"), float("inf")],
        nested,
    )

    columns = [(f"col_{i}",) for i in range(len(row))]
    cursor = FakeCursor(description=columns, rows=[row])
    conn = FakeConnection(cursor)

    result = SQLExecutionService().execute(FakeDatabase(conn), "SELECT * FROM edge_types")
    normalized = result["rows"][0]

    assert normalized[0] is None
    assert normalized[1] is True
    assert normalized[2] == 42
    assert normalized[3] == 3.14
    assert normalized[4] == "NaN"
    assert normalized[5] == "Infinity"
    assert normalized[6] == "-Infinity"
    assert normalized[7] == "123.45"
    assert normalized[8] == dt.isoformat()
    assert normalized[9] == "2026-05-01"
    assert normalized[10] == "14:30:00"
    assert normalized[11] == str(td)
    assert normalized[12] == str(uid)
    assert normalized[13] == "hello-mv"
    assert normalized[14] == "0xfffe00"
    assert normalized[15] == "hello-bytes"
    assert normalized[16] == "0x8081"
    assert normalized[17] == str(num_range)
    assert normalized[18] == str(date_range)
    assert normalized[19] == ["1.5", "Infinity"]
    assert normalized[20] == {
        "amount": "99.95",
        "bad_float": "NaN",
        "items": [str(uid), "abc", "0xff00", dt.isoformat()],
    }

    # Ensure nested non-string dict keys normalize cleanly too
    assert normalize_cell({1: Decimal("2.5")}) == {"1": "2.5"}

    # Strict JSON serialization (allow_nan=False) must succeed without error
    serialized = json.dumps(result, allow_nan=False)
    assert '"NaN"' in serialized
    assert '"Infinity"' in serialized
    assert '"-Infinity"' in serialized


def test_execute_mutation_returns_rows_affected_and_returning_rows():
    cursor = FakeCursor(
        description=[("id",), ("name",)],
        rows=[(10, "Alice")],
        rowcount=1,
    )
    conn = FakeConnection(cursor)
    result = SQLExecutionService().execute(
        FakeDatabase(conn),
        "INSERT INTO customers (name) VALUES ('Alice') RETURNING id, name",
        is_mutation=True,
    )

    assert result["columns"] == ["id", "name"]
    assert result["rows"] == [[10, "Alice"]]
    assert result["row_count"] == 1
    assert result["rows_affected"] == 1
    assert conn.committed == 1
    assert conn.rolled_back == 0

    no_returning_cursor = FakeCursor(description=None, rows=[], rowcount=3)
    no_returning_conn = FakeConnection(no_returning_cursor)
    no_ret_result = SQLExecutionService().execute(
        FakeDatabase(no_returning_conn),
        "UPDATE customers SET active = true WHERE city = 'Delhi'",
        is_mutation=True,
    )
    assert no_ret_result["columns"] == []
    assert no_ret_result["rows"] == []
    assert no_ret_result["row_count"] == 0
    assert no_ret_result["rows_affected"] == 3
    assert no_returning_conn.committed == 1


def test_execute_dry_run_always_rolls_back():
    cursor = FakeCursor(description=[("id",)], rows=[(1,), (2,)], rowcount=2)
    conn = FakeConnection(cursor)
    result = SQLExecutionService().execute(
        FakeDatabase(conn),
        "DELETE FROM customers WHERE city = 'Old'",
        is_mutation=True,
        dry_run=True,
    )

    assert result["rows_affected"] == 2
    assert result["committed"] is False
    assert result["limit_exceeded"] is False
    assert conn.committed == 0
    assert conn.rolled_back == 1
    assert cursor.closed is True


def test_execute_max_commit_rows_rolls_back_when_exceeded():
    high_cursor = FakeCursor(description=None, rows=[], rowcount=51)
    high_conn = FakeConnection(high_cursor)
    high_res = SQLExecutionService().execute(
        FakeDatabase(high_conn),
        "INSERT INTO customers (name) VALUES ...",
        is_mutation=True,
        max_commit_rows=50,
    )
    assert high_res["rows_affected"] == 51
    assert high_res["committed"] is False
    assert high_res["limit_exceeded"] is True
    assert high_conn.committed == 0
    assert high_conn.rolled_back == 1

    ok_cursor = FakeCursor(description=None, rows=[], rowcount=50)
    ok_conn = FakeConnection(ok_cursor)
    ok_res = SQLExecutionService().execute(
        FakeDatabase(ok_conn),
        "INSERT INTO customers (name) VALUES ...",
        is_mutation=True,
        max_commit_rows=50,
    )
    assert ok_res["rows_affected"] == 50
    assert "limit_exceeded" not in ok_res
    assert ok_conn.committed == 1
    assert ok_conn.rolled_back == 0


def test_execute_dry_run_rejects_autocommit_connection():
    cursor = FakeCursor(description=None, rows=[], rowcount=1)
    conn = FakeConnection(cursor, autocommit=True)
    with pytest.raises(SQLExecutionError, match="autocommit=False"):
        SQLExecutionService().execute(
            FakeDatabase(conn),
            "DELETE FROM customers WHERE id = 1",
            is_mutation=True,
            dry_run=True,
        )
