"""
Automatic appointment reminders.

A background task wakes up every REMINDER_INTERVAL_SECONDS and emails both the
patient and the doctor about any *accepted* appointment starting within the
next REMINDER_HOURS_BEFORE hours. Each booking is reminded once.

Note: on a host that puts the service to sleep when idle (e.g. Render's free
tier) the loop only runs while the service is awake.
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import AsyncSessionLocal
from models import Booking, BookingStatus, Doctor, User
from notifications import notify_doctor_reminder, notify_patient_reminder

logger = logging.getLogger(__name__)


async def _doctor_email(session: AsyncSession, doctor: Doctor) -> Optional[str]:
    if doctor.email:
        return doctor.email
    if doctor.user_id:
        user = await session.get(User, doctor.user_id)
        if user:
            return user.email
    return None


async def send_due_reminders() -> int:
    """Sends every reminder that is due right now. Returns how many bookings
    were processed."""
    now = datetime.now(timezone.utc)
    horizon = now + timedelta(hours=settings.REMINDER_HOURS_BEFORE)
    processed = 0

    async with AsyncSessionLocal() as session:
        due = (
            await session.execute(
                select(Booking).where(
                    Booking.status == BookingStatus.ACCEPTED.value,
                    Booking.reminder_sent.is_(False),
                    Booking.start_time > now,
                    Booking.start_time <= horizon,
                )
            )
        ).scalars().all()

        for booking in due:
            doctor = await session.get(Doctor, booking.doctor_id) if booking.doctor_id else None
            await notify_patient_reminder(booking, doctor.name if doctor else None)
            if doctor:
                doctor_email = await _doctor_email(session, doctor)
                if doctor_email:
                    await notify_doctor_reminder(booking, doctor_email, doctor.name)
            # Marked even if SMTP failed (send_email logs the error): retrying
            # a broken mail setup every few minutes forever helps nobody.
            booking.reminder_sent = True
            processed += 1

        await session.commit()

    if processed:
        logger.info("Sent reminders for %d appointment(s)", processed)
    return processed


async def reminder_loop() -> None:
    while True:
        try:
            await send_due_reminders()
        except Exception:
            logger.exception("Reminder run failed")
        await asyncio.sleep(settings.REMINDER_INTERVAL_SECONDS)
