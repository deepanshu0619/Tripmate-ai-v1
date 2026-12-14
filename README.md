# Tripmate-ai-v1

A real-world, source-grounded travel planner built with **LangGraph**, **LangChain**, **Groq**, **Tavily**, and **MCP**. The supervisor interprets the request into a validated trip spec and asks the user to confirm it before research begins; specialist agents then gather transport, hotel, entry-fee, daily-cost and weather data; deterministic services build the itinerary and budget; and the user reviews the draft before the final plan is delivered.

The core rule is **fail closed**: researched prices require an amount and a usable source URL. Missing prices are excluded from the subtotal; explicitly user-reported INR accommodation costs may be shown separately as unverified and keep the budget incomplete. The LLM never invents prices, names, or URLs.

The repository contains the agent pipeline (`graph.py`, `agents.py`), a React landing/auth/planner UI, and a FastAPI service for authentication and planner APIs.

## Features

- **Verified-only pricing** for transport, hotels, entry fees, food, and local transport.
- **Four specialist agents**: transport research, hotel research, itinerary/entry-fee research, and response generation.
- **Deterministic safeguards**: budget arithmetic, source checks, duplicate-place removal, critic checks, and a number validator that rejects unsourced numbers in free text.
- **Honest partial plans**: missing prices appear as `unavailable`, are listed under **Still missing**, and prevent a false affordability claim.
- **Two-step human confirmation** with LangGraph `interrupt`: confirm extracted trip details before research, then approve or revise the completed draft.
- **Booked accommodation handling**: an explicit full-trip booking skips hotel research; partial or conflicting booking statements ask for clarification. Missing costs remain unknown, and user-reported prices are labeled unverified.
- **PDF export** of the current plan with sources and missing-data notes.
- **Responsive itinerary map** with numbered pins for geocoded places to visit.
- **Persistent threads** through PostgreSQL when `DATABASE_URL` is set.
- **React planner UI** with chat history, approval flow, and PDF download.

## Newly Implemented Features

- **Foreign-currency budget and hotel-price conversion:** TripMate converts supported foreign-currency budgets and clearly labeled hotel quotes to INR using dated Frankfurter/ECB reference rates. The original amount, converted value, and rate date are shown. If a budget currency or rate is unavailable, the planner asks for an INR budget instead of guessing.
- **Accommodation-aware planning:** The planner distinguishes between a full-trip booking, accommodation that is not needed, and unclear or partial-stay information. It skips hotel research when appropriate and asks for clarification when the booking details conflict or cover only part of the trip. User-reported prices are labeled unverified; unknown lodging costs are excluded from the subtotal and keep the budget marked incomplete.
- **Enhanced budget option:** Users can choose the existing calculation or an enhanced calculation that adds a 10% contingency to the known base cost and presents researched lower-cost transport or hotel alternatives. Suggestions do not silently change the traveler's selected options.
- **Clearer planner status and API compatibility:** The planner displays accommodation and incomplete-budget notices, and the authenticated `/api/travel` endpoint provides legacy response field names for existing clients alongside the current planner API.
- **Safer concurrent conversation handling:** Operations on the same planner conversation are serialized within a backend process to avoid overlapping updates to its workflow state.

## Use-Case Task

### Question 5: Conditional Skip of `hotel_agent` When Accommodation Is Already Booked
**Problem:** Running hotel research when the traveler has already booked accommodation wastes API calls and may produce irrelevant recommendations.

**Objective:** Skip `hotel_agent` for an explicit full-trip accommodation booking (or when accommodation is explicitly not needed), while preserving transport research, weather, itinerary, budget, approval, and existing API contracts. Never fabricate a booking or assume an unknown lodging cost is zero.

**Example:** `Plan a 3-day trip from Delhi to Tokyo for 2 people starting 2026-12-24. My accommodation is already booked.`

