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
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _make_completion(content)
    mock_groq_cls = MagicMock(return_value=mock_client)
    monkeypatch.setattr(llm_module, "Groq", mock_groq_cls)
    return LLMService(), mock_client, mock_groq_cls


def _create_dual_provider_service(monkeypatch, groq_side_effect=None, gemini_text="SELECT 1;", cooldown_seconds=60):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_secret_123")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaTestSecretKey123")
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    mock_groq_client = MagicMock()
    if groq_side_effect is not None:
        mock_groq_client.chat.completions.create.side_effect = groq_side_effect
    else:
        mock_groq_client.chat.completions.create.return_value = _make_completion("SELECT * FROM books;")
    monkeypatch.setattr(llm_module, "Groq", MagicMock(return_value=mock_groq_client))

    mock_gemini_client = MagicMock()
    mock_gemini_client.models.generate_content.return_value = SimpleNamespace(text=gemini_text)
    monkeypatch.setattr(llm_module.genai, "Client", MagicMock(return_value=mock_gemini_client))

    svc = LLMService(cooldown_seconds=cooldown_seconds)
    return svc, mock_groq_client, mock_gemini_client


def test_llm_service_missing_api_keys_allows_init_but_raises_on_call(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    service = LLMService()
    with pytest.raises(ValueError, match="Neither GROQ_API_KEY nor GEMINI_API_KEY is configured"):
        service.generate_sql("List books", {"tables": {}})
    with pytest.raises(ValueError, match="Neither GROQ_API_KEY nor GEMINI_API_KEY is configured"):
        service.fix_sql("List books", {}, "SELECT 1", "err")
    with pytest.raises(ValueError, match="Neither GROQ_API_KEY nor GEMINI_API_KEY is configured"):
        service.generate_answer("List books", "SELECT 1", {"columns": [], "rows": [], "row_count": 0})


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
    assert "INSERT, UPDATE, DELETE, CREATE TABLE, or ALTER TABLE" in user_prompt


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


class _RateLimitError(Exception):
    status_code = 429


def test_groq_primary_sets_provider_metadata(monkeypatch):
    service, mock_groq, mock_gemini = _create_dual_provider_service(monkeypatch)

    sql = service.generate_sql("List books", {"tables": {"books": {}}})
    assert sql == "SELECT * FROM books;"
    assert service.last_provider == "groq"
    assert service.last_model == "openai/gpt-oss-20b"
    mock_groq.chat.completions.create.assert_called_once()
    mock_gemini.models.generate_content.assert_not_called()


def test_groq_429_fails_over_to_gemini_across_all_methods(monkeypatch, caplog):
    service, mock_groq, mock_gemini = _create_dual_provider_service(
        monkeypatch,
        groq_side_effect=_RateLimitError("429 RESOURCE_EXHAUSTED with key gsk_test_secret_123"),
    )
    mock_gemini.models.generate_content.side_effect = [
        SimpleNamespace(text="```sql\nSELECT id FROM books;\n```"),
        SimpleNamespace(text="SELECT title FROM books;"),
        SimpleNamespace(text="Found 1 book."),
    ]

    sql = service.generate_sql("List books", {"tables": {"books": {}}})
    assert sql == "SELECT id FROM books;"
    assert service.last_provider == "gemini"
    assert service.last_model == "gemini-2.5-flash"

    repaired = service.fix_sql("List books", {"tables": {"books": {}}}, "SELECT bad FROM books", "err")
    assert repaired == "SELECT title FROM books;"
    assert service.last_provider == "gemini"

    answer = service.generate_answer(
        "List books",
        "SELECT title FROM books;",
        {"columns": ["title"], "rows": [["Dune"]], "row_count": 1, "truncated": False},
    )
    assert answer == "Found 1 book."
    assert service.last_provider == "gemini"

    # Verify Gemini config passed system_instruction and secrets are redacted from logs
    call_kwargs = mock_gemini.models.generate_content.call_args_list[0].kwargs
    assert call_kwargs["model"] == "gemini-2.5-flash"
    assert "PostgreSQL" in call_kwargs["config"].system_instruction
    assert "gsk_test_secret_123" not in caplog.text
    assert mock_groq.chat.completions.create.call_count == 1  # Cooldown skipped Groq on calls 2 & 3


def test_cooldown_circuit_breaker_skips_and_recovers(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(llm_module.time, "monotonic", lambda: now[0])

    service, mock_groq, mock_gemini = _create_dual_provider_service(
        monkeypatch,
        cooldown_seconds=60,
    )
    mock_groq.chat.completions.create.side_effect = [
        _RateLimitError("429 Rate limit reached"),
        _make_completion("SELECT id FROM recovered;"),
    ]
    mock_gemini.models.generate_content.side_effect = [
        SimpleNamespace(text="SELECT id FROM fallback_1;"),
        SimpleNamespace(text="SELECT id FROM fallback_2;"),
    ]

    # Call 1: Groq hits 429 -> falls back to Gemini & starts 60s cooldown
    assert service.generate_sql("Q1", {"tables": {}}) == "SELECT id FROM fallback_1;"
    assert mock_groq.chat.completions.create.call_count == 1

    # Call 2 at t=130s: still in cooldown -> skips Groq completely
    now[0] = 130.0
    assert service.generate_sql("Q2", {"tables": {}}) == "SELECT id FROM fallback_2;"
    assert mock_groq.chat.completions.create.call_count == 1
    assert service.last_provider == "gemini"

    # Call 3 at t=161s: cooldown expired -> retries Groq and succeeds
    now[0] = 161.0
    assert service.generate_sql("Q3", {"tables": {}}) == "SELECT id FROM recovered;"
    assert mock_groq.chat.completions.create.call_count == 2
    assert service.last_provider == "groq"


def test_transient_503_fails_over_without_triggering_cooldown(monkeypatch):
    service, mock_groq, mock_gemini = _create_dual_provider_service(monkeypatch, cooldown_seconds=60)
    mock_groq.chat.completions.create.side_effect = [
        RuntimeError("503 Service Unavailable"),
        _make_completion("SELECT id FROM groq_ok;"),
    ]
    mock_gemini.models.generate_content.return_value = SimpleNamespace(text="SELECT id FROM gemini_ok;")

    assert service.generate_sql("Q1", {"tables": {}}) == "SELECT id FROM gemini_ok;"
    assert service.last_provider == "gemini"

    # Next request still tries Groq because 503 did not trigger rate-limit cooldown
    assert service.generate_sql("Q2", {"tables": {}}) == "SELECT id FROM groq_ok;"
    assert service.last_provider == "groq"


def test_gemini_only_mode_when_groq_unset(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-only-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    mock_gemini_client = MagicMock()
    mock_gemini_client.models.generate_content.return_value = SimpleNamespace(text="SELECT * FROM orders;")
    monkeypatch.setattr(llm_module.genai, "Client", MagicMock(return_value=mock_gemini_client))

    service = LLMService()
    assert service.groq_client is None
    assert service.generate_sql("Show orders", {"tables": {"orders": {}}}) == "SELECT * FROM orders;"
    assert service.last_provider == "gemini"
    assert service.last_model == "gemini-2.5-flash"


def test_both_providers_failing_raises(monkeypatch):
    service, _, mock_gemini = _create_dual_provider_service(
        monkeypatch,
        groq_side_effect=_RateLimitError("429 Too Many Requests"),
    )
    mock_gemini.models.generate_content.side_effect = RuntimeError("Gemini backend outage")

    with pytest.raises(RuntimeError, match="Gemini backend outage"):
        service.generate_sql("Show books", {"tables": {}})


@pytest.mark.parametrize("greeting", ["hi", "hai", "Hello!", "  thanks  ", "   "])
def test_generate_sql_rejects_greetings_without_calling_llm(monkeypatch, greeting):
    service, mock_groq, mock_gemini = _create_dual_provider_service(monkeypatch)

    with pytest.raises(ValueError, match="doesn't appear to be a database query"):
        service.generate_sql(greeting, {"tables": {"books": {}}})

    mock_groq.chat.completions.create.assert_not_called()
    mock_gemini.models.generate_content.assert_not_called()


def test_generate_sql_rejects_llm_off_topic_sentinel(monkeypatch):
    service, _, _ = _create_service_with_mock_groq(monkeypatch, "OFF_TOPIC")

    with pytest.raises(ValueError, match="doesn't appear to be a database query"):
        service.generate_sql("Write a poem about clouds", {"tables": {"books": {}}})
