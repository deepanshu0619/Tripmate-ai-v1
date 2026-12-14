# Question 5: Conditional Skip of `hotel_agent`

## What changed

TripMate now carries accommodation intent through request parsing, the
LangGraph state, planning and API responses. When the request clearly says
accommodation is booked, the graph bypasses `hotel_agent` after
`flight_agent`. A clear request for no accommodation uses the same skip route.
Missing or unclear booking intent does not skip hotel research; partial or
contradictory booking statements stop for clarification. The system reports
what the traveler said and does not present it as an independently verified
booking.

## Data flow

```text
Browser request
  -> POST /api/planner/plan (current UI)
     or POST /api/travel (legacy-compatible API)
  -> PlanRequest / TravelRequest validation
  -> LangGraph START -> supervisor
       -> deterministic extraction from the original user query
       -> optional ChatGroq extraction/classification
       -> validate details and determine accommodation status
       -> clarification END, or trip_confirmation interrupt
  -> traveler confirms
  -> flight_agent
       -> Tavily fare search; optional AviationStack flight schedules
  -> route_after_flight
       -> booked / not_needed: weather_agent (bypass hotel_agent)
       -> other status: hotel_agent -> weather_agent
  -> itinerary_agent -> budget_agent -> human approval -> final response
  -> API response and frontend status notices
```

The booking status is parsed deterministically from the original request
before the optional LLM classification. `supervisor_agent` then sets
`needs_hotel` from that status, overriding the classifier's answer. The graph
route also checks the status itself, rather than relying only on the LLM's
`needs_hotel` decision. Therefore an LLM classification failure does not turn
an explicit booking into hotel research, and an LLM guess alone cannot mark
accommodation as booked.

### Flight search is not skipped

There is no function literally named `search_flights` in this codebase.
`flight_agent` is the flight-research node: it uses
`mcp_client.tavily_search` to look for fare results and
`_aviationstack_flight_schedules` for optional flight schedules. The
accommodation route runs after this node, so skipping hotel research does not
skip transport, weather, itinerary, or budget processing.

## State, schemas, routes, and tools

- [`state.py`](./state.py): `TravelState` carries
  `accommodation_booking_status`, `accommodation_price_status`,
  `accommodation_price_inr`, and `accommodation_price_text`. These are ordinary
  state fields; no new custom reducer was added. The existing
  `MessagesState` message reducer remains unchanged.
- [`models.py`](./models.py): `ParsedRequest` and `TripSpec` validate booking
  status against `booked`, `not_booked`, `not_needed`, `unspecified`,
  `partial`, and `ambiguous`. Price status distinguishes `unknown` from
  `user_reported_unverified`. `Plan` carries the booking and price statuses;
  `BudgetBreakdown` records missing amounts and whether the budget is
  `incomplete`.
- [`agents.py`](./agents.py): `_parse_accommodation_booking_status` reads the
  request; `_parse_accommodation_price` only captures a user-reported amount
  and does not verify it or convert foreign accommodation prices.
  `supervisor_agent` asks follow-up questions for partial or ambiguous claims,
  prompts the LLM not to infer booking status, and enforces the deterministic
  status. It pre-populates `hotel_results` with an explicit, unverified
  explanation for booked accommodation. `_trip_confirmation_text` tells the
  traveler whether accommodation is booked, not needed, or unstated before
  research begins. `trip_confirmation_agent` still waits for confirmation.
  `hotel_agent` also has a defensive early return for `booked` and
  `not_needed`, with no Tavily call.
- [`graph.py`](./graph.py): the existing conditional edge from
  `flight_agent` remains wired to `route_after_flight`. The changed route
  sends `booked` and `not_needed` directly to the next required node; other
  statuses continue to `hotel_agent`. No parallel branch or custom reducer was
  added.
- [`config.py`](./config.py) and [`mcp_client.py`](./mcp_client.py): no new
  configuration variables or provider tools are required. The existing
  `ChatGroq` factory, LLM call limits, Tavily tool, and optional AviationStack
  schedule tool are reused. Hotel skipping does not make an external hotel
  search call.

## Behavior by input

