import json
from datetime import date, timedelta
from types import SimpleNamespace

import agents
from models import BudgetBreakdown, HotelOption, HotelTier, TripSpec


def test_hotel_results_are_clear_and_mark_only_the_selected_option():
    duplicate_hotels = [
        HotelOption(
            name="Hotels",
            area="Mumbai",
            tier=HotelTier.LUXURY,
            nightly_inr=12000,
            total_inr=24000,
            source_url="https://example.com/luxury",
        ),
        HotelOption(
            name="Hotels",
            area="Mumbai",
            tier=HotelTier.BUDGET,
            nightly_inr=1500,
            total_inr=3000,
            source_url="https://example.com/budget",
        ),
    ]
    hotels = agents._unique_hotel_names(duplicate_hotels)

    markdown = agents._hotel_markdown(hotels, hotels[1].name)

    assert "Hotels — Option 1" in markdown
    assert "Hotels — Option 2 (selected)" in markdown
    assert "Budget" in markdown
    assert "HotelTier." not in markdown
    assert markdown.count("(selected)") == 1


def test_hotel_agent_disambiguates_options_and_budget_uses_selected_hotel(monkeypatch):
    start = date.today() + timedelta(days=2)
    spec = TripSpec(
        query="Trip from Delhi to Mumbai",
        origin="Delhi",
        destination="Mumbai",
        origin_key="delhi",
        destination_key="mumbai",
        start_date=start,
        end_date=start + timedelta(days=2),
        days=3,
        nights=2,
        travellers=2,
    )
    results = [
        {
            "title": "Hotels in Mumbai - luxury rates",
            "content": "Hotels in Mumbai with a nightly rate of INR 12000.",
            "url": "https://example.com/luxury",
        },
        {
            "title": "Hotels in Mumbai - budget rates",
            "content": "Hotels in Mumbai with a nightly rate of INR 1500.",
            "url": "https://example.com/budget",
        },
    ]

    async def search(query):
        return [{"type": "text", "text": json.dumps({"results": results})}]

    monkeypatch.setattr(agents.mcp_client, "tavily_search", search)
    hotel_result = agents.hotel_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_hotel": True},
            "llm_calls": 0,
            "research_calls": 0,
        }
    )

    assert hotel_result["selected_hotel"] == "Hotels — Option 2"
    assert hotel_result["hotel_results"].count("(selected)") == 1
    budget_result = agents.budget_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_budget": True},
            "hotel_options": hotel_result["hotel_options"],
            "selected_hotel": hotel_result["selected_hotel"],
            "llm_calls": 0,
        }
    )
    assert budget_result["budget"]["hotel_inr"] == 3000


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
            "and Jaigarh Fort are popular places to visit. Jaipur Tourist Attractions. "
            "Amber Fort is open 8:00 AM to 5:30 PM."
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
        def __init__(self):
            self.calls = 0

        def invoke(self, messages):
            self.calls += 1
            if self.calls == 1:
                return FakeResponse()
            return type(
                "ScheduleResponse",
                (),
                {
                    "content": json.dumps(
                        [
                            {
                                "name": "Amber Fort",
                                "day": 1,
                                "order": 1,
                                "area_group": "Amer",
                                "visit_duration_minutes": 120,
                                "travel_minutes_from_previous": 0,
                                "opening_hours": "8:00 AM to 5:30 PM",
                            },
                            {
                                "name": "Jaigarh Fort",
                                "day": 1,
                                "order": 2,
                                "area_group": "Amer",
                                "visit_duration_minutes": 90,
                                "travel_minutes_from_previous": 20,
                                "opening_hours": None,
                            },
                            {
                                "name": "Nahargarh Fort",
                                "day": 1,
                                "order": 3,
                                "area_group": "Amer",
                                "visit_duration_minutes": 90,
                                "travel_minutes_from_previous": 25,
                                "opening_hours": None,
                            },
                            {
                                "name": "Hawa Mahal",
                                "day": 2,
                                "order": 1,
                                "area_group": "Old City",
                                "visit_duration_minutes": 60,
                                "travel_minutes_from_previous": 0,
                                "opening_hours": None,
                            },
                            {
                                "name": "City Palace",
                                "day": 2,
                                "order": 2,
                                "area_group": "Old City",
                                "visit_duration_minutes": 120,
                                "travel_minutes_from_previous": 10,
                                "opening_hours": None,
                            },
                            {
                                "name": "Jantar Mantar",
                                "day": 3,
                                "order": 1,
                                "area_group": "Old City",
                                "visit_duration_minutes": 90,
                                "travel_minutes_from_previous": 0,
                                "opening_hours": None,
                            },
                        ]
                    )
                },
            )()

    fake_llm = FakeLLM()
    monkeypatch.setattr(agents.mcp_client, "tavily_search", search)
    monkeypatch.setattr(agents.config, "get_llm", lambda: fake_llm)

    result = agents.itinerary_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_itinerary": True},
            "weather": {"city": "Jaipur", "available": False, "note": "Forecast unavailable"},
            "budget": {"estimated_total_inr": 0},
            "llm_calls": 0,
            "research_calls": 0,
        }
    )

    names = [stop["name"] for day in result["itinerary_days"] for stop in day["stops"]]
    assert set(names) == {
        "Amber Fort",
        "Hawa Mahal",
        "City Palace",
        "Jantar Mantar",
        "Nahargarh Fort",
        "Jaigarh Fort",
    }
    assert [stop["name"] for stop in result["itinerary_days"][0]["stops"]] == [
        "Amber Fort",
        "Jaigarh Fort",
        "Nahargarh Fort",
    ]
    assert all(len(day["stops"]) <= 3 for day in result["itinerary_days"])
    assert result["itinerary_days"][0]["stops"][0]["area_group"] == "Amer"
    assert result["itinerary_days"][0]["stops"][0]["opening_hours"] == "8:00 AM to 5:30 PM"
    assert result["itinerary_days"][0]["stops"][1]["scheduled_start"] == "11:50"
    assert result["itinerary_days"][0]["stops"][2]["travel_minutes_from_previous"] == 25
    assert all(
        stop["entry_fee_is_estimate"]
        for day in result["itinerary_days"]
        for stop in day["stops"]
    )
    assert fake_llm.calls == 2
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

    monkeypatch.setattr(agents.mcp_client, "tavily_search", search)
    monkeypatch.setattr(agents.config, "LLM_MAX_CALLS_PER_PLAN", 0)

    result = agents.itinerary_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_itinerary": True},
            "weather": {"city": "Jaipur", "available": False, "note": "Forecast unavailable"},
            "budget": {"estimated_total_inr": 0},
            "llm_calls": 0,
            "research_calls": 0,
        }
    )

    names = [stop["name"] for day in result["itinerary_days"] for stop in day["stops"]]
    assert len(search_calls) == 1
    assert "Amber Fort" in names
    assert "Hawa Mahal" in names
    assert all(len(day["stops"]) == 3 for day in result["itinerary_days"])


