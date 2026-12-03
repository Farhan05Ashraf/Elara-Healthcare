import logging
from datetime import date as date_type, datetime, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from agent import detect_intent, run_customer_chat
from auth import get_optional_user, require_roles
from config import settings
from database import get_session
from escalations import open_escalation
from knowledge import find_disease, match_symptoms, medicines_for_disease
from models import Booking, BookingStatus, Doctor, User, UserRole
from reminders import send_due_reminders
from routes_clinical import prescriptions_for_email
from safety import EMERGENCY, classify_conversation, override_message
from scheduling import (
    doctor_name_map, free_slots, get_doctor, local_to_utc, parse_days, utc_to_local, validate_slot,
)
from schemas import AgentQuery, AgentResponse, BookingCreate, PrescriptionRead, PublicChatRequest, PublicChatResponse
from services import cancel_booking, create_booking, doctor_profile_for, reschedule_booking, serialize_booking

logger = logging.getLogger(__name__)

router = APIRouter()

_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _label(dt: datetime) -> str:
    return utc_to_local(dt).strftime("%a %d %b, %I:%M %p")


def _hour(hour: int) -> str:
    return f"{hour % 12 or 12} {'AM' if hour < 12 or hour == 24 else 'PM'}"


def _doctor_summary(doctor: Doctor) -> dict:
    return {
        "doctor_id": doctor.id,
        "name": doctor.name,
        "specialty": doctor.specialty,
        "works_on": [_WEEKDAYS[d] for d in parse_days(doctor)],
        "hours": f"{_hour(doctor.start_hour)} - {_hour(doctor.end_hour)} IST",
    }


def _match_view(match: dict, include_all_symptoms: bool = False) -> dict:
    view = {
        "name": match["name"],
        "matched_symptoms": match["matched_symptoms"],
        "match_strength": match["match_strength"],
        "description": match["description"],
        "specialty": match["specialty"],
        "care_note": match["care_note"],
        "urgent": match["is_emergency"],
    }
    if include_all_symptoms:
        view["listed_symptoms"] = match["listed_symptoms"]
    return view


async def _find_doctor_by_name(session: AsyncSession, name: Optional[str]) -> Optional[Doctor]:
    wanted = (name or "").lower().replace("dr.", "").replace("dr ", "").strip()
    if not wanted:
        return None
    doctors = (await session.execute(select(Doctor))).scalars().all()
    for doctor in doctors:
        if wanted in doctor.name.lower() or wanted in doctor.specialty.lower():
            return doctor
    return None