| Request status | Result |
| --- | --- |
| Clearly says accommodation is booked | Status is `booked`; hotel research is skipped; booking and price are labeled as traveler-reported and unverified. |
| Clearly says accommodation is not needed | Status is `not_needed`; hotel research is skipped and no lodging cost is added. |
| Says accommodation is not booked, or says nothing about it | Status is `not_booked` or `unspecified`; normal hotel research remains enabled. Missing information is not treated as a booking. |
| Says only some nights are booked | Status is `partial`; the supervisor asks which nights are covered and ends before research. |
| Contains conflicting or uncertain booking statements | Status is `ambiguous`; the supervisor asks for clarification and ends before research. |
| Contains a vague phrase the parser cannot recognize | Status remains `unspecified`; hotel research proceeds rather than assuming a booking. |
| Has an invalid API body or unsupported typed value | Pydantic/FastAPI rejects the request with a validation response (HTTP 422); it is not coerced into a booked status. |

Accommodation prices are handled separately from booking status. If the
traveler gives no price, the booked stay's hotel cost is `null`, excluded from
the subtotal, and listed as missing; the budget is incomplete rather than
showing a fabricated zero. An explicitly reported INR amount may be included
in a partial subtotal but remains unverified and keeps the budget incomplete.
A reported foreign-currency accommodation amount is not converted or included
as a verified INR hotel cost.

## LangGraph trace

For a complete, explicitly booked trip after the traveler confirms the trip
details, the expected state/event path is:

```text
supervisor
  state: accommodation_booking_status="booked"
         supervisor_decision.needs_hotel=false
         hotel_results=<reported-booking / unverified explanation>
         hotel_options=[]; selected_hotel=null
  -> trip_confirmation interrupt
  -> flight_agent
       may call Tavily fare search and AviationStack schedules
  -> route_after_flight returns "weather_agent"
       hotel_agent is not invoked; no hotel Tavily query is made
  -> weather_agent -> itinerary_agent -> budget_agent
       missing booked-stay price => hotel_inr=null, budget_status="incomplete"
  -> human_approval interrupt -> final_response (after approval)
```

The graph still executes the same transport and downstream planning nodes.
The early hotel explanation is state data; it is not evidence that a
reservation was checked with a hotel provider.

## API and example payloads

The legacy-compatible endpoint accepts the existing request shape, with
`budget_mode` optional and defaulting to `legacy`:

```http
POST /api/travel
Authorization: Bearer <access-token>
Content-Type: application/json
```

```json
{
  "query": "3-day trip from Delhi to Tokyo for 2 people starting 2026-12-24; accommodation is already booked",
  "budget_mode": "legacy"
}
```

The response retains all existing compatibility fields:
`thread_id`, `answer`, `flight_results`, `hotel_results`, `itinerary`, and
`llm_calls`. `thread_id` remains the same identifier as `conversationId`.
Accommodation status is also returned separately:

```json
{
  "conversationId": "<conversation id>",
  "thread_id": "<same conversation id>",
  "stage": "confirmation",
  "awaitingApproval": true,
  "answer": "<trip confirmation text>",
  "flight_results": "",
  "hotel_results": "Accommodation is reported by the traveler as already booked.\nHotel research was skipped; TripMate has not independently verified the booking.\nNo accommodation price was provided.",
  "itinerary": "",
  "llm_calls": "<integer from this request>",
  "accommodation": {
    "bookingStatus": "booked",
    "priceStatus": "unknown",
    "priceInr": null,
    "reportedPrice": null
  },
  "budgetStatus": null
}
```

Values in angle brackets are response-dependent examples, not literal values.
The first response may be a trip-confirmation interrupt, before flight or
itinerary research starts. After confirmation and approval, the same
conversation continues through the normal planner endpoints.

The current React page uses `plannerApi.createPlan` and
`POST /api/planner/plan`; [`travelApi`](./web-frontend/src/lib/api.ts) defines
the typed legacy response but is not the page's active create-plan call.
`PlannerResult` uses camelCase status fields (`accommodation`, `budgetStatus`),
while the compatibility endpoint also emits the legacy snake_case fields.

## Frontend behavior

[`PlannerPage.tsx`](./web-frontend/src/pages/PlannerPage.tsx) renders separate
status notices:

- **Booked:** says hotel research was skipped and the booking was not
  independently verified.
