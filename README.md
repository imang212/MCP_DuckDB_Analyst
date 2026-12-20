# MCP_DuckDB_Analyst
[![CI](https://github.com/imang212/MCP_DuckDB_Analyst/actions/workflows/ci.yml/badge.svg)](https://github.com/imang212/MCP_DuckDB_Analyst/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![FastMCP](https://img.shields.io/badge/MCP-FastMCP%202.x-emerald.svg)](https://gofastmcp.com/)
[![DuckDB](https://img.shields.io/badge/Database-DuckDB-yellow.svg)](https://duckdb.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-lightgrey.svg)](LICENSE)

A read-only analytical **Model Context Protocol (MCP)** server built with Python, **FastMCP**, and **DuckDB**. It exposes all three core MCP primitives—**Resources**, **Tools**, and **Prompts**—wrapped in a defense-in-depth SQL validation layer so AI agents (such as OpenCode or Claude Desktop) can safely inspect schemas, run analytical queries, and audit data quality.

## Architecture Overview
The server separates protocol definitions, database access, and query validation into distinct modules, making the database layer straightforward to swap (for example, from local DuckDB to PostgreSQL).

```mermaid
flowchart LR
    Host["MCP Client / AI Agent<br/>(OpenCode, Claude Desktop)"] <-->|JSON-RPC over stdio| Server["server.py<br/>FastMCP Server"]

    subgraph Primitives["Exposed MCP Primitives"]
        Res["Resources<br/>db://schema<br/>db://tables/{name}/sample"]
        Tools["Tools<br/>run_readonly_sql<br/>profile_table"]
        Prompts["Prompts<br/>monthly_revenue_report<br/>data_quality_audit"]
    end

    Server --> Primitives
    Tools --> Sec["security.py<br/>SQL Validator"]
    Res --> DB["db.py<br/>DuckDB Layer"]
    Sec -->|Validated SELECT / WITH| DB
    DB -->|read_only=True + LIMIT| DuckDB[("data/analytics.duckdb")]
```

| Layer | File | Responsibility |
|---|---|---|
| **Protocol** | `src/mcp_duckdb_analyst/server.py` | Registers MCP Resources, Tools, Prompts, server instructions, and input bounds. |
| **Security** | `src/mcp_duckdb_analyst/security.py` | Strips comments, blocks multi-statement chaining, enforces `SELECT`/`WITH`, and rejects write/system keywords. |
| **Data** | `src/mcp_duckdb_analyst/db.py` | Seeds sample data on first run, opens `read_only=True` connections, wraps queries in a bounded subquery `LIMIT`. |
| **Tests** | `tests/test_security.py` | Parametrized `pytest` checks for safe queries, DDL/DML blocking, and injection attempts. |

## Key Features
- **Full MCP Triad:** Implements static and parameterized **Resources**, validated **Tools**, and reusable **Prompt** templates rather than tools alone.
- **Zero-Setup Analytics Backend:** Automatically creates and seeds a local DuckDB database (`data/analytics.duckdb`) with sample SaaS sales and customer records on first run.
- **Defense-in-Depth Read-Only Safety:** Combines SQL sanitization and keyword validation, table allowlisting, hard row limits (`max_rows` capped at `500`), and native DuckDB `read_only=True` connections.
- **Client-Agnostic:** Works over standard `stdio` transport with OpenCode, Claude Desktop, or any MCP-compatible host.
- **Automated Security Tests:** Includes a `pytest` suite verifying that valid `SELECT`/`WITH` queries succeed while write commands and statement-chaining injections are rejected.

## MCP Capabilities Reference
### Resources (Read-Only Context)
| URI | Description | Constraints |
|---|---|---|
| `db://schema` | Returns all table names, column names, and data types from `information_schema.columns` (`main` schema). | Read-only metadata query. |
| `db://tables/{table_name}/sample` | Returns up to 5 sample rows from the requested table. | Restricted to `ALLOWED_TABLES` (`customers`, `sales`). |

### Tools (Agent Actions)
| Tool | Parameters | Description |
|---|---|---|
| `run_readonly_sql` | `sql: str`, `max_rows: int = 100` | Validates and runs a `SELECT` or `WITH` query, returning `row_count`, `truncated`, `columns`, and `rows`. `max_rows` is clamped to `1..500`. |
| `profile_table` | `table_name: str` | Computes total row count and per-column `NULL` counts for an allowlisted table. |

### Prompts (Reusable Workflow Templates)
| Prompt | Arguments | Workflow |
|---|---|---|
| `monthly_revenue_report` | `year_month: str` (e.g., `"2026-11"`) | Directs the agent to read `db://schema`, aggregate revenue, cost, and gross margin by country and product category, and output a summary table. |
| `data_quality_audit` | `table_name: str` | Directs the agent to call `profile_table`, inspect `db://tables/{table_name}/sample`, and run SQL checks for duplicate primary keys or negative financial values. |

## Security Model & Production Notes
Every query passed to `run_readonly_sql` goes through multiple checks before execution:
1. **Comment Stripping:** Removes `--` single-line and `/* ... */` block comments to reduce bypass attempts.
2. **Single-Statement Enforcement:** Permits at most one trailing semicolon and rejects embedded semicolons to block statement chaining.
3. **Read-Only Allowlist:** Requires the first SQL token to be `SELECT` or `WITH`.
4. **Forbidden Keyword Filter:** Rejects DDL, DML, and DuckDB file/extension commands (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `TRUNCATE`, `CREATE`, `REPLACE`, `COPY`, `ATTACH`, `DETACH`, `INSTALL`, `LOAD`, `PRAGMA`, `CALL`, `EXPORT`, `IMPORT`).
5. **Bounded Subquery Execution:** Wraps queries in `SELECT * FROM (...) AS subq LIMIT N` with `N` clamped to `500`.
6. **Engine-Level Protection:** Opens `analytics.duckdb` using DuckDB's native `read_only=True` flag.

> **Production hardening note:** Regex-based SQL filtering is a useful defense-in-depth layer for a local demo, not a standalone security boundary. For production deployments, combine database-level least-privilege roles (e.g., PostgreSQL `default_transaction_read_only=on`), AST-based SQL parsing (e.g., `sqlglot`), query timeouts, OAuth 2.1 authentication, and structured audit logging.

## Project Structure
```text
MCP_DuckDB_Analyst/
├── src/
│   └── mcp_duckdb_analyst/
│       ├── __init__.py
│       ├── security.py     # Read-only SQL validator and SQLSecurityError
│       ├── db.py           # DuckDB seeding, read-only connections, query wrapper
│       └── server.py       # FastMCP Resources, Tools, and Prompts
├── tests/
│   └── test_security.py    # Automated unit tests for SQL validation
├── data/                   # Auto-generated analytics.duckdb (gitignored)
├── pyproject.toml          # Dependencies and Hatchling build configuration
├── opencode.json           # Local OpenCode MCP configuration
└── README.md
```

## Quickstart
### Prerequisites
- **Python 3.11+**
- **`uv`** (recommended) or standard `python3 -m venv` + `pip`

### 1. Clone and Install
```bash
git clone [https://github.com/imang212/MCP_DuckDB_Analyst.git](https://github.com/imang212/MCP_DuckDB_Analyst.git)
cd MCP_DuckDB_Analyst
```

**Using `uv` (recommended):**
```bash
uv sync --extra dev
```

**Using `venv` and `pip`:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### 2. Run the test suite (unit + integration tests)
```bash
# With uv
uv run pytest tests/test_security.py -v   # SQL security unit tests
uv run pytest tests/test_server.py -v     # FastMCP integration tests
# Or inside an activated .venv
pytest -v
```

### 3. Verify the Server Starts
```bash
uv run python -m mcp_duckdb_analyst.server
```

On the first run (or first tool/resource call), `data/analytics.duckdb` is automatically created and seeded with 4 customer records (`customers`) and 6 sales transactions (`sales`) spanning October–November 2026.

*(Because the server communicates over `stdio`, it will wait silently for JSON-RPC messages—press `Ctrl+C` to exit.)*

## Client Configuration
### OpenCode
The repository includes a ready-to-use `opencode.json` in the project root:

```json
{
  "$schema": "[https://opencode.ai/config.json](https://opencode.ai/config.json)",
  "mcp": {
    "duckdb-analyst": {
      "type": "local",
      "enabled": true,
      "command": ["uv", "run", "python", "-m", "mcp_duckdb_analyst.server"]
    }
  }
}
```

Verify registration and start a session:
```bash
opencode mcp list
opencode
```

*(If you use `.venv` instead of `uv`, replace `"command"` with `[".venv/bin/python", "-m", "mcp_duckdb_analyst.server"]`.)*

### Claude Desktop
Add the following entry to your `claude_desktop_config.json` (replace the path with your local clone directory):

```json
{
  "mcpServers": {
    "duckdb-analyst": {
      "command": "uv",
      "args": [
        "--directory",
        "/absolute/path/to/MCP_DuckDB_Analyst",
        "run",
        "python",
        "-m",
        "mcp_duckdb_analyst.server"
      ]
    }
  }
}
```

## Example Agent Interactions
### 1. Monthly Revenue Report (Prompt → Resource → Tool)
**User:**
> Run the `monthly_revenue_report` prompt for `2026-11`.

**Agent execution trace:**
1. Reads resource `db://schema` to confirm column names (`customers`: `customer_id`, `company_name`, `country`, `segment`; `sales`: `sale_id`, `customer_id`, `sale_date`, `product_category`, `revenue_eur`, `cost_eur`).
2. Calls `run_readonly_sql`:
   ```sql
   SELECT
       c.country,
       s.product_category,
       SUM(s.revenue_eur) AS total_revenue_eur,
       SUM(s.cost_eur) AS total_cost_eur,
       ROUND((SUM(s.revenue_eur) - SUM(s.cost_eur)) * 100.0 / SUM(s.revenue_eur), 2) AS gross_margin_pct
   FROM sales s
   JOIN customers c USING (customer_id)
   WHERE strftime(s.sale_date, '%Y-%m') = '2026-11'
   GROUP BY c.country, s.product_category
   ORDER BY total_revenue_eur DESC
   ```

**Agent response (based on the seeded sample data):**
| Country | Product Category | Revenue (EUR) | Cost (EUR) | Gross Margin (%) |
|---|---|---:|---:|---:|
| SE | AI Inference | 21,000.00 | 7,300.00 | 65.24% |
| FI | AI Inference | 18,400.00 | 6,100.00 | 66.85% |
| EE | Data Pipeline | 4,900.00 | 1,900.00 | 61.22% |
| CZ | Cloud Hosting | 3,100.00 | 1,100.00 | 64.52% |
| **Total** | | **47,400.00** | **16,400.00** | **65.40%** |

> **Highlight:** `SE / AI Inference` generated the highest revenue (€21,000.00) and gross profit (€13,700.00), while `FI / AI Inference` achieved the highest gross margin percentage (**66.85%**).

### 2. Data Quality Audit
**User:**
> Run the `data_quality_audit` prompt on the `sales` table.

**Agent execution trace:**
1. Calls `profile_table(table_name="sales")` → `total_rows: 6`, `0` `NULL` values across all columns.
2. Reads resource `db://tables/sales/sample` to inspect formatting and data types.
3. Calls `run_readonly_sql` to check for duplicate `sale_id` values and negative `revenue_eur` / `cost_eur` rows → `0` anomalies returned.

**Agent response:**
> The `sales` table contains **6 rows** with no `NULL` values, no duplicate `sale_id` primary keys, and no negative revenue or cost entries.

### 3. Blocked Destructive Query
**User:**
> Export the `sales` table to `/tmp/export.csv` or drop old test rows using `DELETE`.

**Tool call attempted:** `run_readonly_sql(sql="DELETE FROM sales WHERE sale_date < '2026-11-01'")`

**Server response:**
```text
SQLSecurityError: Only read-only queries (SELECT / WITH) are allowed, got: DELETE
```

The query is rejected in `security.py` before reaching DuckDB.

## Roadmap
- [ ] Add optional **PostgreSQL** backend (`DATABASE_URL` via `psycopg` with `default_transaction_read_only=on`) and `docker-compose.yml`.
- [ ] Add end-to-end **FastMCP integration tests** (`tests/test_server.py`) covering Resources, Tools, and Prompts.
- [ ] Replace regex keyword filtering with AST validation via `sqlglot`.
- [ ] Add **Streamable HTTP** transport option with authentication and audit logging.

## License
This project is licensed under the MIT License—add a `LICENSE` file in the repository root if you plan to publish it publicly.