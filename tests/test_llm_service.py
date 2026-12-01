import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.services import llm_service as llm_module
from app.services.llm_service import LLMService


def _make_completion(content):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


def _create_service_with_mock_groq(monkeypatch, content):
    monkeypatch.setenv("GROQ_API_KEY", "test-dummy-key")
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _make_completion(content)
    mock_groq_cls = MagicMock(return_value=mock_client)
    monkeypatch.setattr(llm_module, "Groq", mock_groq_cls)
    return LLMService(), mock_client, mock_groq_cls


def test_llm_service_missing_api_key_raises(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    with pytest.raises(ValueError, match="GROQ_API_KEY is not configured"):
        LLMService()


@pytest.mark.parametrize(
    "raw_sql,expected_sql",
    [
        ("```sql\nSELECT id, name FROM customers;\n```", "SELECT id, name FROM customers;"),
        ("```\nSELECT count(*) FROM orders;\n```", "SELECT count(*) FROM orders;"),
        ("  SELECT * FROM books;  ", "SELECT * FROM books;"),
    ],
)
def test_generate_sql_strips_fences_and_passes_context(monkeypatch, raw_sql, expected_sql):
    service, mock_client, mock_groq_cls = _create_service_with_mock_groq(monkeypatch, raw_sql)
    schema = {"tables": {"customers": {"columns": [{"name": "id", "type": "integer"}]}}}

    sql = service.generate_sql("List customers", schema)

    assert sql == expected_sql
    mock_groq_cls.assert_called_once_with(api_key="test-dummy-key")
    call_kwargs = mock_client.chat.completions.create.call_args.kwargs
    assert call_kwargs["model"] == "openai/gpt-oss-20b"
    assert call_kwargs["temperature"] == 0
    user_prompt = call_kwargs["messages"][1]["content"]
    assert "List customers" in user_prompt
    assert "customers" in user_prompt
    assert "INSERT, UPDATE, or DELETE" in user_prompt


@pytest.mark.parametrize("empty_content", ["", None])
def test_generate_sql_empty_response_raises(monkeypatch, empty_content):
    service, _, _ = _create_service_with_mock_groq(monkeypatch, empty_content)

    with pytest.raises(ValueError, match="empty SQL response"):
        service.generate_sql("List books", {"tables": {}})


def test_generate_answer_caps_preview_and_truncates_cells(monkeypatch):
    service, mock_client, _ = _create_service_with_mock_groq(
        monkeypatch, "  There are 50 matching rows.  "
    )
    long_text = "A" * 260
    rows = [[i, long_text if i == 0 else f"item-{i}"] for i in range(25)]
    result_preview = {
        "columns": ["id", "description"],
        "rows": rows,
        "row_count": 50,
        "truncated": False,
    }

    answer = service.generate_answer(
        question="Show items",
        sql="SELECT id, description FROM items",
        result_preview=result_preview,
    )

    assert answer == "There are 50 matching rows."
    call_kwargs = mock_client.chat.completions.create.call_args.kwargs
    user_prompt = call_kwargs["messages"][1]["content"]
    preview_marker = "RESULT PREVIEW (JSON):\n"
    rules_marker = "\n\nRULES:"
    preview_json_str = user_prompt.split(preview_marker, 1)[1].split(rules_marker, 1)[0]
    preview_payload = json.loads(preview_json_str)

    assert preview_payload["columns"] == ["id", "description"]
    assert preview_payload["row_count"] == 50
    assert preview_payload["preview_row_count"] == 20
    assert len(preview_payload["rows"]) == 20
    assert preview_payload["truncated"] is True
    truncated_cell = preview_payload["rows"][0][1]
    assert len(truncated_cell) == 200
    assert truncated_cell.endswith("...")


def test_generate_answer_preserves_truncated_flag_and_custom_caps(monkeypatch):
    service, mock_client, _ = _create_service_with_mock_groq(monkeypatch, "Summary ok.")
    result_preview = {
        "columns": ["id", "note"],
        "rows": [[1, "1234567890"], [2, "short"], [3, "third"]],
        "row_count": 10,
        "truncated": True,
    }

    answer = service.generate_answer(
        question="Show notes",
        sql="SELECT id, note FROM notes",
        result_preview=result_preview,
        max_preview_rows=2,
        max_cell_chars=8,
    )

    assert answer == "Summary ok."
    user_prompt = mock_client.chat.completions.create.call_args.kwargs["messages"][1]["content"]
    preview_json_str = user_prompt.split("RESULT PREVIEW (JSON):\n", 1)[1].split("\n\nRULES:", 1)[0]
    preview_payload = json.loads(preview_json_str)

    assert preview_payload["row_count"] == 10
    assert preview_payload["preview_row_count"] == 2
    assert preview_payload["truncated"] is True
    assert preview_payload["rows"] == [[1, "12345..."], [2, "short"]]


@pytest.mark.parametrize("empty_answer", ["", "   \n\t ", None])
def test_generate_answer_empty_response_raises(monkeypatch, empty_answer):
    service, _, _ = _create_service_with_mock_groq(monkeypatch, empty_answer)

    with pytest.raises(ValueError, match="empty answer response"):
        service.generate_answer(
            question="Count books",
            sql="SELECT count(*) FROM books",
            result_preview={"columns": ["count"], "rows": [[5]], "row_count": 1, "truncated": False},
        )


def test_generate_answer_includes_rows_affected_for_mutations(monkeypatch):
    service, mock_client, _ = _create_service_with_mock_groq(
        monkeypatch, "Updated 2 customer records."
    )
    answer = service.generate_answer(
        question="Update city for Alice",
        sql="UPDATE customers SET city = 'Pune' WHERE name = 'Alice' RETURNING id, city",
        result_preview={
            "columns": ["id", "city"],
            "rows": [[1, "Pune"], [2, "Pune"]],
            "row_count": 2,
            "rows_affected": 2,
            "truncated": False,
        },
    )

    assert answer == "Updated 2 customer records."
    user_prompt = mock_client.chat.completions.create.call_args.kwargs["messages"][1]["content"]
    preview_json_str = user_prompt.split("RESULT PREVIEW (JSON):\n", 1)[1].split("\n\nRULES:", 1)[0]
    preview_payload = json.loads(preview_json_str)
    assert preview_payload["rows_affected"] == 2
    assert "inserted, updated, or deleted" in user_prompt


def test_generate_sql_includes_only_last_three_context_turns(monkeypatch):
    service, mock_client, _ = _create_service_with_mock_groq(
        monkeypatch, "SELECT * FROM orders WHERE status = 'pending';"
    )
    context = [
        {"question": "Turn 1 old", "sql": "SELECT 1"},
        {"question": "Turn 2", "sql": "SELECT 2"},
        {"question": "Turn 3", "sql": "SELECT * FROM orders"},
        {"question": "Turn 4", "sql": "SELECT id FROM orders"},
    ]

    sql = service.generate_sql(
        question="Filter those by pending status",
        schema={"tables": {"orders": {"columns": []}}},
        conversation_context=context,
    )

    assert sql == "SELECT * FROM orders WHERE status = 'pending';"
    user_prompt = mock_client.chat.completions.create.call_args.kwargs["messages"][1]["content"]
    assert "Turn 1 old" not in user_prompt
    assert "Turn 2" in user_prompt
    assert "Turn 4" in user_prompt
    assert "Filter those by pending status" in user_prompt


def test_fix_sql_strips_fences_and_raises_on_empty(monkeypatch):
    service, mock_client, _ = _create_service_with_mock_groq(
        monkeypatch, "```sql\nSELECT full_name FROM customers;\n```"
    )
    repaired = service.fix_sql(
        question="Show customer names",
        schema={"tables": {"customers": {"columns": [{"name": "full_name"}]}}},
        failed_sql="SELECT name FROM customers;",
        db_error='column "name" does not exist',
    )

    assert repaired == "SELECT full_name FROM customers;"
    user_prompt = mock_client.chat.completions.create.call_args.kwargs["messages"][1]["content"]
    assert "SELECT name FROM customers;" in user_prompt
    assert 'column "name" does not exist' in user_prompt

    empty_service, _, _ = _create_service_with_mock_groq(monkeypatch, "   ")
    with pytest.raises(ValueError, match="empty SQL response"):
        empty_service.fix_sql("q", {}, "SELECT 1", "err")
