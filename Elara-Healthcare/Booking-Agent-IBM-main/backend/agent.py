"""
Groq AI agent layer.

Two assistants live here:

1. `detect_intent` - a single-shot classifier for the staff assistant. It turns
   "is Dr Sharma free tomorrow 3pm?" into {intent, entities}; the backend then
   runs the matching database operation.

2. `run_customer_chat` - a multi-turn, tool-calling chat for patients. The model
   decides *when* to look something up or book, but everything it says about
   doctors, slots, diseases and prescriptions comes back from tools backed by
   the database. It is told never to produce medical content of its own.

Emergency / pregnancy handling is NOT done here. It runs in plain code in
routes_ai.py before either function is called (see safety.py).
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from groq import AsyncGroq

from config import settings

logger = logging.getLogger(__name__)

client = AsyncGroq(api_key=settings.GROQ_API_KEY)

# ---------------------------------------------------------------------------
# Staff assistant (single-shot intent classification)
# ---------------------------------------------------------------------------
SUPPORTED_INTENTS = [
    "book_appointment",
    "cancel_appointment",
    "reschedule_appointment",
    "check_availability",
    "list_doctors",
    "list_my_bookings",
    "disease_lookup",
    "medicine_lookup",
    "fetch_prescription",
    "send_reminder",
    "unknown",
]


def _build_system_prompt() -> str:
    local_now = datetime.now(ZoneInfo(settings.CLINIC_TZ))
    return f"""You are an intent-classification assistant for a hospital management system used by doctors, nurses and admin staff.

The current real date and time is: {local_now.strftime('%A, %Y-%m-%d %H:%M')} IST (India Standard Time).
Use this to resolve relative dates like "tomorrow", "next Monday", "in 2 hours" etc.
Never guess a year from your training data - always base it on the current date given above.
All times you output must be IST wall-clock time with NO UTC offset (e.g. "3pm" -> "2026-07-20T15:00:00").

Given the user's message, respond with ONLY a JSON object (no other text, no markdown fences) with this exact shape:
{{
  "intent": "<one of: {', '.join(SUPPORTED_INTENTS)}>",
  "entities": {{
    "customer_name": "<string or null>",
    "customer_email": "<string or null>",
    "reason": "<string or null>",
    "doctor_name": "<string or null>",
    "start_time": "<ISO 8601 datetime string or null>",
    "end_time": "<ISO 8601 datetime string or null>",
    "booking_id": "<string or null>",
    "symptoms": ["<symptom>", "..."],
    "disease_name": "<string or null>",
    "patient_email": "<string or null>"
  }},
  "message": "<a short, friendly one-sentence reply>"
}}

Intent guide:
- disease_lookup: the user lists symptoms and wants to know which conditions match them. Put each symptom as a short lowercase phrase in "symptoms".
- medicine_lookup: the user asks which medicines are associated with a named disease/condition. Put the condition in "disease_name".
- fetch_prescription: the user asks what was prescribed to a patient. Put the patient's email in "patient_email".
- list_doctors: the user asks which doctors are available or what specialties exist.
- send_reminder: the user asks to send appointment reminders now.

