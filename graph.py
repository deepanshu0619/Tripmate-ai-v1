import os
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph

from agents import (
    budget_agent,
    final_response_agent,
    flight_agent,
    hotel_agent,
    human_approval_agent,
    itinerary_agent,
    route_after_approval,
    route_after_budget,
    route_after_flight,
    route_after_hotel,
    route_after_itinerary,
    route_after_supervisor,
    route_after_trip_confirmation,
    route_after_weather,
    supervisor_agent,
    trip_confirmation_agent,
    weather_agent,
)
from config import DATABASE_URL
from state import TravelState

_connection = None


def build_graph(checkpointer=None, use_postgres: bool = True):
    graph = StateGraph(TravelState)

    graph.add_node("supervisor", supervisor_agent)
    graph.add_node("flight_agent", flight_agent)
    graph.add_node("hotel_agent", hotel_agent)
    graph.add_node("weather_agent", weather_agent)
    graph.add_node("itinerary_agent", itinerary_agent)
    graph.add_node("budget_agent", budget_agent)
    graph.add_node("trip_confirmation", trip_confirmation_agent)
    graph.add_node("human_approval", human_approval_agent)
    graph.add_node("final_response", final_response_agent)

    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges("supervisor", route_after_supervisor)
    graph.add_conditional_edges("trip_confirmation", route_after_trip_confirmation)
    graph.add_conditional_edges("flight_agent", route_after_flight)
    graph.add_conditional_edges("hotel_agent", route_after_hotel)
    graph.add_conditional_edges("weather_agent", route_after_weather)
    graph.add_conditional_edges("budget_agent", route_after_budget)
    graph.add_conditional_edges("itinerary_agent", route_after_itinerary)
    graph.add_conditional_edges("human_approval", route_after_approval)
    graph.add_edge("final_response", END)

    if checkpointer is None:
        global _connection
        if use_postgres and DATABASE_URL:
            try:
                import psycopg
                _connection = psycopg.connect(DATABASE_URL, autocommit=True)
                checkpointer = PostgresSaver(_connection)
                checkpointer.setup()
            except Exception as exc:
                print(f"Postgres checkpointer unavailable, using memory: {exc}")
                checkpointer = MemorySaver()
        else:
            checkpointer = MemorySaver()

    return graph.compile(checkpointer=checkpointer)


app = None if os.getenv("TRIPMATE_NO_APP") == "1" else build_graph()