from typing import Any
import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, TokenError
from sqlglot.tokens import TokenType


_SENTINEL = object()


class SQLSafetyService:
    """
    Defensive validation and AST risk-scoring layer for generated SQL queries.
    Allows read-only SELECT/UNION queries, controlled user-table DML
    (INSERT, UPDATE, DELETE), and high-risk HITL-gated DDL (CREATE TABLE,
    ALTER TABLE, CREATE INDEX) while strictly blocking destructive DDL (DROP, TRUNCATE),
    privilege/command statements, multi-statements, system schema writes,
    internal app-table collisions, and unscoped/tautological UPDATE or DELETE.
    """

    FORBIDDEN_KEYWORDS = {
        "GRANT",
        "REVOKE",
        "COPY",
        "EXEC",
        "EXECUTE",
        "MERGE",
    }

    FORBIDDEN_AST_NODES = (
        exp.TruncateTable,
        exp.Grant,
        exp.Revoke,
        exp.Into,
        exp.Command,
        exp.Merge,
        exp.Copy,
    )

    DML_AST_NODES = (exp.Insert, exp.Update, exp.Delete)
    DDL_HITL_AST_NODES = (exp.Create, exp.Alter)
    ALLOWED_CREATE_KINDS = {"TABLE", "INDEX", "UNIQUE INDEX", "VIEW", "TEMPORARY TABLE", "TEMP TABLE"}
    SYSTEM_SCHEMAS = {"pg_catalog", "information_schema"}
    STRICT_INTERNAL_TABLES = {"refresh_tokens", "query_history", "oauth_accounts"}
    SHARED_INTERNAL_TABLES = {"users"}

    def validate(self, sql: str) -> tuple[bool, str]:
        """
        Validate SQL safety and return `(is_safe, message)` for backward compatibility.
        """
        assessment = self.assess_risk(sql)
        return assessment["safe"], assessment["message"]

    def assess_risk(self, sql: str, *, schema: Any = None) -> dict[str, Any]:
        """
        Parse SQL with SQLGlot and return a deterministic risk assessment:
        {safe, message, operation, risk_score, risk_level, risk_reasons}.
        """
        if not sql or not sql.strip():
            return self._blocked("SQL query is empty.")

        cleaned_sql = self._strip_code_fences(sql.strip())
        if not cleaned_sql:
            return self._blocked("SQL query is empty.")

        cleaned_no_trailing = cleaned_sql.rstrip(";").strip()
        if ";" in cleaned_no_trailing:
            return self._blocked("Multiple SQL statements are not allowed.")

        try:
            tokens = sqlglot.tokenize(cleaned_sql, read="postgres")
        except (TokenError, Exception) as e:
            return self._blocked(f"Invalid SQL tokens or syntax: {str(e)}")

        for token in tokens:
            if token.comments:
                return self._blocked("SQL comments are not allowed.")

        try:
            parsed_statements = sqlglot.parse(cleaned_sql, read="postgres")
        except (ParseError, Exception) as e:
            return self._blocked(f"Invalid SQL syntax: {str(e)}")

        parsed_statements = [s for s in parsed_statements if s is not None]
        if not parsed_statements:
            return self._blocked("SQL query is empty.")

        if len(parsed_statements) > 1:
            return self._blocked("Multiple SQL statements are not allowed.")

        root = parsed_statements[0]
        if not isinstance(
            root,
            (exp.Select, exp.Union, exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Alter, exp.Drop),
        ):
            op_name = getattr(root, "key", type(root).__name__).upper()
            return self._blocked(
                f"SQL operation '{op_name}' is not allowed.",
                operation=op_name,
            )

        operation = self._operation_name(root)

        # Walk the AST to detect forbidden operations or nested DML/DDL abuse.
        for node in root.walk():
            if isinstance(node, self.FORBIDDEN_AST_NODES):
                node_type = type(node).__name__.upper()
                return self._blocked(
                    f"Forbidden SQL operation detected: {node_type}.",
                    operation=operation,
                )
            if node is not root and isinstance(node, self.DML_AST_NODES + self.DDL_HITL_AST_NODES):
                node_type = type(node).__name__.upper()
                return self._blocked(
                    f"Nested {node_type} inside another statement is not allowed.",
                    operation=operation,
                )

        # Defense-in-depth token check outside string literals.
        for token in tokens:
            if token.token_type != TokenType.STRING and token.text.upper() in self.FORBIDDEN_KEYWORDS:
                return self._blocked(
                    f"Forbidden SQL keyword detected: {token.text.upper()}.",
                    operation=operation,
                )

        # Internal app-state table collision guard (public/unqualified schema).
        internal_block = self._check_internal_table_access(root, operation, schema=schema)
        if internal_block is not None:
            return internal_block

        if isinstance(root, (exp.Select, exp.Union)):
            return {
                "safe": True,
                "message": "SQL query passed safety validation.",
                "operation": "SELECT",
                "risk_score": 5,
                "risk_level": "low",
                "risk_reasons": ["Read-only SELECT query"],
            }

        # Validate target schema for DML and HITL-gated DDL.
        target_table = self._get_target_table(root)
        if target_table is not None and target_table.db.lower() in self.SYSTEM_SCHEMAS:
            return self._blocked(
                f"Writes targeting system schema '{target_table.db}' are not allowed.",
                operation=operation,
            )

        if isinstance(root, exp.Drop):
            return self._score_drop(root)

        if isinstance(root, exp.Create):
            return self._score_create(root)

        if isinstance(root, exp.Alter):
            return self._score_alter(root)

        if isinstance(root, exp.Insert):
            return self._score_insert(root)

        if isinstance(root, exp.Update):
            return self._score_update(root)

        return self._score_delete(root)

    @staticmethod
    def _blocked(message: str, operation: str = "BLOCKED") -> dict[str, Any]:
        return {
            "safe": False,
            "message": message,
            "operation": operation,
            "risk_score": 100,
            "risk_level": "blocked",
            "risk_reasons": [message],
        }

    @staticmethod
    def _strip_code_fences(sql: str) -> str:
        if not sql.startswith("```"):
            return sql
        lines = sql.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()

    @staticmethod
    def _operation_name(root: exp.Expression) -> str:
        if isinstance(root, (exp.Select, exp.Union)):
            return "SELECT"
        return type(root).__name__.upper()

    @staticmethod
    def _get_target_table(root: exp.Expression) -> exp.Table | None:
        target = root.this
        if isinstance(target, exp.Schema):
            target = target.this
        return target if isinstance(target, exp.Table) else None

    def _schema_has_internal_auth_users(self, schema: Any) -> bool:
        tables = schema.get("tables") if isinstance(schema, dict) else None
        if not isinstance(tables, dict):
            return False
        users_info = tables.get("users")
        if not isinstance(users_info, dict):
            return False
        col_names = {
            str(col.get("name", "") if isinstance(col, dict) else col).lower()
            for col in (users_info.get("columns") or [])
        }
        return "hashed_password" in col_names

    def _check_internal_table_access(
        self,
        root: exp.Expression,
        operation: str,
        *,
        schema: Any = None,
    ) -> dict[str, Any] | None:
        has_auth_users = self._schema_has_internal_auth_users(schema)
        is_write = not isinstance(root, (exp.Select, exp.Union))
        is_destructive_ddl = isinstance(root, (exp.Drop,))
        for table in root.find_all(exp.Table):
            table_name = (table.name or "").lower()
            table_schema = (table.db or "").lower()
            if table_schema and table_schema != "public":
                continue
            if table_name in self.STRICT_INTERNAL_TABLES:
                return self._blocked(
                    f"Access to internal BaseWise table '{table_name}' is blocked from workspace queries.",
                    operation=operation,
                )
            # Destructive DDL (DROP) is never allowed against shared internal tables,
            # regardless of whether auth columns are present.
            if is_destructive_ddl and table_name in self.SHARED_INTERNAL_TABLES:
                return self._blocked(
                    f"Destructive DDL against internal BaseWise table '{table_name}' is blocked.",
                    operation=operation,
                )
            if table_name in self.SHARED_INTERNAL_TABLES and (has_auth_users and (is_write or table_name == "users")):
                if is_write:
                    return self._blocked(
                        "Modifications targeting BaseWise's internal 'users' auth table are blocked.",
                        operation=operation,
                    )
                return self._blocked(
                    "Workspace queries cannot read BaseWise's internal 'users' auth table (contains hashed credentials).",
                    operation=operation,
                )
        return None

    def _score_create(self, root: exp.Create) -> dict[str, Any]:
        kind = str(root.args.get("kind") or "").strip().upper()
        if kind and kind not in self.ALLOWED_CREATE_KINDS:
            return self._blocked(
                f"CREATE {kind} is not allowed. Only CREATE TABLE/VIEW/INDEX statements can be submitted for confirmation.",
                operation="CREATE",
            )
        return {
            "safe": True,
            "message": "Schema-creating DDL requires explicit human-in-the-loop confirmation.",
            "operation": "CREATE",
            "risk_score": 85,
            "risk_level": "high",
            "risk_reasons": [
                f"CREATE {kind or 'TABLE'} modifies database schema structure",
                "Requires dry-run validation and explicit confirmation before commit",
            ],
        }

    def _score_alter(self, root: exp.Alter) -> dict[str, Any]:
        kind = str(root.args.get("kind") or "TABLE").strip().upper()
        if kind != "TABLE":
            return self._blocked(
                f"ALTER {kind} is not allowed. Only ALTER TABLE statements can be submitted for confirmation.",
                operation="ALTER",
            )
        return {
            "safe": True,
            "message": "Schema-altering DDL requires explicit human-in-the-loop confirmation.",
            "operation": "ALTER",
            "risk_score": 90,
            "risk_level": "high",
            "risk_reasons": [
                "ALTER TABLE modifies live table schema and may affect existing data or indexes",
                "Requires dry-run validation and explicit confirmation before commit",
            ],
        }

    def _score_drop(self, root: exp.Drop) -> dict[str, Any]:
        target = self._get_target_table(root)
        target_name = (target.name or "unknown table") if target else "unknown table"
        return {
            "safe": True,
            "message": "DROP TABLE requires explicit human-in-the-loop confirmation and is never auto-executed.",
            "operation": "DROP",
            "risk_score": 95,
            "risk_level": "high",
            "risk_reasons": [
                f"DROP TABLE {target_name} permanently removes the table and all of its data",
                "Requires explicit human-in-the-loop confirmation before commit; never auto-executed",
            ],
        }

    def _score_insert(self, root: exp.Insert) -> dict[str, Any]:
        expr = root.expression
        is_insert_select = isinstance(expr, (exp.Select, exp.Union, exp.Subquery)) or (
            expr is not None and expr.find(exp.Select) is not None
        )
        if is_insert_select:
            return {
                "safe": True,
                "message": "SQL query passed safety validation.",
                "operation": "INSERT",
                "risk_score": 55,
                "risk_level": "medium",
                "risk_reasons": ["Bulk INSERT ... SELECT may insert multiple rows"],
            }

        return {
            "safe": True,
            "message": "SQL query passed safety validation.",
            "operation": "INSERT",
            "risk_score": 25,
            "risk_level": "low",
            "risk_reasons": ["INSERT with explicit VALUES"],
        }

    def _score_update(self, root: exp.Update) -> dict[str, Any]:
        where_clause = root.args.get("where")
        if where_clause is None or where_clause.this is None:
            return self._blocked(
                "UPDATE queries without a WHERE clause are not allowed.",
                operation="UPDATE",
            )

        if self._is_tautological(where_clause.this):
            return self._blocked(
                "UPDATE queries with a tautological WHERE clause are not allowed.",
                operation="UPDATE",
            )

        score = 50
        reasons = ["UPDATE mutation modifies existing rows"]
        has_equality = self._has_column_equality(where_clause.this)
        multi_column = len(root.expressions) > 1

        if not has_equality or multi_column:
            score += 15
            if not has_equality:
                reasons.append("WHERE clause does not filter on a column equality condition")
            if multi_column:
                reasons.append("UPDATE modifies multiple columns")

        return {
            "safe": True,
            "message": "SQL query passed safety validation.",
            "operation": "UPDATE",
            "risk_score": score,
            "risk_level": self._level_for_score(score),
            "risk_reasons": reasons,
        }

    def _score_delete(self, root: exp.Delete) -> dict[str, Any]:
        where_clause = root.args.get("where")
        if where_clause is None or where_clause.this is None:
            return self._blocked(
                "DELETE queries without a WHERE clause are not allowed.",
                operation="DELETE",
            )

        if self._is_tautological(where_clause.this):
            return self._blocked(
                "DELETE queries with a tautological WHERE clause are not allowed.",
                operation="DELETE",
            )

        return {
            "safe": True,
            "message": "SQL query passed safety validation.",
            "operation": "DELETE",
            "risk_score": 75,
            "risk_level": "high",
            "risk_reasons": ["DELETE mutation permanently removes matching rows"],
        }

    @staticmethod
    def _level_for_score(score: int) -> str:
        if score >= 100:
            return "blocked"
        if score >= 70:
            return "high"
        if score >= 40:
            return "medium"
        return "low"

    @staticmethod
    def _unwrap_parens(node: exp.Expression) -> exp.Expression:
        while isinstance(node, exp.Paren) and node.this is not None:
            node = node.this
        return node

    def _has_column_equality(self, where_expr: exp.Expression) -> bool:
        expr = self._unwrap_parens(where_expr)
        if isinstance(expr, exp.Or):
            return False
        for node in expr.walk():
            if isinstance(node, exp.EQ):
                left_has_col = node.this is not None and node.this.find(exp.Column) is not None
                right_has_col = node.expression is not None and node.expression.find(exp.Column) is not None
                if left_has_col or right_has_col:
                    return True
        return False

    def _is_tautological(self, node: exp.Expression) -> bool:
        """Detect constant-true predicates such as 1=1, TRUE, 'a'='a', or OR 1=1."""
        expr = self._unwrap_parens(node)

        if isinstance(expr, exp.Boolean):
            return bool(expr.this)

        if isinstance(expr, exp.Or):
            return self._is_tautological(expr.this) or self._is_tautological(expr.expression)

        if isinstance(expr, exp.And):
            return self._is_tautological(expr.this) and self._is_tautological(expr.expression)

        if isinstance(expr, exp.Not) and expr.this is not None:
            inner = self._unwrap_parens(expr.this)
            if isinstance(inner, exp.Boolean):
                return inner.this is False
            const_val = self._eval_constant(inner)
            if const_val is not _SENTINEL:
                return not bool(const_val)
            return False

        const_val = self._eval_constant(expr)
        if const_val is not _SENTINEL:
            return bool(const_val)

        return False

    def _eval_constant(self, node: exp.Expression) -> Any:
        """Evaluate pure constant expressions without columns/subqueries; return _SENTINEL if non-constant."""
        expr = self._unwrap_parens(node)

        if any(
            isinstance(n, (exp.Column, exp.Subquery, exp.Select, exp.Parameter, exp.Placeholder))
            for n in expr.walk()
        ):
            return _SENTINEL

        if isinstance(expr, exp.Boolean):
            return bool(expr.this)

        if isinstance(expr, exp.Null):
            return None

        if isinstance(expr, exp.Literal):
            if expr.is_string:
                return expr.this
            raw = expr.this
            try:
                return int(raw) if "." not in raw else float(raw)
            except (TypeError, ValueError):
                return raw

        if isinstance(expr, exp.Neg) and expr.this is not None:
            inner_val = self._eval_constant(expr.this)
            if isinstance(inner_val, (int, float)) and not isinstance(inner_val, bool):
                return -inner_val
            return _SENTINEL

        if isinstance(expr, (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE)):
            left = self._eval_constant(expr.this)
            right = self._eval_constant(expr.expression)
            if left is _SENTINEL or right is _SENTINEL or left is None or right is None:
                return _SENTINEL
            try:
                if isinstance(expr, exp.EQ):
                    return left == right
                if isinstance(expr, exp.NEQ):
                    return left != right
                if isinstance(expr, exp.GT):
                    return left > right
                if isinstance(expr, exp.GTE):
                    return left >= right
                if isinstance(expr, exp.LT):
                    return left < right
                if isinstance(expr, exp.LTE):
                    return left <= right
            except TypeError:
                return _SENTINEL

        return _SENTINEL
