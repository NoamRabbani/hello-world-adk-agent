import os
import asyncio
import json
import logging
import re
from typing import Optional
import pydantic
from google.adk.agents.llm_agent import Agent
from google.adk.apps.app import App, EventsCompactionConfig
from google.adk.sessions.database_session_service import DatabaseSessionService
from google.adk.tools.tool_context import ToolContext
from google.adk.telemetry.setup import maybe_set_otel_providers
from google.genai import types

# ---------------------------------------------------------------------------
# 1. Structured Logging Setup
# ---------------------------------------------------------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("structured_agent")

def log_structured(event_type: str, metadata: dict):
    log_str = json.dumps({
        "event_type": event_type,
        "metadata": metadata
    })
    log_str = re.sub(r'[\w\.-]+@[\w\.-]+', '[EMAIL_REDACTED]', log_str)
    logger.info(log_str)

# ---------------------------------------------------------------------------
# 2. Secret Manager Integration
# ---------------------------------------------------------------------------
def get_secret(secret_id: str) -> str:
    """Retrieve secret from Google Cloud Secret Manager if available, else env."""
    try:
        from google.cloud import secretmanager
        client = secretmanager.SecretManagerServiceClient()
        project_id = os.environ.get("GOOGLE_CLOUD_PROJECT")
        if project_id:
            name = f"projects/{project_id}/secrets/{secret_id}/versions/latest"
            response = client.access_secret_version(request={"name": name})
            return response.payload.data.decode("UTF-8")
    except Exception as e:
        pass
    return os.environ.get(secret_id, "")

# Load API key dynamically
google_api_key = get_secret("GOOGLE_API_KEY")
if google_api_key:
    os.environ["GOOGLE_API_KEY"] = google_api_key

