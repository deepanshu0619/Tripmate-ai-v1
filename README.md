# Tripmate-ai-v1

A real-world, source-grounded travel planner built with **LangGraph**, **LangChain**, **Groq**, **Tavily**, and **MCP**. A parser turns the request into a validated trip spec; specialist agents gather transport, hotel, entry-fee, daily-cost and weather data; deterministic services build the itinerary and budget; and the user approves a draft before the final plan is delivered.

The core rule is **fail closed**: a price is shown only when web research provides an amount and a usable source URL. When a price cannot be verified, the plan says so, leaves that component out of the total, and marks the budget incomplete. The LLM never invents prices, names, or URLs.

The repository contains the agent pipeline (`graph.py`, `agents.py`) and a Streamlit UI (`frontend.py`), plus React auth pages and a FastAPI auth service.

## Features

- **Verified-only pricing** for transport, hotels, entry fees, food, and local transport.
- **Four specialist agents**: transport research, hotel research, itinerary/entry-fee research, and response generation.
- **Deterministic safeguards**: budget arithmetic, source checks, duplicate-place removal, critic checks, and a number validator that rejects unsourced numbers in free text.
- **Honest partial plans**: missing prices appear as `unavailable`, are listed under **Still missing**, and prevent a false affordability claim.
- **Human-in-the-loop approval** with LangGraph `interrupt`; chat edits reuse the existing research.
- **PDF export** of the current plan with sources and missing-data notes.
- **Persistent threads** through PostgreSQL when `DATABASE_URL` is set.
- **Streamlit planner UI** with chat history and a React login/landing flow.

## Architecture

```text
user query
    |
  parser  (LLM fills ParsedRequest; deterministic finalizer asks for missing details)
    |
  transport_agent  (Tavily research -> fare extraction -> source validation)
    |
  hotel_agent      (Tavily research -> hotel name/rate/source validation)
    |
  itinerary_agent  (Tavily entry fees + daily costs + OpenWeather + real place names)
    |
  budget_check     (verified lines only, gaps, partial total, no contingency)
    |
  critic           (budget sum, provenance, dates, transport rule, duplicates)
    |
  human_approval   (LangGraph interrupt)
    |             \
 approve          revise_itinerary -- feedback edit -> back to budget_check
    |
  final_response -> END
```

Research and extraction:
- `research.py` calls Tavily through MCP and normalizes the MCP result. Raw JSON-string responses are parsed into readable result blocks before extraction.
- `transport_service.py`, `hotel_service.py`, `entry_fee_service.py`, and `daily_cost_service.py` each require a stated amount plus a valid HTTP source. There are no per-km fares, tier rates, bundled fee amounts, or fixed daily-cost fallbacks.
- `budget_service.py` only sums verified lines. It does not add a contingency or estimate a missing component.

## Tech Stack

- **LangGraph** / **LangChain** for the agent graph and state
- **Groq** (`openai/gpt-oss-20b` by default) as the LLM
- **Tavily** through MCP for web research
- **MCP** (Model Context Protocol) via `langchain-mcp-adapters`
- **Streamlit** for the planner UI
- **PostgreSQL** for users, chat history, and optional LangGraph checkpoints
- **ReportLab** for PDF export

## Project Structure

| File | Purpose |
| --- | --- |
| `frontend.py` | Streamlit planner, approval flow, PDF download |
| `graph.py` | Builds and compiles the LangGraph state machine |
| `state.py` | `TravelState` shared graph state |
| `agents.py` | Parser, transport/hotel/itinerary/response agents, budget, critic, approval, revision |
| `models.py` | Pydantic plan models and validated LLM schemas |
| `trip_spec.py` | Deterministic request parsing and missing-detail questions |
| `transport_service.py` | Verified round-trip transport fares and transport choice |
| `hotel_service.py` | Verified hotel names, nightly rates, rooms, totals |
| `entry_fee_service.py` | Real attraction names plus verified entry fees |
| `daily_cost_service.py` | Verified food and local-transport daily costs |
| `itinerary_service.py` | Place dedupe, day distribution, LLM reorder guard |
| `weather_service.py` | OpenWeather forecast matching and notes |
| `budget_service.py` | Verified-only budget arithmetic, gaps, suggestions |
| `critic.py` | Deterministic plan validation checks |
| `render.py` / `response_validator.py` | Markdown rendering and number grounding |
| `pdf.py` / `formatting.py` | ReportLab PDF export and INR formatting |
| `llm.py` / `research.py` | Budgeted, cached Groq and Tavily wrappers |
| `store.py` | PostgreSQL cache/counters |
| `datasets.py` / `data/` | City, airport, airline and real attraction-name datasets |
| `config.py` | Environment loading, budgets, LLM factory |
| `mcp_client.py` | MCP client for Tavily and the local weather server |
| `weather_mcp_server.py` | Local FastMCP weather server (OpenWeather API) |
| `tests/` | Deterministic and end-to-end pytest suite |
| `web-frontend/` | Active React + Vite landing, authentication, and embedded planner UI |
| `backend/` | FastAPI auth service (JWT + PostgreSQL) |

## Prerequisites

- Python 3.11+ (developed on 3.13)
- API keys: Groq, Tavily, OpenWeather
- (Optional) PostgreSQL for persistent threads, accounts, and chat history

## Setup

1. **Create and activate a virtual environment**

   ```bash
   python -m venv .venv
   # Windows
   .venv\Scripts\activate
   # macOS/Linux
   source .venv/bin/activate

   pip install -r requirements.txt
   ```