| Input condition | Expected behavior |
| --- | --- |
| Full-trip accommodation already booked | Skip hotel research; label the booking as traveler-reported, not independently verified. |
| Accommodation not needed | Skip hotel research; no lodging expense is included. |
| Not booked or unspecified | Run normal hotel research. |
| Partial or contradictory booking | Ask for clarification before research. |
| Booked, price missing | Store cost as `null`; mark the budget incomplete. |
| Booked, INR price reported | Include it in the partial subtotal, label it unverified, and keep the budget incomplete. |
| Invalid API body | Return HTTP 422. |

## Implementation

### Data flow and conditional routing

```mermaid
flowchart TD
    A([User request]) --> B[Supervisor]
    B --> C{Accommodation<br/>clarification needed?}
    C -->|Yes| D[Ask for clarification]
    C -->|No| E[Confirm trip details]
    E --> F[Flight research]
    F --> G{Stay booked or<br/>not needed?}
    G -->|Yes| H[Skip hotel research]
    G -->|No| I[Hotel research]
    H --> J[Weather research]
    I --> J
    J --> K[Itinerary research]
    K --> L[Budget calculation]
    L --> M{User approval?}
    M -->|Approve| N([Final response])
    M -->|Revise| O[Apply feedback]
    O --> L

    classDef startEnd fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef decision fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef process fill:#f3e8ff,stroke:#9333ea,color:#581c87

    class A,N startEnd
    class C,G,M decision
    class B,D,E,F,H,I,J,K,L,O process
```

The supervisor parses explicit accommodation intent from the original query before optional `ChatGroq` extraction/classification. The deterministic status overrides the LLM's `needs_hotel` decision. The existing conditional edge after `flight_agent` uses `route_after_flight` to bypass hotel research for `booked` and `not_needed`. A defensive early return in `hotel_agent` also prevents hotel Tavily calls for these statuses. There is no function literally named `search_flights`; `flight_agent` continues to use `mcp_client.tavily_search` for fares and `_aviationstack_flight_schedules` for optional schedules.

### Modified modules

| File | Implementation |
| --- | --- |
| `agents.py` | `_parse_accommodation_booking_status`, `_parse_accommodation_price`, `supervisor_agent`, `_accommodation_booking_status`, `route_after_flight`, hotel guard, confirmation text, and budget handling. |
| `state.py` | Adds accommodation booking and price fields to `TravelState`. |
| `models.py` | Validates accommodation statuses in `ParsedRequest` and `TripSpec`; exposes statuses in `Plan` and incomplete costs in `BudgetBreakdown`. |
| `backend/planner_routes.py`, `backend/main.py` | Compatibility API, response serialization, and per-thread locking. |
| `web-frontend/src/lib/api.ts` | Typed accommodation and legacy API responses. |
| `web-frontend/src/pages/PlannerPage.tsx`, `PlannerPage.css` | Booking, clarification, and incomplete-budget notices. |
| `pdf.py` | Labels missing costs and incomplete totals. |
| `tests/test_accommodation_routing.py`, `tests/test_planner_api.py` | Parser, routing, integration, API validation, and concurrency tests. |

The existing `graph.py` conditional edge, `MessagesState` reducer, `config.py` ChatGroq factory and `mcp_client.py` provider tools are reused without new reducers or configuration variables.

### State and budget handling
Booking status is one of `booked`, `not_booked`, `not_needed`, `unspecified`, `partial`, or `ambiguous`. Price status is `unknown` or `user_reported_unverified`. A missing booked-stay cost remains null and is excluded from the subtotal. A reported INR amount may be included but remains unverified; reported foreign-currency accommodation costs are not treated as verified INR costs.

The base trip estimate combines transport, accommodation, food, local transportation and attraction fees. Missing or unverified costs prevent a complete affordability claim.

### API and frontend
The React planner continues to use authenticated `POST /api/planner/plan`. Authenticated `POST /api/travel` provides compatibility aliases: `thread_id`, `answer`, `flight_results`, `hotel_results`, `itinerary`, and `llm_calls`.

