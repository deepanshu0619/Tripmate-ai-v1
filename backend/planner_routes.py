from __future__ import annotations

import logging
import threading
import time
import uuid
from contextlib import contextmanager
from functools import lru_cache
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response, status
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from pydantic import BaseModel, Field

import chat_store
import pdf
from backend.auth_routes import get_current_user
from config import GEOAPIFY_API_KEY
from graph import app as planner_graph
from models import Plan

router = APIRouter(prefix="/api/planner", tags=["planner"])
travel_router = APIRouter(tags=["planner-compat"])
logger = logging.getLogger(__name__)
_GEOCODE_LOCK = threading.Lock()
_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, tuple[threading.Lock, int]] = {}
_LAST_GEOCODE_REQUEST = 0.0
_GEOCODE_MIN_INTERVAL_SECONDS = 2.0
_GEOCODE_USER_AGENT = (
    "TripMatePlanner/1.0 (+https://github.com/deepanshu0619/Tripmate-ai-v1)"
)


class PlanRequest(BaseModel):
    query: str = Field(min_length=1, max_length=10_000)
    budget_mode: Literal["legacy", "modular"] = "legacy"


class TravelRequest(PlanRequest):
    pass


class ApprovalRequest(BaseModel):
    approved: bool
    feedback: str = Field(default="", max_length=4_000)


class PlaceLookup(BaseModel):
    day: int = Field(ge=1, le=60)
    name: str = Field(min_length=1, max_length=200)


class GeocodeRequest(BaseModel):
    destination: str = Field(min_length=1, max_length=120)
    places: list[PlaceLookup] = Field(min_length=1, max_length=12)


def _nominatim_geocode_place(place: str, destination: str) -> dict[str, Any] | None:
    global _LAST_GEOCODE_REQUEST
    with _GEOCODE_LOCK:
        wait_seconds = _GEOCODE_MIN_INTERVAL_SECONDS - (
            time.monotonic() - _LAST_GEOCODE_REQUEST
        )
        if wait_seconds > 0:
            time.sleep(wait_seconds)
        _LAST_GEOCODE_REQUEST = time.monotonic()
        response = httpx.get(
            "https://nominatim.openstreetmap.org/search",
            params={
                "q": f"{place}, {destination}",
                "format": "jsonv2",
                "limit": 1,
            },
            headers={
                "User-Agent": _GEOCODE_USER_AGENT,
                "Referer": "https://github.com/deepanshu0619/Tripmate-ai-v1",
            },
            timeout=8.0,
        )
    response.raise_for_status()
    matches = response.json()
    if not matches:
        return None
    match = matches[0]
    latitude = float(match["lat"])
    longitude = float(match["lon"])
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("Geocoding provider returned invalid coordinates.")
    return {
        "latitude": latitude,
        "longitude": longitude,
    }


def _geoapify_geocode_place(
    place: str, destination: str
) -> dict[str, Any] | None:
    response = httpx.get(
        "https://api.geoapify.com/v1/geocode/search",
        params={
            "text": f"{place}, {destination}",
            "format": "json",
            "limit": 1,
            "apiKey": GEOAPIFY_API_KEY,
        },
        timeout=8.0,
    )
    response.raise_for_status()
    response_data = response.json()
    if not isinstance(response_data, dict):
        raise ValueError("Geoapify returned an invalid response.")
    results = response_data.get("results")
    if not isinstance(results, list):
        raise ValueError("Geoapify returned an invalid results list.")
    if not results:
        return None
    result = results[0]
    latitude = float(result["lat"])
    longitude = float(result["lon"])
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("Geoapify returned invalid coordinates.")
    return {
        "latitude": latitude,
        "longitude": longitude,
    }


def _geocode_place(place: str, destination: str) -> dict[str, Any] | None:
    if GEOAPIFY_API_KEY:
        return _geoapify_geocode_place(place, destination)
    return _nominatim_geocode_place(place, destination)


@lru_cache(maxsize=512)
def _cached_geocode_place(place: str, destination: str) -> dict[str, Any] | None:
    return _geocode_place(place, destination)


def _conversation_or_404(conversation_id: str, user_id: str) -> dict[str, Any]:
    conversation = chat_store.get_conversation(conversation_id, user_id)
    if not conversation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    return conversation


