from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, ConfigDict, Field, field_validator

from models import BookingStatus, UserRole


def _as_utc(v: datetime) -> datetime:
    """SQLite has no real timezone storage - even with DateTime(timezone=True),
    values come back from the DB naive. Every datetime this API stores or
    reads is UTC (we always write datetime.now(timezone.utc) or a client's
    already-UTC ISO timestamp), so if it comes back naive we just tag it as
    UTC rather than leaving it ambiguous. Without this, FastAPI serializes a
    naive datetime with no 'Z'/offset suffix, and browsers then parse that
    string as *local* time - silently shifting every booking by the reader's
    UTC offset (e.g. a 1pm IST booking would render as ~7:30am)."""
    if v.tzinfo is None:
        return v.replace(tzinfo=timezone.utc)
    return v.astimezone(timezone.utc)


def _lower_email(v):
    """Emails are matched across bookings, accounts and prescriptions, so they
    are always stored lower-case."""
    return v.strip().lower() if isinstance(v, str) else v


# ---------------------------------------------------------------------------
# Booking schemas
# ---------------------------------------------------------------------------
class BookingCreate(BaseModel):
    customer_name: str
    customer_email: EmailStr
    customer_phone: Optional[str] = None
    reason: str
    doctor_id: Optional[str] = None
    start_time: datetime
    end_time: datetime

    @field_validator("customer_email", mode="after")
    @classmethod
    def lower_customer_email(cls, v):
        return _lower_email(v)

    # Normalise to UTC on the way in: SQLite drops the offset when storing, so
    # a client sending "+05:30" would otherwise be stored as if it were UTC.
    @field_validator("start_time", "end_time", mode="after")
    @classmethod
    def normalise_utc(cls, v):
        return _as_utc(v)

    @field_validator("end_time")
    @classmethod
    def end_after_start(cls, v, info):
        start = info.data.get("start_time")
        if start and v <= start:
            raise ValueError("end_time must be after start_time")
        return v


class StatusUpdate(BaseModel):
    status: BookingStatus


class BookingCancel(BaseModel):
    # Required for anyone who isn't signed in: booking ID + email together
    # prove the caller is the person who made the booking.
    customer_email: Optional[EmailStr] = None

    @field_validator("customer_email", mode="after")
    @classmethod
    def lower_email(cls, v):
        return _lower_email(v)


class BookingReschedule(BaseModel):
    customer_email: Optional[EmailStr] = None
    start_time: datetime
    end_time: datetime

    @field_validator("customer_email", mode="after")
    @classmethod
    def lower_email(cls, v):
        return _lower_email(v)

    @field_validator("start_time", "end_time", mode="after")
    @classmethod
    def normalise_utc(cls, v):
        return _as_utc(v)

    @field_validator("end_time")
    @classmethod
    def end_after_start(cls, v, info):
        start = info.data.get("start_time")
        if start and v <= start:
            raise ValueError("end_time must be after start_time")
        return v


class BookingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    customer_name: str
    customer_email: str
    customer_phone: Optional[str] = None
    doctor_id: Optional[str] = None
    doctor_name: Optional[str] = None
    reason: str
    start_time: datetime
    end_time: datetime
    status: str
    created_at: datetime

    @field_validator("start_time", "end_time", "created_at", mode="after")
    @classmethod
    def tag_utc(cls, v):
        return _as_utc(v)


# ---------------------------------------------------------------------------
# Doctors
# ---------------------------------------------------------------------------
class DoctorRead(BaseModel):
    id: str
    name: str
    specialty: str
    available_days: list[int]
    start_hour: int
    end_hour: int


class DoctorAdminRead(DoctorRead):
    email: Optional[str] = None
    user_id: Optional[str] = None


class DoctorCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    specialty: str = Field(min_length=2, max_length=100)
    email: Optional[EmailStr] = None
    available_days: list[int] = [0, 1, 2, 3, 4, 5]
    start_hour: int = Field(default=9, ge=0, le=23)
    end_hour: int = Field(default=17, ge=1, le=24)
    # Optional: also create a login for this doctor.
    login_password: Optional[str] = Field(default=None, min_length=8)

    @field_validator("email", mode="after")
    @classmethod
    def lower_email(cls, v):
        return _lower_email(v)

    @field_validator("available_days")
    @classmethod
    def valid_days(cls, v):
        if not v or any(d < 0 or d > 6 for d in v):
            raise ValueError("available_days must be a non-empty list of weekday numbers 0 (Mon) - 6 (Sun)")
        return sorted(set(v))

    @field_validator("end_hour")
    @classmethod
    def end_after_start_hour(cls, v, info):
        start = info.data.get("start_hour")
        if start is not None and v <= start:
            raise ValueError("end_hour must be after start_hour")
        return v


class DoctorAccountCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)

    @field_validator("email", mode="after")
    @classmethod
    def lower_email(cls, v):
        return _lower_email(v)


class SlotRead(BaseModel):
    start_time: datetime
    end_time: datetime