def test_budget_includes_disclosed_daily_and_attraction_fee_estimates():
    start = date.today() + timedelta(days=2)
    spec = TripSpec(
        query="Trip from Delhi to Jaipur",
        origin="Delhi",
        destination="Jaipur",
        origin_key="delhi",
        destination_key="jaipur",
        start_date=start,
        end_date=start + timedelta(days=2),
        days=3,
        nights=2,
        travellers=2,
        budget_inr=35000,
    )
    hotel = HotelOption(
        name="Mid hotel",
        area="Jaipur",
        tier=HotelTier.MID,
        nightly_inr=3000,
        total_inr=6000,
        source_url="https://example.com/hotel",
    )
    state = {
        "trip_spec": spec.model_dump(mode="json"),
        "transport_options": [
            {
                "mode": "flight",
                "label": "Flight",
                "details": {},
                "cost_inr": 10000,
                "cost_per_traveller_inr": 5000,
                "source_url": "https://example.com/flight",
                "recommended": True,
            }
        ],
        "selected_transport": "Flight",
        "hotel_options": [hotel.model_dump(mode="json")],
        "selected_hotel": hotel.name,
        "entry_fees": [
            {
                "name": "Patrika Gate",
                "canonical": "patrika gate",
                "type": "attraction",
                "entry_fee_inr": 0,
                "entry_fee_is_estimate": False,
            },
            {
                "name": "Amber Fort",
                "canonical": "amber fort",
                "type": "attraction",
                "entry_fee_inr": 300,
                "entry_fee_is_estimate": True,
            },
        ],
        "itinerary_days": [],
        "weather": {"city": "Jaipur", "available": False, "note": "Unavailable"},
        "llm_calls": 0,
    }

    result = agents.budget_agent(state)
    budget = result["budget"]

    assert budget["food_inr"] == 9000
    assert budget["local_transport_inr"] == 4800
    assert budget["entry_fees_inr"] == 600
    assert budget["estimated_total_inr"] == 30400
    assert budget["base_total_inr"] == 30400
    assert budget["mode"] == "legacy"
    assert budget["feasible"] is True
    assert budget["missing"] == []
    assert "₹1,500 per traveller/day" in result["budget_results"]
    assert "Estimated trip total" in result["budget_results"]
    assert "Verified Total" not in result["budget_results"]

    over_budget_spec = spec.model_copy(update={"budget_inr": 30000})
    over_budget_state = {
        **state,
        "trip_spec": over_budget_spec.model_dump(mode="json"),
        "entry_fees": [
            {**stop, "notes": "Ferry fare may be extra"}
            for stop in state["entry_fees"]
        ],
    }
    over_budget_result = agents.budget_agent(over_budget_state)
    over_budget = over_budget_result["budget"]

    assert over_budget["estimated_total_inr"] == 30400
    assert over_budget["budget_status"] == "over_budget"
    assert over_budget["feasible"] is False
    assert over_budget["budget_difference_inr"] == -400
    assert over_budget["minimum_over_budget_inr"] == 400
    assert over_budget["missing"]
    assert "**Budget status: Over Budget**" in over_budget_result["budget_results"]
    assert "Minimum known amount over budget: ₹400" in over_budget_result["budget_results"]


