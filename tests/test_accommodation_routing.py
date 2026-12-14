import json
from datetime import date, timedelta

import agents
import config
import graph
from langgraph.types import Command
from models import TripSpec


def _trip_spec(**updates) -> TripSpec:
    start = date.today() + timedelta(days=10)
    values = {
        "query": "3-day trip from Delhi to Tokyo",
        "origin": "Delhi",
        "destination": "Tokyo",
        "origin_key": "delhi",
        "destination_key": "tokyo",
        "start_date": start,
        "end_date": start + timedelta(days=2),
        "days": 3,
        "nights": 2,
        "travellers": 1,
    }
    values.update(updates)
    return TripSpec(**values)


def test_booking_detection_only_skips_for_explicit_full_booking():
    assert agents._parse_accommodation_booking_status(
        "Accommodation is already booked for the entire trip."
    ) == "booked"
    assert agents._parse_accommodation_booking_status(
        "I have not booked a hotel yet."
    ) == "not_booked"
    assert agents._parse_accommodation_booking_status(
        "Plan a 3-day trip to Tokyo."
    ) == "unspecified"
    assert agents._parse_accommodation_booking_status(
        "Hotel booked only for the first 2 nights."
    ) == "partial"
    assert agents._parse_accommodation_booking_status(
        "The hotel is booked, but I have not booked accommodation."
    ) == "ambiguous"
    assert agents._parse_accommodation_booking_status(
        "My hotel might already be booked."
    ) == "ambiguous"
    assert agents._parse_accommodation_booking_status(
        "The accommodation is partially booked."
    ) == "partial"
    assert agents._parse_accommodation_booking_status(
        "No hotel accomodation needed."
    ) == "not_needed"
    assert agents._parse_accommodation_booking_status(
        "I don't need accommodation."
    ) == "not_needed"
    assert agents._parse_accommodation_booking_status(
        "I don't need accomodation."
    ) == "not_needed"


def test_supervisor_requires_clarification_for_partial_or_conflicting_booking(
    monkeypatch,
):
    monkeypatch.setattr(agents, "_extract_request_with_llm", lambda *_: (None, None))
    start = date.today() + timedelta(days=5)

    for booking_text, expected_status in (
        ("hotel booked only for the first 2 nights", "partial"),
        ("hotel is booked but accommodation is not booked", "ambiguous"),
    ):
        result = agents.supervisor_agent(
            {
                "user_query": (
                    f"3-day trip from Delhi to Tokyo for 2 people starting "
                    f"{start:%d %B %Y}; {booking_text}"
                ),
                "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
            }
        )

        assert result["needs_clarification"] is True
        assert result["trip_spec"] is None
        assert result["accommodation_booking_status"] == expected_status
        assert any("accommodation" in item.lower() for item in result["clarifying_questions"])


def test_supervisor_skips_hotels_when_accommodation_is_not_needed(monkeypatch):
    monkeypatch.setattr(agents, "_extract_request_with_llm", lambda *_: (None, None))
    monkeypatch.setattr(
        agents,
        "_convert_budget_to_inr",
        lambda amount, currency: (amount * 92.42, 92.42, date(2026, 12, 11)),
    )
    result = agents.supervisor_agent(
        {
            "user_query": (
                "Plan a 3-day trip to Tokyo with a budget of $1200 from delhi "
                "start from 15 december. for 1 person. no hotel accomodation needed."
            ),
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
        }
    )

    assert result["needs_clarification"] is False
    assert result["trip_spec"]["origin"] == "Delhi"
    assert result["trip_spec"]["budget_inr"] == 110904
    assert result["accommodation_booking_status"] == "not_needed"
    assert result["supervisor_decision"]["needs_hotel"] is False
    assert "hotel_agent" not in result["selected_agents"]
    assert "not needed" in result["hotel_results"].lower()
    assert "already booked" not in result["hotel_results"].lower()


