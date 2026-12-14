# TripMate: AI-Assisted Travel Planner

TripMate is a full-stack travel-planning application. A traveler describes a
trip in natural language; the application extracts and confirms the required
details, researches travel information, builds an itinerary and cost estimate,
and lets the traveler review the draft before showing the final plan.

The project combines a React/Vite web application, a FastAPI service, a
LangGraph workflow, Groq-hosted language models, MCP-connected data providers,
and PostgreSQL persistence.

> **Important:** TripMate is a planning and research tool, not a booking
> service. Provider results and prices can change, and the application does
> not reserve flights, rooms, or attraction tickets.

## Project at a glance

- **Frontend:** React 18, TypeScript, Vite, React Router, Leaflet.
- **Backend:** FastAPI, Pydantic, JWT authentication, bcrypt password hashing.
- **Agent orchestration:** LangGraph and LangChain.
- **Language model:** Groq; default model is `openai/gpt-oss-20b`.
- **Research and external data:** Tavily, optional AviationStack, OpenWeather,
  and Geoapify or OpenStreetMap Nominatim for map geocoding.
- **Persistence:** PostgreSQL for users and chat history; LangGraph's
  `PostgresSaver` can persist workflow checkpoints.
- **Exports:** ReportLab-generated PDF plans.
- **Current verification:** The test suite has 57 tests; the latest run passed
  all 57.

## What TripMate does

1. Accepts a natural-language trip request.
2. Extracts origin, destination, dates or duration, traveler count, optional
   budget in INR or a supported foreign currency, and preferences.
3. Asks for missing required details rather than silently making them up.
4. Shows the interpreted trip details and waits for the traveler to confirm
   them before starting research.
5. Runs the selected planning workflow: transport fare and schedule research,
   hotel research, weather lookup, attraction research, itinerary scheduling,
   and budget calculation.
6. Presents a draft for approval or revision.
7. Shows a final plan, stores the conversation when PostgreSQL is configured,
   and provides a PDF export.

## What it does not promise

- It does not book, pay for, or reserve travel services.
- It does not guarantee that a quoted web price is still available.
- AviationStack schedule data is not a fare quote.
- The current fare-search implementation creates flight options; do not
  describe it as a complete train, bus, or car comparison service.
- Supported foreign-currency budgets and clearly labeled hotel quotes can be
  converted to INR using dated Frankfurter/ECB reference rates. The displayed
  rate is indicative; the planner asks for an INR budget when conversion is
  unavailable.
- Weather is limited to the configured rolling forecast window, capped at five
  days.
- Results can vary between runs because external search results, provider
  availability, and model responses can change.

## Architecture

```text
React/Vite browser
    |
    | /api requests, bearer JWT
    v
FastAPI backend
    |-- authentication and user profile
    |-- planner endpoints
    |-- map geocoding
    |-- PDF export
    |
    v
LangGraph stateful workflow
    supervisor
       -> trip_confirmation (human interrupt)
       -> flight_agent
       -> hotel_agent
       -> weather_agent
       -> itinerary_agent
       -> budget_agent
       -> human_approval (human interrupt)
       -> final_response
    |
    |-- Groq via LangChain
    |-- Tavily MCP: web research
    |-- AviationStack MCP: optional future flight schedules
    |-- local weather MCP server -> OpenWeather
    |-- Geoapify or Nominatim: map coordinates
    |
    v
PostgreSQL
    |-- users, conversations, messages
    |-- LangGraph checkpoint tables when PostgresSaver is active
```

### The nine LangGraph nodes

The graph has **nine registered nodes**, not ten:

1. `supervisor`
2. `trip_confirmation`
3. `flight_agent`
4. `hotel_agent`
5. `weather_agent`
6. `itinerary_agent`
7. `budget_agent`
8. `human_approval`
9. `final_response`

The five planning specialists are the flight, hotel, weather, itinerary, and
budget agents. The supervisor and the remaining nodes control the workflow or
handle human approval and final rendering.

### Workflow and conditional routing

```text
START
  -> supervisor
       -> clarification or non-travel request: END
       -> complete trip request: trip_confirmation
  -> traveler confirms trip details
       -> not confirmed: END; traveler must update and resubmit
       -> confirmed: flight_agent
  -> hotel_agent -> weather_agent -> itinerary_agent -> budget_agent
  -> human_approval
       -> approved: final_response -> END
       -> declined and revision limit not reached: restart at flight_agent
       -> revision limit reached: final_response -> END
```

The supervisor can mark specialist work as unnecessary. The corresponding
node then records that it was skipped, while the graph continues through the
remaining route.

The workflow state is defined by `TravelState` in `state.py`. Nodes return
partial state updates: for example, the flight agent fills transport fields,
the itinerary agent fills stops and daily schedules, and the budget agent
builds the typed `Plan` and budget breakdown.

## How each agent works

### 1. Supervisor: `supervisor_agent`

**Purpose:** Turn the raw request into a validated `TripSpec`, ask for missing
information, and decide which specialists are needed.

**How it works:**

- Uses direct text patterns for common route, date, duration, traveler, and
  budget details.
- May use Groq to extract details that are expressed less directly. The
  extraction prompt requests JSON and tells the model not to invent missing
  values.
