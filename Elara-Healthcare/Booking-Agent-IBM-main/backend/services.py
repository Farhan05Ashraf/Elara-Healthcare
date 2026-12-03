"""
Booking business logic shared by the REST routes and the AI tools.
"""

import asyncio
from datetime import datetime, timezone
from typing import Optional

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models import Booking, BookingStatus, Doctor, User, UserRole
from notifications import (
    notify_booking_cancelled,
    notify_booking_created,
    notify_booking_rescheduled,
)
from scheduling import doctor_name_map, get_doctor, validate_slot
from schemas import BookingCreate, BookingRead

# Serialises "check the slot is free, then insert" so two simultaneous requests
# can't both grab the same slot. Enough for a single-process deployment.
_booking_lock = asyncio.Lock()

_ACTIVE = (BookingStatus.PENDING.value, BookingStatus.ACCEPTED.value)


async def serialize_bookings(session: AsyncSession, bookings: list[Booking]) -> list[BookingRead]:
    names = await doctor_name_map(session, (b.doctor_id for b in bookings))
    out = []
    for booking in bookings:
        item = BookingRead.model_validate(booking)
        item.doctor_name = names.get(booking.doctor_id)
        out.append(item)
    return out


async def serialize_booking(session: AsyncSession, booking: Booking) -> BookingRead:
    return (await serialize_bookings(session, [booking]))[0]


async def doctor_profile_for(session: AsyncSession, user: Optional[User]) -> Optional[Doctor]:
    if user is None or user.role != UserRole.DOCTOR.value:
        return None
    result = await session.execute(select(Doctor).where(Doctor.user_id == user.id))
    return result.scalars().first()


def _same_email(a: Optional[str], b: Optional[str]) -> bool:
    return bool(a) and bool(b) and a.strip().lower() == b.strip().lower()


async def can_manage_booking(
    session: AsyncSession,
    booking: Booking,
    actor: Optional[User],
    email: Optional[str],
    admin_key_used: bool = False,
) -> bool:
    """Who may cancel / reschedule / change the status of a booking."""
    if admin_key_used or (actor is not None and actor.role in (UserRole.ADMIN.value, UserRole.NURSE.value)):
        return True
    if actor is not None and actor.role == UserRole.DOCTOR.value:
        profile = await doctor_profile_for(session, actor)
        return profile is not None and booking.doctor_id == profile.id
    if actor is not None and actor.role == UserRole.PATIENT.value:
        return booking.patient_user_id == actor.id or _same_email(booking.customer_email, actor.email)
    # Anonymous: the booking ID plus the email it was made with.
    return _same_email(booking.customer_email, email)


async def create_booking(
    session: AsyncSession,
    background_tasks: BackgroundTasks,
    payload: BookingCreate,
    patient: Optional[User] = None,
) -> Booking:
    doctor = None
    if payload.doctor_id:
        doctor = await get_doctor(session, payload.doctor_id)
        if doctor is None:
            raise HTTPException(status_code=404, detail="That doctor could not be found")

    async with _booking_lock:
        await validate_slot(session, doctor, payload.start_time, payload.end_time)

        booking = Booking(
            customer_name=payload.customer_name,
            customer_email=payload.customer_email,
            customer_phone=payload.customer_phone,
            reason=payload.reason,
            doctor_id=doctor.id if doctor else None,
            patient_user_id=patient.id if patient is not None and patient.role == UserRole.PATIENT.value else None,
            start_time=payload.start_time,
            end_time=payload.end_time,
            status=BookingStatus.PENDING.value,
        )
        session.add(booking)
        await session.commit()
        await session.refresh(booking)

    background_tasks.add_task(notify_booking_created, booking, doctor.name if doctor else None)
    return booking


async def _load_manageable(
    session: AsyncSession,
    booking_id: str,
    actor: Optional[User],
    email: Optional[str],
    admin_key_used: bool,
) -> Booking:
    booking = await session.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    if not await can_manage_booking(session, booking, actor, email, admin_key_used):
        if actor is None:
            # Don't reveal whether the ID exists to someone who can't prove they own it.
            raise HTTPException(status_code=404, detail="We couldn't find a booking with that ID and email.")
        raise HTTPException(status_code=403, detail="You don't have permission to change this booking")
    return booking


def _staff(actor: Optional[User], admin_key_used: bool) -> bool:
    return admin_key_used or (
        actor is not None
        and actor.role in (UserRole.ADMIN.value, UserRole.NURSE.value, UserRole.DOCTOR.value)
    )


async def cancel_booking(
    session: AsyncSession,
    background_tasks: BackgroundTasks,
    booking_id: str,
    actor: Optional[User] = None,
    email: Optional[str] = None,
    admin_key_used: bool = False,
) -> Booking:
    booking = await _load_manageable(session, booking_id, actor, email, admin_key_used)

    if booking.status not in _ACTIVE:
        raise HTTPException(status_code=400, detail=f"This booking is already {booking.status}.")
    start = booking.start_time if booking.start_time.tzinfo else booking.start_time.replace(tzinfo=timezone.utc)
    if not _staff(actor, admin_key_used) and start <= datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="That appointment has already started or passed.")

    booking.status = BookingStatus.CANCELLED.value
    session.add(booking)
    await session.commit()
    await session.refresh(booking)

    doctor = await get_doctor(session, booking.doctor_id)
    background_tasks.add_task(notify_booking_cancelled, booking, doctor.name if doctor else None)
    return booking


async def reschedule_booking(
    session: AsyncSession,
    background_tasks: BackgroundTasks,
    booking_id: str,
    new_start: datetime,
    new_end: datetime,
    actor: Optional[User] = None,
    email: Optional[str] = None,
    admin_key_used: bool = False,
) -> Booking:
    booking = await _load_manageable(session, booking_id, actor, email, admin_key_used)

    if booking.status not in _ACTIVE:
        raise HTTPException(status_code=400, detail=f"A {booking.status} booking can't be rescheduled.")

    doctor = await get_doctor(session, booking.doctor_id)

    async with _booking_lock:
        await validate_slot(session, doctor, new_start, new_end, exclude_booking_id=booking.id)
        booking.start_time = new_start
        booking.end_time = new_end
        booking.reminder_sent = False
        # A patient moving their own appointment needs the doctor to re-confirm;
        # staff moving it on someone's behalf keeps the existing status.
        if not _staff(actor, admin_key_used):
            booking.status = BookingStatus.PENDING.value
        session.add(booking)
        await session.commit()
        await session.refresh(booking)

    background_tasks.add_task(notify_booking_rescheduled, booking, doctor.name if doctor else None)
    return booking