def test_tokyo_usd_budget_converts_and_missing_details_are_asked(monkeypatch):
    monkeypatch.setattr(
        agents,
        "_convert_budget_to_inr",
        lambda amount, currency: (amount * 92.42, 92.42, date(2026, 12, 11)),
    )
    result = agents.supervisor_agent(
        {
            "user_query": "Plan a 3-day trip to Tokyo with a budget of $1200",
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
        }
    )

    parsed = result["parsed_request"]
    assert result["needs_clarification"] is True
    assert result["trip_spec"] is None
    assert parsed["destination"] == "Tokyo"
    assert parsed["days"] == 3
    assert parsed["budget_inr"] == 110904
    assert parsed["budget_original_amount"] == 1200
    assert parsed["budget_original_currency"] == "USD"
    assert parsed["budget_conversion_status"] == "converted"
    assert parsed["budget_exchange_rate"] == 92.42
    assert parsed["budget_exchange_rate_date"] == "2026-12-11"
    questions = " ".join(result["clarifying_questions"]).lower()
    assert "travelling from" in questions
    assert "how many people" in questions
    assert "start date" in questions
    assert "currency" not in questions
    assert agents._unsupported_budget_currency("budget of 1200 US dollars") == "USD"
    assert agents._unsupported_budget_currency("budget CHF 1,200") == "CHF"
    assert agents._unsupported_budget_currency("trip budget 1200 CNY") == "CNY"
    assert agents._unsupported_budget_currency("budget of 1200 Swiss francs") == "CHF"
    assert agents._unsupported_budget_currency("budget of 1200 yen") == "JPY"
    assert agents._unsupported_budget_currency("budget 1200 NPR") == "NPR"
    assert agents._unsupported_budget_currency("budget of 1200 Nepalese rupees") == "NPR"
    assert agents._unsupported_budget_currency("budget 1200 XYZ") == "XYZ"
    assert agents._unsupported_budget_currency("budget INR 30,000") is None
    assert agents._unsupported_budget_currency(
        "Hotel cost INR 18,000; trip budget 1,200 CHF"
    ) == "CHF"
    assert agents._parse_budget_inr("trip budget 1200 CNY") is None


def test_foreign_currency_budgets_convert_even_when_trip_details_are_complete(monkeypatch):
    monkeypatch.setattr(
        agents,
        "_convert_budget_to_inr",
        lambda amount, currency: (amount * 90, 90, date(2026, 12, 11)),
    )
    start = date.today() + timedelta(days=7)
    for amount_currency, expected_currency in (
        ("1200 CHF", "CHF"),
        ("1200 CNY", "CNY"),
        ("1200 Nepalese rupees", "NPR"),
    ):
        result = agents.supervisor_agent(
            {
                "user_query": (
                    f"3-day trip from Delhi to Tokyo for 2 people starting "
                    f"{start:%d %B %Y} with a budget of {amount_currency}"
                ),
                "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
            }
        )

        assert result["needs_clarification"] is False
        assert result["trip_spec"]["budget_inr"] == 108000
        assert result["trip_spec"]["budget_original_currency"] == expected_currency
        assert result["trip_spec"]["budget_conversion_status"] == "converted"


def test_exact_user_prompt_parses_origin_date_travellers_and_converts_budget(
    monkeypatch,
):
    monkeypatch.setattr(
        agents,
        "_convert_budget_to_inr",
        lambda amount, currency: (amount * 92.42, 92.42, date(2026, 12, 11)),
    )
    result = agents.supervisor_agent(
        {
            "user_query": (
                "Plan a 3-day trip to Tokyo with a budget of $1200 from delhi "
                "start from 15 december. for 1 person."
            ),
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
        }
    )

    spec = result["trip_spec"]
    assert result["needs_clarification"] is False
    assert spec["origin"] == "Delhi"
    assert spec["destination"] == "Tokyo"
    assert spec["travellers"] == 1
    assert date.fromisoformat(spec["start_date"]).month == 12
    assert date.fromisoformat(spec["start_date"]).day == 15
    assert spec["days"] == 3
    assert spec["budget_inr"] == 110904
    assert spec["budget_original_currency"] == "USD"
    confirmation = agents._trip_confirmation_text(
        agents.TripSpec.model_validate(spec)
    )
    assert "1,200.00 USD" in confirmation
    assert "Frankfurter (ECB reference rates)" in confirmation


def test_exchange_rate_failure_requires_inr_budget_instead_of_guessing(monkeypatch):
    def fail_conversion(_amount, currency):
        raise agents.ExchangeRateUnavailable(
            f"A reference rate from {currency} to INR is currently unavailable."
        )

    monkeypatch.setattr(agents, "_convert_budget_to_inr", fail_conversion)
    start = date.today() + timedelta(days=7)
    result = agents.supervisor_agent(
        {
            "user_query": (
                f"3-day trip from Delhi to Tokyo for 2 people starting "
                f"{start:%d %B %Y} with a budget of 1200 CHF"
            ),
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
        }
    )

    assert result["needs_clarification"] is True
    assert result["trip_spec"] is None
    assert result["parsed_request"]["budget_inr"] is None
    assert result["parsed_request"]["budget_conversion_status"] == "unavailable"
    assert any("reference rate" in item.lower() for item in result["clarifying_questions"])


