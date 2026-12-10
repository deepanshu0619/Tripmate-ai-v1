# Tripmate-ai

A real-world multi-agent travel planner built with **LangGraph**, **LangChain**, **Groq**, and **MCP (Model Context Protocol)** tool servers. Enter a travel request and a supervisor agent routes it through specialist agents that research flights, hotels, weather, and budget, then produce a draft itinerary for **human approval** before delivering a final plan. A **Streamlit** UI drives the whole flow.

## Features

- **Supervisor routing** with an input guardrail that rejects non-travel requests.
- **Specialist agents**: flights (Aviationstack MCP), hotels (Tavily web search), weather (OpenWeather MCP), budget analysis, and itinerary planning.
- **Human-in-the-loop approval** using LangGraph `interrupt` — approve the draft or send feedback for revision.
- **Persistent threads** via a PostgreSQL checkpointer when `DATABASE_URL` is set.
- **Single-page Streamlit UI** with a session/thread manager.

## Architecture

```
                 +----------------+
   user query -> |   supervisor   |  (input guardrail + agent selection)
                 +-------+--------+
                         |
       conditional routing to selected agents, in order:
                         |
   flight_agent -> hotel_agent -> weather_agent -> budget_agent
                         |
                 itinerary_agent
                         |
                 human_approval  (LangGraph interrupt)
                         |
                 final_response -> END
```

Specialist agents call MCP tools:
- **flight_agent** -> `aviationstack` MCP server (airports, airlines)
- **hotel_agent** -> `tavily` MCP server (web search)
- **weather_agent** -> local `weather_mcp_server.py` (OpenWeather)

## Tech Stack

- **LangGraph** / **LangChain** for the agent graph and state
- **Groq** (`openai/gpt-oss-20b` by default) as the LLM
- **MCP** (Model Context Protocol) tool servers, via `langchain-mcp-adapters`
- **Streamlit** for the frontend
- **PostgreSQL** (psycopg + `langgraph-checkpoint-postgres`) for optional persistence
- **uv** to run the Aviationstack MCP server

## Project Structure

| File | Purpose |
| --- | --- |
| `frontend.py` | Streamlit app (UI + approval flow) |
| `graph.py` | Builds and compiles the LangGraph state machine |
| `state.py` | `TravelState` shared graph state |
| `agents.py` | Supervisor, specialist agents, guardrail, approval, final response |
| `config.py` | Loads env vars and constructs the LLM |
| `mcp_client.py` | Multi-server MCP client (Tavily, Aviationstack, Weather) |
| `weather_mcp_server.py` | Local FastMCP weather server (OpenWeather API) |
| `requirements.txt` | Python dependencies |

## Prerequisites

- Python 3.11+ (developed on 3.13)
- [`uv`](https://docs.astral.sh/uv/) installed (used to launch the Aviationstack MCP server)
- API keys: Groq, Tavily, Aviationstack, OpenWeather
- (Optional) PostgreSQL database for persistent threads

## Setup

1. **Clone the repo**

   ```bash
   git clone https://github.com/deepanshu0619/Tripmate-ai.git
   cd Tripmate-ai
   ```

2. **Fetch the Aviationstack MCP server**

   This dependency is a separate repository and is **not** included here (it is gitignored). Clone it into the project root so the folder is named `aviationstack-mcp`:

   ```bash
   git clone https://github.com/Pradumnasaraf/aviationstack-mcp.git aviationstack-mcp
   ```

3. **Create a virtual environment and install dependencies**

   ```bash
   python -m venv .venv
   # Windows
   .venv\Scripts\activate
   # macOS/Linux
   source .venv/bin/activate

   pip install -r requirements.txt
   ```

4. **Configure environment variables**

   Create a `.env` file in the project root:

   ```env
   GROQ_API_KEY=your_groq_key
   TAVILY_API_KEY=your_tavily_key
   AVIATION_STACK_API_KEY=your_aviationstack_key
   OPENWEATHER_API_KEY=your_openweather_key

   # Optional: enables PostgreSQL-backed thread persistence
   # DATABASE_URL=postgresql://user:password@localhost:5432/tripmate

   # Optional: override the default model
   # GROQ_MODEL=openai/gpt-oss-20b
   ```

   > `.env` is gitignored and is never committed. Do not hardcode keys in source files.

5. **Run the app**

   ```bash
   streamlit run frontend.py
   ```

   Then open the URL Streamlit prints (default `http://localhost:8501`).

## Environment Variables

| Variable | Required | Description |
| --- | --- | --- |
| `GROQ_API_KEY` | Yes | Groq API key for the LLM |
| `GROQ_MODEL` | No | Groq model id (default `openai/gpt-oss-20b`) |
| `TAVILY_API_KEY` | Yes | Tavily search key (hotel agent + Tavily MCP) |
| `AVIATION_STACK_API_KEY` | Yes | Aviationstack key (flight agent) |
| `OPENWEATHER_API_KEY` | Yes | OpenWeather key (weather agent) |
| `DATABASE_URL` | No | PostgreSQL URL; enables persistent checkpoints |

## Usage

1. Enter a **User ID** in the sidebar (a thread id is generated per session; use **New Thread** to start fresh).
2. Describe your trip, e.g. _"Plan a 7-day Japan trip under Rs. 2 lakh. I prefer budget hotels and no overnight flights."_
3. Click **Create Draft Plan**. The supervisor picks agents, then flights, hotels, weather, and budget are gathered.
4. Review each section and the **Draft Itinerary**.
5. Approve, or choose _No, revise it_ and add feedback.
6. The **Final Travel Plan** is generated.

## Notes & Limitations

- If `DATABASE_URL` is not set, the graph runs without a checkpointer; thread state is not persisted across process restarts.
- The Aviationstack MCP server is a third-party project cloned separately (see Setup step 2) and is excluded from this repository.
- Agents use small truncation windows (e.g. MCP tool output is sliced) to keep prompts within model limits; outputs are guidance, not live bookings or prices.

## License

Add a license of your choice if you plan to distribute this project.
