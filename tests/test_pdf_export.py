from datetime import date, timedelta

import pdf
from models import (
    BudgetBreakdown,
    FlightOption,
    FlightSchedule,
    HotelOption,
    HotelTier,
    ItineraryDay,
    ItineraryStop,
    Plan,
    TransportMode,
    TransportOption,
    TripSpec,
    TravelPreference,
    WeatherSummary,
)


def _plan() -> Plan:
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
        budget_inr=25000,
        preference=TravelPreference.BALANCED,
    )
    return Plan(
        spec=spec,
        flight_schedules=[
            FlightSchedule(
                flight_date=start,
                flight_number="EA100",
                airline="Example Air",
                departure_iata="DEL",
                departure_time=f"{start.isoformat()}T09:00:00+00:00",
                arrival_iata="BOM",
                arrival_time=f"{start.isoformat()}T11:00:00+00:00",
                aircraft="Airbus A320",
            )
        ],
        transports=[
            TransportOption(
                mode=TransportMode.FLIGHT,
                label="Flight",
                details=FlightOption(
                    airline="Example Air",
                    flight_number="EA100",
                    departure="Delhi",
                    arrival="Mumbai",
                    duration_minutes=120,
                    price_inr=5000,
                    source_url="https://example.com/flight",
                ),
                cost_inr=10000,
                cost_per_traveller_inr=5000,
                source_url="https://example.com/flight",
                recommended=True,
            )
        ],
        hotels=[
            HotelOption(
                name="Example Hotel",
                area="Central Mumbai",
                tier=HotelTier.MID,
                nightly_inr=3000,
                total_inr=3000,
                source_url="https://example.com/hotel",
            )
        ],
        selected_transport="Flight",
        selected_hotel="Example Hotel",
        weather=WeatherSummary(
            city="Mumbai",
            available=False,
            note="Forecast unavailable for these dates.",
        ),
        itinerary=[
            ItineraryDay(
                day=1,
                date=start,
                stops=[
                    ItineraryStop(
                        name="Gateway of India",
                        canonical="gateway of india",
                        type="attraction",
                        entry_fee_inr=0,
                        source_url="https://example.com/attraction",
                    )
                ],
            )
        ],
        budget=BudgetBreakdown(
            transport_inr=10000,
            hotel_inr=3000,
            estimated_total_inr=13000,
            feasible=True,
            missing=[],
        ),
    )


def test_pdf_build_uses_current_plan_model_fields():
    result = pdf.build_pdf(_plan())

    assert result.startswith(b"%PDF")
    assert len(result) > 1000