- Validates the extracted fields through Pydantic models.
- Treats a start date and end date as inclusive: `days = (end - start) + 1`,
  and `nights = days - 1`.
- Requires origin, destination, traveler count, a start date, and either an
  end date or trip duration. A budget is optional.
- If extraction fails, retains directly recognized details and records a
  warning.
- May use Groq to classify the request and choose specialists. If
  classification fails or the LLM call budget is exhausted, it defaults to
  running all five specialists.
- Ends the run with a clarification response if required details are missing.
  It does not start research in that case.

**Useful presentation point:** The supervisor prepares the trip request; it
does not search for fares or decide the final cost.

### 2. Trip confirmation: `trip_confirmation_agent`

**Purpose:** Give the traveler a chance to correct the interpreted request
before external research begins.

It summarizes the route, dates, number of days and nights, travelers, budget,
travel style, and special preferences. LangGraph pauses at an `interrupt` until
the traveler confirms or declines. If declined, the application asks the
traveler to edit and resubmit the request; research has not started yet.

### 3. Transport research: `flight_agent`

**Purpose:** Find candidate flight fares and, when available, matching future
flight schedules.

**Tavily fare search:**

- Searches for a fare for the origin, destination, trip start date, and INR.
- Looks at up to the first three Tavily results.
- Parses the first recognizable `₹`, `Rs`, or `INR` amount from each result's
  content and stores the result URL when supplied.
- Treats the parsed amount as a per-traveler fare and multiplies it by the
  traveler count for `cost_inr`.
- If no usable amount is found, it reports that no verified transport fare
  was found rather than creating a fare from a schedule.

**AviationStack schedules:**

- Runs only when `AVIATION_STACK_API_KEY` is configured.
- Supports trip start dates from tomorrow through approximately 365 days
  ahead.
- Resolves airport IATA codes, checks route-matched departures, removes
  duplicates, and returns at most eight schedules.
- Schedule information is displayed separately from fares; AviationStack
  schedules do not supply ticket prices.

**Selection detail to know:** The cheapest candidate is marked
`recommended`. In the current implementation, `selected_transport` is assigned
from the first returned fare candidate, and the budget agent uses the first
option matching that label. Since web fare candidates share the label
`Flight (web)`, the selected budget fare may not be the same candidate marked
recommended if results arrive in a different order. This is a known
implementation limitation.

### 4. Accommodation research: `hotel_agent`

**Purpose:** Find candidate hotel rates for the destination and dates.

**How it works:**

- Sends a destination, date range, and INR-rate query to Tavily.
- Looks at up to the first five results and parses the first recognizable
  `₹`, `Rs`, or `INR` amount in each result's content.
- Treats the parsed amount as a nightly rate and calculates
  `total_inr = nightly_inr * trip_nights`.
- Copies the result URL into the hotel option if one is supplied.
- Assigns a tier from the nightly rate: below INR 3,000 is `budget`, above
  INR 8,000 is `luxury`, and the values in between are `mid`.
- Disambiguates duplicate extracted names and selects the option with the
  lowest total rate.
- If no usable rate is returned, it leaves the hotel selection empty and
  records a warning.

**Limitations:** Rate and hotel-name extraction use simple text patterns, not
a live hotel inventory API. The parsed amount is assumed to be a nightly rate.
The current selection logic chooses the lowest total; it does not yet optimize
the choice against the traveler's `cheapest`, `fastest`, or `comfort`
preference.

### 5. Weather: `weather_agent`

**Purpose:** Add destination forecasts that overlap the requested travel dates.

It calls the local weather MCP server, which calls OpenWeather in metric units.
The agent requests up to five forecast days, filters forecast entries to the
trip dates, and marks weather unavailable if none overlap. A trip outside the
rolling forecast window receives an explicit unavailable note; the agent does
not invent weather for distant dates.

The local MCP server also exposes a current-weather tool, but the planner
agent currently uses the forecast tool.

### 6. Itinerary and attraction research: `itinerary_agent`

**Purpose:** Select real named places and distribute them across days at the
requested pace.

**Candidate places and evidence:**

- Reads destination-specific place notes from `data/entry_fees.json`.
- Searches Tavily for named attractions and practical visitor information.
- When more candidates are needed and an LLM call is available, asks Groq for
  names found in the supplied search titles or content.
- Filters out generic categories, duplicate names, and names not found in
  the supplied source text.
- Retains relevant source URLs and evidence notes where present.

**Scheduling:**

- The prompt is interpreted as relaxed (two stops/day), packed (up to four
  stops/day), or normal (up to three stops/day); absent these keywords the
  normal limit is three.
- The total candidate target is capped at 20 stops.
- When the LLM scheduler succeeds, it groups places by area, assigns days and
  order, and proposes visit/travel durations and opening hours.
- The code validates returned place names, dates, daily stop limits, closure
  notes, duration bounds, and that reported opening hours appear in the
  supplied evidence.
- It schedules a day from 09:00 and adds a 30-minute gap between stops.
- If scheduling fails or there is no LLM-call budget, a provisional
  deterministic schedule is used. It defaults visits to 90 minutes and
  respects known closing days when possible.
- Stops that do not fit the duration or pace may be omitted with a warning.

**Attraction fee handling:** Explicitly free places are assigned INR 0.
Unpriced places are assigned an application-defined allowance of **INR 300
per traveler per attraction**, marked as an estimate. This is not a current
ticket quote from a provider. Additional on-site costs mentioned in notes
(such as transport or activities) can make the budget incomplete.