# ---------------------------------------------------------------------------
# Public patient chat
# ---------------------------------------------------------------------------
@router.post("/public/chat", response_model=PublicChatResponse)
async def public_chat(
    payload: PublicChatRequest,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: Optional[User] = Depends(get_optional_user),
):
    patient = user if user is not None and user.role == UserRole.PATIENT.value else None
    history = [m.model_dump() for m in payload.messages]

    # --- Emergency / pregnancy override -----------------------------------
    # Plain code, before the model is involved. Once any user message in the
    # conversation trips it, the assistant stays locked for the whole chat.
    trigger, trigger_index = classify_conversation(history)
    if trigger.triggered:
        escalation_id = None
        if trigger_index == len(history) - 1:
            escalation = await open_escalation(
                session, background_tasks, trigger.category, history[trigger_index]["content"], patient
            )
            escalation_id = escalation.id
        return PublicChatResponse(
            reply=override_message(trigger.category, settings.EMERGENCY_NUMBER_TEXT),
            escalated=True,
            escalation_id=escalation_id,
            escalation_category=trigger.category,
        )

    checked_slots: set[tuple] = set()
    emergency_from_lookup: dict = {}
    prescription_cards: list = []

    async def execute_tool(name: str, args: dict) -> dict:
        try:
            return await _run_tool(name, args)
        except HTTPException as e:
            return {"error": e.detail}
        except ValidationError:
            return {"error": "Some of those details look invalid - please double-check the email and times."}

    async def _run_tool(name: str, args: dict) -> dict:
        if name == "list_doctors":
            doctors = (await session.execute(select(Doctor).order_by(Doctor.name))).scalars().all()
            return {"doctors": [_doctor_summary(d) for d in doctors]}

        if name == "get_doctor_availability":
            doctor = await get_doctor(session, args.get("doctor_id"))
            if doctor is None:
                return {"error": "Unknown doctor_id - call list_doctors and use an id from it."}
            try:
                day = date_type.fromisoformat(args["date"])
            except (KeyError, ValueError):
                return {"error": "Invalid date - use YYYY-MM-DD."}
            slots = await free_slots(session, doctor, day)
            if not slots:
                return {"doctor": doctor.name, "date": day.isoformat(), "free_slots": [],
                        "note": "No free slots that day (day off, fully booked, or already past)."}
            return {
                "doctor": doctor.name,
                "date": day.isoformat(),
                "free_slots": [utc_to_local(s).strftime("%H:%M") for s, _ in slots[:24]],
                "slot_length_minutes": 30,
            }

        if name == "check_availability":
            doctor = await get_doctor(session, args.get("doctor_id"))
            if doctor is None:
                return {"error": "Unknown doctor_id - call list_doctors and use an id from it."}
            try:
                start, end = local_to_utc(args["start_time"]), local_to_utc(args["end_time"])
            except (KeyError, ValueError):
                return {"error": "invalid start_time/end_time"}
            try:
                await validate_slot(session, doctor, start, end)
            except HTTPException as e:
                return {"available": False, "reason": e.detail}
            checked_slots.add((doctor.id, start, end))
            return {"available": True, "doctor": doctor.name}

        if name == "book_appointment":
            doctor = await get_doctor(session, args.get("doctor_id"))
            if doctor is None:
                return {"error": "Unknown doctor_id - call list_doctors and use an id from it."}
            try:
                start, end = local_to_utc(args["start_time"]), local_to_utc(args["end_time"])
            except Exception as e:
                return {"error": f"missing or invalid start_time/end_time: {e}"}

            if (doctor.id, start, end) not in checked_slots:
                return {
                    "error": (
                        "You haven't confirmed this exact doctor and time is available yet. Call "
                        "check_availability with this exact doctor_id/start_time/end_time first, and "
                        "make sure the patient has explicitly agreed to it, before booking."
                    )
                }

            booking_payload = BookingCreate(
                customer_name=(patient.name or patient.email) if patient else args["customer_name"],
                customer_email=patient.email if patient else args["customer_email"],
                customer_phone=args.get("customer_phone"),
                reason=args["reason"],
                doctor_id=doctor.id,
                start_time=start,
                end_time=end,
            )
            booking = await create_booking(session, background_tasks, booking_payload, patient=patient)
            return (await serialize_booking(session, booking)).model_dump(mode="json")

        if name == "cancel_appointment":
            booking = await cancel_booking(
                session, background_tasks, str(args.get("booking_id", "")).strip(),
                actor=patient, email=None if patient else args.get("customer_email"),
            )
            return {"cancelled": True, "booking_id": booking.id, "was_scheduled_for": _label(booking.start_time)}

        if name == "reschedule_appointment":
            try:
                start, end = local_to_utc(args["start_time"]), local_to_utc(args["end_time"])
            except (KeyError, ValueError):
                return {"error": "invalid start_time/end_time"}
            booking = await reschedule_booking(
                session, background_tasks, str(args.get("booking_id", "")).strip(), start, end,
                actor=patient, email=None if patient else args.get("customer_email"),
            )
            return {"rescheduled": True, "booking_id": booking.id, "new_time": _label(booking.start_time),
                    "status": booking.status, "note": "The doctor needs to confirm the new time."}

        if name == "symptom_lookup":
            symptoms = [s for s in args.get("symptoms", []) if isinstance(s, str)][:15]
            matches = await match_symptoms(session, symptoms)
            if any(m["is_emergency"] and m["match_strength"] == "strong" for m in matches):
                emergency_from_lookup["hit"] = True
            if not matches:
                return {"matches": [], "note": "Nothing in the reference list matches those symptoms."}
            return {
                "matches": [_match_view(m) for m in matches],
                "disclaimer": "Reference list only - not a diagnosis. Only a doctor can diagnose.",
            }

        if name == "list_my_appointments":
            if patient is None:
                return {"error": "The patient isn't signed in."}
            rows = (
                await session.execute(
                    select(Booking)
                    .where(or_(Booking.patient_user_id == patient.id, Booking.customer_email == patient.email))
                    .order_by(Booking.start_time.desc())
                    .limit(15)
                )
            ).scalars().all()
            names = await doctor_name_map(session, (b.doctor_id for b in rows))
            return {"appointments": [
                {"booking_id": b.id, "doctor": names.get(b.doctor_id), "when": _label(b.start_time),
                 "status": b.status, "reason": b.reason}
                for b in rows
            ]}

        if name == "get_my_prescriptions":
            if patient is None:
                return {"error": "The patient isn't signed in."}
            rows = await prescriptions_for_email(session, patient.email)
            if not rows:
                return {"prescriptions": [], "note": "No prescriptions on record for this patient."}
            prescription_cards[:] = rows[:30]
            return {"shown_to_patient_automatically": True, "prescriptions": [
                {"diagnosis": p.diagnosis, "medicine": p.medicine_name, "dosage": p.dosage, "timing": p.timing,
                 "duration": p.duration, "instructions": p.instructions, "prescribed_by": p.doctor_name,
                 "prescribed_on": utc_to_local(p.created_at).strftime("%d %b %Y")}
                for p in rows[:30]
            ]}

        return {"error": f"unknown tool {name}"}

    reply, booking_dict = await run_customer_chat(
        history, execute_tool,
        patient_name=patient.name if patient else None,
        patient_email=patient.email if patient else None,
    )

    # A symptom lookup that lands squarely on an emergency condition overrides
    # whatever the model was about to say.
    if emergency_from_lookup:
        last_user = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
        escalation = await open_escalation(session, background_tasks, EMERGENCY, last_user, patient)
        return PublicChatResponse(
            reply=override_message(EMERGENCY, settings.EMERGENCY_NUMBER_TEXT),
            escalated=True, escalation_id=escalation.id, escalation_category=EMERGENCY,
        )

    return PublicChatResponse(
        reply=reply,
        booking=booking_dict,
        prescriptions=[PrescriptionRead.model_validate(p) for p in prescription_cards] or None,
    )