def test_exchange_rate_response_is_validated_and_cached(monkeypatch):
    calls = []

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "base": "USD",
                "date": "2026-12-11",
                "rates": {"INR": 92.42},
            }

    def fake_get(url, params, timeout):
        calls.append((url, params, timeout))
        return FakeResponse()

    monkeypatch.setattr(agents.httpx, "get", fake_get)
    agents._FX_RATE_CACHE.clear()
    first = agents._exchange_rate_to_inr("USD")
    second = agents._exchange_rate_to_inr("USD")

    assert first == second == (92.42, date(2026, 12, 11))
    assert len(calls) == 1
    assert calls[0][1] == {"base": "USD", "symbols": "INR"}


def test_hotel_agent_and_route_skip_only_for_explicitly_booked_accommodation(
    monkeypatch,
):
    spec = _trip_spec(accommodation_booking_status="booked")
    tavily_calls = []

    async def tavily_search(query):
        tavily_calls.append(query)
        return []

    monkeypatch.setattr(agents.mcp_client, "tavily_search", tavily_search)
    result = agents.hotel_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_hotel": True},
            "llm_calls": 0,
            "research_calls": 0,
        }
    )
    assert tavily_calls == []
    assert result["hotel_options"] == []
    assert result["selected_hotel"] is None
    assert "not independently verified" in result["hotel_results"]

    assert agents.route_after_flight(
        {
            "accommodation_booking_status": "booked",
            "supervisor_decision": {"needs_hotel": True, "needs_weather": True},
        }
    ) == "weather_agent"
    assert agents.route_after_flight(
        {
            "accommodation_booking_status": "unspecified",
            "supervisor_decision": {
                "needs_hotel": False,
                "needs_weather": True,
            },
        }
    ) == "hotel_agent"


def test_not_needed_accommodation_skips_hotel_research_and_budget_cost(monkeypatch):
    spec = _trip_spec(accommodation_booking_status="not_needed")
    tavily_calls = []

    async def tavily_search(query):
        tavily_calls.append(query)
        return []

    monkeypatch.setattr(agents.mcp_client, "tavily_search", tavily_search)
    hotel_result = agents.hotel_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_hotel": False},
            "llm_calls": 0,
            "research_calls": 0,
        }
    )
    assert tavily_calls == []
    assert hotel_result["hotel_options"] == []
    assert hotel_result["selected_hotel"] is None
    assert "not needed" in hotel_result["hotel_results"].lower()

    assert agents.route_after_flight(
        {
            "accommodation_booking_status": "not_needed",
            "supervisor_decision": {"needs_hotel": False, "needs_weather": True},
        }
    ) == "weather_agent"

    expenses = agents._collect_budget_expenses(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "transport_options": [],
            "hotel_options": [],
            "selected_hotel": None,
            "entry_fees": [],
        },
        spec,
    )
    assert expenses["hotel_inr"] == 0
    assert "hotel rate" not in expenses["missing"]
    assert any(
        note.startswith("Hotel: not needed")
        for note in expenses["pricing_notes"]
    )


def test_booked_accommodation_cost_is_null_or_unverified_not_zero():
    spec = _trip_spec(accommodation_booking_status="booked")
    no_price = agents._collect_budget_expenses(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "transport_options": [],
            "hotel_options": [],
            "selected_hotel": None,
            "entry_fees": [],
        },
        spec,
    )
    assert no_price["hotel_inr"] is None
    assert "booked accommodation cost (not provided)" in no_price["missing"]

    reported_spec = spec.model_copy(
        update={
            "accommodation_price_inr": 18000,
            "accommodation_price_text": "INR 18,000",
            "accommodation_price_status": "user_reported_unverified",
        }
    )
    reported = agents._collect_budget_expenses(
        {
            "trip_spec": reported_spec.model_dump(mode="json"),
            "transport_options": [],
            "hotel_options": [],
            "selected_hotel": None,
            "entry_fees": [],
        },
        reported_spec,
    )
    assert reported["hotel_inr"] == 18000
    assert "user-reported accommodation price (not independently verified)" in reported["missing"]
    assert reported["accommodation_price_status"] == "user_reported_unverified"


