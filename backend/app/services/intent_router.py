"""Deterministic, zero-LLM intent routing for incoming prompts.

Routes a prompt before SQL generation into one of:
`conversational`, `off_topic`, `architecture_advisory`, `simple_query`, or `full_pipeline`.
"""

import re

from app.services.llm_service import _is_conversational_filler

CONVERSATIONAL = "conversational"
OFF_TOPIC = "off_topic"
ARCHITECTURE_ADVISORY = "architecture_advisory"
DB_EXPERT = ARCHITECTURE_ADVISORY
SIMPLE_QUERY = "simple_query"
FULL_PIPELINE = "full_pipeline"

MAX_SIMPLE_QUERY_WORDS = 12
MAX_SIMPLE_QUERY_CHARS = 160

_ACK_PATTERN = re.compile(
    r"^(?:(?:hi+|hey+|hello+|helo|hai|hola|namaste|yo|sup|good\s+(?:morning|afternoon|evening))[\s,!.]*|"
    r"ok(?:ay)?(?:\s+got\s+it)?|got\s+it|cool|nice|great|perfect|sure|yes|no|yep|nope|"
    r"thanks|thank\s+you|thx|i\s+see|makes\s+sense|sounds\s+good|alright|fine)[\s!.]*$",
    re.IGNORECASE,
)

_HELP_PATTERN = re.compile(
    r"\b(?:help|what\s+can\s+you\s+do|capabilities|how\s+do\s+i\s+use|what\s+do\s+you\s+do|who\s+are\s+you|how\s+are\s+you)\b",
    re.IGNORECASE,
)

_AGGREGATION_PATTERN = re.compile(
    r"\b(?:count|counts|counting|sum|total|avg|average|mean|median|min|max|minimum|maximum|"
    r"group(?:ed)?\s+by|how\s+many|number\s+of|distinct|aggregate|percentage|percent|ratio|"
    r"trend|trends|chart|charts|graph|plot|visuali[sz]\w*|compare|comparison|correlat\w*)\b",
    re.IGNORECASE,
)

_JOIN_PATTERN = re.compile(
    r"\b(?:join|joins|joined|joining|combine|combined|relationship|related)\b",
    re.IGNORECASE,
)

_SCHEMA_QA_PATTERN = re.compile(
    r"\b(?:what|which)\b[^.?!]*\b(?:tables?|columns?|schema|fields?|keys?|relationships?)\b"
    r"|\b(?:show|list|display)\b\s+(?:me\s+)?(?:all\s+)?(?:the\s+)?(?:tables|columns)\b"
    r"|\b(?:explain|describe)\b[^.?!]*\b(?:tables?|columns?|schema)\b"
    r"|\bhow\s+are\b[^.?!]*\b(?:linked|related|connected)\b"
    r"|\bwhat\s+columns?\b[^.?!]*\bfor\b",
    re.IGNORECASE,
)

_WRITE_PATTERN = re.compile(
    r"\b(?:insert|update|delete|remove|add|create|alter|drop|truncate|write|modify|rename|"
    r"grant|revoke|merge|copy)\b",
    re.IGNORECASE,
)

_ACTION_START_RE = re.compile(
    r"^(?:please\s+)?(?:create|alter|add|drop|truncate|insert|update|delete|remove|rename|grant|revoke)\b",
    re.IGNORECASE,
)

_ADVISORY_DB_CONTEXT_RE = re.compile(
    r"\b(?:database|databases|db|schema|data\s+model|relational\s+model|sql|tables?|quer(?:y|ies)|"
    r"index(?:es|ing)?|slow\s+quer(?:y|ies)|query\s+(?:optimization|performance|plan)|partition(?:s|ed|ing)?|shard(?:s|ed|ing)?|"
    r"normali[sz](?:ation|e|ing)|denormali[sz](?:ation|e|ing)|"
    r"replicas?|replication|read\s+replicas?|rls|row[-\s]+level\s+security|"
    r"primary\s+keys?|foreign\s+keys?|constraints?|audit\s+logs?|soft\s+deletes?|"
    r"idempotency|architecture)\b",
    re.IGNORECASE,
)

