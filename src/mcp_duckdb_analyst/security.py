import re

FORBIDDEN_KEYWORDS = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|REPLACE|"
    r"COPY|ATTACH|DETACH|INSTALL|LOAD|PRAGMA|CALL|EXPORT|IMPORT"
    r")\b",
    re.IGNORECASE,
)

class SQLSecurityError(ValueError):
    """Raised when a disallowed or write-capable SQL query is detected."""

def validate_readonly_sql(sql: str) -> str:
    """Verify that the query is a single read-only SELECT or CTE (WITH) statement."""
    # Strip single-line and multi-line SQL comments
    cleaned = re.sub(r"--.*?$", "", sql, flags=re.MULTILINE)
    cleaned = re.sub(r"/\*[\s\S]*?\*/", "", cleaned).strip()
    if not cleaned:
        raise SQLSecurityError("SQL query cannot be empty.")
    # Allow a trailing semicolon only at the very end (prevents statement chaining)
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if ";" in cleaned:
        raise SQLSecurityError("Multiple SQL statements in a single query are not allowed.")
    first_token = cleaned.split(None, 1)[0].upper()
    if first_token not in {"SELECT", "WITH"}:
        raise SQLSecurityError(f"Only read-only queries (SELECT / WITH) are allowed, got: {first_token}")
    match = FORBIDDEN_KEYWORDS.search(cleaned)
    if match:
        raise SQLSecurityError(f"Query contains a forbidden SQL keyword: {match.group(0).upper()}")
    return cleaned