def test_modular_budget_adds_buffer_and_recommends_without_changing_selection(
    monkeypatch,
):
    start = date.today() + timedelta(days=2)
    spec = TripSpec(
        query="Trip from Delhi to Jaipur",
        origin="Delhi",
        destination="Jaipur",
        origin_key="delhi",
        destination_key="jaipur",
        start_date=start,
        end_date=start + timedelta(days=2),
        days=3,
        nights=2,
        travellers=2,
        budget_inr=33000,
    )
    selected_hotel = HotelOption(
        name="Mid hotel",
        area="Jaipur",
        tier=HotelTier.MID,
        nightly_inr=3000,
        total_inr=6000,
        source_url="https://example.com/mid-hotel",
    )
    cheaper_hotel = HotelOption(
        name="Budget hotel",
        area="Jaipur",
        tier=HotelTier.BUDGET,
        nightly_inr=2250,
        total_inr=4500,
        source_url="https://example.com/budget-hotel",
    )

    class FakeLLM:
        def invoke(self, _messages):
            return SimpleNamespace(
                content=(
                    "The lower-cost options may reduce trip spending while "
                    "leaving the selected itinerary unchanged."
                )
            )

    monkeypatch.setattr(agents.config, "get_llm", lambda: FakeLLM())
    state = {
        "trip_spec": spec.model_dump(mode="json"),
        "budget_mode": "modular",
        "transport_options": [
            {
                "mode": "flight",
                "label": "Flight",
                "details": {},
                "cost_inr": 10000,
                "cost_per_traveller_inr": 5000,
                "source_url": "https://example.com/flight",
                "recommended": True,
            },
            {
                "mode": "train",
                "label": "Train",
                "details": {},
                "cost_inr": 8500,
                "cost_per_traveller_inr": 4250,
                "source_url": "https://example.com/train",
            },
        ],
        "selected_transport": "Flight",
        "hotel_options": [
            selected_hotel.model_dump(mode="json"),
            cheaper_hotel.model_dump(mode="json"),
        ],
        "selected_hotel": selected_hotel.name,
        "entry_fees": [
            {
                "name": "Patrika Gate",
                "canonical": "patrika gate",
                "type": "attraction",
                "entry_fee_inr": 0,
                "entry_fee_is_estimate": False,
            }
        ],
        "itinerary_days": [],
        "weather": {"city": "Jaipur", "available": False, "note": "Unavailable"},
        "llm_calls": 0,
    }

    result = agents.budget_agent(state)
    budget = result["budget"]

    assert budget["base_total_inr"] == 29800
    assert budget["contingency_rate"] == 0.1
    assert budget["contingency_inr"] == 2980
    assert budget["estimated_total_inr"] == 32780
    assert budget["feasible"] is True
    assert len(budget["alternatives"]) == 2
    assert any("₹1,500" in item for item in budget["alternatives"])
    assert any("₹8,100" in item for item in budget["alternatives"])
    assert result["plan"]["selected_transport"] == "Flight"
    assert result["plan"]["selected_hotel"] == "Mid hotel"
    assert budget["recommendation_explanation"]
    assert "Contingency (10%)" in result["budget_results"]

    over_budget_spec = spec.model_copy(update={"budget_inr": 30000})
    over_budget_state = {
        **state,
        "trip_spec": over_budget_spec.model_dump(mode="json"),
        "entry_fees": [
            {
                **state["entry_fees"][0],
                "notes": "Boat fare may be extra",
            },
            {
                "name": "Unpriced stop",
                "canonical": "unpriced stop",
                "type": "attraction",
                "entry_fee_inr": None,
                "notes": "Admission price not found",
            },
        ],
    }
    over_budget_result = agents.budget_agent(over_budget_state)
    over_budget = over_budget_result["budget"]

    assert over_budget["budget_status"] == "over_budget"
    assert over_budget["feasible"] is False
    assert over_budget["budget_difference_inr"] == -2780
    assert over_budget["minimum_over_budget_inr"] == 2780
    assert "entry fee at Unpriced stop" in over_budget["missing"]
    assert any("Food: ₹9,000 (estimated)" in item for item in over_budget["cost_drivers"])
    assert any("Transport: ₹10,000 (researched/source-listed)" in item for item in over_budget["cost_drivers"])
    assert "Estimated subtotal (incomplete)" in over_budget_result["budget_results"]
    assert "Minimum known amount over budget: ₹2,780" in over_budget_result["budget_results"]
    assert "Entry fees: incomplete" in over_budget_result["budget_results"]
    assert over_budget_result["plan"]["selected_transport"] == "Flight"
    assert over_budget_result["plan"]["selected_hotel"] == "Mid hotel"

    incomplete_spec = spec.model_copy(update={"budget_inr": 35000})
    incomplete_result = agents.budget_agent(
        {
            **over_budget_state,
            "trip_spec": incomplete_spec.model_dump(mode="json"),
        }
    )
    incomplete_budget = incomplete_result["budget"]

    assert incomplete_budget["budget_status"] == "incomplete"
    assert incomplete_budget["feasible"] is None
    assert incomplete_budget["budget_difference_inr"] == 2220
    assert incomplete_budget["minimum_over_budget_inr"] is None