def _response_from_state(
    values: dict[str, Any], interrupt: dict[str, Any] | None = None
) -> dict[str, Any]:
    interrupt = interrupt or {}
    plan = values.get("plan") or interrupt.get("plan")
    budget = plan.get("budget") if isinstance(plan, dict) else {}
    if not isinstance(budget, dict):
        budget = {}
    awaiting_approval = bool(interrupt)
    needs_clarification = bool(values.get("needs_clarification"))
    spec = values.get("trip_spec") or values.get("parsed_request") or (
        plan.get("spec") if isinstance(plan, dict) else {}
    )
    if not isinstance(spec, dict):
        spec = {}
    budget_status = budget.get("budget_status")
    if awaiting_approval:
        if interrupt.get("approval_type") == "trip_confirmation":
            stage = "confirmation"
            text = interrupt.get("confirmation_summary", "")
        else:
            stage = "draft"
            text = interrupt.get("draft_itinerary") or values.get("approval_request", "")
    elif needs_clarification:
        stage = "clarification"
        text = values.get("final_response") or values.get("approval_request", "")
    else:
        stage = "final"
        text = values.get("final_response") or values.get("approval_request", "")

    return {
        "stage": stage,
        "text": text,
        "plan": plan,
        "awaitingApproval": awaiting_approval,
        "budgetMode": values.get("budget_mode") or budget.get("mode") or "legacy",
        "accommodation": {
            "bookingStatus": spec.get(
                "accommodation_booking_status",
                values.get("accommodation_booking_status", "unspecified"),
            ),
            "priceStatus": (
                plan.get("accommodation_price_status")
                if isinstance(plan, dict)
                else None
            )
            or spec.get(
                "accommodation_price_status",
                values.get("accommodation_price_status", "unknown"),
            ),
            "priceInr": spec.get(
                "accommodation_price_inr",
                values.get("accommodation_price_inr"),
            ),
            "reportedPrice": spec.get(
                "accommodation_price_text",
                values.get("accommodation_price_text"),
            ),
        },
        "budgetStatus": budget_status,
    }


def _result_response(result: dict[str, Any]) -> dict[str, Any]:
    interrupts = result.get("__interrupt__", [])
    interrupt = interrupts[0].value if interrupts else None
    return _response_from_state(result, interrupt)


def _graph():
    if planner_graph is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The planner service is unavailable.",
        )
    return planner_graph


@contextmanager
def _serialized_thread(thread_id: str):
    with _THREAD_LOCKS_GUARD:
        lock, references = _THREAD_LOCKS.get(thread_id, (threading.Lock(), 0))
        _THREAD_LOCKS[thread_id] = (lock, references + 1)
    lock.acquire()
    try:
        yield
    finally:
        lock.release()
        with _THREAD_LOCKS_GUARD:
            current_lock, references = _THREAD_LOCKS[thread_id]
            if references == 1:
                del _THREAD_LOCKS[thread_id]
            else:
                _THREAD_LOCKS[thread_id] = (current_lock, references - 1)


