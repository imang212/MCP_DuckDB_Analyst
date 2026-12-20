import json
from pathlib import Path
import duckdb
import pytest
import pytest_asyncio
from fastmcp import Client
from fastmcp.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp_duckdb_analyst import security as db_module
from mcp_duckdb_analyst import db as db_module
from mcp_duckdb_analyst.server import mcp

def _extract_dict(result) -> dict:
    """Extract a dict payload from a FastMCP CallToolResult (compatible across 2.x releases)."""
    if hasattr(result, "data") and isinstance(result.data, dict):
        return result.data
    content = result.content if hasattr(result, "content") else result
    return json.loads(content[0].text)

def _prompt_text(prompt_result) -> str:
    """Flatten rendered prompt message text into a single string for assertions."""
    parts = []
    for msg in prompt_result.messages:
        content = msg.content
        parts.append(content.text if hasattr(content, "text") else str(content))
    return "\n".join(parts)

@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    test_db_path = tmp_path / "analytics.duckdb"
    monkeypatch.setattr(db_module, "DB_PATH", test_db_path)
    return test_db_path

@pytest_asyncio.fixture()
async def mcp_client(isolated_db: Path):
    """Yield a connected in-memory FastMCP client backed by the isolated database."""
    async with Client(mcp) as client:
        yield client

# Discovery
@pytest.mark.asyncio
async def test_lists_resources_tools_and_prompts(mcp_client: Client):
    resources = await mcp_client.list_resources()
    templates = await mcp_client.list_resource_templates()
    tools = await mcp_client.list_tools()
    prompts = await mcp_client.list_prompts()
    assert "db://schema" in {str(r.uri) for r in resources}
    assert "db://tables/{table_name}/sample" in {getattr(t, "uri_template", None) or t.uriTemplate for t in templates}
    assert {"run_readonly_sql", "profile_table"}.issubset({t.name for t in tools})
    assert {"monthly_revenue_report", "data_quality_audit"}.issubset({p.name for p in prompts})

# Resources
@pytest.mark.asyncio
async def test_read_schema_resource(mcp_client: Client):
    contents = await mcp_client.read_resource("db://schema")
    schema_text = contents[0].text
    assert "Table `customers`:" in schema_text
    assert "Table `sales`:" in schema_text
    for col in ("customer_id", "country", "segment", "sale_date", "revenue_eur", "cost_eur"):
        assert col in schema_text

@pytest.mark.asyncio
async def test_read_table_sample_resources(mcp_client: Client):
    customers = await mcp_client.read_resource("db://tables/customers/sample")
    customers_text = customers[0].text
    assert "NordicTech Oy" in customers_text
    assert customers_text.count("'customer_id':") == 4
    sales = await mcp_client.read_resource("db://tables/sales/sample")
    sales_text = sales[0].text
    # Seeded sales table has 6 rows; sample resource caps output at 5
    assert sales_text.count("'sale_id':") == 5
    assert "AI Inference" in sales_text

@pytest.mark.asyncio
async def test_read_unknown_table_sample_raises_error(mcp_client: Client):
    with pytest.raises(MCPError, match="Unknown table"):
        await mcp_client.read_resource("db://tables/users/sample")
        
# Tools 
@pytest.mark.asyncio
async def test_run_readonly_sql_aggregates_november_revenue(mcp_client: Client):
    sql = """
        SELECT c.country, s.product_category, SUM(s.revenue_eur) AS total_revenue_eur
        FROM sales s
        JOIN customers c USING (customer_id)
        WHERE strftime(s.sale_date, '%Y-%m') = '2026-11'
        GROUP BY c.country, s.product_category
        ORDER BY total_revenue_eur DESC;
    """
    result = await mcp_client.call_tool("run_readonly_sql", {"sql": sql})
    data = _extract_dict(result)
    assert data["row_count"] == 4
    assert data["truncated"] is False
    assert data["columns"] == ["country", "product_category", "total_revenue_eur"]
    assert data["rows"][0]["country"] == "SE"
    assert float(data["rows"][0]["total_revenue_eur"]) == pytest.approx(21000.0)
    assert sum(float(r["total_revenue_eur"]) for r in data["rows"]) == pytest.approx(47400.0)

