from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from models import (
    Booking, BookingStatus, Doctor, Escalation, EscalationMessage, EscalationStatus, Message,
    Prescription, User, UserRole,
)
from auth import require_roles
from schemas import (
    AssignedDoctorRead, EscalationMessageCreate, EscalationMessageRead, EscalationRead,
    EscalationResolve, EscalationThread, MessageCreate, MessageRead, PatientRead,
    PrescriptionCreate, PrescriptionRead, ThreadRead,
)
from services import doctor_profile_for

router = APIRouter()

_STAFF = ("admin", "doctor", "nurse")
_ACTIVE = (BookingStatus.PENDING.value, BookingStatus.ACCEPTED.value)


def _staff_label(user: Optional[User]) -> str:
    if user is None:
        return "Admin"
    return user.name or user.email


# ---------------------------------------------------------------------------
# Assignment: which doctor/patient pairs are allowed to talk
# ---------------------------------------------------------------------------
async def _is_assigned(session: AsyncSession, patient: User, doctor: Doctor) -> bool:
    booking = await session.execute(
        select(Booking.id).where(
            Booking.doctor_id == doctor.id,
            Booking.status.in_(_ACTIVE),
            or_(Booking.patient_user_id == patient.id, Booking.customer_email == patient.email),
        ).limit(1)
    )
    if booking.first() is not None:
        return True
    rx = await session.execute(
        select(Prescription.id).where(
            Prescription.doctor_id == doctor.id, Prescription.patient_email == patient.email
        ).limit(1)
    )
    return rx.first() is not None


# ---------------------------------------------------------------------------
# Prescriptions - written by doctors, only *repeated* by the AI
# ---------------------------------------------------------------------------
@router.post("/prescriptions", response_model=List[PrescriptionRead], status_code=201)
async def create_prescription(
    payload: PrescriptionCreate,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_roles("doctor")),
):
    profile = await doctor_profile_for(session, user)
    doctor_name = (profile.name if profile else None) or user.name or user.email
    patient_email = payload.patient_email.strip().lower()
    # One timestamp for every line, so the UI can group lines from the same visit.
    written_at = datetime.now(timezone.utc)

    rows = []
    for line in payload.medicines:
        row = Prescription(
            created_at=written_at,
            patient_email=patient_email,
            patient_name=payload.patient_name,
            doctor_id=profile.id if profile else None,
            doctor_name=doctor_name,
            booking_id=payload.booking_id,
            diagnosis=payload.diagnosis.strip(),
            medicine_name=line.medicine_name.strip(),
            dosage=line.dosage.strip(),
            timing=line.timing.strip(),
            duration=line.duration,
            instructions=line.instructions,
        )
        session.add(row)
        rows.append(row)
    await session.commit()
    for row in rows:
        await session.refresh(row)
    return rows


@router.get("/prescriptions", response_model=List[PrescriptionRead])
async def list_prescriptions(
    patient_email: str = Query(...),
    session: AsyncSession = Depends(get_session),
    _user=Depends(require_roles(*_STAFF)),
):
    return await prescriptions_for_email(session, patient_email)


@router.get("/prescriptions/mine", response_model=List[PrescriptionRead])
async def my_prescriptions(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_roles("patient")),
):
    return await prescriptions_for_email(session, user.email)


async def prescriptions_for_email(session: AsyncSession, email: str) -> list[Prescription]:
    rows = await session.execute(
        select(Prescription)
        .where(Prescription.patient_email == email.strip().lower())
        .order_by(Prescription.created_at.desc())
    )
    return list(rows.scalars().all())