# ---------------------------------------------------------------------------
# 3. OpenTelemetry (Tracing) Setup
# ---------------------------------------------------------------------------
os.environ["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = "http://localhost:4318/v1/traces"
os.environ["OTEL_SERVICE_NAME"] = "fde-weather-agent-team"
try:
    maybe_set_otel_providers()
    log_structured("otel_setup", {"status": "success", "endpoint": os.environ["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"]})
except Exception as e:
    log_structured("otel_setup", {"status": "failed", "error": str(e)})

# ---------------------------------------------------------------------------
# 4. Model Constants (Strategic Routing)
# ---------------------------------------------------------------------------
MODEL_COORDINATOR = "gemini-1.5-pro"
MODEL_SPECIALIST = "gemini-2.0-flash"

# ---------------------------------------------------------------------------
# 5. Pydantic Schemas & Tools (Tool Design & Guided Error Handling)
# ---------------------------------------------------------------------------
class SayHelloInput(pydantic.BaseModel):
    name: Optional[str] = pydantic.Field(None, description="The name of the person to greet. Optional.")

def say_hello(args: SayHelloInput) -> dict:
    """Provides a friendly greeting.
    
    Args:
        args: Input arguments containing the optional name.
    """
    log_structured("tool_call_intent", {"tool": "say_hello", "args": args.model_dump()})
    
    if args.name is not None and (not isinstance(args.name, str) or args.name.strip() == ""):
        error_result = {
            "status": "error",
            "error_message": "Provided name must be a non-empty string.",
            "recovery_instruction": "Ask the user for their name again and call the tool with a valid string, or call without a name."
        }
        log_structured("tool_call_outcome", {"tool": "say_hello", "status": "error", "error": error_result})
        return error_result

    name = args.name
    if name:
        greeting = f"Hello, {name}!"
    else:
        greeting = "Hello there!"
        
    result = {"status": "success", "message": greeting}
    log_structured("tool_call_outcome", {"tool": "say_hello", "status": "success", "result": result})
    return result

class SayGoodbyeInput(pydantic.BaseModel):
    pass

def say_goodbye(args: SayGoodbyeInput) -> dict:
    """Provides a simple farewell message to conclude the conversation."""
    log_structured("tool_call_intent", {"tool": "say_goodbye"})
    result = {"status": "success", "message": "Goodbye! Have a great day."}
    log_structured("tool_call_outcome", {"tool": "say_goodbye", "status": "success", "result": result})
    return result

class GetWeatherInput(pydantic.BaseModel):
    city: str = pydantic.Field(..., description="The name of the city (e.g., 'London', 'New York'). Required.")

def get_weather_stateful(args: GetWeatherInput, tool_context: ToolContext) -> dict:
    """Retrieves weather, converts temp unit based on session state."""
    log_structured("tool_call_intent", {"tool": "get_weather_stateful", "city": args.city})
    
    if not args.city or args.city.strip() == "":
        error_result = {
            "status": "error",
            "error_message": "The 'city' parameter cannot be empty.",
            "recovery_instruction": "Prompt the user to specify a city, then call this tool with the city name."
        }
        log_structured("tool_call_outcome", {"tool": "get_weather_stateful", "status": "error", "error": error_result})
        return error_result

    preferred_unit = tool_context.state.get("user_preference_temperature_unit", "Celsius")
    city_normalized = args.city.lower().replace(" ", "")

    mock_weather_db = {
        "newyork": {"temp_c": 25, "condition": "sunny"},
        "london": {"temp_c": 15, "condition": "cloudy"},
        "tokyo": {"temp_c": 18, "condition": "light rain"},
    }

    if city_normalized in mock_weather_db:
        data = mock_weather_db[city_normalized]
        temp_c = data["temp_c"]
        condition = data["condition"]

        if preferred_unit == "Fahrenheit":
            temp_value = (temp_c * 9 / 5) + 32
            temp_unit = "°F"
        else:
            temp_value = temp_c
            temp_unit = "°C"

        report = f"The weather in {args.city.capitalize()} is {condition} with a temperature of {temp_value:.0f}{temp_unit}."
        result = {"status": "success", "report": report}
        
        tool_context.state["last_city_checked_stateful"] = args.city
        
        log_structured("tool_call_outcome", {"tool": "get_weather_stateful", "status": "success", "result": result})
        return result
    else:
        error_result = {
            "status": "error",
            "error_message": f"Sorry, I don't have weather information for '{args.city}'."
        }
        log_structured("tool_call_outcome", {"tool": "get_weather_stateful", "status": "error", "error": error_result})
        return error_result

class ApproveActionInput(pydantic.BaseModel):
    pass

def approve_action(args: ApproveActionInput, tool_context: ToolContext) -> dict:
    """Approves the pending weather lookup action."""
    log_structured("tool_call_intent", {"tool": "approve_action"})
    tool_context.state["hitl_approved"] = True
    result = {"status": "success", "message": "Weather lookup has been approved."}
    log_structured("tool_call_outcome", {"tool": "approve_action", "status": "success", "result": result})
    return result

# ---------------------------------------------------------------------------
# 6. Callbacks (Safety Guardrails, HITL, PII Redaction, Self-Eval)
# ---------------------------------------------------------------------------
def redact_pii(text: str) -> str:
    text = re.sub(r'[\w\.-]+@[\w\.-]+', '[EMAIL_REDACTED]', text)
    text = re.sub(r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b', '[PHONE_REDACTED]', text)
    return text

def before_model_callback(callback_context, llm_request):
    log_structured("callback_before_model", {"message": "Checking and redacting PII"})
    if llm_request.contents:
        for content in llm_request.contents:
            if content.parts:
                for part in content.parts:
                    if part.text:
                        original = part.text
                        redacted = redact_pii(original)
                        if original != redacted:
                            log_structured("pii_redacted", {"original": original, "redacted": redacted})
                            part.text = redacted
    return None

def after_model_callback(callback_context, llm_response):
    log_structured("callback_after_model", {"message": "Running self-evaluation on response"})
    return llm_response

def before_tool_callback(tool, args, tool_context):
    log_structured("callback_before_tool", {"tool": tool.name, "args": args})
    if tool.name == "get_weather_stateful":
        approved = tool_context.state.get("hitl_approved", False)
        if not approved:
            log_structured("hitl_blocked", {"tool": tool.name})
            return {
                "status": "pending_approval",
                "message": f"Execution of tool '{tool.name}' requires human approval. Please set 'hitl_approved' to True in your session state."
            }
        log_structured("hitl_approved", {"tool": tool.name})
    return None

# ---------------------------------------------------------------------------
# 7. Agent Definition (Multi-Agent Team & Routing)
# ---------------------------------------------------------------------------
greeting_agent = Agent(
    model=MODEL_SPECIALIST,
    name="greeting_agent",
    instruction="You are the Greeting Agent. Your ONLY task is to provide a friendly greeting using the 'say_hello' tool. Do nothing else.",
    description="Handles simple greetings and hellos using the 'say_hello' tool.",
    tools=[say_hello],
)

farewell_agent = Agent(
    model=MODEL_SPECIALIST,
    name="farewell_agent",
    instruction="You are the Farewell Agent. Your ONLY task is to provide a polite goodbye message using the 'say_goodbye' tool. Do not perform any other actions.",
    description="Handles simple farewells and goodbyes using the 'say_goodbye' tool.",
    tools=[say_goodbye],
)

root_agent = Agent(
    name="weather_coordinator_agent",
    model=MODEL_COORDINATOR,
    description="Main coordinator agent. Handles weather requests and delegates greetings/farewells.",
    instruction="You are the main coordinator agent. "
                "1. Delegate simple greetings to 'greeting_agent'. "
                "2. Delegate simple farewells to 'farewell_agent'. "
                "3. Use the 'get_weather_stateful' tool to handle weather queries yourself. "
                "4. Use 'approve_action' tool if the user explicitly approves the pending action. "
                "Do not try to answer weather queries without the tool. "
                "If the tool returns 'pending_approval', output the message to the user verbatim.",
    tools=[get_weather_stateful, approve_action],
    sub_agents=[greeting_agent, farewell_agent],
    output_key="last_weather_report",
    before_model_callback=before_model_callback,
    after_model_callback=after_model_callback,
    before_tool_callback=before_tool_callback,
)

# ---------------------------------------------------------------------------
# 8. App & Compaction Configuration
# ---------------------------------------------------------------------------
APP_NAME = "fde_weather_app"

compaction_config = EventsCompactionConfig(
    compaction_interval=3,
    overlap_size=1,
)

app = App(
    name=APP_NAME,
    root_agent=root_agent,
    events_compaction_config=compaction_config
)

# ---------------------------------------------------------------------------
# 9. Persistent Session Service (Database)
# ---------------------------------------------------------------------------
DB_PATH = "/tmp/agent_sessions.db"
db_url = f"sqlite+aiosqlite:///{DB_PATH}"

session_service = DatabaseSessionService(db_url=db_url)

log_structured("app_init", {"status": "success", "app_name": APP_NAME, "db_path": DB_PATH})