@pytest.mark.asyncio
async def test_run_readonly_sql_supports_cte_and_clamps_max_rows(mcp_client: Client):
    cte_sql = """
        WITH high_value AS (SELECT sale_id, revenue_eur FROM sales WHERE revenue_eur > 5000)
        SELECT * FROM high_value ORDER BY revenue_eur DESC
    """
    truncated = _extract_dict(await mcp_client.call_tool("run_readonly_sql", {"sql": cte_sql, "max_rows": 2}))
    assert truncated["row_count"] == 2
    assert truncated["truncated"] is True
    # max_rows <= 0 is clamped to 1
    clamped = _extract_dict(await mcp_client.call_tool("run_readonly_sql", {"sql": cte_sql, "max_rows": 0}))
    assert clamped["row_count"] == 1
    assert clamped["truncated"] is True

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "malicious_sql",
    [
        "DROP TABLE sales;",
        "DELETE FROM sales WHERE sale_id = 101",
        "SELECT * FROM sales; DROP TABLE sales;",
        "COPY sales TO '/tmp/leak.csv' (HEADER, DELIMITER ',');",
    ],
)
async def test_run_readonly_sql_blocks_destructive_queries(mcp_client: Client, malicious_sql: str):
    with pytest.raises(ToolError):
        await mcp_client.call_tool("run_readonly_sql", {"sql": malicious_sql})

@pytest.mark.asyncio
async def test_profile_table_reports_row_and_null_counts(mcp_client: Client, isolated_db: Path):
    profile = _extract_dict(await mcp_client.call_tool("profile_table", {"table_name": "sales"}))
    assert profile["table_name"] == "sales"
    assert profile["total_rows"] == 6
    assert all(count == 0 for count in profile["null_counts"].values())
    # Insert one row with a NULL cost_eur directly into the isolated DB
    with duckdb.connect(str(isolated_db)) as conn:
        conn.execute("INSERT INTO sales VALUES (107, 1, '2026-11-30', 'Cloud Hosting', 1500.00, NULL)")
    updated = _extract_dict(await mcp_client.call_tool("profile_table", {"table_name": "sales"}))
    assert updated["total_rows"] == 7
    assert updated["null_counts"]["cost_eur"] == 1
    assert updated["null_counts"]["revenue_eur"] == 0

@pytest.mark.asyncio
async def test_profile_table_rejects_unknown_table(mcp_client: Client):
    with pytest.raises(ToolError, match="Unknown table"):
        await mcp_client.call_tool("profile_table", {"table_name": "secrets"})

# Prompts
@pytest.mark.asyncio
async def test_monthly_revenue_report_prompt(mcp_client: Client):
    result = await mcp_client.get_prompt("monthly_revenue_report", {"year_month": "2026-11"})
    text = _prompt_text(result)
    assert "db://schema" in text
    assert "run_readonly_sql" in text
    assert "2026-11" in text

@pytest.mark.asyncio
async def test_data_quality_audit_prompt(mcp_client: Client):
    result = await mcp_client.get_prompt("data_quality_audit", {"table_name": "sales"})
    text = _prompt_text(result)
    assert "profile_table" in text
    assert "db://tables/sales/sample" in text
    assert "run_readonly_sql" in text

# End-to-End Workflow
@pytest.mark.asyncio
async def test_end_to_end_data_quality_audit_workflow(mcp_client: Client):
    # 1. Fetch workflow instructions from the Prompt template
    prompt_text = _prompt_text(await mcp_client.get_prompt("data_quality_audit", {"table_name": "sales"}))
    assert "sales" in prompt_text
    # 2. Profile nulls and inspect sample records
    profile = _extract_dict(await mcp_client.call_tool("profile_table", {"table_name": "sales"}))
    sample = await mcp_client.read_resource("db://tables/sales/sample")
    assert profile["total_rows"] == 6
    assert "sale_id" in sample[0].text
    # 3. Verify no duplicate primary keys or negative financial values
    dup_check = _extract_dict(
        await mcp_client.call_tool(
            "run_readonly_sql",
            {
                "sql": (
                    "SELECT COUNT(*) AS dup_count FROM ("
                    "SELECT sale_id FROM sales GROUP BY sale_id HAVING COUNT(*) > 1"
                    ")"
                )
            },
        )
    )
    neg_check = _extract_dict(
        await mcp_client.call_tool(
            "run_readonly_sql",
            {
                "sql": (
                    "SELECT COUNT(*) AS neg_count FROM sales "
                    "WHERE revenue_eur < 0 OR cost_eur < 0"
                )
            },
        )
    )
    assert dup_check["rows"][0]["dup_count"] == 0
    assert neg_check["rows"][0]["neg_count"] == 0