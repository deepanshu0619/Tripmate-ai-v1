from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from time import sleep
from types import SimpleNamespace

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.auth_routes import get_current_user
from backend import planner_routes


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(planner_routes.router)
    app.include_router(planner_routes.travel_router)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "user-1",
        "name": "Test User",
    }
    return TestClient(app)


def test_create_plan_returns_draft_and_persists_chat(monkeypatch) -> None:
    writes: list[tuple] = []

    class FakeGraph:
        def invoke(self, input_value, config):
            assert input_value["user_id"] == "user-1"
            assert input_value["budget_mode"] == "modular"
            assert config["configurable"]["thread_id"].startswith("user-1_")
            return {
                "plan": {"destination": "Jaipur"},
                "budget_mode": input_value["budget_mode"],
                "__interrupt__": [
                    SimpleNamespace(
                        value={
                            "draft_itinerary": "A draft itinerary",
                            "plan": {"destination": "Jaipur"},
                        }
                    )
                ],
            }

    monkeypatch.setattr(planner_routes, "planner_graph", FakeGraph())
    monkeypatch.setattr(
        planner_routes.chat_store,
        "ensure_conversation",
        lambda *args: writes.append(("conversation", *args)),
    )
    monkeypatch.setattr(
        planner_routes.chat_store,
        "add_message",
        lambda *args, **kwargs: writes.append(("message", *args, kwargs)),
    )

    response = _client().post(
        "/api/planner/plan",
        json={
            "query": "Plan a 3-day trip to Jaipur",
            "budget_mode": "modular",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["stage"] == "draft"
    assert body["text"] == "A draft itinerary"
    assert body["awaitingApproval"] is True
    assert body["budgetMode"] == "modular"
    assert body["plan"] == {"destination": "Jaipur"}
    assert len([write for write in writes if write[0] == "message"]) == 2


def test_legacy_travel_endpoint_preserves_response_fields(monkeypatch) -> None:
    class FakeGraph:
        def invoke(self, input_value, config):
            return {
                "trip_spec": {
                    "accommodation_booking_status": "booked",
                    "accommodation_price_status": "unknown",
                    "accommodation_price_inr": None,
                    "accommodation_price_text": None,
                },
                "hotel_results": "Accommodation was reported as booked.",
                "flight_results": "No verified transport fare was found.",
                "itinerary": "Draft itinerary",
                "llm_calls": 2,
                "budget_mode": input_value["budget_mode"],
                "__interrupt__": [
                    SimpleNamespace(
                        value={
                            "approval_type": "trip_confirmation",
                            "confirmation_summary": "Confirm trip details.",
                        }
                    )
                ],
            }

    monkeypatch.setattr(planner_routes, "planner_graph", FakeGraph())
    monkeypatch.setattr(planner_routes.chat_store, "ensure_conversation", lambda *args: None)
    monkeypatch.setattr(planner_routes.chat_store, "add_message", lambda *args, **kwargs: None)

    response = _client().post(
        "/api/travel",
        json={"query": "3-day trip; accommodation is already booked"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["thread_id"] == body["conversationId"]
    assert body["answer"] == "Confirm trip details."
    assert body["flight_results"] == "No verified transport fare was found."
    assert body["hotel_results"] == "Accommodation was reported as booked."
    assert body["itinerary"] == "Draft itinerary"
    assert body["llm_calls"] == 2
    assert body["accommodation"]["bookingStatus"] == "booked"
    assert body["accommodation"]["priceInr"] is None


def test_create_plan_rejects_unknown_budget_mode() -> None:
    response = _client().post(
        "/api/planner/plan",
        json={
            "query": "Plan a 3-day trip to Jaipur",
            "budget_mode": "unsupported",
        },
    )

    assert response.status_code == 422


def test_plan_request_defaults_to_existing_budget_mode() -> None:
    request = planner_routes.PlanRequest(query="Plan a trip to Jaipur")

    assert request.budget_mode == "legacy"


def test_trip_confirmation_interrupt_is_returned_as_confirmation_stage() -> None:
    response = planner_routes._response_from_state(
        {"needs_clarification": False, "budget_mode": "modular"},
        {
            "approval_type": "trip_confirmation",
            "confirmation_summary": "Confirm the Delhi to Goa request.",
        },
    )

    assert response["stage"] == "confirmation"
    assert response["text"] == "Confirm the Delhi to Goa request."
    assert response["awaitingApproval"] is True
    assert response["plan"] is None
    assert response["budgetMode"] == "modular"


def test_concurrent_approvals_on_one_thread_are_serialized(monkeypatch) -> None:
    state_lock = Lock()

    class FakeGraph:
        def __init__(self) -> None:
            self.waiting = True
            self.active = 0
            self.max_active = 0
            self.invocations = 0

        def get_state(self, _config):
            with state_lock:
                tasks = (
                    [
                        SimpleNamespace(
                            interrupts=[
                                SimpleNamespace(
                                    value={"approval_type": "trip_confirmation"}
                                )
                            ]
                        )
                    ]
                    if self.waiting
                    else []
                )
                return SimpleNamespace(tasks=tasks)

        def invoke(self, _command, config):
            assert config["configurable"]["thread_id"] == thread_id
            with state_lock:
                self.active += 1
                self.invocations += 1
                self.max_active = max(self.max_active, self.active)
            sleep(0.05)
            with state_lock:
                self.waiting = False
                self.active -= 1
            return {
                "final_response": "Planning started.",
                "needs_clarification": False,
                "__interrupt__": [],
            }

    fake_graph = FakeGraph()
    thread_id = "user-1_concurrent"
    monkeypatch.setattr(planner_routes, "planner_graph", fake_graph)
    monkeypatch.setattr(
        planner_routes.chat_store,
        "get_conversation",
        lambda conversation_id, user_id: {"id": conversation_id}
        if conversation_id == thread_id and user_id == "user-1"
        else None,
    )
    monkeypatch.setattr(planner_routes.chat_store, "add_message", lambda *args, **kwargs: None)

    def submit():
        return _client().post(
            f"/api/planner/conversations/{thread_id}/approval",
            json={"approved": True, "feedback": ""},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _index: submit(), range(2)))

    assert sorted(response.status_code for response in responses) == [200, 409]
    assert fake_graph.max_active == 1
    assert fake_graph.invocations == 1


def test_conversation_lookup_is_scoped_to_signed_in_user(monkeypatch) -> None:
    monkeypatch.setattr(planner_routes.chat_store, "get_conversation", lambda *_: None)

    response = _client().get("/api/planner/conversations/another-users-thread")

    assert response.status_code == 404
    assert response.json()["detail"] == "Conversation not found."


def test_delete_conversation_removes_chat_and_graph_checkpoint(monkeypatch) -> None:
    thread_id = "user-1_trip-123"
    deleted_threads: list[str] = []
    deleted_conversations: list[tuple[str, str]] = []

    class FakeCheckpointer:
        def delete_thread(self, value: str) -> None:
            deleted_threads.append(value)

    class FakeGraph:
        checkpointer = FakeCheckpointer()

    monkeypatch.setattr(
        planner_routes.chat_store,
        "get_conversation",
        lambda conversation_id, user_id: {"id": conversation_id}
        if conversation_id == thread_id and user_id == "user-1"
        else None,
    )
    monkeypatch.setattr(
        planner_routes.chat_store,
        "delete_conversation",
        lambda conversation_id, user_id: (
            deleted_conversations.append((conversation_id, user_id)) or True
        ),
    )
    monkeypatch.setattr(planner_routes, "planner_graph", FakeGraph())

    response = _client().delete(f"/api/planner/conversations/{thread_id}")

    assert response.status_code == 204
    assert deleted_threads == [thread_id]
    assert deleted_conversations == [(thread_id, "user-1")]


def test_delete_conversation_does_not_touch_another_users_checkpoint(monkeypatch) -> None:
    deleted_threads: list[str] = []

    class FakeCheckpointer:
        def delete_thread(self, value: str) -> None:
            deleted_threads.append(value)

    class FakeGraph:
        checkpointer = FakeCheckpointer()

    monkeypatch.setattr(planner_routes.chat_store, "get_conversation", lambda *_: None)
    monkeypatch.setattr(planner_routes, "planner_graph", FakeGraph())

    response = _client().delete(
        "/api/planner/conversations/another-users-thread"
    )

    assert response.status_code == 404
    assert deleted_threads == []


def test_map_locations_returns_found_and_unmatched_itinerary_places(monkeypatch) -> None:
    def geocode(place: str, destination: str):
        assert destination == "Mumbai"
        if place == "Gateway of India":
            return {"latitude": 18.922, "longitude": 72.834}
        return None

    monkeypatch.setattr(planner_routes, "_cached_geocode_place", geocode)

    response = _client().post(
        "/api/planner/map-locations",
        json={
            "destination": "Mumbai",
            "places": [
                {"day": 1, "name": "Gateway of India"},
                {"day": 2, "name": "Unlisted stop"},
            ],
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "locations": [
            {
                "day": 1,
                "name": "Gateway of India",
                "latitude": 18.922,
                "longitude": 72.834,
            }
        ],
        "notFound": ["Unlisted stop"],
        "lookupErrors": [],
    }


def test_map_locations_rejects_too_many_place_lookups() -> None:
    response = _client().post(
        "/api/planner/map-locations",
        json={
            "destination": "Mumbai",
            "places": [{"day": 1, "name": f"Stop {index}"} for index in range(13)],
        },
    )

    assert response.status_code == 422


def test_map_locations_logs_upstream_request_failures(caplog, monkeypatch) -> None:
    def fail_geocode(_place: str, _destination: str):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(planner_routes, "GEOAPIFY_API_KEY", "test-key")
    monkeypatch.setattr(planner_routes, "_cached_geocode_place", fail_geocode)

    response = _client().post(
        "/api/planner/map-locations",
        json={
            "destination": "Mumbai",
            "places": [{"day": 1, "name": "Gateway of India"}],
        },
    )

    assert response.status_code == 200
    assert response.json()["lookupErrors"] == ["Gateway of India"]
    assert "Geoapify map lookup failed (ConnectError)" in caplog.text


def test_map_locations_stops_after_nominatim_rate_limit(caplog, monkeypatch) -> None:
    requested_places: list[str] = []
    request = httpx.Request("GET", "https://nominatim.openstreetmap.org/search")
    response = httpx.Response(629, request=request, headers={"Retry-After": "30"})
    error = httpx.HTTPStatusError(
        "Nominatim rate limited the request.",
        request=request,
        response=response,
    )

    def rate_limited_geocode(place: str, _destination: str):
        requested_places.append(place)
        raise error

    monkeypatch.setattr(
        planner_routes, "_cached_geocode_place", rate_limited_geocode
    )

    result = _client().post(
        "/api/planner/map-locations",
        json={
            "destination": "Mumbai",
            "places": [
                {"day": 1, "name": "Gateway of India"},
                {"day": 1, "name": "Marine Drive"},
            ],
        },
    )

    assert result.status_code == 200
    assert requested_places == ["Gateway of India"]
    assert result.json()["lookupErrors"] == ["Gateway of India", "Marine Drive"]
    assert "HTTP 629 (Retry-After: 30)" in caplog.text


def test_geoapify_geocoding_uses_configured_key(monkeypatch) -> None:
    calls: list[tuple[str, dict, float]] = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            return {"results": [{"lat": 18.922, "lon": 72.834}]}

    def fake_get(url: str, params: dict, timeout: float) -> FakeResponse:
        calls.append((url, params, timeout))
        return FakeResponse()

    monkeypatch.setattr(planner_routes, "GEOAPIFY_API_KEY", "test-key")
    monkeypatch.setattr(planner_routes.httpx, "get", fake_get)

    coordinates = planner_routes._geocode_place("Gateway of India", "Mumbai")

    assert coordinates == {"latitude": 18.922, "longitude": 72.834}
    assert calls == [
        (
            "https://api.geoapify.com/v1/geocode/search",
            {
                "text": "Gateway of India, Mumbai",
                "format": "json",
                "limit": 1,
                "apiKey": "test-key",
            },
            8.0,
        )
    ]


def test_nominatim_remains_fallback_without_geoapify_key(monkeypatch) -> None:
    monkeypatch.setattr(planner_routes, "GEOAPIFY_API_KEY", None)
    monkeypatch.setattr(
        planner_routes,
        "_nominatim_geocode_place",
        lambda place, destination: {
            "latitude": 18.922,
            "longitude": 72.834,
        },
    )

    coordinates = planner_routes._geocode_place("Gateway of India", "Mumbai")

    assert coordinates == {"latitude": 18.922, "longitude": 72.834}