### 7. Budget calculation: `budget_agent`

**Purpose:** Combine selected transport, hotel, attraction fees, and daily
allowances into an auditable estimated total.

**Key point:** The budget agent does **not** divide the user's total budget
into percentage allocations or reserve fixed shares for each category. It
calculates the expected trip costs from the current plan and compares their
sum with the user's stated budget afterward.

Let:

- `N` = number of travelers
- `D` = number of trip days
- `H` = number of trip nights
- `T` = selected transport total for all travelers
- `Hotel` = selected nightly hotel rate multiplied by nights
- `Fees` = sum of each attraction's per-traveler fee multiplied by travelers
- `FoodDaily` and `LocalDaily` = per-traveler daily allowances for the
  selected hotel tier

The current calculation is:

```text
Food          = FoodDaily  * N * D
Local         = LocalDaily * N * D
Base cost     = T + Hotel + Fees + Food + Local
```

The planner includes a per-trip **Budget calculation** selector:

- **Current budget** (`legacy`) runs the existing calculation: the displayed
  total is the base cost, with no contingency.
- **Enhanced budget** (`modular`) runs the same deterministic expense
  collection and base-cost calculation, then adds a 10% contingency:

  ```text
  Contingency = 0.10 * Base cost
  Final budget = Base cost + Contingency
  ```

Both modes compare their estimated total with the stated budget. The enhanced
mode includes its contingency in that comparison. Both modes can suggest
researched cheaper transport or hotel options; hotel comparisons include the
food and local-transport allowance associated with the alternative hotel's
tier. Suggestions never change the selected flight, hotel, or itinerary.

The two modes share focused Python components inside `budget_agent`: expense
collection, base-cost calculation, feasibility checking, cheaper-option
comparison, contingency calculation, recommendation generation, and report
assembly. The graph still has one budget node. Python performs all arithmetic
and comparisons. When available, the LLM only writes a short explanation of
the already-calculated suggestions; generated text is rejected if it includes
currency symbols or numeric digits. If the explanation cannot be generated,
the deterministic recommendation text and an explicit warning are retained.

The daily allowances are fixed in `agents.py`:

| Hotel tier | Food per traveler/day | Local transport per traveler/day |
| --- | ---: | ---: |
| Budget | INR 800 | INR 400 |
| Mid | INR 1,500 | INR 800 |
| Luxury | INR 3,000 | INR 1,500 |

If no hotel is selected, the calculation uses the `mid` tier for these daily
allowances. These food and local-transport figures are estimates, not quotes
from Tavily or a local transport provider.

#### Worked example

This example mirrors a budget-agent test case; the numbers are illustrative,
not a live quote:

- Two travelers, three days, two nights, stated budget INR 35,000.
- Selected transport total: INR 10,000 (INR 5,000 per traveler).
- Mid-tier hotel: INR 3,000/night * 2 nights = INR 6,000.
- Attraction fees: one free stop plus one unpriced stop estimated at
  INR 300/person = INR 600 total.
- Food: INR 1,500/person/day * 2 people * 3 days = INR 9,000.
- Local transport: INR 800/person/day * 2 people * 3 days = INR 4,800.

```text
INR 10,000 + 6,000 + 600 + 9,000 + 4,800 = INR 30,400 estimated total
```

If no required components are missing, INR 30,400 is below the INR 35,000
stated budget, so this example produces `feasible = true`.

In enhanced mode, the same base cost of INR 30,400 gets a INR 3,040
contingency, making the final estimate INR 33,440. The budget difference is
INR 35,000 − INR 33,440 = INR 1,560 remaining.

#### Missing values and feasibility

- A missing selected transport fare contributes zero to the arithmetic
  subtotal, but adds `transport fare` to `missing`.
- A missing selected hotel rate contributes zero to the subtotal, but adds
  `hotel rate` to `missing`.
- An itinerary stop with no fee amount adds `entry fee at <stop>` to `missing`;
  it does not silently count as free.
- No itinerary stops adds `attraction fees (no itinerary stops)` to `missing`.
- Notes about possible extras can add an item such as `optional on-site
  extras at ...` to `missing`.
- If a budget was provided, calculate `budget difference = user budget −
  estimated total`. If this is negative, its absolute value is the minimum
  amount over budget. In enhanced mode, the estimated total includes the 10%
  contingency.
- Compare the known subtotal before deciding how missing prices affect status.
  If the known subtotal already exceeds the budget, the status is **Over
  Budget** even when other prices are missing. The reported overrun is a
  minimum; missing costs can increase it. The report lists the largest known
  cost contributors.
- If prices are missing but the known subtotal does not exceed the budget, the
  status is **Incomplete estimate**; positive budget difference is only
  remaining headroom on known costs, not a confirmed affordable balance.
- If nothing is missing and the total is within the stated budget, status is
  **Within Budget**. If no budget was provided, feasibility is unknown
  (`null`) because there is no limit to compare against.
- Price status distinguishes researched/source-listed transport and hotel
  prices, entry fees that are researched, estimated, mixed, or missing, and
  estimated food/local-transport allowances and contingency. Research-derived
  amounts are not live quotes. Missing prices and optional extras remain
  clearly listed.
