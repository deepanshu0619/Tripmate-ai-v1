from datetime import date, datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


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
    source_url: Optional[str] = None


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
    verified_total_inr: float
    feasible: Optional[bool] = None
    missing: list[str] = []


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
    preference: TravelPreference = TravelPreference.BALANCED
    special_preferences: list[str] = []


class Plan(BaseModel):
    spec: TripSpec
    transports: list[TransportOption] = []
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


class ParsedRequest(BaseModel):
    origin: Optional[str] = None
    destination: Optional[str] = None
    travellers: Optional[int] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    days: Optional[int] = None
    nights: Optional[int] = None
    budget_inr: Optional[float] = None
    preference: Optional[TravelPreference] = None
    special_preferences: list[str] = []
    clarifying_questions: list[str] = []


class SupervisorDecision(BaseModel):
    needs_flight: bool = True
    needs_hotel: bool = True
    needs_weather: bool = True
    needs_budget: bool = True
    needs_itinerary: bool = True
    reasoning: str = ""
    is_travel_request: bool = True
    rejection_reason: Optional[str] = None