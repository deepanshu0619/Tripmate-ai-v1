"""PDF export for the current plan using reportlab."""

from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from formatting import inr
from models import BusOption, FlightOption, Plan, TrainOption, TransportOption


def _money(value: float | None) -> str:
    return inr(value).replace("₹", "Rs ") if value is not None else "unavailable"


def _duration(minutes: int | None) -> str:
    if minutes is None:
        return "not stated"
    return f"{minutes // 60}h {minutes % 60:02d}m"


def _transport_duration(option: TransportOption) -> str:
    details = option.details
    if isinstance(details, (FlightOption, TrainOption, BusOption)):
        minutes = details.duration_minutes
    elif isinstance(details, dict):
        minutes = details.get("duration_minutes")
    else:
        minutes = None
    return _duration(minutes if isinstance(minutes, int) else None)


def _para(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text).replace("₹", "Rs ")), style)


def _table(data: list[list[str]], widths: list[float], header: bool = True) -> Table:
    table = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    commands = [
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9c9c9")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        commands.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f0ece3")))
        commands.append(("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"))
    table.setStyle(TableStyle(commands))
    return table


def build_pdf(plan: Plan) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"TripMate plan - {plan.spec.destination}",
    )

    styles = getSampleStyleSheet()
    title = ParagraphStyle("TripTitle", parent=styles["Title"], fontSize=17, spaceAfter=6)
    heading = ParagraphStyle("TripHeading", parent=styles["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("TripBody", parent=styles["BodyText"], fontSize=9, leading=12)
    small = ParagraphStyle("TripSmall", parent=body, fontSize=8, textColor=colors.HexColor("#555555"))

    spec = plan.spec
    story: list = []
    story.append(_para(f"{spec.days}-day trip to {spec.destination} from {spec.origin}", title))
    story.append(
        _para(
            f"{spec.start_date.isoformat()} to {spec.end_date.isoformat()} ({spec.days} days, "
            f"{spec.nights} nights) | {spec.travellers} traveller(s) | {spec.preference.value}",
            body,
        )
    )
    if spec.budget_inr is not None:
        story.append(_para(f"Budget: {_money(spec.budget_inr)}", body))
    story.append(Spacer(1, 4))

    story.append(_para("Transport comparison", heading))
    rows = [["Option", "Total", "Per traveller", "Duration", "Recommended"]]
    for option in plan.transports:
        rows.append(
            [
                option.label,
                _money(option.cost_inr),
                _money(option.cost_per_traveller_inr),
                _transport_duration(option),
                "Yes" if option.recommended else "No",
            ]
        )
    if plan.transports:
        story.append(_table(rows, [90, 70, 70, 70, 70]))
        selected = next((option for option in plan.transports if option.recommended), None)
        if selected is not None:
            story.append(_para(f"Selected: {selected.label}.", small))
        story.append(_para("Fares are taken from the linked sources and can change; confirm before booking.", small))
    else:
        story.append(_para("No verified transport fare was found for this route.", body))

    if plan.flight_schedules:
        story.append(_para("Scheduled flights (AviationStack)", heading))
        rows = [["Flight", "Airline", "Date", "Departure", "Arrival"]]
        for flight in plan.flight_schedules:
            departure = " ".join(
                part
                for part in (flight.departure_iata, flight.departure_time)
                if part
            )
            arrival = " ".join(
                part for part in (flight.arrival_iata, flight.arrival_time) if part
            )
            rows.append(
                [
                    flight.flight_number,
                    flight.airline or "Not listed",
                    flight.flight_date.isoformat(),
                    departure,
                    arrival,
                ]
            )
        story.append(_table(rows, [28, 42, 26, 39, 39]))
        story.append(
            _para(
                "Schedule details only; AviationStack does not provide fare quotes. "
                "Confirm schedules with the airline before booking.",
                small,
            )
        )

    story.append(_para("Places to stay", heading))
    rows = [["Option", "Area", "Tier", "Nightly", "Nights", "Total"]]
    for hotel in plan.hotels:
        rows.append(
            [
                hotel.name + (" (selected)" if hotel.name == plan.selected_hotel else ""),
                hotel.area,
                hotel.tier,
                _money(hotel.nightly_inr),
                str(spec.nights),
                _money(hotel.total_inr),
            ]
        )
    if plan.hotels:
        story.append(_table(rows, [120, 90, 50, 60, 70, 60]))
        story.append(_para("Nightly prices are taken from the linked sources; confirm availability for your dates.", small))
    else:
        story.append(_para("No hotel with a stated nightly price and source URL was found.", body))

    story.append(_para("Day-by-day plan", heading))
    for day in plan.itinerary:
        header = f"Day {day.day} - {day.date.isoformat()}"
        story.append(_para(header, body))
        if not day.stops:
            story.append(_para("- No verified stop for this day.", body))
        for stop in day.stops:
            details = []
            if stop.scheduled_start:
                details.append(stop.scheduled_start)
            if stop.visit_duration_minutes:
                details.append(f"allow {stop.visit_duration_minutes} min")
            if stop.area_group:
                details.append(f"area approx. {stop.area_group}")
            if stop.travel_minutes_from_previous:
                details.append(f"~{stop.travel_minutes_from_previous} min travel")
            if stop.opening_hours:
                details.append(f"hours: {stop.opening_hours}")
            elif stop.scheduled_start:
                details.append("confirm opening hours")
            if stop.entry_fee_inr is None:
                fee = "fee not verified"
            elif stop.entry_fee_inr <= 0:
                fee = "free (verified)"
            elif stop.entry_fee_is_estimate:
                fee = f"{_money(stop.entry_fee_inr)} per person (estimate)"
            else:
                fee = f"{_money(stop.entry_fee_inr)} (verified)"
            schedule = f" ({'; '.join(details)})" if details else ""
            story.append(_para(f"- {stop.name}{schedule}: {fee}", body))
        story.append(Spacer(1, 2))

    story.append(_para("Budget", heading))
    budget_status = plan.budget.budget_status
    budget_difference = plan.budget.budget_difference_inr
    minimum_over_budget = plan.budget.minimum_over_budget_inr
    if budget_status == "no_budget" and spec.budget_inr is not None:
        budget_difference = round(
            spec.budget_inr - plan.budget.estimated_total_inr, 2
        )
        if budget_difference < 0:
            budget_status = "over_budget"
            minimum_over_budget = abs(budget_difference)
        elif plan.budget.missing:
            budget_status = "incomplete"
        else:
            budget_status = "within_budget"
    rows = [["Item", "Amount", "Basis"]]
    for label, amount, basis in (
        ("Transport", plan.budget.transport_inr, "source-found fare; may change"),
        ("Hotel", plan.budget.hotel_inr, "source-found rate; may change"),
        ("Entry fees", plan.budget.entry_fees_inr, "includes estimates for unpriced stops"),
        ("Food", plan.budget.food_inr, "estimate"),
        ("Local transport", plan.budget.local_transport_inr, "estimate"),
    ):
        if amount is not None:
            rows.append([label, _money(amount), basis])
    if plan.budget.mode == "modular":
        rows.append(["Base cost", _money(plan.budget.base_total_inr), ""])
        rows.append(
            [
                f"Contingency ({plan.budget.contingency_rate:.0%})",
                _money(plan.budget.contingency_inr),
                "estimate",
            ]
        )
    total_label = (
        "Estimated subtotal (incomplete)"
        if plan.budget.missing
        else "Estimated trip total"
    )
    rows.append([total_label, _money(plan.budget.estimated_total_inr), ""])
    story.append(_table(rows, [140, 70, 240]))
    if budget_status == "over_budget":
        story.append(_para("Budget status: OVER BUDGET", body))
        if budget_difference is not None:
            story.append(
                _para(
                    "Budget difference (user budget - estimated total): "
                    f"{_money(budget_difference)}",
                    small,
                )
            )
        if minimum_over_budget is not None:
            overrun_label = (
                "Minimum known amount over budget"
                if plan.budget.missing
                else "Amount over budget"
            )
            story.append(
                _para(
                    f"{overrun_label}: {_money(minimum_over_budget)}",
                    small,
                )
            )
        if plan.budget.missing:
            story.append(
                _para(
                    "Known costs already exceed the budget; missing prices can increase the overrun.",
                    small,
                )
            )
        for driver in plan.budget.cost_drivers:
            story.append(_para(f"- Largest cost contributor: {driver}", small))
    elif budget_status == "within_budget":
        story.append(_para("Budget status: Within Budget", body))
        if budget_difference is not None:
            story.append(
                _para(
                    "Budget difference (remaining): "
                    f"{_money(budget_difference)}",
                    small,
                )
            )
    elif budget_status == "incomplete":
        story.append(_para("Budget status: Incomplete estimate", body))
        if budget_difference is not None:
            story.append(
                _para(
                    "Difference on known subtotal: "
                    f"{_money(budget_difference)} remaining; "
                    "unknown prices could change this result.",
                    small,
                )
            )
    else:
        story.append(_para("Budget status: No budget provided", body))
    for estimate in plan.budget.estimates:
        story.append(_para(f"- {estimate}", small))
    for note in plan.budget.pricing_notes:
        story.append(_para(f"- Price status: {note}", small))
    story.append(
        _para(
            "Planning estimate only; actual prices, hours, and travel conditions can vary.",
            small,
        )
    )
    for gap in plan.budget.missing:
        story.append(_para(f"- Missing: {gap}", small))
    for alternative in plan.budget.alternatives:
        story.append(_para(f"- Cheaper researched alternative: {alternative}", small))
    for recommendation in plan.budget.recommendations:
        story.append(_para(f"- Recommendation: {recommendation}", small))
    if plan.budget.recommendation_explanation:
        story.append(_para(plan.budget.recommendation_explanation, small))

    story.append(_para("Weather", heading))
    if plan.weather.available:
        story.append(_para(plan.weather.note, body))
        for day in plan.weather.days:
            temp = f"{day.temperature_c:.0f}C, " if day.temperature_c is not None else ""
            story.append(_para(f"{day.date.isoformat()}: {temp}{day.condition}", body))
    else:
        story.append(_para(plan.weather.note or "No forecast available for these dates.", body))

    if plan.warnings:
        story.append(_para("Checks and warnings", heading))
        for warning in plan.warnings:
            story.append(_para(f"- {warning}", small))

    sources: list[str] = []
    for option in plan.transports:
        if option.source_url and option.source_url not in sources:
            sources.append(option.source_url)
    for hotel in plan.hotels:
        if hotel.source_url and hotel.source_url not in sources:
            sources.append(hotel.source_url)
    for day in plan.itinerary:
        for stop in day.stops:
            if stop.source_url and stop.source_url not in sources:
                sources.append(stop.source_url)
    if sources:
        story.append(_para("Sources", heading))
        for url in sources:
            story.append(_para(url, small))

    doc.build(story)
    return buffer.getvalue()


def pdf_filename(plan: Plan) -> str:
    return f"tripmate-{plan.spec.destination_key}-{plan.spec.start_date.isoformat()}.pdf"