- Weather, shopping, insurance, and unspecified optional extras are not
  included in the formula.
- The result is an estimate, not a guarantee of affordability or final spend.

The test that checks the worked example is in
`tests/test_itinerary_agent.py`.

### 8. Draft approval: `human_approval_agent`

**Purpose:** Pause at the draft so the traveler can approve or decline it.

The agent uses a LangGraph `interrupt`. Approval routes to final rendering.
Declining records the feedback and increments `revision_count`. The graph
restarts at `flight_agent` while the revision count is below
`MAX_REVISIONS` (default 3); once the limit is reached, it routes to the final
response.

**Known revision limitation:** The current code stores `revision_feedback`,
but the specialist agent prompts do not read that state field. Although the
workflow reruns after a decline, the new result is not yet guaranteed to
implement the requested change. Review revisions carefully.

### 9. Final response: `final_response_agent`

**Purpose:** Render the typed `Plan` into final Markdown sections for transport,
hotels, weather, itinerary, budget, assumptions, and warnings. It formats the
existing plan; it does not perform another round of price research.

## Budget answers for a project presentation

**Does TripMate allocate the total budget by percentages?**

No. It calculates category costs and compares the resulting estimate to the
user's stated budget. It does not split a total budget into percentages or
reduce other categories to force a plan under budget.

**Which values are researched and which are estimates?**

- Transport and hotel amounts are extracted from Tavily result text.
- Food and local transport use the fixed per-person/day estimates in the
  table above.
- Attraction fees use source/local notes when present; free entries are INR
  0; unpriced stops receive the disclosed INR 300/person allowance.
- Weather and provider availability are not budget components.

**Why can the result be incomplete?**

The plan can lack a selected fare or hotel rate, have no itinerary stops, or
mention possible extras without a known amount. The system reports these gaps
and sets `feasible` to `null` instead of claiming the trip fits the budget.

**Why run itinerary before budget?**

The budget needs the final list of itinerary stops to sum attraction fees and
identify unpriced or optional on-site costs.

## Request format and input interpretation

Include as many of these details as possible:

- Origin and destination.
- Start date and end date, or start date and number of days/nights.
- Number of travelers.
- Optional total budget in INR.
- Travel preference: `cheapest`, `fastest`, `comfort`, or `balanced`.
- Optional interests and pace, such as local food, museums, or relaxed.

Example:

```text
Plan a 5-day trip from Delhi to Jaipur for 2 people, starting 2027-01-15.
Our total budget is INR 40,000. We prefer a balanced pace, historic sites,
local food, and a mid-range stay. Show source links and mark any unverified
costs as estimates or unavailable. Do not book anything.
```

The API request itself is `{ "query": "..." }`. Dates and trip details are
parsed from that text and confirmed in the UI before research begins. The
budget is currently INR; there is no currency-conversion service.

## Core models

The principal Pydantic models are in `models.py`:

- `TripSpec`: original query, origin/destination, normalized keys, date range,
  day/night counts, travelers, optional INR budget, travel preference, and
  special preferences.
- `TransportOption`: mode, label, details, total and per-traveler cost,
  source URL, and recommendation flag.
- `FlightSchedule`: date, flight number, origin/destination IATA codes, times,
  airline, and aircraft when available.
- `HotelOption`: name, area, tier, nightly rate, total rate, source URL, and
  amenities.
- `WeatherSummary` and `WeatherDay`: availability note and any matching
  forecast days.
- `ItineraryDay` and `ItineraryStop`: dated day, place, fee, evidence,
  approximate schedule, and optional closure/opening information.
- `BudgetBreakdown`: five cost categories, selected mode, base and final
  totals, contingency, estimate notes, missing items, cheaper alternatives,
  recommendations, signed budget difference, minimum overrun, price-status
  notes, largest cost contributors, and feasibility/status.
- `Plan`: combines the trip specification, options, weather, itinerary,
  budget, assumptions, warnings, and provider-use flags.

## Frontend design

The frontend is a React single-page application built with Vite and TypeScript.
`web-frontend/src/App.tsx` defines the routes and lazy-loads each page inside
shared authentication and theme providers:

- `/landing`: public introduction, sample trip ideas, prompt composer, and
  navigation to sign-in/sign-up.
- `/login`: sign-in form.
- `/signup`: account creation form.
- `/planner`: authenticated planning workspace.

### Landing experience

`LandingPage.tsx` is designed to help a visitor start with a plain-language
idea rather than a complex form. It combines:

- A responsive navigation bar with login/signup or "My trips" actions.
- A hero section with a trip prompt composer, rotating example prompts, and
  suggested trips.
- A guided walkthrough and destination inspiration further down the page.
- `HeroGlobe`, `CyclingPrompt`, and scroll-reveal components for motion and
  visual storytelling.

Submitting a prompt sends an authenticated user to `/planner?q=...`; an
unauthenticated user is routed through login/signup with the query preserved.
The walkthrough's example plan is illustrative and is not saved or booked.

### Authentication experience

`LoginPage.tsx` and `SignupPage.tsx` use a shared split-screen layout, form
styles, travel image panel, and theme toggle. The forms show loading and
validation/error states. Signup validates required fields, email format, and
the six-character minimum password before calling the API. A successful
signup/login stores the returned JWT and user profile in `AuthContext`.

