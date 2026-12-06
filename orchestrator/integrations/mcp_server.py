"""Optional MCP stdio server exposing only the read-only financial tool."""
from mcp.server.fastmcp import FastMCP
from ..financials import FinancialTool
from ..models import Company

server = FastMCP('financial-snapshot')
tool = FinancialTool()


@server.tool()
def financial_lookup(company: Company, years: list[int]) -> list[dict]:
    if not years or not set(years) <= {2022, 2023, 2024}:
        raise ValueError('Unsupported years')
    facts, _ = tool.lookup(company, years)
    return [f.model_dump() for f in facts]


if __name__ == '__main__':
    server.run(transport='stdio')