def test_legacy_budget_total_is_loaded_as_unverified():
    budget = BudgetBreakdown.model_validate(
        {
            "transport_inr": 10000,
            "hotel_inr": 6000,
            "verified_total_inr": 16000,
            "feasible": True,
        }
    )

    assert budget.estimated_total_inr == 16000
    assert budget.feasible is None
    assert "Legacy budget categories have not been recalculated." in budget.missing
    assert any("Legacy total retained" in note for note in budget.estimates)


def test_hotel_agent_does_not_add_a_fake_rate_when_research_is_empty(monkeypatch):
    start = date.today() + timedelta(days=2)
    spec = TripSpec(
        query="Trip from Delhi to Jaipur",
        origin="Delhi",
        destination="Jaipur",
        origin_key="delhi",
        destination_key="jaipur",
        start_date=start,
        end_date=start + timedelta(days=1),
        days=2,
        nights=1,
        travellers=2,
    )

    async def search(query):
        return []

    monkeypatch.setattr(agents.mcp_client, "tavily_search", search)
    result = agents.hotel_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_hotel": True},
            "llm_calls": 0,
            "research_calls": 0,
        }
    )

    assert result["hotel_options"] == []
    assert result["selected_hotel"] is None
    assert "No verified hotel rate" in result["hotel_results"]


def test_hotel_agent_converts_jpy_rates_to_inr_with_visible_provenance(monkeypatch):
    start = date(2026, 12, 15)
    spec = TripSpec(
        query="3-day trip to Tokyo",
        origin="Delhi",
        destination="Tokyo",
        origin_key="delhi",
        destination_key="tokyo",
        start_date=start,
        end_date=start + timedelta(days=2),
        days=3,
        nights=2,
        travellers=1,
    )
    captured_queries = []

    async def search(query):
        captured_queries.append(query)
        return [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "results": [
                            {
                                "title": "Hotel Gracery Shinjuku rates",
                                "content": (
                                    "Hotel Gracery Shinjuku: JPY 15,000 per night."
                                ),
                                "url": "https://example.com/hotel-gracery",
                            }
                        ]
                    }
                ),
            }
        ]

    monkeypatch.setattr(agents.mcp_client, "tavily_search", search)
    monkeypatch.setattr(
        agents,
        "_exchange_rate_to_inr",
        lambda currency: (0.62, date(2026, 12, 11)),
    )
    result = agents.hotel_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_hotel": True},
            "llm_calls": 0,
            "research_calls": 0,
        }
    )

    assert "JPY or INR" in captured_queries[0]
    assert result["hotel_options"][0]["nightly_inr"] == 9300
    assert result["hotel_options"][0]["total_inr"] == 18600
    assert result["hotel_options"][0]["original_nightly_amount"] == 15000
    assert result["hotel_options"][0]["original_currency"] == "JPY"
    assert result["hotel_options"][0]["exchange_rate_to_inr"] == 0.62
    assert "JPY 15,000" in result["hotel_results"]
    assert "2026-12-11" in result["hotel_results"]


