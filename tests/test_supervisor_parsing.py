import json
from datetime import date, timedelta

import agents
import config
import graph


def test_supervisor_parses_a_bare_budget_and_uses_explicit_trip_duration():
    start = date.today() + timedelta(days=2)
    result = agents.supervisor_agent(
        {
            "user_query": "4-day trip from Delhi to Jaipur for 2 people, 15000",
            "start_date_override": start.isoformat(),
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
        }
    )

    assert result["trip_spec"]["budget_inr"] == 15000
    assert result["trip_spec"]["days"] == 4
    assert result["trip_spec"]["start_date"] == start.isoformat()
    assert result["trip_spec"]["end_date"] == (start + timedelta(days=3)).isoformat()


def test_supervisor_extracts_origin_when_destination_comes_first():
    result = agents.supervisor_agent(
        {
            "user_query": (
                "plan a trip for 3 days to goa from Delhi in 30000 for 2 people "
                "starting from 15 december 2026"
            ),
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
        }
    )

    spec = result["trip_spec"]
    assert result["needs_clarification"] is False
    assert spec["origin"] == "Delhi"
    assert spec["destination"] == "Goa"
    assert spec["travellers"] == 2
    assert spec["budget_inr"] == 30000
    assert spec["start_date"] == "2026-12-15"
    assert spec["end_date"] == "2026-12-17"


def test_supervisor_uses_llm_to_extract_natural_trip_details(monkeypatch):
    class FakeResponse:
        def __init__(self, content):
            self.content = content

    responses = [
        FakeResponse(
            json.dumps(
                {
                    "origin": "Delhi",
                    "destination": "Goa",
                    "travellers": 2,
                    "start_date": "2026-12-15",
                    "days": 3,
                    "budget_inr": 30000,
                    "preference": "cheapest",
                    "special_preferences": ["relaxed pace", "budget stays"],
                }
            )
        ),
        FakeResponse(
            json.dumps(
                {
                    "is_travel_request": True,
                    "needs_flight": True,
                    "needs_hotel": True,
                    "needs_weather": True,
                    "needs_budget": True,
                    "needs_itinerary": True,
                }
            )
        ),
    ]

    class FakeLLM:
        def invoke(self, messages):
            return responses.pop(0)

    monkeypatch.setattr(config, "get_llm", lambda: FakeLLM())
    result = agents.supervisor_agent(
        {
            "user_query": (
                "A relaxed beach getaway for two, departing from the capital "
                "on 15 December 2026 for a long weekend in Goa"
            ),
            "llm_calls": 0,
        }
    )

    spec = result["trip_spec"]
    assert result["needs_clarification"] is False
    assert spec["origin"] == "Delhi"
    assert spec["destination"] == "Goa"
    assert spec["travellers"] == 2
    assert spec["start_date"] == "2026-12-15"
    assert spec["end_date"] == "2026-12-17"
    assert spec["budget_inr"] == 30000
    assert spec["special_preferences"] == ["relaxed pace", "budget stays"]
    assert result["llm_calls"] == 2


def test_supervisor_parses_yearless_date_range_and_budget_phrase():
    start = date.today() + timedelta(days=2)
    end = start + timedelta(days=6)
    query = (
        f"plan a trip from delhi to mumbai from {start.day} {start.strftime('%B')} "
        f"to {end.day} {end.strftime('%B')} in 25000 for 4 people"
    )
    result = agents.supervisor_agent(
        {
            "user_query": query,
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
        }
    )

    spec = result["trip_spec"]
    assert spec["origin"] == "Delhi"
    assert spec["destination"] == "Mumbai"
    assert spec["travellers"] == 4
    assert spec["budget_inr"] == 25000
    assert spec["start_date"] == start.isoformat()
    assert spec["end_date"] == end.isoformat()


def test_supervisor_asks_for_missing_date_and_duration_instead_of_guessing():
    result = agents.supervisor_agent(
        {
            "user_query": "trip from Delhi to Jaipur for 2 people",
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
        }
    )

    assert result["needs_clarification"] is True
    assert any("start" in question.lower() and "date" in question.lower()
               for question in result["clarifying_questions"])
    assert not result.get("trip_spec")


def test_graph_stops_on_clarification_without_running_flight_agent():
    app = graph.build_graph(use_postgres=False)
    result = app.invoke(
        {
            "user_query": "trip to Jaipur",
            "user_id": "test",
            "start_date_override": None,
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
            "research_calls": 0,
        },
        config={"configurable": {"thread_id": "clarification-no-trip-spec"}},
    )

    assert result["needs_clarification"] is True
    assert "date" in result["final_response"].lower()
    assert not result.get("plan")


def test_successful_retry_clears_prior_clarification_state():
    initial = agents.supervisor_agent(
        {
            "user_query": "trip to Jaipur",
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
        }
    )
    start = date.today() + timedelta(days=2)
    end = start + timedelta(days=6)
    retry = agents.supervisor_agent(
        {
            "user_query": (
                f"plan a trip from delhi to mumbai from {start.day} {start.strftime('%B')} "
                f"to {end.day} {end.strftime('%B')} in 25000 for 4 people"
            ),
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
        }
    )

    merged_state = {**initial, **retry}
    assert merged_state["needs_clarification"] is False
    assert merged_state["clarifying_questions"] == []
    assert agents.route_after_supervisor(merged_state) == "trip_confirmation"