Example request:

```json
{
  "query": "3-day trip from Delhi to Tokyo for 2 people starting 2026-12-24; accommodation is already booked",
  "budget_mode": "legacy"
}
```

Example accommodation portion of the response:

```json
{
  "accommodation": {
    "bookingStatus": "booked",
    "priceStatus": "unknown",
    "priceInr": null,
    "reportedPrice": null
  }
}
```
Expected confirmed-trip trace: `supervisor → trip_confirmation → flight_agent → weather_agent → itinerary_agent → budget_agent → human_approval → final_response`. No hotel node or hotel Tavily query executes. The UI reports skipped research, unknown/unverified prices and incomplete budgets; partial or ambiguous input requests clarification. API/network failures display an error rather than a fabricated result. The final response follows approval.

### Concurrency and trade-off
A process-local per-thread lock (`_serialized_thread`) serializes graph operations on the same conversation. Concurrent approval tests report one invocation and HTTP 200/409 responses. Multiple worker processes require shared coordination. Deterministic parsing prevents LLM guesses from triggering a skip, but unusual wording may require clarification or fall back to normal hotel research.

### Verification

```bash
python -m pytest -q
```
Reported result: **57 passed**. Tests use mocked LLM, Tavily, AviationStack, exchange-rate and persistence services, plus in-memory graph state. No live provider or PostgreSQL calls are required. Coverage includes explicit and negative booking statements, missing prices, partial/conflicting input, API validation, legacy aliases and concurrent approvals.

Regression test: `Plan a 3-day trip to Tokyo with a budget of $1200` verifies USD-to-INR conversion using a mocked exchange rate and asks for missing origin, traveler count and start date. A second test supplies those details and verifies the request can proceed.

## Architecture

```mermaid
flowchart LR
    U[User query] --> S[Supervisor]
    S --> TC[Trip confirmation]
    TC --> F[Flight agent]
    F --> R{Accommodation route}
    R -->|Booked / not needed| W[Weather agent]
    R -->|Normal stay| H[Hotel agent]
    H --> W
    W --> I[Itinerary agent]
    I --> B[Budget agent]
    B --> A[Human approval]
    A -->|Approve| FR[Final response]
    A -->|Revise| RI[Revise itinerary]
    RI --> B
```

Research and extraction:

- `agents.py` uses AviationStack for supported future flight schedules and Tavily for source-linked fare research; prices are never inferred from schedules.
- `mcp_client.py` keeps AviationStack, Tavily, and weather MCP connections separate so an unavailable optional flight-schedule provider does not block other research.
- The planner uses Geoapify for map geocoding when `GEOAPIFY_API_KEY` is configured, with OpenStreetMap Nominatim as a fallback.
- `data/entry_fees.json` supplies local attraction notes; prices and research limitations are disclosed in the plan.

## Tech Stack

- **LangGraph** / **LangChain** for the agent graph and state
- **Groq** (`openai/gpt-oss-20b` by default) as the LLM
- **Tavily** through MCP for web research
- **AviationStack** through MCP for future flight schedules
- **MCP** (Model Context Protocol) via `langchain-mcp-adapters`
- **React** / **Vite** for the web and planner UI
- **PostgreSQL** for users, chat history, and optional LangGraph checkpoints
- **ReportLab** for PDF export

## Project Structure

