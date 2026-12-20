import pytest
from mcp_duckdb_analyst.security import SQLSecurityError, validate_readonly_sql

@pytest.mark.parametrize(
    "valid_sql",
    [
        "SELECT * FROM sales",
        "SELECT country, SUM(revenue_eur) FROM sales JOIN customers USING(customer_id) GROUP BY 1;",
        "WITH top_sales AS (SELECT * FROM sales WHERE revenue_eur > 5000) SELECT * FROM top_sales",
    ],
)
def test_allows_safe_select_queries(valid_sql: str):
    assert validate_readonly_sql(valid_sql) != ""

@pytest.mark.parametrize(
    "malicious_sql",
    [
        "DROP TABLE sales;",
        "DELETE FROM customers WHERE customer_id = 1",
        "SELECT * FROM sales; DROP TABLE sales;",
        "COPY sales TO '/tmp/leak.csv' (HEADER, DELIMITER ',');",
        "INSTALL httpfs; LOAD httpfs;",
        "SELECT * FROM sales -- \n ; UPDATE sales SET revenue_eur = 0",
    ],
)

def test_blocks_write_and_injection_queries(malicious_sql: str):
    with pytest.raises(SQLSecurityError):
        validate_readonly_sql(malicious_sql)