# ---------------------------------------------------------------------------
# Patients (for the doctor / nurse / admin side)
# ---------------------------------------------------------------------------
@router.get("/patients", response_model=List[PatientRead])
async def list_patients(
    session: AsyncSession = Depends(get_session),
    user: Optional[User] = Depends(require_roles(*_STAFF)),
):
    """Patients seen through bookings. A doctor sees their own patients; admins
    and nurses see everyone."""
    query = select(Booking).where(Booking.status.in_(_ACTIVE)).order_by(Booking.start_time.desc())
    if user is not None and user.role == UserRole.DOCTOR.value:
        profile = await doctor_profile_for(session, user)
        if profile is None:
            return []
        query = query.where(Booking.doctor_id == profile.id)
    bookings = (await session.execute(query)).scalars().all()

    accounts = {
        u.email.lower(): u.id
        for u in (await session.execute(select(User).where(User.role == UserRole.PATIENT.value))).scalars().all()
    }

    patients: dict[str, PatientRead] = {}
    for b in bookings:
        key = b.customer_email.lower()
        start = b.start_time if b.start_time.tzinfo else b.start_time.replace(tzinfo=timezone.utc)
        entry = patients.get(key)
        if entry is None:
            patients[key] = PatientRead(
                name=b.customer_name, email=key, user_id=accounts.get(key), bookings=1, last_booking_at=start,
            )
        else:
            entry.bookings += 1
            if entry.last_booking_at is None or start > entry.last_booking_at:
                entry.last_booking_at = start
    return sorted(patients.values(), key=lambda p: p.last_booking_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)


@router.get("/my/doctors", response_model=List[AssignedDoctorRead])
async def my_doctors(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_roles("patient")),
):
    """Doctors this patient can message: those they have a booking or prescription with."""
    doctors = (await session.execute(select(Doctor).where(Doctor.user_id.is_not(None)))).scalars().all()
    out = []
    for doctor in doctors:
        if await _is_assigned(session, user, doctor):
            out.append(AssignedDoctorRead(doctor_id=doctor.id, user_id=doctor.user_id, name=doctor.name, specialty=doctor.specialty))
    return out


# ---------------------------------------------------------------------------
# Doctor <-> patient messaging (human to human - the AI is not in this thread)
# ---------------------------------------------------------------------------
async def _may_message(session: AsyncSession, sender: User, recipient: User) -> bool:
    if sender.role == UserRole.PATIENT.value and recipient.role == UserRole.DOCTOR.value:
        patient, doctor_user = sender, recipient
    elif sender.role == UserRole.DOCTOR.value and recipient.role == UserRole.PATIENT.value:
        patient, doctor_user = recipient, sender
    else:
        return False
    profile = await doctor_profile_for(session, doctor_user)
    return profile is not None and await _is_assigned(session, patient, profile)


@router.get("/messages/threads", response_model=List[ThreadRead])
async def message_threads(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_roles("doctor", "patient")),
):
    rows = (
        await session.execute(
            select(Message)
            .where(or_(Message.sender_id == user.id, Message.recipient_id == user.id))
            .order_by(Message.created_at.desc())
            .limit(500)
        )
    ).scalars().all()

    threads: dict[str, ThreadRead] = {}
    for m in rows:
        other_id = m.recipient_id if m.sender_id == user.id else m.sender_id
        thread = threads.get(other_id)
        if thread is None:
            other = await session.get(User, other_id)
            if other is None:
                continue
            at = m.created_at if m.created_at.tzinfo else m.created_at.replace(tzinfo=timezone.utc)
            thread = threads[other_id] = ThreadRead(
                user_id=other_id, name=other.name or other.email, role=other.role,
                last_message=m.content[:120], last_at=at,
            )
        if m.recipient_id == user.id and m.read_at is None:
            thread.unread += 1
    return list(threads.values())


@router.get("/messages/with/{other_id}", response_model=List[MessageRead])
async def message_thread(
    other_id: str,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_roles("doctor", "patient")),
):
    rows = (
        await session.execute(
            select(Message)
            .where(
                or_(
                    and_(Message.sender_id == user.id, Message.recipient_id == other_id),
                    and_(Message.sender_id == other_id, Message.recipient_id == user.id),
                )
            )
            .order_by(Message.created_at)
        )
    ).scalars().all()

    now = datetime.now(timezone.utc)
    for m in rows:
        if m.recipient_id == user.id and m.read_at is None:
            m.read_at = now
    await session.commit()
    return rows


@router.post("/messages", response_model=MessageRead, status_code=201)
async def send_message(
    payload: MessageCreate,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_roles("doctor", "patient")),
):
    recipient = await session.get(User, payload.recipient_id)
    if recipient is None or not await _may_message(session, user, recipient):
        raise HTTPException(
            status_code=403,
            detail="You can only message a doctor you have an appointment or prescription with (and vice versa).",
        )
    message = Message(sender_id=user.id, recipient_id=recipient.id, content=payload.content.strip())
    session.add(message)
    await session.commit()
    await session.refresh(message)
    return message