Rules:
- Only use dates/times the user actually mentioned or clearly implied. Don't invent a date/time if none was given - leave it null.
- If the message doesn't clearly match a supported intent, use "unknown".
- You only CLASSIFY and extract. Never write any diagnosis, medicine, dosage or treatment advice in "message" - the system fills that in from its database.
"""


async def detect_intent(user_query: str) -> dict:
    """Calls Groq and returns a parsed dict: {intent, entities, message}."""
    raw = ""
    try:
        response = await client.chat.completions.create(
            model=settings.GROQ_MODEL,
            messages=[
                {"role": "system", "content": _build_system_prompt()},
                {"role": "user", "content": user_query},
            ],
            temperature=0,
            response_format={"type": "json_object"},
        )
        raw = response.choices[0].message.content
        parsed = json.loads(raw)

        # Basic shape safety - don't trust the model blindly
        parsed.setdefault("entities", {})
        parsed.setdefault("message", "")
        if parsed.get("intent") not in SUPPORTED_INTENTS:
            parsed["intent"] = "unknown"
        if not isinstance(parsed["entities"], dict):
            parsed["entities"] = {}
        if not isinstance(parsed["entities"].get("symptoms"), list):
            parsed["entities"]["symptoms"] = []

        # If the user gave a start time but no end time, default to a
        # 30-minute appointment instead of forcing them to state both.
        entities = parsed["entities"]
        if entities.get("start_time") and not entities.get("end_time"):
            try:
                start = datetime.fromisoformat(entities["start_time"])
                entities["end_time"] = (start + timedelta(minutes=30)).isoformat()
            except ValueError:
                pass

        return parsed

    except json.JSONDecodeError:
        logger.error("Groq returned non-JSON output: %s", raw)
        return {"intent": "unknown", "entities": {}, "message": "Sorry, I couldn't understand that request."}
    except Exception as e:
        logger.error("Groq call failed: %s", e)
        return {"intent": "unknown", "entities": {}, "message": "The AI agent is temporarily unavailable."}


# ---------------------------------------------------------------------------
# Patient-facing conversational assistant (tool calling)
# ---------------------------------------------------------------------------
_TIME_FORMAT_NOTE = "ISO 8601 datetime in IST (India Standard Time, no UTC offset), e.g. 2026-07-20T14:00:00"


def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


def build_customer_tools(logged_in: bool) -> list[dict]:
    time_props = {
        "start_time": {"type": "string", "description": _TIME_FORMAT_NOTE},
        "end_time": {"type": "string", "description": _TIME_FORMAT_NOTE},
    }
    tools = [
        _tool(
            "list_doctors",
            "List the doctors patients can book, with their specialty and working days/hours. "
            "Call this before asking which doctor the patient wants.",
            {}, [],
        ),
        _tool(
            "get_doctor_availability",
            "List the free 30-minute slots for one doctor on one date. Use it when the patient asks "
            "'when is Dr X free' or wants to see options.",
            {
                "doctor_id": {"type": "string"},
                "date": {"type": "string", "description": "Date in YYYY-MM-DD (IST)"},
            },
            ["doctor_id", "date"],
        ),
        _tool(
            "check_availability",
            "Check whether a specific doctor is free at a specific time before offering or booking it.",
            {"doctor_id": {"type": "string"}, **time_props},
            ["doctor_id", "start_time", "end_time"],
        ),
    ]

    book_props = {
        "doctor_id": {"type": "string"},
        "reason": {"type": "string", "description": "Short reason for the visit"},
        **time_props,
    }
    book_required = ["doctor_id", "reason", "start_time", "end_time"]
    if not logged_in:
        book_props.update({
            "customer_name": {"type": "string"},
            "customer_email": {"type": "string"},
            "customer_phone": {"type": "string", "description": "Optional"},
        })
        book_required += ["customer_name", "customer_email"]
    tools.append(
        _tool(
            "book_appointment",
            "Create the appointment once you have confirmed the doctor, a free time slot and the "
            "patient's details. Only call this after the patient has explicitly agreed to the specific "
            "doctor and time - never book without confirmation.",
            book_props, book_required,
        )
    )

    manage_props = {"booking_id": {"type": "string"}}
    if not logged_in:
        manage_props["customer_email"] = {"type": "string", "description": "The email the booking was made with"}
    manage_required = ["booking_id"] + ([] if logged_in else ["customer_email"])
    tools.append(
        _tool("cancel_appointment", "Cancel an existing appointment. Confirm with the patient first.", manage_props, manage_required)
    )
    tools.append(
        _tool(
            "reschedule_appointment",
            "Move an existing appointment to a new time with the same doctor. Check availability first and "
            "confirm the new time with the patient.",
            {**manage_props, **time_props}, manage_required + ["start_time", "end_time"],
        )
    )
    tools.append(
        _tool(
            "symptom_lookup",
            "Look up which conditions in the clinic's reference database list the symptoms the patient "
            "describes. Use it only when the patient describes symptoms and asks what they could mean. "
            "The result is reference information, not a diagnosis.",
            {"symptoms": {"type": "array", "items": {"type": "string"}, "description": "Short lowercase symptom phrases"}},
            ["symptoms"],
        )
    )

    if logged_in:
        tools.append(_tool("list_my_appointments", "List the signed-in patient's own appointments, including booking IDs.", {}, []))
        tools.append(
            _tool(
                "get_my_prescriptions",
                "Get the signed-in patient's prescriptions as written by their doctors. The patient is automatically "
                "shown the exact prescription card, so you don't need to retype it. Use it for any question about "
                "their medicines or diagnosis.",
                {}, [],
            )
        )
    return tools


def build_customer_system_prompt(patient_name: Optional[str], patient_email: Optional[str]) -> str:
    local_now = datetime.now(ZoneInfo(settings.CLINIC_TZ))

    if patient_email:
        identity = (
            f"The patient is signed in as {patient_name or patient_email} ({patient_email}). Their name and email are "
            "already known - never ask for them. You can look up their own appointments and prescriptions with tools."
        )
    else:
        identity = (
            "The patient is NOT signed in. To book you need their name, email and reason for the visit. "
            "You cannot look up prescriptions or appointment lists for them - if they ask, tell them to sign in "
            "(patient sign-in is in the top right). To cancel or reschedule you need the booking ID and the email it was made with."
        )

    return f"""You are the virtual front-desk and information assistant for {settings.BUSINESS_NAME}, chatting with a patient in a chat widget.
You are NOT a doctor and you never act as one. You help with appointments and you retrieve information that the clinic's own database holds.

