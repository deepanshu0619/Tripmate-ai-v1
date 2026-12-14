from datetime import date, datetime
from enum import Enum
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, model_validator


class TravelPreference(str, Enum):
    CHEAPEST = "cheapest"
    FASTEST = "fastest"
    COMFORT = "comfort"
    BALANCED = "balanced"


class TransportMode(str, Enum):
    FLIGHT = "flight"
    TRAIN = "train"
    BUS = "bus"
    CAR = "car"


class HotelTier(str, Enum):
    BUDGET = "budget"
    MID = "mid"
    LUXURY = "luxury"


class FlightOption(BaseModel):
    airline: str
    flight_number: str
    departure: str
    arrival: str
    duration_minutes: int
    price_inr: float
    source_url: str


class FlightSchedule(BaseModel):
    flight_date: date
    flight_number: str
    airline: str | None = None
    departure_iata: str
    departure_time: str | None = None
    arrival_iata: str
    arrival_time: str | None = None
    aircraft: str | None = None


class TrainOption(BaseModel):
    train_name: str
    train_number: str
    departure: str
    arrival: str
    duration_minutes: int
    price_inr: float
    source_url: str
    class_type: str


class BusOption(BaseModel):
    operator: str
    departure: str
    arrival: str
    duration_minutes: int
    price_inr: float
    source_url: str


class TransportOption(BaseModel):
    mode: TransportMode
    label: str
    details: FlightOption | TrainOption | BusOption | dict
    cost_inr: float
    cost_per_traveller_inr: float
    source_url: str
    recommended: bool = False


class HotelOption(BaseModel):
    name: str
    area: str
    tier: HotelTier
    nightly_inr: float
    total_inr: float
    source_url: str
    amenities: list[str] = []
    original_nightly_amount: Optional[float] = None
    original_currency: Optional[str] = None
    exchange_rate_to_inr: Optional[float] = None
    exchange_rate_date: Optional[date] = None
    exchange_source: Optional[str] = None


class WeatherDay(BaseModel):
    date: date
    temperature_c: Optional[float] = None
    condition: str


class WeatherSummary(BaseModel):
    city: str
    available: bool
    note: str
    days: list[WeatherDay] = []


class ItineraryStop(BaseModel):
    name: str
    canonical: str
    type: str
    entry_fee_inr: Optional[float] = None
    entry_fee_is_estimate: bool = False
    source_url: Optional[str] = None
    notes: Optional[str] = None
    area_group: Optional[str] = None
    scheduled_start: Optional[str] = None
    visit_duration_minutes: Optional[int] = None
    travel_minutes_from_previous: Optional[int] = None
    opening_hours: Optional[str] = None


class ItineraryDay(BaseModel):
    day: int
    date: date
    stops: list[ItineraryStop] = []


class BudgetBreakdown(BaseModel):
    transport_inr: Optional[float] = None
    hotel_inr: Optional[float] = None
    entry_fees_inr: Optional[float] = None
    food_inr: Optional[float] = None
    local_transport_inr: Optional[float] = None
    estimated_total_inr: float
    mode: Literal["legacy", "modular"] = "legacy"
    base_total_inr: Optional[float] = None
    contingency_rate: float = 0
    contingency_inr: float = 0
    estimates: list[str] = []
    feasible: Optional[bool] = None
    budget_status: Literal[
        "within_budget", "over_budget", "incomplete", "no_budget"
    ] = "no_budget"
    budget_difference_inr: Optional[float] = None
    minimum_over_budget_inr: Optional[float] = None
    missing: list[str] = []
    pricing_notes: list[str] = []
    cost_drivers: list[str] = []
    alternatives: list[str] = []
    recommendations: list[str] = []
    recommendation_explanation: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def migrate_legacy_total(cls, values: Any) -> Any:
        if not isinstance(values, dict) or "verified_total_inr" not in values:
            return values

        values = values.copy()
        values.setdefault("estimated_total_inr", values.pop("verified_total_inr"))
        values["estimates"] = list(values.get("estimates", []))
        values["estimates"].append(
            "Legacy total retained; its cost categories have not been recalculated."
        )
        values["missing"] = list(values.get("missing", []))
        values["missing"].append("Legacy budget categories have not been recalculated.")
        values["feasible"] = None
        return values


class TripSpec(BaseModel):
    query: str
    origin: str
    destination: str
    origin_key: str
    destination_key: str
    start_date: date
    end_date: date
    days: int
    nights: int
    travellers: int
    budget_inr: Optional[float] = None
    unsupported_budget_currency: Optional[str] = None
    budget_original_amount: Optional[float] = None
    budget_original_currency: Optional[str] = None
    budget_conversion_status: Literal[
        "not_needed", "converted", "unavailable"
    ] = "not_needed"
    budget_exchange_rate: Optional[float] = None
    budget_exchange_rate_date: Optional[date] = None
    budget_exchange_source: Optional[str] = None
    preference: TravelPreference = TravelPreference.BALANCED
    special_preferences: list[str] = []
    accommodation_booking_status: Literal[
        "booked", "not_booked", "not_needed", "unspecified", "partial", "ambiguous"
    ] = "unspecified"
    accommodation_price_inr: Optional[float] = None
    accommodation_price_text: Optional[str] = None
    accommodation_price_status: Literal[
        "unknown", "user_reported_unverified"
    ] = "unknown"


class Plan(BaseModel):
    spec: TripSpec
    transports: list[TransportOption] = []
    flight_schedules: list[FlightSchedule] = []
    selected_transport: str = ""
    hotels: list[HotelOption] = []
    selected_hotel: Optional[str] = None
    weather: WeatherSummary
    itinerary: list[ItineraryDay] = []
    budget: BudgetBreakdown
    assumptions: list[str] = []
    warnings: list[str] = []
    used_tavily: bool = False
    used_aviationstack: bool = False
    accommodation_booking_status: Literal[
        "booked", "not_booked", "not_needed", "unspecified", "partial", "ambiguous"
    ] = "unspecified"
    accommodation_price_status: Literal[
        "unknown", "user_reported_unverified", "source_verified"
    ] = "unknown"


class ParsedRequest(BaseModel):
    origin: Optional[str] = None
    destination: Optional[str] = None
    travellers: Optional[int] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    days: Optional[int] = None
    nights: Optional[int] = None
    budget_inr: Optional[float] = None
    unsupported_budget_currency: Optional[str] = None
    budget_original_amount: Optional[float] = None
    budget_original_currency: Optional[str] = None
    budget_conversion_status: Literal[
        "not_needed", "converted", "unavailable"
    ] = "not_needed"
    budget_exchange_rate: Optional[float] = None
    budget_exchange_rate_date: Optional[str] = None
    budget_exchange_source: Optional[str] = None
    preference: Optional[TravelPreference] = None
    special_preferences: list[str] = []
    clarifying_questions: list[str] = []
    accommodation_booking_status: Literal[
        "booked", "not_booked", "not_needed", "unspecified", "partial", "ambiguous"
    ] = "unspecified"
    accommodation_price_inr: Optional[float] = None
    accommodation_price_text: Optional[str] = None
    accommodation_price_status: Literal[
        "unknown", "user_reported_unverified"
    ] = "unknown"


class SupervisorDecision(BaseModel):
    needs_flight: bool = True
    needs_hotel: bool = True
    needs_weather: bool = True
    needs_budget: bool = True
    needs_itinerary: bool = True
    reasoning: str = ""
    is_travel_request: bool = True
    rejection_reason: Optional[str] = None