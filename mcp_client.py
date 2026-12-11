import os
import sys
from pathlib import Path

from langchain_mcp_adapters.client import MultiServerMCPClient

from config import OPENWEATHER_API_KEY, TAVILY_API_KEY, AVIATION_STACK_API_KEY

BASE_DIR = Path(__file__).resolve().parent

client = MultiServerMCPClient(
    {
        "tavily": {
            "transport": "streamable_http",
            "url": f"https://mcp.tavily.com/mcp/?tavilyApiKey={TAVILY_API_KEY}",
        },
        "aviationstack": {
            "transport": "stdio",
            "command": "uvx",
            "args": [
                "--from",
                "git+https://github.com/Pradumnasaraf/aviationstack-mcp.git",
                "aviationstack-mcp",
            ],
            "env": {"AVIATION_STACK_API_KEY": AVIATION_STACK_API_KEY},
        },
        "weather": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(BASE_DIR / "weather_mcp_server.py")],
            "env": {"OPENWEATHER_API_KEY": OPENWEATHER_API_KEY},
        },
    }
)

_tools_cache = None


async def get_tools():
    global _tools_cache
    if _tools_cache is None:
        try:
            _tools_cache = await client.get_tools()
        except Exception as e:
            print("\n========== MCP TOOLS ERROR ==========")
            print(type(e))
            print(repr(e))
            if hasattr(e, "exceptions"):
                print("\nSUB EXCEPTIONS:")
                for i, sub in enumerate(e.exceptions):
                    print(f"\n--- Exception {i+1} ---")
                    print(type(sub))
                    print(repr(sub))
            raise
    return _tools_cache


async def call_tool(tool_name: str, args: dict = None):
    tools = await get_tools()
    tool = next((t for t in tools if t.name == tool_name), None)
    if tool is None:
        raise ValueError(f"Tool '{tool_name}' not found")
    return await tool.ainvoke(args or {})


async def tavily_search(query: str):
    return await call_tool("tavily_search", {"query": query})


async def aviationstack_search_flights(params: dict):
    return await call_tool("search_flights", params)


async def aviationstack_airports(params: dict):
    return await call_tool("search_airports", params)


async def aviationstack_airlines(params: dict):
    return await call_tool("search_airlines", params)


async def current_weather(city: str):
    return await call_tool("get_current_weather", {"city": city})


async def forecast(city: str, days: int = 5):
    return await call_tool("get_forecast", {"city": city, "days": days})