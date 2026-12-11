import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from langchain_groq import ChatGroq

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

load_dotenv(dotenv_path=BASE_DIR / ".env")

if sys.platform == "win32":
    try:
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    except Exception:
        pass

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
AVIATION_STACK_API_KEY = os.getenv("AVIATION_STACK_API_KEY")
OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY")
GEOAPIFY_API_KEY = os.getenv("GEOAPIFY_API_KEY")
DATABASE_URL = os.getenv("DATABASE_URL")

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
GROQ_FALLBACK_MODEL = os.getenv("GROQ_FALLBACK_MODEL", "llama-3.1-8b-instant")

# LLM budgets
LLM_MAX_CALLS_PER_MINUTE = int(os.getenv("LLM_MAX_CALLS_PER_MINUTE", "8"))
LLM_MAX_CALLS_PER_PLAN = int(os.getenv("LLM_MAX_CALLS_PER_PLAN", "10"))
LLM_DAILY_CALL_BUDGET = int(os.getenv("LLM_DAILY_CALL_BUDGET", "200"))
LLM_CACHE_TTL_HOURS = int(os.getenv("LLM_CACHE_TTL_HOURS", "168"))
LLM_TIMEOUT_SECONDS = int(os.getenv("LLM_TIMEOUT_SECONDS", "45"))

# External data budgets
TAVILY_MAX_CALLS_PER_PLAN = int(os.getenv("TAVILY_MAX_CALLS_PER_PLAN", "6"))
TAVILY_CACHE_TTL_HOURS = int(os.getenv("TAVILY_CACHE_TTL_HOURS", "168"))
FORECAST_WINDOW_DAYS = int(os.getenv("FORECAST_WINDOW_DAYS", "5"))

# Planning policy
ROOM_CAPACITY = int(os.getenv("ROOM_CAPACITY", "2"))
FLIGHT_MIN_KM = float(os.getenv("FLIGHT_MIN_KM", "400"))
MAX_REVISIONS = int(os.getenv("MAX_REVISIONS", "3"))


def get_llm(model: str | None = None) -> ChatGroq:
    return ChatGroq(model=model or GROQ_MODEL, temperature=0)


def get_fallback_llm() -> ChatGroq:
    return ChatGroq(model=GROQ_FALLBACK_MODEL, temperature=0)