`AuthContext.tsx` is the frontend auth state owner. On app startup it checks
for a saved token and calls `/api/auth/me`; an invalid token is cleared.
Components use the context for the current user, loading status, sign-in,
sign-up, profile updates, and logout.

### Planner workspace

`PlannerPage.tsx` is organized around a progressive workflow:

1. The traveler enters one free-text request. The page shows which details
   make the request useful and that missing dates/duration are requested
   rather than guessed.
2. The API returns either clarification, trip confirmation, or a draft. The
   page renders the stage text as Markdown.
3. If confirmation or approval is required, the page displays the appropriate
   choice and submits it to the approval endpoint.
4. While research is running, the page displays a progress state; failures are
   surfaced as UI errors.
5. Once a plan exists, the traveler can view the map, download the PDF, open a
   saved conversation, start a new thread, or delete a selected conversation.

Before creating a plan, the traveler can select either the unchanged current
budget calculation or the enhanced modular calculation. The selection is sent
as `budget_mode` to the planner API and stored in graph state, so it remains
the same when the conversation resumes after confirmation or approval.

The planner page redirects unauthenticated visitors to login. Once signed in,
it loads the user's recent conversations. Conversation history is displayed
separately from the current plan; the backend currently caps the displayed
message retrieval at 200 messages per conversation.

### Shared frontend services and visual design

- `web-frontend/src/lib/api.ts` owns the Axios client, API wrappers, token
  retrieval, bearer-token request interceptor, and user-facing API error
  parsing. A 401 response clears the stored token.
- `AuthContext` holds user/authentication state so pages do not each implement
  their own login lifecycle.
- `ThemeContext` provides light/dark theme state and persists the selection
  under `tripmate_theme` in local storage.
- Page-specific CSS keeps landing, authentication, and planner layouts
  separate; shared CSS variables support theme changes. Responsive breakpoints
  adapt the pages for smaller screens, and some animated landing content
  respects reduced-motion preferences.
- `ItineraryMap.tsx` is a focused map component built with React Leaflet. It
  renders numbered pins, popups, a list of located places, attribution, and
  separate messages for missing or failed location lookups.

The frontend stores the JWT under `tripmate_token` in browser local storage
and attaches it as a bearer token to API calls. The Vite development server
proxies `/api` requests to `http://localhost:8000`.

## Backend design

The backend separates HTTP routing, authentication, graph orchestration,
persistence, and external-service access:

- `backend/main.py` creates the FastAPI application, installs CORS middleware,
  includes the auth and planner routers, and opens/closes the user database
  pool through the application lifespan.
- `backend/auth_routes.py` handles signup, login, current-user lookup, and
  profile updates. Pydantic request/response models constrain these payloads.
- `backend/security.py` hashes passwords with bcrypt and creates/validates
  signed JWTs.
- `backend/db.py` owns the PostgreSQL connection pool and creates the `users`
  table.
- `backend/planner_routes.py` validates planner requests, authenticates the
  caller, invokes/resumes the graph, translates graph state into API stages,
  stores chat history, calls geocoding providers, and serves PDF responses.
- `chat_store.py` creates and queries `conversations` and `messages`.
- `graph.py` compiles the LangGraph workflow and selects a PostgreSQL or
  in-memory checkpointer.
- `mcp_client.py` isolates the Tavily, AviationStack, and weather MCP clients
  from the graph agents.

### Request lifecycle

1. The frontend sends an API request through the Vite `/api` proxy and includes
   `Authorization: Bearer <token>` for protected routes.
2. FastAPI validates the request body and, for protected routes, decodes the
   JWT and loads the corresponding user.
3. `POST /api/planner/plan` creates a thread ID, passes the query and initial
   state to the graph, then maps a graph interrupt or result into a response
   stage (`clarification`, `confirmation`, `draft`, or `final`).
4. The route stores the conversation and user/assistant messages in
   PostgreSQL. The graph checkpoint stores resumable workflow state when
   `PostgresSaver` is active.
5. When the traveler confirms or approves, the frontend posts to the
   conversation approval route. The backend resumes the same graph thread
   with LangGraph's `Command(resume=...)`.
6. Conversation retrieval reads both the saved messages and current graph
   checkpoint state. The map and PDF routes use the plan from that thread.

Authentication endpoints are public where needed for signup/login. Planner,
map, approval, conversation, and PDF endpoints require the authenticated
owner. Conversation ownership is checked before reading, resuming, exporting,
or deleting its graph thread.

### API design choices

- Request bodies are explicit Pydantic models, such as `PlanRequest`,
  `ApprovalRequest`, and `GeocodeRequest`.
- The plan endpoint takes a natural-language `query` and a `budget_mode`
  (`legacy` or `modular`, defaulting to `legacy`); the graph owns interpretation
  and stage transitions rather than duplicating agent logic in the HTTP layer.
  Its response includes `budgetMode`, and the selected mode is retained in the
  thread state when the graph resumes.
- Approval is a resume operation against the existing thread, not a second
  independent plan request.
- Map lookups return separate `locations`, `notFound`, and `lookupErrors`
  collections so partial geocoding failures are visible.
- PDF export validates the saved graph plan with the `Plan` model before
  generating a PDF.
