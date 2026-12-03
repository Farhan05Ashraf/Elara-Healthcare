import logging
from datetime import timezone
from email.message import EmailMessage
from typing import Optional
from zoneinfo import ZoneInfo

import aiosmtplib

from config import settings
from models import Booking, Escalation

logger = logging.getLogger(__name__)


async def send_email(to_email: str, subject: str, body: str):
    message = EmailMessage()
    message["From"] = settings.SMTP_USER
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body)

    try:
        await aiosmtplib.send(
            message,
            hostname=settings.SMTP_HOST,
            port=settings.SMTP_PORT,
            start_tls=True,
            username=settings.SMTP_USER,
            password=settings.SMTP_PASSWORD,
        )
        logger.info(f"Email sent to {to_email}: {subject}")
    except Exception as e:
        logger.error(f"Failed to send email to {to_email}: {e}")


def _when(dt) -> str:
    """Times are stored in UTC; emails show the clinic's local time."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    local = dt.astimezone(ZoneInfo(settings.CLINIC_TZ))
    return local.strftime("%A, %d %B %Y at %I:%M %p IST")


def _with(doctor_name: Optional[str]) -> str:
    return f"Doctor: {doctor_name}\n" if doctor_name else ""


async def notify_booking_created(booking: Booking, doctor_name: Optional[str] = None):
    await send_email(
        booking.customer_email,
        f"Booking Received - {settings.BUSINESS_NAME}",
        f"Hi {booking.customer_name},\n\n"
        f"We received your booking request.\n\n"
        f"{_with(doctor_name)}"
        f"Reason: {booking.reason}\n"
        f"Requested time: {_when(booking.start_time)}\n\n"
        f"We'll confirm shortly.\n\n{settings.BUSINESS_NAME}",
    )


async def notify_booking_accepted(booking: Booking, doctor_name: Optional[str] = None):
    await send_email(
        booking.customer_email,
        f"Booking Confirmed - {settings.BUSINESS_NAME}",
        f"Hi {booking.customer_name},\n\n"
        f"Your booking is CONFIRMED.\n\n"
        f"{_with(doctor_name)}"
        f"Reason: {booking.reason}\n"
        f"Time: {_when(booking.start_time)}\n\n"
        f"See you then!\n\n{settings.BUSINESS_NAME}",
    )


async def notify_booking_rejected(booking: Booking, doctor_name: Optional[str] = None):
    await send_email(
        booking.customer_email,
        f"Booking Not Available - {settings.BUSINESS_NAME}",
        f"Hi {booking.customer_name},\n\n"
        f"Unfortunately we couldn't confirm your booking for:\n\n"
        f"{_with(doctor_name)}"
        f"Reason: {booking.reason}\n"
        f"Requested time: {_when(booking.start_time)}\n\n"
        f"Please try a different time slot.\n\n{settings.BUSINESS_NAME}",
    )


async def notify_booking_cancelled(booking: Booking, doctor_name: Optional[str] = None):
    await send_email(
        booking.customer_email,
        f"Booking Cancelled - {settings.BUSINESS_NAME}",
        f"Hi {booking.customer_name},\n\n"
        f"Your appointment has been cancelled.\n\n"
        f"{_with(doctor_name)}"
        f"Was scheduled for: {_when(booking.start_time)}\n\n"
        f"You're welcome to book a new time whenever you like.\n\n{settings.BUSINESS_NAME}",
    )


async def notify_booking_rescheduled(booking: Booking, doctor_name: Optional[str] = None):
    await send_email(
        booking.customer_email,
        f"Booking Rescheduled - {settings.BUSINESS_NAME}",
        f"Hi {booking.customer_name},\n\n"
        f"Your appointment has been rescheduled and is awaiting confirmation.\n\n"
        f"{_with(doctor_name)}"
        f"New time: {_when(booking.start_time)}\n\n{settings.BUSINESS_NAME}",
    )


async def notify_patient_reminder(booking: Booking, doctor_name: Optional[str] = None):
    await send_email(
        booking.customer_email,
        f"Appointment Reminder - {settings.BUSINESS_NAME}",
        f"Hi {booking.customer_name},\n\n"
        f"This is a reminder of your upcoming appointment.\n\n"
        f"{_with(doctor_name)}"
        f"Reason: {booking.reason}\n"
        f"When: {_when(booking.start_time)}\n"
        f"Booking ID: {booking.id}\n\n"
        f"If you can't make it, please cancel or reschedule in advance.\n\n{settings.BUSINESS_NAME}",
    )


async def notify_doctor_reminder(booking: Booking, doctor_email: str, doctor_name: str):
    await send_email(
        doctor_email,
        f"Upcoming appointment - {settings.BUSINESS_NAME}",
        f"Hello {doctor_name},\n\n"
        f"You have an upcoming appointment.\n\n"
        f"Patient: {booking.customer_name} ({booking.customer_email})\n"
        f"Reason: {booking.reason}\n"
        f"When: {_when(booking.start_time)}\n\n{settings.BUSINESS_NAME}",
    )


async def notify_escalation(recipient_emails: list[str], escalation: Escalation):
    label = "PREGNANCY-RELATED" if escalation.category == "pregnancy" else "POSSIBLE EMERGENCY"
    for email in recipient_emails:
        await send_email(
            email,
            f"[{label}] Patient needs a doctor or nurse - {settings.BUSINESS_NAME}",
            f"A patient's chat was handed over to clinical staff.\n\n"
            f"Category: {escalation.category}\n"
            f"Patient: {escalation.patient_name or 'Anonymous'}"
            f"{f' ({escalation.patient_email})' if escalation.patient_email else ''}\n"
            f"Message: {escalation.trigger_text}\n\n"
            f"Please open the Emergency queue in the staff dashboard to take over.\n\n"
            f"{settings.BUSINESS_NAME}",
        )
