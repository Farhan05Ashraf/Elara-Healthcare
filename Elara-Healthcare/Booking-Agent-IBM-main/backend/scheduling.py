"""
Doctor availability and slot validation, shared by the REST routes and the AI
tools so both enforce exactly the same rules.

All stored times are UTC. Working hours and "what day is it" are clinic-local
(CLINIC_TZ, IST by default) - hardcoded rather than taken from the browser.
"""

from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models import Booking, BookingStatus, Doctor

SLOT_MINUTES = 30
_ACTIVE_STATUSES = [BookingStatus.PENDING.value, BookingStatus.ACCEPTED.value]


def clinic_tz() -> ZoneInfo:
    return ZoneInfo(settings.CLINIC_TZ)


def local_to_utc(value: str) -> datetime:
    """The agent always sends clinic wall-clock time (e.g. "2pm" ->
    "2026-07-20T14:00:00"). Interpret it as clinic-local and convert to UTC."""
    naive = datetime.fromisoformat(value)
    if naive.tzinfo is not None:
        naive = naive.replace(tzinfo=None)
    return naive.replace(tzinfo=clinic_tz()).astimezone(timezone.utc)


def utc_to_local(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(clinic_tz())


def parse_days(doctor: Doctor) -> list[int]:
    return sorted({int(d) for d in doctor.available_days.split(",") if d.strip().isdigit()})


async def get_doctor(session: AsyncSession, doctor_id: Optional[str]) -> Optional[Doctor]:
    if not doctor_id:
        return None
    return await session.get(Doctor, doctor_id)


async def doctor_name_map(session: AsyncSession, doctor_ids) -> dict[str, str]:
    ids = {d for d in doctor_ids if d}
    if not ids:
        return {}
    rows = await session.execute(select(Doctor).where(Doctor.id.in_(ids)))
    return {d.id: d.name for d in rows.scalars().all()}


async def slot_is_free(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    doctor_id: Optional[str],
    exclude_booking_id: Optional[str] = None,
) -> bool:
    query = select(Booking.id).where(
        Booking.status.in_(_ACTIVE_STATUSES),
        Booking.start_time < end,
        Booking.end_time > start,
        Booking.doctor_id == doctor_id if doctor_id else Booking.doctor_id.is_(None),
    )
    if exclude_booking_id:
        query = query.where(Booking.id != exclude_booking_id)
    return (await session.execute(query.limit(1))).first() is None


def _working_hours_problem(doctor: Doctor, start: datetime, end: datetime) -> Optional[str]:
    local_start, local_end = utc_to_local(start), utc_to_local(end)
    if local_start.date() != local_end.date():
        return "An appointment can't run past midnight."
    if local_start.weekday() not in parse_days(doctor):
        return f"{doctor.name} doesn't see patients on {local_start.strftime('%A')}s."
    open_minute = doctor.start_hour * 60
    close_minute = doctor.end_hour * 60
    start_minute = local_start.hour * 60 + local_start.minute
    end_minute = local_end.hour * 60 + local_end.minute
    if start_minute < open_minute or end_minute > close_minute:
        return (
            f"{doctor.name} is available between {_fmt_hour(doctor.start_hour)} and "
            f"{_fmt_hour(doctor.end_hour)}."
        )
    return None


def _fmt_hour(hour: int) -> str:
    suffix = "AM" if hour < 12 or hour == 24 else "PM"
    display = hour % 12 or 12
    return f"{display} {suffix}"


async def validate_slot(
    session: AsyncSession,
    doctor: Optional[Doctor],
    start: datetime,
    end: datetime,
    exclude_booking_id: Optional[str] = None,
) -> None:
    """Raises HTTPException with a customer-readable message if the slot can't
    be booked. Checks, in order: in the future, within the doctor's working
    hours, and not already taken."""
    if start <= datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="That time has already passed. Please choose a future time.")

    if doctor is not None:
        problem = _working_hours_problem(doctor, start, end)
        if problem:
            raise HTTPException(status_code=400, detail=problem)

    if not await slot_is_free(session, start, end, doctor.id if doctor else None, exclude_booking_id):
        raise HTTPException(status_code=409, detail="That time slot is already booked")


async def free_slots(session: AsyncSession, doctor: Doctor, day: date) -> list[tuple[datetime, datetime]]:
    """Free 30-minute slots for `day` (a clinic-local date), in UTC."""
    if day.weekday() not in parse_days(doctor):
        return []

    tz = clinic_tz()
    day_start = datetime.combine(day, time(doctor.start_hour), tzinfo=tz).astimezone(timezone.utc)
    day_end = (
        datetime.combine(day, time(0), tzinfo=tz) + timedelta(hours=doctor.end_hour)
    ).astimezone(timezone.utc)

    busy_rows = await session.execute(
        select(Booking.start_time, Booking.end_time).where(
            Booking.doctor_id == doctor.id,
            Booking.status.in_(_ACTIVE_STATUSES),
            Booking.start_time < day_end,
            Booking.end_time > day_start,
        )
    )
    busy = [
        (
            s.replace(tzinfo=timezone.utc) if s.tzinfo is None else s,
            e.replace(tzinfo=timezone.utc) if e.tzinfo is None else e,
        )
        for s, e in busy_rows.all()
    ]

    now = datetime.now(timezone.utc)
    slots = []
    cursor = day_start
    step = timedelta(minutes=SLOT_MINUTES)
    while cursor + step <= day_end:
        slot_end = cursor + step
        if cursor > now and not any(cursor < b_end and slot_end > b_start for b_start, b_end in busy):
            slots.append((cursor, slot_end))
        cursor = slot_end
    return slots