def test_accommodation_price_parser_never_converts_or_verifies_user_amounts():
    amount, text, status = agents._parse_accommodation_price(
        "Our hotel is already booked for INR 18,000."
    )
    assert amount == 18000
    assert text == "INR 18,000"
    assert status == "user_reported_unverified"

    amount, text, status = agents._parse_accommodation_price(
        "Our hotel cost is INR 18k for the stay."
    )
    assert amount == 18000
    assert text == "INR 18k"
    assert status == "user_reported_unverified"

    amount, text, status = agents._parse_accommodation_price(
        "Our hotel is already booked for $400."
    )
    assert amount is None
    assert text == "$400"
    assert status == "user_reported_unverified"

    amount, text, status = agents._parse_accommodation_price(
        "Accommodation is already booked. The trip budget is INR 30,000."
    )
    assert amount is None
    assert text is None
    assert status == "unknown"

    assert agents._parse_budget_inr(
        "Accommodation is already booked for INR 18,000."
    ) is None
    assert agents._parse_budget_inr(
        "Hotel booked for INR 18,000; trip budget INR 30,000."
    ) == 30000

    amount, text, status = agents._parse_accommodation_price(
        "Our accommodation is already booked for $400."
    )
    assert amount is None
    assert text == "$400"
    assert status == "user_reported_unverified"


def test_user_reported_accommodation_price_keeps_budget_incomplete():
    spec = _trip_spec(
        accommodation_booking_status="booked",
        accommodation_price_inr=18000,
        accommodation_price_text="INR 18,000",
        accommodation_price_status="user_reported_unverified",
    )
    result = agents.budget_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_budget": True},
            "transport_options": [],
            "hotel_options": [],
            "entry_fees": [],
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
            "budget_mode": "legacy",
        }
    )

    budget = result["budget"]
    assert budget["hotel_inr"] == 18000
    assert budget["budget_status"] == "incomplete"
    assert budget["feasible"] is None
    assert any("not independently verified" in item for item in budget["missing"])
    assert result["plan"]["accommodation_price_status"] == "user_reported_unverified"

    foreign_spec = spec.model_copy(
        update={
            "accommodation_price_inr": None,
            "accommodation_price_text": "$400",
            "accommodation_price_status": "user_reported_unverified",
        }
    )
    foreign_result = agents.budget_agent(
        {
            "trip_spec": foreign_spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_budget": True},
            "transport_options": [],
            "hotel_options": [],
            "entry_fees": [],
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
            "budget_mode": "legacy",
        }
    )
    assert foreign_result["budget"]["hotel_inr"] is None
    assert any("not converted to INR" in note for note in foreign_result["budget"]["pricing_notes"])


def test_graph_skips_hotel_node_and_keeps_budget_incomplete(monkeypatch):
    start = date.today() + timedelta(days=10)
    user_query = (
        f"3-day trip from Delhi to Tokyo for 2 people starting {start:%d %B %Y}; "
        "accommodation is already booked"
    )
    hotel_calls = []
    tavily_queries = []

    async def tavily_search(query):
        tavily_queries.append(query)
        return [{"type": "text", "text": json.dumps({"results": []})}]

    async def forecast(_city, days=5):
        return [{"type": "text", "text": json.dumps({"forecast": []})}]

    monkeypatch.setattr(agents.mcp_client, "tavily_search", tavily_search)
    monkeypatch.setattr(agents.mcp_client, "forecast", forecast)
    monkeypatch.setattr(agents, "_extract_request_with_llm", lambda *_: (None, None))
    monkeypatch.setattr(agents, "_aviationstack_flight_schedules", lambda *_: ([], False))
    monkeypatch.setattr(graph, "hotel_agent", lambda _state: hotel_calls.append(True))
    app = graph.build_graph(use_postgres=False)
    thread_id = "booked-accommodation-test"

    confirmation = app.invoke(
        {
            "user_query": user_query,
            "user_id": "test",
            "start_date_override": None,
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
            "research_calls": 0,
        },
        config={"configurable": {"thread_id": thread_id}},
    )
    assert confirmation["__interrupt__"][0].value["approval_type"] == "trip_confirmation"

    result = app.invoke(
        Command(resume={"approved": True, "feedback": ""}),
        config={"configurable": {"thread_id": thread_id}},
    )

    assert hotel_calls == []
    assert not any(query.startswith("hotels in ") for query in tavily_queries)
    assert result["hotel_options"] == []
    assert result["selected_hotel"] is None
    assert "No accommodation price was provided." in result["hotel_results"]
    assert result["plan"]["budget"]["hotel_inr"] is None
    assert result["plan"]["budget"]["budget_status"] == "incomplete"
    assert result["plan"]["accommodation_booking_status"] == "booked"