# ---------------------------------------------------------------------------
# Auth schemas
# ---------------------------------------------------------------------------
class UserSignup(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    role: UserRole = UserRole.STAFF
    name: Optional[str] = None

    @field_validator("email", mode="after")
    @classmethod
    def lower_email(cls, v):
        return _lower_email(v)


class PatientRegister(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    name: str = Field(min_length=2, max_length=100)

    @field_validator("email", mode="after")
    @classmethod
    def lower_email(cls, v):
        return _lower_email(v)


class UserLogin(BaseModel):
    email: EmailStr
    password: str

    @field_validator("email", mode="after")
    @classmethod
    def lower_email(cls, v):
        return _lower_email(v)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    name: Optional[str] = None
    role: str
    created_at: datetime

    @field_validator("created_at", mode="after")
    @classmethod
    def tag_utc(cls, v):
        return _as_utc(v)


# ---------------------------------------------------------------------------
# Prescriptions & messaging
# ---------------------------------------------------------------------------
class MedicineLine(BaseModel):
    medicine_name: str = Field(min_length=1, max_length=120)
    dosage: str = Field(min_length=1, max_length=120)
    timing: str = Field(min_length=1, max_length=200)
    duration: Optional[str] = Field(default=None, max_length=120)
    instructions: Optional[str] = Field(default=None, max_length=600)


class PrescriptionCreate(BaseModel):
    patient_email: EmailStr
    patient_name: Optional[str] = None
    diagnosis: str = Field(min_length=2, max_length=200)
    booking_id: Optional[str] = None
    medicines: list[MedicineLine] = Field(min_length=1, max_length=20)


class PrescriptionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    patient_email: str
    patient_name: Optional[str] = None
    doctor_id: Optional[str] = None
    doctor_name: str
    diagnosis: str
    medicine_name: str
    dosage: str
    timing: str
    duration: Optional[str] = None
    instructions: Optional[str] = None
    created_at: datetime

    @field_validator("created_at", mode="after")
    @classmethod
    def tag_utc(cls, v):
        return _as_utc(v)


class MessageCreate(BaseModel):
    recipient_id: str
    content: str = Field(min_length=1, max_length=2000)


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    sender_id: str
    recipient_id: str
    content: str
    created_at: datetime
    read_at: Optional[datetime] = None

    @field_validator("created_at", mode="after")
    @classmethod
    def tag_utc(cls, v):
        return _as_utc(v)


class ThreadRead(BaseModel):
    user_id: str
    name: str
    role: str
    last_message: Optional[str] = None
    last_at: Optional[datetime] = None
    unread: int = 0


# ---------------------------------------------------------------------------
# Emergency / pregnancy escalations
# ---------------------------------------------------------------------------
class EscalationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    category: str
    status: str
    patient_name: Optional[str] = None
    patient_email: Optional[str] = None
    trigger_text: str
    handler_name: Optional[str] = None
    resolution_note: Optional[str] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None

    @field_validator("created_at", "resolved_at", mode="after")
    @classmethod
    def tag_utc(cls, v):
        return _as_utc(v) if v else v


class EscalationMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    sender_role: str
    sender_name: Optional[str] = None
    content: str
    created_at: datetime

    @field_validator("created_at", mode="after")
    @classmethod
    def tag_utc(cls, v):
        return _as_utc(v)


class EscalationMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


class EscalationResolve(BaseModel):
    note: Optional[str] = Field(default=None, max_length=1000)


class EscalationThread(BaseModel):
    """What the patient sees while waiting for a doctor or nurse."""

    status: str
    category: str
    handler_name: Optional[str] = None
    messages: list[EscalationMessageRead]


class PatientRead(BaseModel):
    name: str
    email: str
    user_id: Optional[str] = None
    bookings: int = 0
    last_booking_at: Optional[datetime] = None


class AssignedDoctorRead(BaseModel):
    doctor_id: str
    user_id: str
    name: str
    specialty: str


# ---------------------------------------------------------------------------
# Public chat schemas
# ---------------------------------------------------------------------------
class ChatMessage(BaseModel):
    # Only user/assistant turns are accepted from the browser. Letting a client
    # send "system" or "tool" turns would let anyone rewrite the assistant's rules.
    role: Literal["user", "assistant"]
    content: str = Field(max_length=2000)


class PublicChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)


class PublicChatResponse(BaseModel):
    reply: str
    booking: Optional[BookingRead] = None
    # The doctor's own prescription text, attached verbatim by the backend so
    # the patient never has to rely on the model retyping a dose correctly.
    prescriptions: Optional[list[PrescriptionRead]] = None
    # Set when the emergency / pregnancy override fired and the conversation
    # has been handed to doctors and nurses.
    escalated: bool = False
    escalation_id: Optional[str] = None
    escalation_category: Optional[str] = None


# ---------------------------------------------------------------------------
# Staff AI agent schemas
# ---------------------------------------------------------------------------
class AgentQuery(BaseModel):
    query: str = Field(min_length=1, max_length=1000)


class AgentResponse(BaseModel):
    intent: str
    entities: dict
    message: str
    result: Optional[dict] = None
