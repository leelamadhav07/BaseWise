import logging
from typing import Optional

from app.dependencies.database import get_database
from app.services.schema_service import SchemaService
from app.services.llm_service import DEFAULT_MAX_PREVIEW_ROWS, LLMService
from app.services.sql_safety_service import SQLSafetyService
from app.services.sql_execution_service import SQLExecutionService, SQLExecutionError


logger = logging.getLogger(__name__)


class QueryService:
    def __init__(
        self,
        llm_service: Optional[LLMService] = None,
        sql_safety_service: Optional[SQLSafetyService] = None,
        sql_execution_service: Optional[SQLExecutionService] = None,
    ):
        self.llm_service = llm_service or LLMService()
        self.sql_safety_service = sql_safety_service or SQLSafetyService()
        self.sql_execution_service = sql_execution_service or SQLExecutionService()

    def process_question(self, question: str) -> dict:
        database = get_database()
        schema_service = SchemaService(database)
        schema = schema_service.get_schema()

        sql = self.llm_service.generate_sql(
            question=question,
            schema=schema
        )

        is_safe, message = self.sql_safety_service.validate(sql)
        if not is_safe:
            # Query rejected by security validation layer: DO NOT execute against database
            return {
                "question": question,
                "sql": sql,
                "safe": False,
                "message": message,
                "result": None,
                "answer": None,
            }

        # SQL passed safety checks: execute query
        try:
            result = self.sql_execution_service.execute(database, sql)
        except SQLExecutionError as e:
            return {
                "question": question,
                "sql": sql,
                "safe": True,
                "message": str(e),
                "result": None,
                "answer": None,
            }

        row_count = result.get("row_count", 0)
        if row_count == 0:
            answer: Optional[str] = "No matching rows were found for your query."
        else:
            result_preview = {
                "columns": result.get("columns", []),
                "rows": result.get("rows", [])[:DEFAULT_MAX_PREVIEW_ROWS],
                "row_count": row_count,
                "truncated": result.get("truncated", False),
            }
            try:
                answer = self.llm_service.generate_answer(
                    question=question,
                    sql=sql,
                    result_preview=result_preview,
                )
            except Exception as exc:
                logger.warning("Failed to generate natural-language answer: %s", exc)
                answer = None

        return {
            "question": question,
            "sql": sql,
            "safe": True,
            "message": message,
            "result": result,
            "answer": answer,
        }