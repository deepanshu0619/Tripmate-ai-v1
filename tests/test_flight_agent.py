import json
from datetime import date, timedelta

import agents
from models import TripSpec


def test_flight_agent_adds_aviationstack_schedules_without_inventing_fares(monkeypatch):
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
    airport_searches = []
    schedule_requests = []

    def mcp_response(data):
        return [
            {
                "type": "text",
                "text": json.dumps({"ok": True, "count": len(data), "data": data}),
            }
        ]

    async def aviationstack_airports(params):
        airport_searches.append(params["search"])
        code = "DEL" if params["search"] == "Delhi" else "BOM"
        return mcp_response(
            [{"airport_name": "International Airport", "iata_code": code}]
        )

    async def aviationstack_schedule(params):
        schedule_requests.append(params)
        return mcp_response(
            [
                {
                    "flight_number": "AI123",
                    "airline": "Air India",
                    "departure_scheduled_time": f"{start.isoformat()}T09:00:00+00:00",
                    "arrival_scheduled_time": f"{start.isoformat()}T11:00:00+00:00",
                    "arrival_airport_code": "BOM",
                    "aircraft": "Airbus A320",
                },
                {
                    "flight_number": "AI456",
                    "airline": "Air India",
                    "departure_scheduled_time": f"{start.isoformat()}T12:00:00+00:00",
                    "arrival_scheduled_time": f"{start.isoformat()}T14:00:00+00:00",
                    "arrival_airport_code": "BLR",
                },
            ]
        )

    async def tavily_search(query):
        return [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "results": [
                            {
                                "content": "One-way fare: INR 5,000 per person",
                                "url": "https://example.com/fare",
                            }
                        ]
                    }
                ),
            }
        ]

    monkeypatch.setattr(agents.config, "AVIATION_STACK_API_KEY", "test-key")
    monkeypatch.setattr(
        agents.mcp_client, "aviationstack_airports", aviationstack_airports
    )
    monkeypatch.setattr(
        agents.mcp_client,
        "aviationstack_future_schedule",
        aviationstack_schedule,
    )
    monkeypatch.setattr(agents.mcp_client, "tavily_search", tavily_search)

    result = agents.flight_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_flight": True},
            "llm_calls": 0,
            "research_calls": 0,
        }
    )

    assert airport_searches == ["Delhi", "Mumbai"]
    assert schedule_requests == [
        {
            "airport_iata_code": "DEL",
            "schedule_type": "departure",
            "airline_iata": "",
            "date": start.isoformat(),
            "number_of_flights": 100,
        }
    ]
    assert result["used_aviationstack"] is True
    assert result["transport_meta"]["used_aviationstack"] is True
    assert len(result["flight_schedules"]) == 1
    assert result["flight_schedules"][0]["flight_number"] == "AI123"
    assert result["transport_options"][0]["cost_per_traveller_inr"] == 5000
    assert "does not provide fare quotes" in result["flight_results"]


def test_flight_agent_keeps_tavily_fares_when_aviationstack_fails(monkeypatch):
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

    async def unavailable_airports(_params):
        raise agents.mcp_client.MCPToolError("airport lookup unavailable")

    async def tavily_search(_query):
        return [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "results": [
                            {
                                "content": "Fare ₹4,000 per person",
                                "url": "https://example.com/fare",
                            }
                        ]
                    }
                ),
            }
        ]

    monkeypatch.setattr(agents.config, "AVIATION_STACK_API_KEY", "test-key")
    monkeypatch.setattr(
        agents.mcp_client, "aviationstack_airports", unavailable_airports
    )
    monkeypatch.setattr(agents.mcp_client, "tavily_search", tavily_search)

    result = agents.flight_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_flight": True},
            "llm_calls": 0,
            "research_calls": 0,
        }
    )

    assert result["used_aviationstack"] is False
    assert result["transport_options"][0]["cost_per_traveller_inr"] == 4000
    assert any(
        "AviationStack schedule lookup unavailable" in warning
        for warning in result["warnings"]
    )