| File | Purpose |
| --- | --- |
| `graph.py` | Builds and compiles the LangGraph state machine. |
| `state.py` | Defines the shared `TravelState`. |
| `agents.py` | Supervisor, specialist agents, budget, itinerary, and approval flow. |
| `models.py` | Pydantic plan models and validated LLM schemas. |
| `pdf.py` / `formatting.py` | ReportLab PDF export and INR formatting. |
| `chat_store.py` | PostgreSQL conversation and message persistence. |
| `config.py` | Environment loading, budgets, and LLM configuration. |
| `mcp_client.py` | Separate MCP clients for Tavily, AviationStack, and weather. |
| `weather_mcp_server.py` | Local FastMCP weather server (OpenWeather API). |
| `data/entry_fees.json` | Local attraction notes used by itinerary research. |
| `tests/` | Deterministic and end-to-end pytest suite. |
| `web-frontend/` | React + Vite landing, authentication, and planner UI. |
| `backend/` | FastAPI authentication and planner APIs (JWT + PostgreSQL). |
| `render.yaml` | Render Blueprint for the API and React site. |

## Prerequisites

- Python 3.11+ (developed on 3.13)
- API keys: Groq, Tavily, OpenWeather
- Optional AviationStack API key for future flight schedule data; airport search availability depends on the AviationStack plan
- PostgreSQL for the React authentication API, accounts, chat history, and persistent planner threads (standalone graph runs can use in-memory state)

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
GEOAPIFY_API_KEY=your_geoapify_key
AVIATION_STACK_API_KEY=your_aviationstack_key

# Required for the React authentication and planner API
DATABASE_URL=postgresql://user:password@localhost:5432/tripmate

# Optional: override the default model
# GROQ_MODEL=openai/gpt-oss-20b
```

`.env` is gitignored. Do not hardcode keys in source files.

## Web UI (landing, login, signup)
The React landing, authentication, and planner pages in `web-frontend/` use the FastAPI service in `backend/`. The planner API invokes the same LangGraph pipeline and persists its approval state in the configured checkpointer.

1. **Start the auth API** from the project root:

```bash
uvicorn backend.main:app --reload --port 8000
```

The `users` table is created automatically on startup. Set `JWT_SECRET` in `.env` to a long random value outside local development.

2. **Start the React web UI**:

```bash
cd web-frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` to FastAPI. Open `/planner` to use the React planner.

3. **Use the planner** — sign in or create an account, then use the landing-page prompt or **My trips** to open the planner.
The authenticated `POST /api/planner/plan` endpoint is used by the React planner. For clients expecting the legacy response field names, authenticated `POST /api/travel` accepts the same `{ "query": "...", "budget_mode": "legacy" }` payload and adds `thread_id`, `answer`, `flight_results`, `hotel_results`, `itinerary`, and `llm_calls` to the planner response. `thread_id` is the same conversation identifier returned as `conversationId`.

When a user explicitly reports accommodation booked for the full trip, TripMate skips the hotel research node and says the booking was not independently verified. When the user explicitly says accommodation is not needed, TripMate also skips hotel research, marks it as not needed (not booked), and excludes lodging from the budget. A missing price for reported booked accommodation is `null`, excluded from the subtotal, and makes the budget incomplete. An explicitly supplied INR amount can appear in the partial total but remains user-reported and unverified. Foreign budgets identified by ISO currency codes, common currency names, or supported symbols are converted to INR using the latest available Frankfurter/ECB reference rate. The original amount, rate, and rate date are shown; this is indicative and does not include bank/card fees. If the currency or rate is unavailable, the user is asked to provide an INR budget instead. Partial-stay or contradictory booking statements request clarification before research. The current API serializes operations per conversation within one process; deployments with multiple workers need cross-process coordination to provide the same guarantee across workers.

Hotel searches request local-currency or INR rates. Explicitly labeled foreign rates are converted to INR with the same dated reference-rate service, and the original quote and conversion are shown; rates without a usable conversion are not included. Tokyo itineraries include a small set of official-source-linked places as a fallback when attraction search is unavailable. Current hours, venue-specific admission prices, and availability are not inferred from that list; generic entry-fee placeholders are labeled as estimates.

## Deploy to Render
The root `render.yaml` defines the FastAPI API and React static site. It expects an existing PostgreSQL database and prompts for `DATABASE_URL`, `GROQ_API_KEY`, `TAVILY_API_KEY`, `OPENWEATHER_API_KEY`, `GEOAPIFY_API_KEY`, and `AVIATION_STACK_API_KEY` during initial Blueprint setup. `JWT_SECRET` is generated by Render, and the API/frontend URLs are wired together automatically.

1. Push the project to the GitHub branch you want Render to deploy.
2. In Render, choose **New → Blueprint**, connect the repository, and select `render.yaml`.
3. Enter the PostgreSQL connection string and API keys in Render's secure prompt. For a database hosted on Render, use its internal connection string and place the API in the same region; for another provider, use its Render- reachable connection string and required SSL options.
4. Deploy the Blueprint. The frontend is served from the static-site URL, and the API health check is available at `/api/health`.
The API uses Render's free web-service plan in this Blueprint, so it can spin down after inactivity and take about a minute to wake. Upgrade it in Render for an always-on service. The database is not created by this Blueprint; its cost, availability, and data retention depend on the existing database provider.

## Accounts and chat history
All persistent data is stored in PostgreSQL via `DATABASE_URL`:

- **Users / credentials** — the `users` table.
- **Chat history** — `chat_store.py` creates `conversations` and `messages` tables.
- **Agent checkpoints** — LangGraph's `PostgresSaver` stores thread state.
The planner API verifies the bearer JWT and uses its subject as the `user_id`. Planner conversation and approval endpoints are available only to the owning signed-in user. The React app sends the token in the `Authorization` header.

## Environment Variables

| Variable | Required | Description |
| --- | --- | --- |
| `GROQ_API_KEY` | Yes | Groq API key for the LLM. |
| `GROQ_MODEL` | No | Groq model ID (default: `openai/gpt-oss-20b`). |
| `TAVILY_API_KEY` | Yes | Tavily search key for price research. |
| `OPENWEATHER_API_KEY` | Yes | OpenWeather key for forecasts. |
| `GEOAPIFY_API_KEY` | Recommended | Geoapify key for itinerary map geocoding; Nominatim is used if unset. |
| `AVIATION_STACK_API_KEY` | No | AviationStack key for future schedules; airport search may require plan-level autocomplete access. |
| `DATABASE_URL` | Required for React/API | PostgreSQL URL for users, chat history, and checkpoints. |
| `JWT_SECRET` | Recommended | Secret used to sign authentication tokens. |
| `FRONTEND_ORIGINS` | No | CORS origins for the API (default: `http://localhost:5173`). |

