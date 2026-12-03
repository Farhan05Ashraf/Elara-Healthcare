import uuid
from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text
from sqlalchemy.orm import declarative_base

Base = declarative_base()


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class BookingStatus(str, Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class UserRole(str, Enum):
    ADMIN = "admin"
    STAFF = "staff"  # legacy role, kept so older accounts still load
    DOCTOR = "doctor"
    NURSE = "nurse"
    PATIENT = "patient"


class EscalationCategory(str, Enum):
    EMERGENCY = "emergency"
    PREGNANCY = "pregnancy"


class EscalationStatus(str, Enum):
    OPEN = "open"
    RESOLVED = "resolved"


class User(Base):
    """A logged-in user: admin, doctor, nurse or patient. Walk-in customers can
    still book without an account (name + email), exactly as before."""

    __tablename__ = "users"

    id = Column(String, primary_key=True, default=_uuid)
    email = Column(String, unique=True, nullable=False, index=True)
    name = Column(String, nullable=True)
    hashed_password = Column(String, nullable=False)
    role = Column(String, default=UserRole.STAFF.value, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now)


class Doctor(Base):
    """A bookable doctor. `user_id` links to a login (optional - a doctor can be
    bookable before anyone has created their account)."""

    __tablename__ = "doctors"

    id = Column(String, primary_key=True, default=_uuid)
    user_id = Column(String, nullable=True, index=True)
    name = Column(String, nullable=False)
    specialty = Column(String, nullable=False)
    email = Column(String, nullable=True)
    # Weekdays the doctor works, Monday=0 ... Sunday=6, comma separated.
    available_days = Column(String, default="0,1,2,3,4,5", nullable=False)
    # Working hours are clinic-local (IST) wall-clock hours, 24h clock.
    start_hour = Column(Integer, default=9, nullable=False)
    end_hour = Column(Integer, default=17, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now)


class Booking(Base):
    __tablename__ = "bookings"

    id = Column(String, primary_key=True, default=_uuid)

    customer_name = Column(String, nullable=False)
    customer_email = Column(String, nullable=False)
    customer_phone = Column(String, nullable=True)

    doctor_id = Column(String, nullable=True, index=True)
    patient_user_id = Column(String, nullable=True, index=True)

    reason = Column(String, nullable=False)
    start_time = Column(DateTime(timezone=True), nullable=False)
    end_time = Column(DateTime(timezone=True), nullable=False)

    status = Column(String, default=BookingStatus.PENDING.value, nullable=False)
    reminder_sent = Column(Boolean, default=False, nullable=False)

    created_at = Column(DateTime(timezone=True), default=_now)


# ---------------------------------------------------------------------------
# Medical knowledge base (predefined, clinician-reviewed data - the AI only
# ever *retrieves* from these tables, it never invents medical content)
# ---------------------------------------------------------------------------
class Disease(Base):
    __tablename__ = "diseases"

    id = Column(String, primary_key=True, default=_uuid)
    name = Column(String, unique=True, nullable=False, index=True)
    description = Column(Text, nullable=False)
    # Comma separated, lowercase symptom phrases.
    symptoms = Column(Text, nullable=False)
    is_emergency = Column(Boolean, default=False, nullable=False)
    specialty = Column(String, nullable=True)
    care_note = Column(Text, nullable=True)


class Medicine(Base):
    __tablename__ = "medicines"

    id = Column(String, primary_key=True, default=_uuid)
    name = Column(String, unique=True, nullable=False, index=True)
    drug_class = Column(String, nullable=True)
    general_instructions = Column(Text, nullable=True)
    requires_prescription = Column(Boolean, default=True, nullable=False)


class DiseaseMedicine(Base):
    __tablename__ = "disease_medicines"

    disease_id = Column(String, primary_key=True)
    medicine_id = Column(String, primary_key=True)


class Prescription(Base):
    """One medicine line written by a doctor. These are the only prescription
    facts the AI is allowed to repeat back to a patient."""

    __tablename__ = "prescriptions"

    id = Column(String, primary_key=True, default=_uuid)
    patient_email = Column(String, nullable=False, index=True)
    patient_name = Column(String, nullable=True)
    doctor_id = Column(String, nullable=True, index=True)
    doctor_name = Column(String, nullable=False)
    booking_id = Column(String, nullable=True)
    diagnosis = Column(String, nullable=False)
    medicine_name = Column(String, nullable=False)
    dosage = Column(String, nullable=False)
    timing = Column(String, nullable=False)
    duration = Column(String, nullable=True)
    instructions = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now)


# ---------------------------------------------------------------------------
# Doctor <-> patient messaging
# ---------------------------------------------------------------------------
class Message(Base):
    __tablename__ = "messages"

    id = Column(String, primary_key=True, default=_uuid)
    sender_id = Column(String, nullable=False, index=True)
    recipient_id = Column(String, nullable=False, index=True)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now)
    read_at = Column(DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------------------
# Emergency / pregnancy override: the case is handed to doctors and nurses
# ---------------------------------------------------------------------------
class Escalation(Base):
    __tablename__ = "escalations"

    id = Column(String, primary_key=True, default=_uuid)
    category = Column(String, nullable=False)
    status = Column(String, default=EscalationStatus.OPEN.value, nullable=False, index=True)
    patient_user_id = Column(String, nullable=True)
    patient_name = Column(String, nullable=True)
    patient_email = Column(String, nullable=True)
    trigger_text = Column(Text, nullable=False)
    handled_by = Column(String, nullable=True)
    handler_name = Column(String, nullable=True)
    resolution_note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now)
    resolved_at = Column(DateTime(timezone=True), nullable=True)


class EscalationMessage(Base):
    __tablename__ = "escalation_messages"

    id = Column(String, primary_key=True, default=_uuid)
    escalation_id = Column(String, nullable=False, index=True)
    sender_role = Column(String, nullable=False)  # "patient" | "staff"
    sender_name = Column(String, nullable=True)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now)