def _run_new_plan(
    query: str, budget_mode: str, user: dict[str, Any]
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    conversation_id = f"{user['id']}_{uuid.uuid4().hex[:8]}"
    initial_state = {
        "messages": [HumanMessage(content=query)],
        "user_id": user["id"],
        "user_query": query,
        "start_date_override": None,
        "budget_mode": budget_mode,
        "flight_results": "",
        "hotel_results": "",
        "weather_results": "",
        "budget_results": "",
        "itinerary": "",
        "final_response": "",
        "llm_calls": 0,
        "research_calls": 0,
        "revision_count": 0,
    }
    with _serialized_thread(conversation_id):
        result = _graph().invoke(
            initial_state,
            config={"configurable": {"thread_id": conversation_id}},
        )
    response = _result_response(result)
    chat_store.ensure_conversation(conversation_id, user["id"], query)
    chat_store.add_message(conversation_id, "user", query)
    chat_store.add_message(
        conversation_id,
        "assistant",
        response["text"] or result.get("supervisor_reasoning", ""),
        {"stage": response["stage"], "agents": result.get("selected_agents", [])},
    )
    return conversation_id, result, response


@router.get("/conversations")
def list_planner_conversations(
    user: dict[str, Any] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return chat_store.list_conversations(user["id"])


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_planner_conversation(
    conversation_id: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> Response:
    with _serialized_thread(conversation_id):
        _conversation_or_404(conversation_id, user["id"])
        graph = _graph()
        graph.checkpointer.delete_thread(conversation_id)
        if not chat_store.delete_conversation(conversation_id, user["id"]):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found.",
            )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/map-locations")
def get_map_locations(
    payload: GeocodeRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    locations = []
    not_found = []
    lookup_errors = []
    provider = "Geoapify" if GEOAPIFY_API_KEY else "Nominatim"
    destination = payload.destination.strip()
    for index, place in enumerate(payload.places):
        name = place.name.strip()
        try:
            coordinates = _cached_geocode_place(name, destination)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            if isinstance(exc, httpx.HTTPStatusError):
                logger.warning(
                    "%s map lookup failed with HTTP %s (Retry-After: %s).",
                    provider,
                    exc.response.status_code,
                    exc.response.headers.get("Retry-After", "not provided"),
                )
            else:
                logger.warning(
                    "%s map lookup failed (%s).",
                    provider,
                    type(exc).__name__,
                )
            lookup_errors.append(name)
            if (
                isinstance(exc, httpx.HTTPStatusError)
                and exc.response.status_code in {429, 629}
            ):
                lookup_errors.extend(
                    pending.name.strip()
                    for pending in payload.places[index + 1 :]
                    if pending.name.strip()
                )
                break
            continue
        if coordinates is None:
            not_found.append(name)
            continue
        locations.append({"day": place.day, "name": name, **coordinates})
    return {
        "locations": locations,
        "notFound": not_found,
        "lookupErrors": lookup_errors,
    }


@router.post("/plan")
def create_plan(
    payload: PlanRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    query = payload.query.strip()
    if not query:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Enter a travel request first.",
        )
    conversation_id, _, response = _run_new_plan(
        query, payload.budget_mode, user
    )
    return {"conversationId": conversation_id, **response}


@travel_router.post("/api/travel")
def create_legacy_travel(
    payload: TravelRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    query = payload.query.strip()
    if not query:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Enter a travel request first.",
        )
    thread_id, state, response = _run_new_plan(query, payload.budget_mode, user)
    return {
        **response,
        "conversationId": thread_id,
        "thread_id": thread_id,
        "answer": response["text"],
        "flight_results": state.get("flight_results", ""),
        "hotel_results": state.get("hotel_results", ""),
        "itinerary": state.get("itinerary", ""),
        "llm_calls": int(state.get("llm_calls", 0)),
    }


@router.get("/conversations/{conversation_id}")
def get_planner_conversation(
    conversation_id: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    conversation = _conversation_or_404(conversation_id, user["id"])
    with _serialized_thread(conversation_id):
        snapshot = _graph().get_state(
            {"configurable": {"thread_id": conversation_id}}
        )
    interrupt = None
    for task in snapshot.tasks:
        if task.interrupts:
            interrupt = task.interrupts[0].value
            break
    response = _response_from_state(snapshot.values, interrupt)
    messages = chat_store.get_messages(conversation_id)
    return {
        "conversation": conversation,
        "messages": messages,
        **response,
    }


@router.post("/conversations/{conversation_id}/approval")
def submit_approval(
    conversation_id: str,
    payload: ApprovalRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    _conversation_or_404(conversation_id, user["id"])
    feedback = payload.feedback.strip()
    with _serialized_thread(conversation_id):
        snapshot = _graph().get_state(
            {"configurable": {"thread_id": conversation_id}}
        )
        approval_type = None
        for task in snapshot.tasks:
            if task.interrupts:
                approval_type = task.interrupts[0].value.get("approval_type")
                break
        if approval_type is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This conversation is no longer waiting for a response.",
            )
        result = _graph().invoke(
            Command(
                resume={
                    "approved": payload.approved,
                    "feedback": feedback,
                }
            ),
            config={"configurable": {"thread_id": conversation_id}},
        )
    if approval_type == "trip_confirmation":
        user_message = (
            "Confirmed trip details."
            if payload.approved
            else "Trip details not confirmed; user will update the request."
        )
    elif payload.approved:
        user_message = "Approved the itinerary."
    else:
        user_message = f"Revise: {feedback}".strip()
    response = _result_response(result)
    chat_store.add_message(
        conversation_id,
        "user",
        user_message,
        {
            "stage": (
                "confirmation"
                if approval_type == "trip_confirmation"
                else "approval"
            ),
            "approved": payload.approved,
        },
    )
    if response["text"]:
        chat_store.add_message(
            conversation_id,
            "assistant",
            response["text"],
            {"stage": response["stage"]},
        )
    return {"conversationId": conversation_id, **response}


@router.get("/conversations/{conversation_id}/pdf")
def download_plan_pdf(
    conversation_id: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> Response:
    _conversation_or_404(conversation_id, user["id"])
    with _serialized_thread(conversation_id):
        snapshot = _graph().get_state(
            {"configurable": {"thread_id": conversation_id}}
        )
    plan_data = snapshot.values.get("plan")
    if not plan_data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No plan is available to export.",
        )
    plan = Plan.model_validate(plan_data)
    filename = pdf.pdf_filename(plan)
    return Response(
        content=pdf.build_pdf(plan),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
