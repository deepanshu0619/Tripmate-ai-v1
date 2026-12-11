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
    assert agents.route_after_supervisor(merged_state) == "flight_agent"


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
    assert "next five days" in result["weather"]["note"]
    assert "0 days during trip" not in result["weather"]["note"]
