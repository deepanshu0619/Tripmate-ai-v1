import sys
from pathlib import Path

from langchain_mcp_adapters.client import MultiServerMCPClient

from config import OPENWEATHER_API_KEY, TAVILY_API_KEY, AVIATION_STACK_API_KEY

BASE_DIR = Path(__file__).resolve().parent


class MCPToolError(RuntimeError):
    """An MCP server or tool could not complete its request."""


_clients = {
    "tavily": MultiServerMCPClient(
        {
            "tavily": {
                "transport": "streamable_http",
                "url": f"https://mcp.tavily.com/mcp/?tavilyApiKey={TAVILY_API_KEY}",
            }
        }
    ),
    "aviationstack": MultiServerMCPClient(
        {
            "aviationstack": {
                "transport": "stdio",
                "command": "uvx",
                "args": [
                    "--from",
                    "git+https://github.com/Pradumnasaraf/aviationstack-mcp.git",
                    "aviationstack-mcp",
                ],
                "env": {"AVIATION_STACK_API_KEY": AVIATION_STACK_API_KEY},
            }
        }
    ),
    "weather": MultiServerMCPClient(
        {
            "weather": {
                "transport": "stdio",
                "command": sys.executable,
                "args": [str(BASE_DIR / "weather_mcp_server.py")],
                "env": {"OPENWEATHER_API_KEY": OPENWEATHER_API_KEY},
            }
        }
    ),
}
_tools_cache: dict[str, list] = {}


async def _call_tool(provider: str, tool_name: str, args: dict | None = None):
    try:
        tools = _tools_cache.get(provider)
        if tools is None:
            tools = await _clients[provider].get_tools()
            _tools_cache[provider] = tools
    except Exception as exc:
        raise MCPToolError(
            f"Unable to load {provider} MCP tools ({type(exc).__name__})."
        ) from exc
    tool = next((t for t in tools if t.name == tool_name), None)
    if tool is None:
        raise MCPToolError(f"Tool '{tool_name}' is not available from {provider}.")
    try:
        return await tool.ainvoke(args or {})
    except Exception as exc:
        raise MCPToolError(
            f"{provider} MCP tool '{tool_name}' failed ({type(exc).__name__})."
        ) from exc


async def tavily_search(query: str):
    return await _call_tool("tavily", "tavily_search", {"query": query})


async def aviationstack_airports(params: dict):
    return await _call_tool("aviationstack", "list_airports", params)


async def aviationstack_airlines(params: dict):
    return await _call_tool("aviationstack", "list_airlines", params)


async def aviationstack_future_schedule(params: dict):
    return await _call_tool(
        "aviationstack",
        "future_flights_arrival_departure_schedule",
        params,
    )


async def current_weather(city: str):
    return await _call_tool("weather", "get_current_weather", {"city": city})


async def forecast(city: str, days: int = 5):
    return await _call_tool("weather", "get_forecast", {"city": city, "days": days})