2. **Configure environment variables**

   Create `.env` in the project root:

   ```env
   GROQ_API_KEY=your_groq_key
   TAVILY_API_KEY=your_tavily_key
   OPENWEATHER_API_KEY=your_openweather_key

   # Optional: enables PostgreSQL-backed threads and chat history
   # DATABASE_URL=postgresql://user:password@localhost:5432/tripmate

   # Optional: override the default model
   # GROQ_MODEL=openai/gpt-oss-20b
   ```

   `.env` is gitignored. Do not hardcode keys in source files.

3. **Run the planner service** (users access it through the web UI)

   ```bash
   streamlit run frontend.py --server.address 127.0.0.1 --server.port 8501 --server.baseUrlPath _planner
   ```

## Web UI (landing, login, signup)

The React landing and auth pages in `web-frontend/` talk to the FastAPI auth service
in `backend/`, which stores users in the same PostgreSQL database
(`DATABASE_URL`) used for agent checkpoints.

1. **Start the auth API** from the project root:

   ```bash
   uvicorn backend.main:app --reload --port 8000
   ```

   The `users` table is created automatically on startup. Set `JWT_SECRET` in
   `.env` to a long random value outside local development.

2. **Start the web UI**:

   ```bash
   cd web-frontend
   npm install
   npm run dev
   ```

   Open `http://localhost:5173`. Vite proxies `/api` to the auth API and `/_planner`
   to the local Streamlit service. Open `/planner` in the web UI to use the embedded
   planner.

3. **Use the planner** — sign in or create an account, then use the landing-page
   prompt or **My trips** to open the embedded planner.

## Accounts and chat history

All persistent data is stored in PostgreSQL via `DATABASE_URL`:

- **Users / credentials** — the `users` table.
- **Chat history** — `chat_store.py` creates `conversations` and `messages` tables.
- **Agent checkpoints** — LangGraph's `PostgresSaver` stores thread state.

The Streamlit app verifies the JWT with `JWT_SECRET` and uses the token subject as
the `user_id`. The planner refuses requests without a valid signed-in token. Keep
port 8501 bound to localhost; users access the planner through the authenticated
web UI. The local Vite proxy handles the embedded route during development; a
production deployment must provide an equivalent same-origin reverse proxy and
keep port 8501 private. The JWT is sent in the embedded iframe request URL, so
use a short-lived handoff token or an httpOnly cookie before public deployment.

## Environment Variables

| Variable | Required | Description |
| --- | --- | --- |
| `GROQ_API_KEY` | Yes | Groq API key for the LLM |
| `GROQ_MODEL` | No | Groq model id (default `openai/gpt-oss-20b`) |
| `TAVILY_API_KEY` | Yes | Tavily search key for all price research |
| `OPENWEATHER_API_KEY` | Yes | OpenWeather key for forecasts |
| `DATABASE_URL` | No | PostgreSQL URL for users, chat history and checkpoints |
| `JWT_SECRET` | Recommended | Secret used to sign auth tokens |
| `FRONTEND_ORIGINS` | No | CORS origins for the auth API (default `http://localhost:5173`) |

## Usage

1. Sign in through the web UI. TripMate uses your account to save conversations.
2. Describe your trip, including origin, destination, start date and trip length (or end date), traveller count, budget and currency, and preferences. For example: _"5-day trip from Delhi to Jaipur, 2 people, budget 15000 INR, starting 2026-12-12"_. A bare budget amount such as `15000` is treated as INR. If the date or duration is missing, TripMate asks rather than assuming.
3. Click **Create Plan**. The planner runs transport, hotel, entry-fee, daily-cost, weather, itinerary, budget and critic steps.
4. Review the **Draft plan for approval**. Every priced item links to its source; missing items are listed explicitly.
5. Approve, or choose _No, revise it_ and add feedback such as _"remove Amber Fort and choose the budget hotel"_. Revisions reuse the existing research.
6. The **Final travel plan** is generated and saved to chat history.

If origin, dates, or traveller count are missing, the planner asks for them instead of inventing them.

## Testing

```bash
# Windows PowerShell / bash, from the project root
PYTHONIOENCODING=utf-8 TRIPMATE_NO_APP=1 python -m pytest tests -q
```

`TRIPMATE_NO_APP=1` prevents `graph.py` from opening the Postgres checkpointer at
import time. Tests build an isolated in-memory graph and mock the LLM, Tavily,
and weather calls, so no API quota is consumed.

## Data Honesty & Limits

- **No synthetic runtime prices.** Transport fares, hotel rates, entry fees,
  food costs, and local transport are included only when the research text
  states the amount and provides an HTTP source URL.
- **Fail-closed budgets.** If any component is unverified, the plan shows a
  verified partial total, lists the missing items, sets `feasible` to `null`,
  and does not claim the trip is within budget.
- **Real names only.** Attraction and hotel names are accepted only when they
  appear in the research text or the bundled real-place dataset.
- **Round-trip transport.** Fares marked `one_way` are doubled for the return;
  fares marked `round_trip` are used as stated. Unknown fare types are rejected.
- **OpenWeather's forecast covers about five days.** For trips beyond that
  window, the plan says a forecast is unavailable for the requested dates.
- **Groq and Tavily calls are budgeted and cached.** On quota errors or invalid
  structured output, the planner falls back to verified local data where
  available and otherwise reports the missing prices.
- **Web prices change and availability is not live inventory.** Always confirm
  fares, hotel availability, and ticket prices before booking.
- If `DATABASE_URL` is not set, the graph uses in-memory checkpoints, so
  approval works for the life of the process but thread state is not persisted
  across restarts.

## License

Add a license of your choice if you plan to distribute this project.
