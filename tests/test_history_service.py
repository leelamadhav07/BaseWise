import sqlite3

from app.services.history_service import HistoryService


def test_history_service_uses_wal_mode_and_isolates_db(tmp_path):
    db_file = tmp_path / "history.db"
    service = HistoryService(db_path=db_file)

    assert db_file.exists()
    with sqlite3.connect(db_file) as conn:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        columns = {row[1] for row in conn.execute("PRAGMA table_info(query_history);").fetchall()}

    assert mode.lower() == "wal"
    assert "confirmation_token" not in columns
    assert "database_url" not in columns
    assert "groq_api_key" not in columns
    assert {"id", "question", "sql", "safe", "status", "result_preview_json", "created_at"} <= columns


def test_record_get_and_delete_entry(tmp_path):
    service = HistoryService(db_path=tmp_path / "history.db")

    created = service.record_entry(
        question="Count customers",
        sql="SELECT count(*) FROM customers",
        safe=True,
        status="executed",
        risk_score=5,
        risk_level="low",
        row_count=1,
        rows_affected=None,
        execution_time_ms=4.2,
        answer="There are 42 customers.",
        message="SQL query passed safety validation.",
        result={
            "columns": ["count"],
            "rows": [[42]],
            "row_count": 1,
            "truncated": False,
            "execution_time_ms": 4.2,
        },
    )

    fetched = service.get_entry(created["id"])
    assert fetched is not None
    assert fetched["id"] == created["id"]
    assert fetched["question"] == "Count customers"
    assert fetched["safe"] is True
    assert fetched["status"] == "executed"
    assert fetched["risk_score"] == 5
    assert fetched["result_preview"]["rows"] == [[42]]

    assert service.get_entry(99999) is None
    assert service.delete_entry(created["id"]) is True
    assert service.delete_entry(created["id"]) is False
    assert service.get_entry(created["id"]) is None


def test_list_entries_pagination_and_clamping(tmp_path):
    service = HistoryService(db_path=tmp_path / "history.db")
    for idx in range(5):
        service.record_entry(
            question=f"Question {idx}",
            sql=f"SELECT {idx}",
            safe=True,
            status="executed",
        )

    page1 = service.list_entries(limit=2, offset=0)
    assert page1["total"] == 5
    assert page1["limit"] == 2
    assert page1["offset"] == 0
    assert page1["has_more"] is True
    assert [item["question"] for item in page1["items"]] == ["Question 4", "Question 3"]

    page3 = service.list_entries(limit=2, offset=4)
    assert page3["has_more"] is False
    assert [item["question"] for item in page3["items"]] == ["Question 0"]

    clamped = service.list_entries(limit=500, offset=-10)
    assert clamped["limit"] == 100
    assert clamped["offset"] == 0
    assert len(clamped["items"]) == 5

    min_clamped = service.list_entries(limit=0, offset=0)
    assert min_clamped["limit"] == 1
    assert len(min_clamped["items"]) == 1


def test_list_entries_escapes_like_wildcards_and_sql_injection(tmp_path):
    service = HistoryService(db_path=tmp_path / "history.db")
    service.record_entry(
        question="Show 100% discount items",
        sql="SELECT * FROM items WHERE discount = '100%'",
        safe=True,
        status="executed",
    )
    service.record_entry(
        question="Find user_name column",
        sql="SELECT user_name FROM users",
        safe=True,
        status="executed",
    )
    service.record_entry(
        question="Plain query",
        sql="SELECT 1",
        safe=True,
        status="blocked",
    )

    pct_matches = service.list_entries(search="100%")
    assert pct_matches["total"] == 1
    assert pct_matches["items"][0]["question"] == "Show 100% discount items"

    underscore_matches = service.list_entries(search="user_name")
    assert underscore_matches["total"] == 1
    assert underscore_matches["items"][0]["question"] == "Find user_name column"

    injection_matches = service.list_entries(search="' OR 1=1 --")
    assert injection_matches["total"] == 0
    assert injection_matches["items"] == []

    status_matches = service.list_entries(status="blocked")
    assert status_matches["total"] == 1
    assert status_matches["items"][0]["question"] == "Plain query"


def test_record_entry_caps_result_preview_size(tmp_path):
    service = HistoryService(db_path=tmp_path / "history.db")
    long_text = "X" * 350
    rows = [[i, long_text if i == 0 else f"row-{i}"] for i in range(30)]

    created = service.record_entry(
        question="List large rows",
        sql="SELECT id, body FROM logs",
        safe=True,
        status="executed",
        row_count=30,
        result={
            "columns": ["id", "body"],
            "rows": rows,
            "row_count": 30,
            "truncated": False,
            "execution_time_ms": 9.1,
        },
    )

    preview = created["result_preview"]
    assert len(preview["rows"]) == 20
    assert preview["row_count"] == 30
    assert preview["truncated"] is True
    assert len(preview["rows"][0][1]) == 200
    assert preview["rows"][0][1].endswith("...")