## Usage

1. Sign in through the web UI. TripMate uses your account to save conversations.
2. Describe your trip, including origin, destination, start date and trip length (or end date), traveller count, budget and currency, and preferences. For example: *"5-day trip from Delhi to Jaipur, 2 people, budget 15000 INR, starting 2026-12-12"*. A bare budget amount such as `15000` is treated as INR. Explicit foreign-currency budgets are converted using the latest available Frankfurter/ECB reference rate and displayed with the original amount, rate date, and an indicative-rate disclaimer. If the currency or rate is unavailable, TripMate asks for an INR budget. If the date or duration is missing, TripMate asks rather than assuming.
3. Click **Create Plan**. The planner extracts trip details and requests confirmation before research; hotel research is conditional on accommodation status.
4. Review the extracted trip details and confirm them to start research. If they are wrong, update the request and submit it again.
5. Review the **Draft plan for approval**. Every priced item links to its source; missing items are listed explicitly.
6. Approve, or choose *No, revise it* and add feedback such as *"remove Amber Fort and choose the budget hotel"*. Revisions reuse the existing research.
7. The **Final travel plan** is generated and saved to chat history.
If origin, dates, or traveller count are missing, the planner asks for them instead of inventing them.

## Testing

```bash
# Run from the project root
python -m pytest -q
```

`TRIPMATE_NO_APP=1` prevents `graph.py` from opening the Postgres checkpointer at import time. Tests build an isolated in-memory graph and mock the LLM, Tavily, and weather calls, so no API quota is consumed.