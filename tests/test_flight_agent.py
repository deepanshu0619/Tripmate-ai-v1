from datetime import date, timedelta

import agents
from models import TripSpec


def test_flight_agent_skips_unsupported_aviationstack_search(monkeypatch):
    start = date.today() + timedelta(days=2)
    spec = TripSpec(
        query="Trip from Delhi to Mumbai",
        origin="Delhi",
        destination="Mumbai",
        origin_key="delhi",
        destination_key="mumbai",
        start_date=start,
        end_date=start + timedelta(days=1),
        days=2,
        nights=1,
        travellers=2,
    )
    aviationstack_calls = []

    async def unavailable_search(params):
        aviationstack_calls.append(params)
        raise ValueError("Tool 'search_flights' not found")

    async def no_tavily_results(query):
        return []

    monkeypatch.setattr(agents.mcp_client, "aviationstack_search_flights", unavailable_search)
    monkeypatch.setattr(agents.mcp_client, "tavily_search", no_tavily_results)

    result = agents.flight_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_flight": True},
            "llm_calls": 0,
            "research_calls": 0,
        }
    )

    assert aviationstack_calls == []
    assert result["used_aviationstack"] is False
    assert not any("Aviationstack" in warning for warning in result["warnings"])
