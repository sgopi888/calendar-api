from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from datetime import datetime, timedelta
from openai import OpenAI
import json
import os
from dotenv import load_dotenv

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# Import OPENAI_MODEL from /Users/sreekanthgopi/Desktop/mobileapps/neuroheart-calendar-api/.env how?
# and replave             model="gpt-5-nano",
model_name = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")

router = APIRouter()

# ── Models ─────────────────────────

class CalendarParseRequest(BaseModel):
    user_uid: str
    command: str
    context_date: datetime
    timezone: str


class TimeRange(BaseModel):
    start: datetime
    end: datetime


class EventSearchCriteria(BaseModel):
    title_contains: str | None = None
    time_range: TimeRange | None = None


class CalendarEventData(BaseModel):
    title: str
    start_time: datetime
    end_time: datetime
    recurrence_rule: str | None = None
    notes: str | None = None


class CalendarParseResponse(BaseModel):
    action: str
    event: CalendarEventData | None = None
    search_criteria: EventSearchCriteria | None = None
    error: str | None = None


# ── Tool Definition ─────────────────

CALENDAR_FUNCTION_TOOL = {
    "type": "function",
    "function": {
        "name": "calendar_action",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["create", "update", "delete"]},
                "event_title": {"type": "string"},
                "start_time": {"type": "string"},
                "end_time": {"type": "string"},
                "recurrence": {
                    "type": "string",
                    "enum": ["none", "daily", "weekly", "monthly", "yearly"]
                },
                "search_title": {"type": "string"},
                "search_time_start": {"type": "string"},
                "search_time_end": {"type": "string"}
            },
            "required": ["action", "event_title"]
        }
    }
}


RECURRENCE_MAP = {
    "none": None,
    "daily": "FREQ=DAILY",
    "weekly": "FREQ=WEEKLY",
    "monthly": "FREQ=MONTHLY",
    "yearly": "FREQ=YEARLY"
}


# ── Endpoint ───────────────────────

@router.post("/v1/calendar/parse", response_model=CalendarParseResponse)
async def parse_calendar_command(
    request: CalendarParseRequest,
    x_app_token: str = Header(...)
):

    if x_app_token != os.getenv("APP_TOKEN"):
        raise HTTPException(status_code=401, detail="Invalid token")

    try:
        system_prompt = f"""
You are a calendar parser.

Current datetime: {request.context_date}
Timezone: {request.timezone}

Rules:
- infer duration = 1 hour if missing
- morning=9am, afternoon=2pm, evening=7pm
- return ISO timestamps
- for update/delete include search fields
"""

        response = client.chat.completions.create(
            model=model_name,
            temperature=1,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": request.command}
            ],
            tools=[CALENDAR_FUNCTION_TOOL],
            tool_choice={"type": "function", "function": {"name": "calendar_action"}}
        )

        message = response.choices[0].message

        if not message.tool_calls:
            return CalendarParseResponse(action="none", error="Parse failed")

        args = json.loads(message.tool_calls[0].function.arguments)

        # guardrail
        if args["action"] != "delete" and "start_time" not in args:
            return CalendarParseResponse(action="none", error="Missing start_time")

        event = None
        if args["action"] != "delete":
            start = datetime.fromisoformat(args["start_time"].replace("Z", "+00:00"))
            end = datetime.fromisoformat(args.get("end_time", args["start_time"]).replace("Z", "+00:00"))

            if "end_time" not in args:
                end = start + timedelta(hours=1)

            event = CalendarEventData(
                title=args["event_title"],
                start_time=start,
                end_time=end,
                recurrence_rule=RECURRENCE_MAP.get(args.get("recurrence", "none")),
                notes=None
            )

        search = None
        if args["action"] in ["update", "delete"]:
            search = EventSearchCriteria(
                title_contains=args.get("search_title")
            )

        return CalendarParseResponse(
            action=args["action"],
            event=event,
            search_criteria=search
        )

    except Exception as e:
        return CalendarParseResponse(action="none", error=str(e))