def test_hotel_agent_skips_foreign_rate_when_conversion_is_unavailable(monkeypatch):
    start = date(2026, 12, 15)
    spec = TripSpec(
        query="3-day trip to Tokyo",
        origin="Delhi",
        destination="Tokyo",
        origin_key="delhi",
        destination_key="tokyo",
        start_date=start,
        end_date=start + timedelta(days=2),
        days=3,
        nights=2,
        travellers=1,
    )

    async def search(query):
        return [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "results": [
                            {
                                "title": "Hotel rates",
                                "content": "JPY 15,000 per night",
                                "url": "https://example.com/hotels",
                            }
                        ]
                    }
                ),
            }
        ]

    def unavailable(currency):
        raise agents.ExchangeRateUnavailable("unavailable")

    monkeypatch.setattr(agents.mcp_client, "tavily_search", search)
    monkeypatch.setattr(agents, "_exchange_rate_to_inr", unavailable)
    result = agents.hotel_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_hotel": True},
            "llm_calls": 0,
            "research_calls": 0,
        }
    )

    assert result["hotel_options"] == []
    assert result["selected_hotel"] is None
    assert "No verified hotel rate" in result["hotel_results"]
    assert any("JPY" in warning for warning in result["hotel_meta"]["warnings"])


def test_tokyo_itinerary_uses_curated_source_linked_places_when_search_fails(monkeypatch):
    start = date(2026, 12, 15)
    spec = TripSpec(
        query="Plan a 3-day trip to Tokyo",
        origin="Delhi",
        destination="Tokyo",
        origin_key="delhi",
        destination_key="tokyo",
        start_date=start,
        end_date=start + timedelta(days=2),
        days=3,
        nights=2,
        travellers=1,
    )

    async def search(query):
        raise RuntimeError("Tavily unavailable")

    monkeypatch.setattr(agents.mcp_client, "tavily_search", search)
    result = agents.itinerary_agent(
        {
            "trip_spec": spec.model_dump(mode="json"),
            "supervisor_decision": {"needs_itinerary": True},
            "llm_calls": agents.config.LLM_MAX_CALLS_PER_PLAN,
            "research_calls": 0,
        }
    )

    assert all(day["stops"] for day in result["itinerary_days"])
    names = {
        stop["name"]
        for day in result["itinerary_days"]
        for stop in day["stops"]
    }
    assert {"Senso-ji Temple", "Meiji Jingu", "Tokyo National Museum"} <= names
    assert "No verified places found" not in result["itinerary"]
    assert "https://www.senso-ji.jp/" in result["itinerary"]
    assert any("Attraction research failed" in warning for warning in result["warnings"])


def test_itinerary_respects_known_closing_day_when_scheduler_does_not(monkeypatch):
    next_monday = date.today() + timedelta(
        days=(7 - date.today().weekday()) % 7
    )
    spec = TripSpec(
        query="Relaxed trip to a city",
        origin="Delhi",
        destination="Example City",
        origin_key="delhi",
        destination_key="example",
        start_date=next_monday,
        end_date=next_monday + timedelta(days=1),
        days=2,
        nights=1,
        travellers=1,
    )
    stop = agents.ItineraryStop(
        name="Lotus Temple",
        canonical="lotus temple",
        type="attraction",
        notes="Free; closed Mondays.",
    )

    class ClosedDayResponse:
        content = json.dumps(
            [
                {
                    "name": "Lotus Temple",
                    "day": 1,
                    "order": 1,
                    "area_group": "South City",
                    "visit_duration_minutes": 60,
                    "travel_minutes_from_previous": 0,
                    "opening_hours": None,
                }
            ]
        )

    class FakeLLM:
        def invoke(self, messages):
            return ClosedDayResponse()

    monkeypatch.setattr(agents.config, "get_llm", lambda: FakeLLM())
    scheduled, warnings = agents._schedule_stops(
        [stop],
        spec,
        [],
        agents._llm_budget({"llm_calls": 0}),
        daily_limit=2,
    )

    assert scheduled[0] == []
    assert [stop.name for stop in scheduled[1]] == ["Lotus Temple"]
    assert any("provisional schedule" in warning for warning in warnings)
