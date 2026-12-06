"""Optional MCP smoke client; run after installing requirements-mcp.txt."""
import asyncio
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    params = StdioServerParameters(command=sys.executable, args=['-m', 'orchestrator.integrations.mcp_server'])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool('financial_lookup', {'company': 'MSFT', 'years': [2024]})
            if result.isError:
                raise RuntimeError('MCP lookup failed')
            print(result.model_dump_json(indent=2))


if __name__ == '__main__':
    asyncio.run(main())
