import logging
import os

import httpx
from mcp.server.fastmcp import FastMCP

logging.getLogger("httpx").setLevel(logging.WARNING)

OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY")
BASE_URL = "https://api.openweathermap.org/data/2.5"

mcp = FastMCP("weather")


@mcp.tool()
async def get_current_weather(city: str) -> dict:
    """Get current weather for a city."""
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            f"{BASE_URL}/weather",
            params={"q": city, "appid": OPENWEATHER_API_KEY, "units": "metric"},
        )
        resp.raise_for_status()
        data = resp.json()
    return {
        "city": data["name"],
        "temperature_c": data["main"]["temp"],
        "condition": data["weather"][0]["description"],
        "humidity": data["main"]["humidity"],
        "wind_kph": data["wind"]["speed"] * 3.6,
    }


@mcp.tool()
async def get_forecast(city: str, days: int = 5) -> dict:
    """Get weather forecast for a city (up to 5 days)."""
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            f"{BASE_URL}/forecast",
            params={"q": city, "appid": OPENWEATHER_API_KEY, "units": "metric", "cnt": days * 8},
        )
        resp.raise_for_status()
        data = resp.json()
    days_out = []
    for item in data["list"]:
        days_out.append({
            "dt": item["dt_txt"],
            "temperature_c": item["main"]["temp"],
            "condition": item["weather"][0]["description"],
        })
    return {"city": city, "forecast": days_out}


if __name__ == "__main__":
    mcp.run(transport="stdio")