- The database `messages` table has a foreign key to `conversations`; the
  authenticated `user_id` is applied in application queries to scope
  conversations to their owner.

## API reference

Start the backend and open `http://localhost:8000/docs` for the live Swagger
UI and request/response schemas.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Health check |
| `POST` | `/api/auth/signup` | Create an account and return a token |
| `POST` | `/api/auth/login` | Authenticate and return a token |
| `GET` | `/api/auth/me` | Return the authenticated user's profile |
| `PATCH` | `/api/auth/me` | Update profile fields |
| `GET` | `/api/planner/conversations` | List the signed-in user's conversations |
| `DELETE` | `/api/planner/conversations/{conversation_id}` | Delete a conversation, messages, and graph thread |
| `POST` | `/api/planner/plan` | Create a planner conversation from a query |
| `GET` | `/api/planner/conversations/{conversation_id}` | Fetch conversation, messages, and current stage |
| `POST` | `/api/planner/conversations/{conversation_id}/approval` | Confirm trip details or approve/decline a draft |
| `POST` | `/api/planner/map-locations` | Geocode up to 12 itinerary places |
| `GET` | `/api/planner/conversations/{conversation_id}/pdf` | Download the plan as a PDF |

Planner endpoints require `Authorization: Bearer <token>`. Conversation
lookups are scoped to the authenticated user. Typical planner stages are
`clarification`, `confirmation`, `draft`, and `final`.

The current backend does not implement the generic `/api/trips` or `/api/chats`
paths also present in some frontend API helper definitions. The active planner
page uses `/api/planner/...`.

## Persistence and authentication

### PostgreSQL application tables

`backend/db.py` creates the `users` table:

- `id` primary key
- `name`
- `email` unique
- `password_hash`
- optional `picture`
- `created_at`, `updated_at`

`chat_store.py` creates:

- `conversations`: `id`, `user_id`, `title`, `created_at`, `updated_at`.
- `messages`: `id`, `conversation_id`, `role`, `content`, JSONB `metadata`,
  and `created_at`.

`messages.conversation_id` is a foreign key to `conversations.id` with
`ON DELETE CASCADE`. The `conversations.user_id` association is used by the
application but is not declared as a database foreign key.

LangGraph's `PostgresSaver` manages its own checkpoint tables when configured.
The planner uses the conversation ID as the graph `thread_id`; this is a
logical association, not a declared SQL foreign key. There is no separate
normalized `trips` table in the current backend.

### Authentication behavior

- Passwords are hashed with bcrypt; plaintext passwords are not stored.
- Email addresses are trimmed and lowercased during signup/profile updates.
- JWTs use HS256 and expire after seven days by default.
- The development fallback `JWT_SECRET` is insecure. Set a strong secret in
  `.env` before exposing the service outside local development.
- Signup requires name, email, and a password of at least six characters.

The API requires PostgreSQL on startup for the user/auth service. The graph
can use `MemorySaver` when PostgreSQL is not configured or its checkpoint
setup fails, but in-memory checkpoints do not survive a process restart.

## External services and integrations

| Service | Used for | Behavior and limitations |
| --- | --- | --- |
| Groq | Request interpretation, agent classification, attraction selection, itinerary scheduling | Default model `openai/gpt-oss-20b`; temperature 0. `get_fallback_llm` exists, but the active agent flow does not automatically invoke it. |
| Tavily MCP | Web research for fares, hotels, and attractions | Result text is parsed for names and INR amounts. Search output and prices can change. |
| AviationStack MCP | Optional future-flight schedules and airport-code lookup | Requires a key and `uvx`; schedules are not fares. |
| OpenWeather MCP | Destination forecasts | Forecast window is capped at five days. |
| Geoapify | Primary geocoding provider | Used when `GEOAPIFY_API_KEY` is set. |
| OpenStreetMap Nominatim | Geocoding fallback | Used without a Geoapify key; requests are serialized with a two-second minimum interval. |

Map coordinates are cached in-process with an LRU cache of up to 512 lookups.
That cache is not a durable database and resets when the API process restarts.

## Configuration

Create a root-level `.env` file. Do not commit it or paste secrets into
screenshots, tickets, or source code.

| Variable | Required? | Purpose/default |
| --- | --- | --- |
| `GROQ_API_KEY` | Required for LLM-backed planning | Groq credentials |
| `GROQ_MODEL` | Optional | Defaults to `openai/gpt-oss-20b` |
| `TAVILY_API_KEY` | Required for web research | Tavily MCP search |
| `OPENWEATHER_API_KEY` | Required for weather data | OpenWeather MCP server |
| `DATABASE_URL` | Required for the full FastAPI auth/chat app | PostgreSQL connection string |
| `JWT_SECRET` | Strongly recommended | Token-signing secret; code fallback is development-only and unsafe |
| `JWT_EXPIRE_DAYS` | Optional | Defaults to `7` |
| `FRONTEND_ORIGINS` | Optional | Defaults to localhost ports `5173` on `localhost` and `127.0.0.1` |
| `GEOAPIFY_API_KEY` | Optional/recommended | Primary map geocoding; Nominatim fallback is used if absent |
| `AVIATION_STACK_API_KEY` | Optional | Enables future flight schedules |
| `GROQ_FALLBACK_MODEL` | Optional | Default `llama-3.1-8b-instant`; helper is defined but not automatically used by current agents |
| `LLM_MAX_CALLS_PER_PLAN` | Optional | Active per-plan LLM-call budget; default `10` |
| `TAVILY_MAX_CALLS_PER_PLAN` | Optional | Active per-plan Tavily research-call budget; default `6` |
| `FORECAST_WINDOW_DAYS` | Optional | Requested forecast window; runtime caps it at five days |
| `MAX_REVISIONS` | Optional | Approval-loop limit; default `3` |