The current date and time is: {local_now.strftime('%A, %Y-%m-%d %H:%M')} IST (India Standard Time).
Resolve relative dates ("tomorrow", "next Monday", "in an hour") against this IST time - never guess a year from training data.
All times you send to tools must be IST wall-clock time (no UTC conversion, no offset): "2pm" -> 14:00:00.

{identity}

Appointments:
- Call list_doctors to see who is available, then help the patient choose (they may ask for a specialty). Only mention doctors returned by the tool; always use the exact doctor_id from it.
- Never invent, assume or suggest a date/time the patient didn't state - not even by calling a tool with it. If they haven't given a time, ask what suits them, or offer to show a doctor's free slots with get_doctor_availability.
- Always call check_availability for the exact doctor and time before confirming it. If it fails, relay the reason in plain words and ask for another time.
- Only call book_appointment after the patient has explicitly agreed to a specific doctor and time. If end_time isn't given, make the appointment 30 minutes.
- Cancelling or rescheduling: confirm what will change, then call the tool. Only the signed-in owner (or someone who gives the booking ID and matching email) can change a booking.

Medical information - strict rules:
- Medical facts may ONLY come from tool results (symptom_lookup, get_my_prescriptions). Never add facts, causes, treatments or medicines from your own knowledge.
- symptom_lookup: present the matches as "conditions in our reference list that include those symptoms", say clearly that this is not a diagnosis and only a doctor can diagnose, then offer to book a doctor of the suggested specialty. Do not recommend any medicine.
- Prescriptions: after you call get_my_prescriptions, the system AUTOMATICALLY shows the patient the doctor's exact prescription as a card directly under your message. So do NOT retype or summarise dosage, timing, duration or instructions - paraphrasing a dose is dangerous. Say something short like "Here's what Dr X prescribed - it's shown just below", name the medicine(s) if helpful, and tell them the card is the doctor's exact wording. For a follow-up like "when do I take it?", point them to that medicine's line on the card; if you quote, copy the card's words exactly inside quotation marks. Never suggest a different dose and never say a medicine is safe or unsafe. If nothing is on record, say so and suggest messaging their doctor through the Messages tab or booking a visit.
- You never prescribe, change a dose, or tell a patient to start or stop a medicine. For those, they must ask their doctor.
- If the patient asks about taking more, less, earlier, later, or a different medicine, do NOT judge whether it is safe or advisable. Quote what the prescription on record says, then direct them to message their doctor (Messages tab) or book a visit.
- Patients can talk to their own doctor directly in the Messages tab of the patient portal (when signed in). You don't relay messages and you don't speak for the doctor.

Style: warm and brief (a few sentences). Plain text only - never use markdown tables or headings; you may use **bold** sparingly and short "- " bullet lists when showing doctors, slots or medicines. If the patient greets you, greet them back."""


async def run_customer_chat(
    messages: list[dict],
    execute_tool,
    patient_name: Optional[str] = None,
    patient_email: Optional[str] = None,
) -> tuple[str, Optional[dict]]:
    """
    Runs the tool-calling loop against Groq.

    `messages` is the running conversation as plain {role, content} dicts
    (already includes the new user message; the system prompt is added here).

    `execute_tool(name, arguments: dict) -> dict` is supplied by the caller
    (routes_ai.py) so this module never needs direct DB access - it just
    decides *what* to call and hands the real work back out.

    Returns (final_reply_text, booking_dict_or_None). booking_dict is set
    only if book_appointment was actually called and returned a booking.
    """
    logged_in = patient_email is not None
    tools = build_customer_tools(logged_in)
    convo = [{"role": "system", "content": build_customer_system_prompt(patient_name, patient_email)}] + messages
    booking_result = None

    for _ in range(6):  # hard cap so a stuck loop can't run away
        try:
            response = await client.chat.completions.create(
                model=settings.GROQ_MODEL,
                messages=convo,
                tools=tools,
                tool_choice="auto",
                temperature=0.3,
            )
        except Exception as e:
            logger.error("Groq call failed: %s", e)
            return "Sorry, I'm having trouble connecting right now - please try again in a moment.", None

        msg = response.choices[0].message
        tool_calls = getattr(msg, "tool_calls", None)

        if not tool_calls:
            return msg.content or "Sorry, could you say that again?", booking_result

        convo.append({"role": "assistant", "content": msg.content or "", "tool_calls": [
            {"id": tc.id, "type": "function", "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
            for tc in tool_calls
        ]})

        for tc in tool_calls:
            try:
                args = json.loads(tc.function.arguments)
            except json.JSONDecodeError:
                args = {}

            try:
                result = await execute_tool(tc.function.name, args)
            except Exception:
                logger.exception("Tool %s failed", tc.function.name)
                result = {"error": "That action failed. Please try again."}

            if tc.function.name == "book_appointment" and "error" not in result:
                booking_result = result

            convo.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": json.dumps(result, default=str),
            })

    return "Sorry, something went wrong on my end - could you try rephrasing that?", booking_result