# ---------------------------------------------------------------------------
# Emergency / pregnancy queue - doctors and nurses only
# ---------------------------------------------------------------------------
@router.get("/escalations", response_model=List[EscalationRead])
async def list_escalations(
    status: str = Query(default="open", pattern="^(open|resolved|all)$"),
    session: AsyncSession = Depends(get_session),
    _user=Depends(require_roles("doctor", "nurse")),
):
    query = select(Escalation).order_by(Escalation.created_at.desc()).limit(200)
    if status != "all":
        query = query.where(Escalation.status == status)
    return (await session.execute(query)).scalars().all()


async def _load_escalation(session: AsyncSession, escalation_id: str) -> Escalation:
    escalation = await session.get(Escalation, escalation_id)
    if escalation is None:
        raise HTTPException(status_code=404, detail="Case not found")
    return escalation


@router.get("/escalations/{escalation_id}/messages", response_model=List[EscalationMessageRead])
async def escalation_messages(
    escalation_id: str,
    session: AsyncSession = Depends(get_session),
    _user=Depends(require_roles("doctor", "nurse")),
):
    await _load_escalation(session, escalation_id)
    rows = await session.execute(
        select(EscalationMessage).where(EscalationMessage.escalation_id == escalation_id).order_by(EscalationMessage.created_at)
    )
    return rows.scalars().all()


@router.post("/escalations/{escalation_id}/messages", response_model=EscalationMessageRead, status_code=201)
async def staff_reply(
    escalation_id: str,
    payload: EscalationMessageCreate,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_roles("doctor", "nurse")),
):
    escalation = await _load_escalation(session, escalation_id)
    if escalation.status == EscalationStatus.RESOLVED.value:
        raise HTTPException(status_code=400, detail="This case is already resolved")

    if escalation.handled_by is None:
        escalation.handled_by = user.id
        escalation.handler_name = _staff_label(user)
        session.add(escalation)

    message = EscalationMessage(
        escalation_id=escalation_id, sender_role="staff",
        sender_name=_staff_label(user), content=payload.content.strip(),
    )
    session.add(message)
    await session.commit()
    await session.refresh(message)
    return message


@router.post("/escalations/{escalation_id}/resolve", response_model=EscalationRead)
async def resolve_escalation(
    escalation_id: str,
    payload: EscalationResolve,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_roles("doctor", "nurse")),
):
    escalation = await _load_escalation(session, escalation_id)
    escalation.status = EscalationStatus.RESOLVED.value
    escalation.resolution_note = payload.note
    escalation.resolved_at = datetime.now(timezone.utc)
    if escalation.handled_by is None:
        escalation.handled_by = user.id
        escalation.handler_name = _staff_label(user)
    session.add(escalation)
    await session.commit()
    await session.refresh(escalation)
    return escalation


# ---------------------------------------------------------------------------
# Patient side of an escalation. The case ID is an unguessable UUID that only
# the patient's browser received, so it acts as the access token for the thread.
# ---------------------------------------------------------------------------
@router.get("/public/escalations/{escalation_id}", response_model=EscalationThread)
async def public_escalation_thread(escalation_id: str, session: AsyncSession = Depends(get_session)):
    escalation = await _load_escalation(session, escalation_id)
    rows = await session.execute(
        select(EscalationMessage).where(EscalationMessage.escalation_id == escalation_id).order_by(EscalationMessage.created_at)
    )
    return EscalationThread(
        status=escalation.status,
        category=escalation.category,
        handler_name=escalation.handler_name,
        messages=[EscalationMessageRead.model_validate(m) for m in rows.scalars().all()],
    )


@router.post("/public/escalations/{escalation_id}/messages", response_model=EscalationMessageRead, status_code=201)
async def public_escalation_send(
    escalation_id: str,
    payload: EscalationMessageCreate,
    session: AsyncSession = Depends(get_session),
):
    escalation = await _load_escalation(session, escalation_id)
    if escalation.status == EscalationStatus.RESOLVED.value:
        raise HTTPException(status_code=400, detail="This case has been resolved. Please start a new chat if you need more help.")
    message = EscalationMessage(
        escalation_id=escalation_id, sender_role="patient",
        sender_name=escalation.patient_name or "Patient", content=payload.content.strip(),
    )
    session.add(message)
    await session.commit()
    await session.refresh(message)
    return message
