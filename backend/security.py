import logging
import re
from typing import Tuple

import sqlglot
from sqlglot import exp

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Words that must never appear in a read-only SELECT (whole-word match)
BLOCKED_WORDS = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "TRUNCATE",
    "GRANT", "REVOKE", "EXECUTE", "CALL", "SET", "USE", "LOAD", "OUTFILE",
    "INTO", "PRAGMA", "ATTACH", "DETACH", "REPLACE",
}
# Marker substrings that must never appear
BLOCKED_MARKERS = {"--", "/*", "*/", "#"}


def clean_llm_sql(raw_sql: str) -> str:
    """Strip markdown code fences, language tags, and leading labels from LLM SQL output."""
    text = (raw_sql or "").strip()
    # Extract fenced SQL block if present
    fence_match = re.search(r"```(?:sql|mysql|sqlite)?\s*(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()
    # Remove optional leading "SQL:" label
    text = re.sub(r"^(?:sql\s*:)\s*", "", text, flags=re.IGNORECASE).strip()
    return text


def validate_sql(sql: str, max_rows: int = 1000, dialect: str = "mysql") -> Tuple[bool, str, str]:
    """
    Validate SQL: parse with sqlglot (matching active dialect), ensure single read-only SELECT,
    and inject LIMIT if missing.
    Returns (is_valid, error_message, cleaned_sql).
    """
    cleaned_sql = clean_llm_sql(sql)
    if not cleaned_sql:
        return False, "Empty SQL query.", ""

    parse_sql = cleaned_sql.rstrip(";").strip()
    if ";" in parse_sql:
        return False, "Multiple SQL statements are not allowed.", ""

    upper_sql = parse_sql.upper()
    for marker in BLOCKED_MARKERS:
        if marker in upper_sql:
            return False, f"Blocked SQL comment/marker detected: {marker}", ""

    for kw in BLOCKED_WORDS:
        if re.search(rf"\b{re.escape(kw)}\b", upper_sql):
            return False, f"Blocked keyword detected: {kw}", ""

    sqlglot_dialect = "sqlite" if dialect == "sqlite" else "mysql"
    try:
        parsed = sqlglot.parse_one(parse_sql, read=sqlglot_dialect)
    except Exception as exc:
        return False, f"SQL parse error ({sqlglot_dialect} dialect): {exc}", ""

    if parsed is None:
        return False, "Failed to parse SQL.", ""

    # Ensure root is SELECT (or CTE/UNION wrapping SELECTs) and contains no write expressions
    disallowed_nodes = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command)
    if any(parsed.find(node_type) is not None for node_type in disallowed_nodes):
        return False, "Only read-only SELECT queries are allowed.", ""

    if not isinstance(parsed, (exp.Select, exp.Union)):
        return False, "Only SELECT queries are allowed.", ""

    if parsed.args.get("limit") is None:
        final_sql = f"{parsed.sql(dialect=sqlglot_dialect)} LIMIT {max_rows};"
    else:
        final_sql = f"{parsed.sql(dialect=sqlglot_dialect)};"

    logger.debug(f"Validated SQL ({sqlglot_dialect}): {final_sql}")
    return True, "", final_sql
