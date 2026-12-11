import json
from datetime import date, timedelta

import agents
from models import TripSpec


def test_itinerary_uses_verified_place_names_and_separates_each_day(monkeypatch):
    start = date.today() + timedelta(days=2)
    spec = TripSpec(
        query="Trip from Delhi to Jaipur",
        origin="Delhi",
        destination="Jaipur",
        origin_key="delhi",
        destination_key="unknown",
        start_date=start,
        end_date=start + timedelta(days=2),
        days=3,
        nights=2,
        travellers=2,
    )
    source = {
        "title": "Popular places to visit in Jaipur",
        "content": (
            "Amber Fort, Hawa Mahal, City Palace, Jantar Mantar, Nahargarh Fort, "
            "and Jaigarh Fort are popular places to visit. Jaipur Tourist Attractions."
        ),
        "url": "https://example.com/jaipur-attractions",
    }

    async def search(query):
        return [
            {
                "type": "text",
                "text": json.dumps({"results": [source]}),
            }
        ]

    class FakeResponse:
        content = json.dumps(
            [
                "Amber Fort",
                "Hawa Mahal",
                "City Palace",
                "Jantar Mantar",
                "Nahargarh Fort",
                "Jaigarh Fort",
                "Jaipur Tourist Attractions",
            ]
        )

    class FakeLLM:
        def invoke(self, messages):
            return FakeResponse()

    monkeypatch.setattr(agents.mcp_client, "tavily_search", search)
    monkeypatch.setattr(agents.config, "get_llm", lambda: FakeLLM())

    result = agents.itinerary_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_itinerary": True},
            "weather": {"city": "Jaipur", "available": False, "note": "Forecast unavailable"},
            "budget": {"verified_total_inr": 0},
            "llm_calls": 0,
            "research_calls": 0,
        }
    )

    names = [stop["name"] for day in result["itinerary_days"] for stop in day["stops"]]
    assert names == [
        "Amber Fort",
        "Hawa Mahal",
        "City Palace",
        "Jantar Mantar",
        "Nahargarh Fort",
        "Jaigarh Fort",
    ]
    assert all(len(day["stops"]) == 2 for day in result["itinerary_days"])
    assert "\n\n### Day 2" in result["itinerary"]
    assert "- **Amber Fort**" in result["itinerary"]


def test_itinerary_uses_bundled_places_when_search_extraction_is_unavailable(monkeypatch):
    start = date.today() + timedelta(days=2)
    spec = TripSpec(
        query="Trip from Delhi to Jaipur",
        origin="Delhi",
        destination="Jaipur",
        origin_key="delhi",
        destination_key="jaipur",
        start_date=start,
        end_date=start + timedelta(days=3),
        days=4,
        nights=3,
        travellers=2,
    )
    search_calls = []

    async def search(query):
        search_calls.append(query)
        return []

    def unexpected_llm():
        raise AssertionError("LLM should not be needed")

    monkeypatch.setattr(agents.mcp_client, "tavily_search", search)
    monkeypatch.setattr(agents.config, "get_llm", unexpected_llm)

    result = agents.itinerary_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_itinerary": True},
            "weather": {"city": "Jaipur", "available": False, "note": "Forecast unavailable"},
            "budget": {"verified_total_inr": 0},
            "llm_calls": 0,
            "research_calls": 0,
        }
    )

    names = [stop["name"] for day in result["itinerary_days"] for stop in day["stops"]]
    assert search_calls == []
    assert "Amber Fort" in names
    assert "Hawa Mahal" in names
    assert all(len(day["stops"]) == 3 for day in result["itinerary_days"])