_ADVISORY_ENGINEERING_RE = re.compile(
    r"\b(?:architecture|architect|design|designing|redesign|structure|model(?:ing|ling)?|"
    r"plan(?:ning)?|normali[sz]\w*|denormali[sz]\w*|partition\w*|shard\w*|index\w*|"
    r"optimi[sz]\w*|improv\w*|suggest\w*|recommend\w*|best\s+practices?|trade[-\s]?offs?|"
    r"scal(?:e|es|ing|ability)|production[-\s]*(?:level|grade|ready)|"
    r"review|audit|secure|security|safe(?:ly)?|performance|high\s+availability|"
    r"read\s+replicas?|replication|replica\w*|rls|row[-\s]+level\s+security|"
    r"constraint\w*|foreign\s+keys?|primary\s+keys?|soft\s+delet\w*|idempoten\w*|"
    r"should\s+i\s+(?:use|choose|add|create|apply)|"
    r"which\s+(?:database|schema|index|architecture))\b",
    re.IGNORECASE,
)

_ADVISORY_DOMAIN_RE = re.compile(
    r"\b(?:e-?commerce|ecommerce|marketplace|online\s+store|retail\s+platform|"
    r"fintech|banking|payment\s+platform|saas|social\s+(?:app|network|platform)|"
    r"ride[-\s]sharing|food\s+delivery|multi[-\s]?tenant|amazon(?:\.in)?|flipkart|uber|netflix)\b",
    re.IGNORECASE,
)

_ADVISORY_DOMAIN_CONTEXT_RE = re.compile(
    r"\b(?:database|schema|tables?|data\s+model|architecture|design|suggest\w*|recommend\w*|structure)\b",
    re.IGNORECASE,
)


def _is_architecture_advisory(normalized: str) -> bool:
    """Detect database engineering, schema design, scaling, and production advisory prompts."""
    if not normalized or _ACTION_START_RE.match(normalized):
        return False
    has_db_context = bool(_ADVISORY_DB_CONTEXT_RE.search(normalized))
    has_engineering_intent = bool(_ADVISORY_ENGINEERING_RE.search(normalized))
    if has_db_context and has_engineering_intent:
        return True
    return bool(
        _ADVISORY_DOMAIN_RE.search(normalized)
        and _ADVISORY_DOMAIN_CONTEXT_RE.search(normalized)
    )


_OFF_TOPIC_PATTERN = re.compile(
    r"\b(?:write|make|create|build|generate|compose|tell|give|code)\b[^?]*\b"
    r"(?:python|javascript|typescript|java|c\+\+|golang|ruby|php|html|css|react|bash|shell|"
    r"script|program|code|poem|poetry|story|essay|joke|song|lyrics|email|resume|cover\s+letter|"
    r"website|web\s+app|mobile\s+app|scraper)\b"
    r"|\b(?:scrape|scraping|scraper|weather\s+forecast|scrape\s+weather|cricket\s+match|"
    r"football\s+match|translate|translation|capital\s+of)\b"
    r"|\bwhat(?:\s+is|\s+s)?\s+the\s+weather\b",
    re.IGNORECASE,
)


def _normalize(question: str) -> str:
    text = re.sub(r"[^\w\s]", " ", (question or "")).strip().lower()
    return re.sub(r"\s+", " ", text)


class IntentRouter:
    """Classify a prompt deterministically into a pipeline route."""

    def route(self, question: str) -> str:
        return classify_intent(question)


def classify_intent(question: str) -> str:
    """Return `conversational`, `off_topic`, `simple_query`, or `full_pipeline`."""
    normalized = _normalize(question)

    if (
        not normalized
        or _is_conversational_filler(question)
        or _ACK_PATTERN.match(normalized)
    ):
        return CONVERSATIONAL

    if _OFF_TOPIC_PATTERN.search(normalized):
        return OFF_TOPIC

    if _is_architecture_advisory(normalized):
        return ARCHITECTURE_ADVISORY

    if _SCHEMA_QA_PATTERN.search(normalized):
        return CONVERSATIONAL

    if _HELP_PATTERN.search(normalized):
        return CONVERSATIONAL

    words = normalized.split()
    is_short = (
        len(words) <= MAX_SIMPLE_QUERY_WORDS
        and len(normalized) <= MAX_SIMPLE_QUERY_CHARS
    )
    if (
        is_short
        and not _AGGREGATION_PATTERN.search(normalized)
        and not _JOIN_PATTERN.search(normalized)
        and not _WRITE_PATTERN.search(normalized)
    ):
        return SIMPLE_QUERY

    return FULL_PIPELINE


def route_intent(question: str) -> str:
    """Alias for `classify_intent`."""
    return classify_intent(question)
