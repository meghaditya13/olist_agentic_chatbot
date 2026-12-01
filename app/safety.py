import re

import sqlglot
import sqlglot.expressions as exp

from app.config import MAX_ROWS

BLOCKED = re.compile(
    r"(?:drop|truncate)\s+(?:table|database|schema)"       # exact SQL DDL: DROP TABLE / TRUNCATE SCHEMA
    r"|(?:drop|truncate)\s+\w+(?:\s+\w+)?\s+(?:table|database|schema)"  # natural-language: "drop the orders table"
    r"|(?:delete|update|insert)\s+(?:from|into|set|rows)"  # SQL DML: DELETE FROM / INSERT INTO
    r"|delete\s+(?:old|all|every|the|those|these|some|any|my|our)\s",    # natural-language: "delete old rows"
    re.IGNORECASE,
)

# Statement types that must be rejected.
_BLOCKED_TYPES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.Command,
)


def validate_sql(
    sql: str,
    allowed: set[str],
    dialect: str,
) -> tuple[str | None, str | None]:
    """Validate and normalise a SQL string.

    Returns (normalised_sql, None) on success, (None, error_message) on failure.
    """
    # Step 1: Parse.
    try:
        statements = sqlglot.parse(sql, read=dialect)
    except Exception as exc:  # noqa: BLE001
        return None, f"SQL parse error: {exc}"

    # Step 2: Require exactly one statement.
    if len(statements) == 0:
        return None, "SQL contains no statements."
    if len(statements) > 1:
        return None, f"SQL contains {len(statements)} statements; only one is allowed."

    stmt = statements[0]

    # Step 3: Reject non-SELECT/UNION top-level statement types.
    if isinstance(stmt, _BLOCKED_TYPES):
        return None, f"SQL statement type '{type(stmt).__name__}' is not allowed; only SELECT is permitted."

    if not isinstance(stmt, (exp.Select, exp.Union)):
        return None, f"SQL statement type '{type(stmt).__name__}' is not allowed; only SELECT is permitted."

    # Step 4: Collect referenced table names, excluding CTE aliases.
    cte_aliases: set[str] = set()
    with_clause = stmt.args.get("with_")
    if with_clause is not None:
        for cte in with_clause.expressions:
            alias = cte.alias
            if alias:
                cte_aliases.add(alias.lower())

    referenced_tables: set[str] = set()
    for node in stmt.walk():
        if isinstance(node, exp.Table):
            name = node.name
            if name and name.lower() not in cte_aliases:
                referenced_tables.add(name.lower())

    unknown = referenced_tables - {t.lower() for t in allowed}
    if unknown:
        return None, f"SQL references unknown table(s): {', '.join(sorted(unknown))}."

    # Step 5: Inject LIMIT MAX_ROWS on SELECT statements that lack one.
    if isinstance(stmt, exp.Select) and stmt.args.get("limit") is None:
        stmt = stmt.limit(MAX_ROWS)

    # Step 6: Serialise and return.
    normalised = stmt.sql(dialect=dialect)
    return normalised, None