- **Price missing:** says the cost is unknown, excluded from the total, and
  leaves the budget incomplete.
- **User-reported price:** labels the amount unverified; it only says the
  amount is included in the partial budget when the API returned an INR value.
- **Not needed:** says no accommodation cost is included.
- **Partial or ambiguous:** asks for clarification and states research has not
  started.
- **Other incomplete costs:** labels the budget subtotal as incomplete rather
  than a confirmed total.

The UI shows the API response text and a non-blocking status notice; it does
not invent a hotel name, booking confirmation, price, or successful research
result. On API or network errors, the existing request handler displays an
error message and clears its busy state. A backend graph-unavailable response
is HTTP 503; malformed request data is rejected with HTTP 422.

## Concurrency

`backend/planner_routes.py` wraps graph reads, invokes, and deletion for the
same conversation in `_serialized_thread`. A guarded, reference-counted
per-thread lock prevents two operations in this backend process from changing
or resuming the same LangGraph thread simultaneously; it is removed when no
operations are waiting or running. The API concurrency test verifies that two
simultaneous approvals produce one graph invocation and responses `200` and
`409`, rather than two concurrent resumes.

This lock is process-local. Deployments with multiple API worker processes
need a shared/distributed lock if they require the same cross-worker
serialization guarantee.

## Tests and verification

The focused tests are deterministic: they mock Tavily, AviationStack,
exchange-rate lookups, and LLM extraction/classification. The API tests use a
fake graph and mocked chat persistence; they do not require live PostgreSQL.
The graph integration test compiles with `MemorySaver`, confirms the trip,
and verifies that `hotel_agent` and the hotel Tavily query are never called
for booked accommodation.

Coverage includes:

- Explicit booked, not booked, unspecified, not needed, partial, ambiguous,
  conflicting, and uncertain wording.
- Confirmed booked accommodation bypassing `hotel_agent` while other graph
  nodes continue.
- Missing and user-reported price behavior, including the incomplete-budget
  boundary.
- Legacy response aliases and request validation.
- Concurrent approvals on the same thread.
- The exact request **"Plan a 3-day trip to Tokyo with a budget of $1200"**:
  the test mocks the exchange rate, verifies USD-to-INR conversion and Tokyo
  and duration extraction, and confirms that missing origin, traveler count,
  and start date are requested instead of guessed. A second deterministic test
  adds those trip details and verifies the request can proceed.

Run the suite from the repository root:

```powershell
python -m pytest -q
```

Verified result for this working tree: **57 passed**.

## Key trade-off

Accommodation intent is decided from deterministic text patterns in the
original query. The LLM receives the parsed status as context, but its
`needs_hotel` answer is overridden by the deterministic status. This prevents
a model response from silently skipping hotel research or marking a booking
that the request did not establish. Unusual wording may remain `unspecified`
and get normal hotel research, or be classified as `ambiguous` and require
clarification. The conservative fallback is intentional: an uncertain phrase
must not be presented as a verified booking.

## Files and functions touched

- `agents.py`: `_parse_accommodation_booking_status`,
  `_parse_accommodation_price`, `supervisor_agent`, `hotel_agent`,
  `_accommodation_booking_status`, `route_after_flight`, and budget handling.
- `state.py`: accommodation fields in `TravelState`.
- `models.py`: accommodation fields and status literals in
  `ParsedRequest`, `TripSpec`, and `Plan`; budget status in
  `BudgetBreakdown`.
- `backend/planner_routes.py`: response serialization, legacy API fields,
  and per-conversation serialization.
- `backend/main.py`: registers the compatibility router.
- `web-frontend/src/lib/api.ts`: typed accommodation and legacy response
  shapes.
- `web-frontend/src/pages/PlannerPage.tsx` and `PlannerPage.css`: request
  status and budget messaging.
- `pdf.py`: labels incomplete budget totals and renders known missing-cost
  notes, instead of implying a missing booked-stay price is a verified total.
- `tests/test_accommodation_routing.py` and `tests/test_planner_api.py`:
  deterministic parsing, graph, API, validation, and concurrency coverage.
- `graph.py`, `mcp_client.py`, and `config.py`: their existing conditional
  edge, provider tools, and `ChatGroq` factory are reused; no edits or new
  configuration variables were needed in these files.