`config.py` also declares settings for per-minute/daily LLM calls, cache TTLs,
room capacity, and minimum flight distance. Those values are not currently
enforced by the active agent flow; do not assume setting them changes behavior
until the relevant code uses them.

## Local setup

### 1. Install Python dependencies

Use Python 3.11 or newer; the deployment Blueprint specifies Python 3.13.5.
From the project root:

**PowerShell**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

**Git Bash**

```bash
python -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements.txt
```

### 2. Configure `.env`

Add the required provider keys and PostgreSQL URL described in the
Configuration table. Keep real credentials private.

### 3. Start the FastAPI backend

From the project root, in one terminal:

```bash
python -m uvicorn backend.main:app --reload --port 8000
```

The API health check is `http://localhost:8000/api/health`; Swagger is
`http://localhost:8000/docs`. Backend startup initializes the PostgreSQL
connection pool and creates the `users` table if needed.

### 4. Start the React frontend

In another terminal:

```bash
cd web-frontend
npm install
npm run dev
```

Open `http://localhost:5173/landing`. Create an account or sign in, then use
`http://localhost:5173/planner`. The planner requires authentication.

### 5. Build production frontend assets

From `web-frontend`:

```bash
npm run build
```

The script runs the TypeScript project build followed by `vite build`; output
is written to `web-frontend/dist/`.

## Tests and verification

Run tests from the project root. `TRIPMATE_NO_APP=1` prevents graph import from
opening a PostgreSQL checkpoint connection. Tests use an in-memory graph and
mock external providers; they do not need to spend live provider quotas.

**PowerShell**

```powershell
$env:TRIPMATE_NO_APP = '1'
$env:PYTHONIOENCODING = 'utf-8'
python -m pytest tests -q
```

**Git Bash**

```bash
export TRIPMATE_NO_APP=1
export PYTHONIOENCODING=utf-8
python -m pytest tests -q
```

### Latest test run

The test suite was run on **2026-12-14** from the project root with
`python -m pytest -q`.

```text
.........................................................                [100%]
57 passed in 17.79s
```

The run completed successfully with **57 tests passed and 0 failures**.

The suite covers:

- Natural-language trip request parsing and missing-detail clarification.
- Trip-confirmation interrupts and LangGraph workflow routing.
- Flight schedule/fare behavior and fallback handling.
- Hotel, weather, itinerary, scheduling, and budget behavior.
- Source checks, duplicate-place removal, and fare/budget arithmetic.
- Accommodation booking detection, foreign-currency conversion, budget modes,
  and incomplete-budget reporting.
- PDF export generation.
- FastAPI planner endpoints, authentication scoping, chat persistence, map
  geocoding, and conversation deletion.

The test files are under `tests/`:

| Test file | Main coverage |
| --- | --- |
| `tests/test_supervisor_parsing.py` | Supervisor extraction and workflow parsing |
| `tests/test_flight_agent.py` | Transport fare and AviationStack schedule behavior |
| `tests/test_itinerary_agent.py` | Itinerary, hotel, weather, and budget logic |
| `tests/test_pdf_export.py` | PDF export behavior |
| `tests/test_planner_api.py` | FastAPI planner and chat routes |

No live Groq, Tavily, OpenWeather, AviationStack, Geoapify, or PostgreSQL
service is required for this recorded test run. Provider-dependent calls are
mocked or isolated behind the test fixtures and in-memory graph setup.

## Important limitations and consistency notes

1. **External results are not reproducible snapshots.** A repeat request can
   receive different search results, rates, schedules, model output, or
   provider errors. A temperature of zero does not make external data
   deterministic.
2. **Budget arithmetic is deterministic for the same state.** The daily
   allowance table, selected options, trip duration, and traveler count
   determine the arithmetic. The research inputs and the choice of selected
   option can still vary.
3. **The stated preference is not a complete optimizer.** The preference is
   saved in `TripSpec` and shown at confirmation, but the current hotel and
   flight selection logic does not optimize all options against it.
4. **Flight fare matching is heuristic.** Amounts are extracted with currency
   text patterns and treated as per-person rates. The code does not perform
   currency conversion or guarantee whether a source amount is one-way or
   round-trip.
5. **Hotel parsing is heuristic.** A matching amount is treated as a nightly
   rate; current availability and room occupancy are not checked.
6. **Some budget components are estimates.** Food and local transport use
   fixed daily allowances; unpriced attraction stops use the INR 300/person
   estimate. These must be distinguished from researched prices.
7. **Approval revisions need further work.** Feedback is recorded, but is not
   currently incorporated into specialist prompts.
8. **Checkpoint persistence depends on configuration.** In-memory graph state
   is lost when the process stops. The full API still needs PostgreSQL for
   accounts and chat persistence.
