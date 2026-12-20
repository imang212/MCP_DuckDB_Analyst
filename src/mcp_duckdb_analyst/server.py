from fastmcp import FastMCP
from .db import ALLOWED_TABLES, execute_safe_query, get_readonly_connection

mcp = FastMCP(
    name="DuckDB Analyst",
    instructions=(
        "Read-only analytical MCP server over a sales database. "
        "Always read the `db://schema` resource before writing SQL queries "
        "to verify exact table and column names."
    ),
)

# RESOURCES (Data and schema context)
@mcp.resource("db://schema")
def get_database_schema() -> str:
    """Return the complete table schema and column data types in the database."""
    with get_readonly_connection() as conn:
        rows = conn.execute("""
            SELECT table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = 'main'
            ORDER BY table_name, ordinal_position
        """).fetchall()
    schema_lines: dict[str, list[str]] = {}
    for table, col, dtype in rows:
        schema_lines.setdefault(table, []).append(f"  - {col} ({dtype})")
    output = []
    for table, cols in schema_lines.items():
        output.append(f"Table `{table}`:\n" + "\n".join(cols))
    return "\n\n".join(output)

@mcp.resource("db://tables/{table_name}/sample")
def get_table_sample(table_name: str) -> str:
    """Return 5 sample rows from the specified table (customers or sales)."""
    if table_name not in ALLOWED_TABLES:
        raise ValueError(f"Unknown table '{table_name}'. Allowed tables: {sorted(ALLOWED_TABLES)}")
    result = execute_safe_query(f"SELECT * FROM {table_name}", max_rows=5)
    return str(result["rows"])

# TOOLS (Active agent actions)
@mcp.tool()
def run_readonly_sql(sql: str, max_rows: int = 100) -> dict:
    """
    Execute a validated read-only SQL query (SELECT / WITH) against DuckDB.
    Returns column names, row count, and rows formatted as JSON.
    """
    clamped_limit = max(1, min(max_rows, 500))
    return execute_safe_query(sql=sql, max_rows=clamped_limit)

@mcp.tool()
def profile_table(table_name: str) -> dict:
    """Compute a basic data profile for a table (total row count and NULL counts per column)."""
    if table_name not in ALLOWED_TABLES:
        raise ValueError(f"Unknown table '{table_name}'. Allowed tables: {sorted(ALLOWED_TABLES)}")
    with get_readonly_connection() as conn:
        total_rows = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
        cols = [
            row[0]
            for row in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = ?",
                [table_name],
            ).fetchall()
        ]
        null_counts = {}
        for col in cols:
            nulls = conn.execute(f"SELECT COUNT(*) FROM {table_name} WHERE {col} IS NULL").fetchone()[0]
            null_counts[col] = nulls
    return {"table_name": table_name, "total_rows": total_rows, "null_counts": null_counts,}

# PROMPTS (Reusable workflow templates)
@mcp.prompt()
def monthly_revenue_report(year_month: str) -> str:
    """Workflow template for a monthly revenue and gross margin report."""
    return (
        f"1. Read the `db://schema` resource to verify the structure of `sales` and `customers`.\n"
        f"2. Use `run_readonly_sql` to calculate total revenue (`revenue_eur`), costs (`cost_eur`), "
        f"and gross margin percentage for '{year_month}', broken down by country and product category.\n"
        f"3. Summarize the findings in a clean Markdown table and highlight the most profitable segment."
    )

@mcp.prompt()
def data_quality_audit(table_name: str) -> str:
    """Workflow template for auditing data quality and anomalies in a table."""
    return (
        f"Run a data quality audit on the `{table_name}` table:\n"
        f"1. Call `profile_table` to check for missing (`NULL`) values across all columns.\n"
        f"2. Inspect sample records via the `db://tables/{table_name}/sample` resource.\n"
        f"3. Use `run_readonly_sql` to check for duplicate primary keys or negative financial values, "
        f"and summarize any anomalies found."
    )

if __name__ == "__main__":
    mcp.run()