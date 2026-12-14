from typing import Any, TypedDict
from langgraph.graph import MessagesState


class TravelState(MessagesState):
    user_id: str
    user_query: str
    start_date_override: str | None
    accommodation_booking_status: str
    accommodation_price_status: str
    accommodation_price_inr: float | None
    accommodation_price_text: str | None
    unsupported_budget_currency: str | None

    supervisor_decision: dict[str, Any] | None

    transport_options: list[dict] = []
    flight_schedules: list[dict] = []
    selected_transport: str = ""
    transport_meta: dict = {}
    flight_results: str = ""

    hotel_options: list[dict] = []
    selected_hotel: str | None = None
    hotel_meta: dict = {}
    hotel_results: str = ""

    weather: dict = {}
    weather_results: str = ""

    budget: dict = {}
    budget_results: str = ""
    budget_mode: str = "legacy"

    itinerary_days: list[dict] = []
    entry_fees: list[dict] = []
    daily_costs: dict = {}
    itinerary: str = ""

    plan: dict = {}
    critic_findings: list[dict] = []
    approval_request: str = ""
    final_response: str = ""

    needs_clarification: bool = False
    clarifying_questions: list[str] = []

    revision_count: int = 0
    revision_feedback: str = ""
    human_feedback: str = ""
    approved: bool = False
    request_confirmed: bool = False

    warnings: list[str] = []
    assumptions: list[str] = []

    llm_calls: int = 0
    research_calls: int = 0
    used_tavily: bool = False
    used_aviationstack: bool = False

    trip_constraints: dict = {}
    trip_spec: dict = {}
    parsed_request: dict = {}
    selected_agents: list[str] = []
    supervisor_reasoning: str = ""