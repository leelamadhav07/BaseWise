"""Composite confidence scoring for the BaseWise two-pass SQL pipeline."""

from typing import Any, Optional

HIGH_THRESHOLD = 0.75
MEDIUM_THRESHOLD = 0.50

SKIPPED_REVIEW_WEIGHTS = {"p1": 0.7, "e": 0.3}
FULL_REVIEW_WEIGHTS = {"p1": 0.3, "p2": 0.4, "e": 0.3}


def _clamp_unit(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number:
        return default
    return max(0.0, min(1.0, number))


def confidence_label(score: float) -> str:
    """Map a composite confidence score to a high/medium/low label."""
    value = _clamp_unit(score)
    if value >= HIGH_THRESHOLD:
        return "high"
    if value >= MEDIUM_THRESHOLD:
        return "medium"
    return "low"


def compute_confidence(
    *,
    p1: Any,
    p2: Any = None,
    e: Any = None,
    execution_succeeded: Optional[bool] = None,
    review_skipped: Optional[bool] = None,
    route: Optional[str] = None,
    selected_tables: Optional[list[str]] = None,
    repairs_used: int = 0,
    veto_reasons: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Compute the composite confidence score and its structured trace.

    Skipped review:  C = 0.7 * p1 + 0.3 * e
    Full review:     C = 0.3 * p1 + 0.4 * p2 + 0.3 * e
    """
    normalized_p1 = _clamp_unit(p1)

    normalized_e = _clamp_unit(e) if e is not None else (1.0 if execution_succeeded else 0.0)

    if review_skipped is None:
        review_skipped = p2 is None

    normalized_p2: Optional[float] = None
    if review_skipped:
        weights = dict(SKIPPED_REVIEW_WEIGHTS)
        raw_score = 0.7 * normalized_p1 + 0.3 * normalized_e
    else:
        weights = dict(FULL_REVIEW_WEIGHTS)
        normalized_p2 = _clamp_unit(p2)
        raw_score = 0.3 * normalized_p1 + 0.4 * normalized_p2 + 0.3 * normalized_e

    score = round(raw_score, 2)

    return {
        "p1": normalized_p1,
        "p2": normalized_p2,
        "e": normalized_e,
        "score": score,
        "label": confidence_label(score),
        "weights": weights,
        "route": route,
        "review_skipped": bool(review_skipped),
        "selected_tables": list(selected_tables or []),
        "repairs_used": max(0, int(repairs_used or 0)),
        "veto_reasons": list(veto_reasons or []),
    }