# ---------------------------------------------------------------------------
# Staff assistant (doctors, nurses, admins)
# ---------------------------------------------------------------------------
@router.post("/agent/query", response_model=AgentResponse)
async def agent_query(
    payload: AgentQuery,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: Optional[User] = Depends(require_roles("admin", "doctor", "nurse")),
):
    """
    Takes a natural-language request, asks Groq to classify intent + extract
    entities, then runs the matching *database* operation. For medical lookups
    the reply text is written by the backend from stored data, never by the
    model. A signed-in staff member is required (admin key also accepted).
    """
    parsed = await detect_intent(payload.query)
    intent = parsed.get("intent", "unknown")
    entities = parsed.get("entities", {})
    message = parsed.get("message", "")
    admin_key_used = user is None
    result = None

    async def resolve_doctor() -> Optional[Doctor]:
        doctor = await _find_doctor_by_name(session, entities.get("doctor_name"))
        return doctor or await doctor_profile_for(session, user)

    def parse_times():
        return local_to_utc(entities["start_time"]), local_to_utc(entities["end_time"])

    if intent == "book_appointment":
        doctor = await resolve_doctor()
        if doctor is None:
            message = "Which doctor should I book this with?"
        elif not entities.get("customer_name") or not entities.get("customer_email"):
            message = "I need the patient's name and email to book this."
        else:
            try:
                start, end = parse_times()
                booking_payload = BookingCreate(
                    customer_name=entities["customer_name"],
                    customer_email=entities["customer_email"],
                    reason=entities.get("reason") or "Not specified",
                    doctor_id=doctor.id, start_time=start, end_time=end,
                )
            except (KeyError, TypeError, ValueError, ValidationError):
                return AgentResponse(intent=intent, entities=entities,
                                     message="I need a valid patient email plus a start time to book this - could you specify them?")
            booking = await create_booking(session, background_tasks, booking_payload)
            result = {"booking_id": booking.id, "status": booking.status}
            message = f"Booked {entities['customer_name']} with {doctor.name} for {_label(booking.start_time)} (pending confirmation)."

    elif intent == "cancel_appointment":
        booking_id = entities.get("booking_id")
        if not booking_id:
            message = "I need the booking ID to cancel it - do you have it?"
        else:
            booking = await cancel_booking(session, background_tasks, booking_id, actor=user, admin_key_used=admin_key_used)
            result = {"booking_id": booking.id, "status": booking.status}
            message = "That appointment has been cancelled."

    elif intent == "reschedule_appointment":
        booking_id = entities.get("booking_id")
        if not booking_id or not entities.get("start_time") or not entities.get("end_time"):
            message = "I need the booking ID plus a new start and end time to reschedule."
        else:
            try:
                start, end = parse_times()
            except (KeyError, TypeError, ValueError):
                return AgentResponse(intent=intent, entities=entities, message="I couldn't read that new time - could you restate it?")
            booking = await reschedule_booking(session, background_tasks, booking_id, start, end, actor=user, admin_key_used=admin_key_used)
            result = {"booking_id": booking.id, "start_time": _label(booking.start_time)}
            message = f"Rescheduled to {_label(booking.start_time)}."

    elif intent == "check_availability":
        doctor = await resolve_doctor()
        if doctor is None:
            message = "Which doctor should I check?"
        elif not entities.get("start_time") or not entities.get("end_time"):
            message = "What time range would you like me to check?"
        else:
            try:
                start, end = parse_times()
            except (KeyError, TypeError, ValueError):
                return AgentResponse(intent=intent, entities=entities, message="I couldn't read that time - could you restate it?")
            try:
                await validate_slot(session, doctor, start, end)
                result, message = {"available": True}, f"{doctor.name} is free then."
            except HTTPException as e:
                result, message = {"available": False}, e.detail

    elif intent == "list_doctors":
        doctors = (await session.execute(select(Doctor).order_by(Doctor.name))).scalars().all()
        result = {"doctors": [_doctor_summary(d) for d in doctors]}
        message = "; ".join(f"{d.name} ({d.specialty})" for d in doctors) or "No doctors are set up yet."

    elif intent == "list_my_bookings":
        query = select(Booking).where(Booking.status.in_([BookingStatus.PENDING.value, BookingStatus.ACCEPTED.value]),
                                      Booking.start_time > datetime.now(timezone.utc)).order_by(Booking.start_time).limit(10)
        profile = await doctor_profile_for(session, user)
        if profile is not None:
            query = query.where(Booking.doctor_id == profile.id)
        rows = (await session.execute(query)).scalars().all()
        result = {"bookings": [{"id": b.id, "patient": b.customer_name, "when": _label(b.start_time), "status": b.status} for b in rows]}
        message = (
            "Upcoming: " + "; ".join(f"{b.customer_name} - {_label(b.start_time)} ({b.status})" for b in rows)
            if rows else "No upcoming appointments."
        )

    elif intent == "disease_lookup":
        symptoms = [s for s in entities.get("symptoms", []) if isinstance(s, str)]
        matches = await match_symptoms(session, symptoms, limit=4)
        result = {"matches": [_match_view(m, include_all_symptoms=True) for m in matches]}
        if not symptoms:
            message = "Which symptoms should I match?"
        elif not matches:
            message = "No condition in the reference database lists those symptoms."
        else:
            parts = [
                f"{'URGENT - ' if m['is_emergency'] else ''}{m['name']} "
                f"(matches: {', '.join(m['matched_symptoms'])}; {m['match_strength']} match)"
                for m in matches
            ]
            message = "Possible matches from the reference database (decision support only, not a diagnosis): " + "; ".join(parts) + "."

    elif intent == "medicine_lookup":
        disease = await find_disease(session, entities.get("disease_name") or "")
        if disease is None:
            message = "I couldn't find that condition in the database - which one do you mean?"
        else:
            meds = await medicines_for_disease(session, disease)
            result = {"disease": disease.name, "medicines": meds, "is_emergency": disease.is_emergency}
            if disease.is_emergency and not meds:
                message = f"{disease.name} is an emergency condition - no medicines are listed; it needs immediate clinical escalation."
            elif not meds:
                message = f"No medicines are listed for {disease.name} in the database."
            else:
                message = (
                    f"Medicines listed for {disease.name}: " + ", ".join(m["name"] for m in meds)
                    + ". Reference only - the prescribing doctor decides the drug, dose and duration."
                )

    elif intent == "fetch_prescription":
        email = (entities.get("patient_email") or "").strip().lower()
        if not email:
            message = "Which patient's email should I look up?"
        else:
            rows = await prescriptions_for_email(session, email)
            result = {"prescriptions": [
                {"diagnosis": p.diagnosis, "medicine": p.medicine_name, "dosage": p.dosage, "timing": p.timing,
                 "duration": p.duration, "instructions": p.instructions, "prescribed_by": p.doctor_name,
                 "prescribed_on": utc_to_local(p.created_at).strftime("%d %b %Y")}
                for p in rows
            ]}
            message = (
                f"{len(rows)} prescription line(s) on record for {email}." if rows
                else f"No prescriptions on record for {email}."
            )

    elif intent == "send_reminder":
        sent = await send_due_reminders()
        result = {"processed": sent}
        message = f"Sent reminders for {sent} upcoming appointment(s)." if sent else "No reminders were due right now."

    else:
        message = message or "Sorry, I didn't understand that request."

    return AgentResponse(intent=intent, entities=entities, message=message, result=result)