def test_graph_waits_for_trip_confirmation_before_running_research():
    app = graph.build_graph(use_postgres=False)
    start = date.today() + timedelta(days=2)
    result = app.invoke(
        {
            "user_query": (
                f"3-day trip to Goa from Delhi for 2 people in 30000 starting "
                f"{start.strftime('%d %B %Y')}"
            ),
            "user_id": "test",
            "start_date_override": None,
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
            "research_calls": 0,
        },
        config={"configurable": {"thread_id": "trip-confirmation-before-research"}},
    )

    interrupt_value = result["__interrupt__"][0].value
    assert interrupt_value["approval_type"] == "trip_confirmation"
    assert "Delhi → Goa" in interrupt_value["confirmation_summary"]
    assert result.get("flight_results", "") == ""
    assert result["needs_clarification"] is False


def test_trip_confirmation_routes_to_research_only_after_approval(monkeypatch):
    start = date.today() + timedelta(days=2)
    spec = {
        "query": "3-day trip to Goa from Delhi",
        "origin": "Delhi",
        "destination": "Goa",
        "origin_key": "delhi",
        "destination_key": "goa",
        "start_date": start.isoformat(),
        "end_date": (start + timedelta(days=2)).isoformat(),
        "days": 3,
        "nights": 2,
        "travellers": 2,
        "budget_inr": 30000,
        "preference": "balanced",
        "special_preferences": [],
    }
    monkeypatch.setattr(
        agents,
        "interrupt",
        lambda value: {"approved": True, "feedback": ""},
    )

    result = agents.trip_confirmation_agent(
        {"trip_spec": spec, "warnings": []}
    )

    assert result["request_confirmed"] is True
    assert agents.route_after_trip_confirmation(result) == "flight_agent"


def test_itinerary_runs_before_budget_estimation():
    state = {
        "supervisor_decision": {
            "needs_itinerary": True,
            "needs_budget": True,
        }
    }

    assert agents.route_after_weather(state) == "itinerary_agent"
    assert agents.route_after_itinerary(state) == "budget_agent"
    assert agents.route_after_budget(state) == "human_approval"


def test_supervisor_asks_for_duration_when_only_start_date_is_known():
    start = date.today() + timedelta(days=2)
    result = agents.supervisor_agent(
        {
            "user_query": "trip from Delhi to Jaipur for 2 people",
            "start_date_override": start.isoformat(),
            "llm_calls": config.LLM_MAX_CALLS_PER_PLAN,
        }
    )

    assert result["needs_clarification"] is True
    assert any("how long" in question.lower() for question in result["clarifying_questions"])
    assert not result.get("trip_spec")


def test_weather_reports_unavailable_when_trip_is_outside_forecast_window(monkeypatch):
    today = date.today()
    start = today + timedelta(days=10)
    spec = {
        "query": "trip",
        "origin": "Delhi",
        "destination": "Jaipur",
        "origin_key": "delhi",
        "destination_key": "jaipur",
        "start_date": start.isoformat(),
        "end_date": (start + timedelta(days=2)).isoformat(),
        "days": 3,
        "nights": 2,
        "travellers": 2,
        "budget_inr": None,
    }

    async def forecast(city, days=5):
        return [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "forecast": [
                            {
                                "dt": (today + timedelta(days=offset)).isoformat() + " 12:00:00",
                                "temperature_c": 25,
                                "condition": "clear",
                            }
                            for offset in range(5)
                        ]
                    }
                ),
            }
        ]

    monkeypatch.setattr(agents.mcp_client, "forecast", forecast)
    result = agents.weather_agent(
        {
            "trip_spec": spec,
            "supervisor_decision": {"needs_weather": True},
            "llm_calls": 0,
        }
    )

    assert result["weather"]["available"] is False
    assert "rolling forecast up to 5 days ahead" in result["weather"]["note"]
    assert "0 days during trip" not in result["weather"]["note"]


def test_weather_fetches_full_window_for_trip_starting_later(monkeypatch):
    today = date.today()
    start = today + timedelta(days=2)
    forecast_days_requested = []
    monkeypatch.setattr(config, "FORECAST_WINDOW_DAYS", 5)
    spec = {
        "query": "trip",
        "origin": "Delhi",
        "destination": "Jaipur",
        "origin_key": "delhi",
        "destination_key": "jaipur",
        "start_date": start.isoformat(),
        "end_date": (start + timedelta(days=2)).isoformat(),
        "days": 3,
        "nights": 2,
        "travellers": 2,
        "budget_inr": None,
    }

    async def forecast(city, days=5):
        forecast_days_requested.append(days)
        return [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "forecast": [
                            {
                                "dt": (today + timedelta(days=offset)).isoformat()
                                + " 12:00:00",
                                "temperature_c": 25,
                                "condition": "clear",
                            }
                            for offset in range(days)
                        ]
                    }
                ),
            }
        ]

    monkeypatch.setattr(agents.mcp_client, "forecast", forecast)
    result = agents.weather_agent(
        {
            "trip_spec": spec,
            "supervisor_decision": {"needs_weather": True},
            "llm_calls": 0,
        }
    )

    assert forecast_days_requested == [config.FORECAST_WINDOW_DAYS]
    assert result["weather"]["available"] is True
    assert [day["date"].isoformat() for day in result["weather"]["days"]] == [
        (start + timedelta(days=offset)).isoformat() for offset in range(3)
    ]