9. **External service limits apply.** AviationStack may not support all
   airport searches/plans; OpenWeather does not forecast arbitrary future
   dates; geocoding can be rate-limited or fail.

## Future scope

These are possible extensions, not features currently delivered:

1. **Make revisions actionable:** Pass approval feedback into a dedicated
   revision node or into the relevant specialist prompts, then test that
   requested changes appear in the revised plan.
2. **Improve option selection:** Use the traveler preference when ranking
   transport and hotels, and ensure the fare used by the budget is exactly the
   fare selected or marked recommended.
3. **Give travelers budget controls:** Allow edits to daily food/local
   transport assumptions, show researched versus estimated values separately,
   and optionally support configurable category caps. Keep the current
   fail-closed behavior when required rates are missing.
4. **Strengthen price evidence:** Parse amounts, currency, per-person versus
   total pricing, one-way versus return fares, source URLs, and retrieval time
   into structured fields before including a price in a plan.
5. **Improve data freshness and resilience:** Add provider-aware caching with
   expiry, retries/backoff, rate-limit handling, and clear timestamps so the
   UI can show when results were collected.
6. **Expand trip management:** Add shareable itineraries, calendar export, and
   optional booking links while making clear that a link is not a reservation.
7. **Prepare for production:** Add end-to-end tests and CI, database
   migrations/backups, operational monitoring, rate limits, and documented
   privacy/data-retention controls.

## Common project questions

### What does “source-grounded” mean here?

Research-derived names and amounts are taken from external result content and
the associated result URL is retained when supplied. If a fare or hotel rate
cannot be parsed, that option is omitted and the missing cost is reported.
The fixed daily allowances and the INR 300 unpriced-attraction allowance are
application estimates, not provider quotes.

### Why use LangGraph?

The planner is a multi-step, stateful process with conditional routes and
human pauses. LangGraph lets each node update shared `TravelState`, supports
the confirmation/approval interrupts, and can checkpoint a thread for
resumption.

### What makes the budget result “feasible”?

If required cost information is missing, `feasible` is `null`. Otherwise, when
a user budget is present, the estimated total is compared with that amount.
It is a planning estimate, not a booking guarantee. See the no-budget edge
case in the budget section.

### Why are daily costs estimates rather than researched prices?

The application currently uses fixed per-person/per-day amounts chosen by
hotel tier. This makes the arithmetic predictable, but it does not personalize
food or local transport estimates from live user data.

### Does the application always use Geoapify?

No. Geoapify is used when `GEOAPIFY_API_KEY` is configured. Otherwise, the API
uses Nominatim with a minimum two-second request interval.

### Is trip information stored as one `trips` database table?

No. The application stores `users`, `conversations`, and `messages`; LangGraph
stores workflow checkpoints separately when configured. The conversation ID
is also used as the graph thread ID.

## Key files

| File/folder | Responsibility |
| --- | --- |
| `graph.py` | Registers nodes, edges, interrupts, and checkpointer |
| `agents.py` | Request parsing, all graph node logic, itinerary and budget calculations |
| `state.py` | Shared LangGraph `TravelState` |
| `models.py` | Pydantic models for trip plans and typed data |
| `mcp_client.py` | MCP clients for Tavily, AviationStack, and weather |
| `weather_mcp_server.py` | Local OpenWeather MCP tools |
| `config.py` | Environment configuration and Groq model factories |
| `data/entry_fees.json` | Bundled attraction names and practical notes |
| `backend/main.py` | FastAPI application and lifespan |
| `backend/auth_routes.py` | Signup, login, and profile routes |
| `backend/planner_routes.py` | Planner, approval, geocoding, and PDF API routes |
| `backend/db.py` | PostgreSQL user table and connection pool |
| `backend/security.py` | Bcrypt password and JWT helpers |
| `chat_store.py` | PostgreSQL conversations and messages |
| `pdf.py` | PDF generation |
| `web-frontend/src/App.tsx` | Frontend routes and providers |
| `web-frontend/src/pages/` | Landing, login, signup, and planner screens |
| `web-frontend/src/lib/api.ts` | Axios client and active planner API methods |
| `tests/` | Unit and API tests |
| `render.yaml` | Render deployment Blueprint |

## Deployment

`render.yaml` describes an API web service and a static React site. It expects
an existing PostgreSQL database and provider credentials. The API health check
is `/api/health`; the frontend build uses `npm ci && npm run build` and serves
`web-frontend/dist`.

Before deploying:

1. Set `DATABASE_URL` and a strong `JWT_SECRET`.
2. Configure required provider keys using the deployment platform's secret
   manager, not source control.
3. Set allowed frontend origins correctly.
4. Review provider quotas, database retention/backups, and platform
   availability.
5. Confirm that the deployed version's tests and frontend build pass.

## Glossary

- **Agent/node:** A function in the LangGraph workflow that updates shared
  state or pauses for a user response.
- **MCP:** Model Context Protocol; the project uses MCP clients to invoke
  external search, schedule, and weather tools.
- **Checkpoint:** A saved LangGraph thread state that allows a paused workflow
  to resume.
- **Source-grounded:** A claim is based on supplied research evidence; it does
  not mean every item is guaranteed live or independently verified.
- **Partial total:** A cost subtotal with one or more required prices missing.
- **Estimate:** A disclosed application allowance or approximation, not a
  provider's quoted price.
