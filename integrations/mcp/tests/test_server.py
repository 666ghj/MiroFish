import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def test_stdio_handshake_lists_tools():
    async def names():
        params = StdioServerParameters(command=sys.executable, args=["-m", "mirofish_mcp.server"])
        async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
            await session.initialize()
            return {t.name for t in (await session.list_tools()).tools}

    assert asyncio.run(names()) == {"start_prediction", "prediction_status", "get_prediction_report",
                                    "ask_report_agent", "list_predictions"}
