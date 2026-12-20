from pathlib import Path
import duckdb
from .security import validate_readonly_sql

DB_PATH = Path(__file__).resolve().parents[2] / "data" / "analytics.duckdb"
ALLOWED_TABLES = {"customers", "sales"}

def ensure_database_seeded() -> None:
    """Create and seed the sample analytical database if it does not exist yet."""
    if DB_PATH.exists(): 
        return
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(DB_PATH)) as conn:
        conn.execute("""
            CREATE TABLE customers (
                customer_id INTEGER PRIMARY KEY,
                company_name VARCHAR,
                country VARCHAR,
                segment VARCHAR
            );
            CREATE TABLE sales (
                sale_id INTEGER PRIMARY KEY,
                customer_id INTEGER,
                sale_date DATE,
                product_category VARCHAR,
                revenue_eur DECIMAL(10, 2),
                cost_eur DECIMAL(10, 2)
            );
            INSERT INTO customers VALUES
                (1, 'NordicTech Oy', 'FI', 'Enterprise'),
                (2, 'BalticCloud AS', 'EE', 'Mid-Market'),
                (3, 'Bohemia Data s.r.o.', 'CZ', 'SMB'),
                (4, 'Svea Logistics AB', 'SE', 'Enterprise');
            INSERT INTO sales VALUES
                (101, 1, '2026-10-05', 'Cloud Hosting', 12500.00, 4200.00),
                (102, 1, '2026-11-12', 'AI Inference', 18400.00, 6100.00),
                (103, 2, '2026-10-19', 'Data Pipeline', 7200.00, 2500.00),
                (104, 3, '2026-11-03', 'Cloud Hosting', 3100.00, 1100.00),
                (105, 4, '2026-11-21', 'AI Inference', 21000.00, 7300.00),
                (106, 2, '2026-11-28', 'Data Pipeline', 4900.00, 1900.00);
        """)

def get_readonly_connection() -> duckdb.DuckDBPyConnection:
    ensure_database_seeded()
    return duckdb.connect(str(DB_PATH), read_only=True)

def execute_safe_query(sql: str, max_rows: int = 100) -> dict:
    safe_sql = validate_readonly_sql(sql)
    bounded_sql = f"SELECT * FROM ({safe_sql}) AS subq LIMIT {int(max_rows)}"
    with get_readonly_connection() as conn:
        cursor = conn.execute(bounded_sql)
        columns = [desc[0] for desc in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    return {
        "row_count": len(rows), 
        "truncated": len(rows) == max_rows,
        "columns": columns,
        "rows": rows,
    }