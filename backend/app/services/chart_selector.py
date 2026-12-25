"""Deterministic chart synthesis from query result columns and values.

Inspects returned values only (zero LLM calls) and never raises: any
unexpected shape returns `None` so chart selection can never fail a query.
"""

from datetime import datetime
import math
import re
from typing import Any, Optional

MAX_BAR_CATEGORIES = 20
MAX_SERIES = 3

_ISO_DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}")
_NUMERIC_STRING = re.compile(r"^-?\d{1,3}(?:,\d{3})*(?:\.\d+)?(?:[eE][+-]?\d+)?$|^-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?$")
_DATE_NAME_HINTS = ("date", "time", "month", "year", "day", "period", "created", "updated")


def _is_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _is_numeric_like(value: Any) -> bool:
    if _is_number(value):
        return True
    if not isinstance(value, str):
        return False
    cleaned = value.strip()
    if not _NUMERIC_STRING.match(cleaned):
        return False
    try:
        return math.isfinite(float(cleaned.replace(",", "")))
    except ValueError:
        return False


def _is_date_value(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not _ISO_DATE_PREFIX.match(text):
        return False
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
        return True
    except ValueError:
        return bool(re.match(r"^\d{4}-\d{2}-\d{2}$", text))


def _column_kind(column: str, values: list[Any]) -> str:
    present = [value for value in values if value is not None]
    if not present:
        return "empty"
    if all(_is_numeric_like(value) for value in present):
        return "numeric"
    if all(_is_date_value(value) for value in present):
        return "date"
    if any(_is_date_value(value) for value in present) and all(
        isinstance(value, str) for value in present
    ):
        return "date"
    if all(isinstance(value, str) for value in present):
        return "text"
    if all(isinstance(value, (str, bool)) for value in present):
        return "text"
    return "other"


def _column_values(rows: list[list[Any]], index: int) -> list[Any]:
    return [row[index] for row in rows if index < len(row)]


def _build_spec(
    chart_type: str,
    x_key: str,
    y_keys: list[str],
    truncated: bool = False,
) -> dict[str, Any]:
    return {
        "type": chart_type,
        "x_key": x_key,
        "y_keys": y_keys,
        "title": f"{', '.join(y_keys)} by {x_key}",
        "truncated": truncated,
    }


class ChartSelector:
    """Deterministic chart selector facade."""

    def select_chart(
        self,
        columns: list[str],
        rows: list[list[Any]],
    ) -> Optional[dict[str, Any]]:
        return select_chart(columns, rows)


def select_chart(
    columns: list[str],
    rows: list[list[Any]],
) -> Optional[dict[str, Any]]:
    """Return an optional chart spec `{type, x_key, y_keys, title, truncated}`."""
    try:
        if not columns or not rows or len(rows) <= 1:
            return None

        kinds = [
            _column_kind(str(column), _column_values(rows, index))
            for index, column in enumerate(columns)
        ]

        date_indexes = [index for index, kind in enumerate(kinds) if kind == "date"]
        numeric_indexes = [index for index, kind in enumerate(kinds) if kind == "numeric"]
        text_indexes = [index for index, kind in enumerate(kinds) if kind == "text"]

        if date_indexes and numeric_indexes:
            return _build_spec(
                "line",
                str(columns[date_indexes[0]]),
                [str(columns[index]) for index in numeric_indexes[:MAX_SERIES]],
            )

        if text_indexes and numeric_indexes:
            category_values = {
                value
                for value in _column_values(rows, text_indexes[0])
                if value is not None
            }
            return _build_spec(
                "bar",
                str(columns[text_indexes[0]]),
                [str(columns[index]) for index in numeric_indexes[:2]],
                truncated=len(category_values) > MAX_BAR_CATEGORIES,
            )

        if len(numeric_indexes) >= 2:
            return _build_spec(
                "scatter",
                str(columns[numeric_indexes[0]]),
                [str(columns[numeric_indexes[1]])],
            )

        return None
    except Exception:
        return None
