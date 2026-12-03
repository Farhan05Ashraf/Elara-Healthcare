from datetime import date as date_type, datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from auth import get_optional_user, hash_password, require_roles
from database import get_session
from models import Booking, BookingStatus, Doctor, User, UserRole
from notifications import notify_booking_accepted, notify_booking_rejected
from reminders import send_due_reminders
from scheduling import clinic_tz, free_slots, get_doctor, parse_days
from schemas import (
    BookingCancel, BookingCreate, BookingRead, BookingReschedule, DoctorAccountCreate,
    DoctorAdminRead, DoctorCreate, DoctorRead, SlotRead, StatusUpdate,
)
from services import (
    can_manage_booking, cancel_booking, create_booking, doctor_profile_for,
    reschedule_booking, serialize_booking, serialize_bookings,
)

router = APIRouter()

_STAFF = ("admin", "doctor", "nurse")


def _doctor_read(doctor: Doctor) -> DoctorRead:
    return DoctorRead(
        id=doctor.id, name=doctor.name, specialty=doctor.specialty,
        available_days=parse_days(doctor), start_hour=doctor.start_hour, end_hour=doctor.end_hour,
    )


def _doctor_admin_read(doctor: Doctor) -> DoctorAdminRead:
    return DoctorAdminRead(
        id=doctor.id, name=doctor.name, specialty=doctor.specialty,
        available_days=parse_days(doctor), start_hour=doctor.start_hour, end_hour=doctor.end_hour,
        email=doctor.email, user_id=doctor.user_id,
    )


# ---------------------------------------------------------------------------
# Doctors
# ---------------------------------------------------------------------------
@router.get("/doctors", response_model=List[DoctorRead])
async def list_doctors(session: AsyncSession = Depends(get_session)):
    rows = await session.execute(select(Doctor).order_by(Doctor.name))
    return [_doctor_read(d) for d in rows.scalars().all()]


@router.get("/doctors/{doctor_id}/availability", response_model=List[SlotRead])
async def doctor_availability(
    doctor_id: str,
    date: Optional[date_type] = Query(default=None, description="Clinic-local date, YYYY-MM-DD. Defaults to today."),
    session: AsyncSession = Depends(get_session),
):
    doctor = await get_doctor(session, doctor_id)
    if doctor is None:
        raise HTTPException(status_code=404, detail="Doctor not found")
    day = date or datetime.now(clinic_tz()).date()
    return [SlotRead(start_time=s, end_time=e) for s, e in await free_slots(session, doctor, day)]


@router.get("/admin/doctors", response_model=List[DoctorAdminRead])
async def admin_list_doctors(
    session: AsyncSession = Depends(get_session),
    _user=Depends(require_roles("admin")),
):
    rows = await session.execute(select(Doctor).order_by(Doctor.name))
    return [_doctor_admin_read(d) for d in rows.scalars().all()]


@router.post("/doctors", response_model=DoctorAdminRead, status_code=201)
async def create_doctor(
    payload: DoctorCreate,
    session: AsyncSession = Depends(get_session),
    _user=Depends(require_roles("admin")),
):
    """Adds a bookable doctor. With an email *and* password it also creates the
    doctor's login so they can sign in and manage their own appointments."""
    if payload.login_password and not payload.email:
        raise HTTPException(status_code=422, detail="An email is required to create a login for the doctor")

    doctor = Doctor(
        name=payload.name.strip(),
        specialty=payload.specialty.strip(),
        email=payload.email,
        available_days=",".join(str(d) for d in payload.available_days),
        start_hour=payload.start_hour,
        end_hour=payload.end_hour,
    )

    if payload.login_password:
        existing = await session.execute(select(User).where(User.email == payload.email))
        if existing.scalars().first():
            raise HTTPException(status_code=409, detail="A user with that email already exists")
        user = User(
            email=payload.email,
            name=doctor.name,
            hashed_password=hash_password(payload.login_password),
            role=UserRole.DOCTOR.value,
        )
        session.add(user)
        await session.flush()
        doctor.user_id = user.id

    session.add(doctor)
    await session.commit()
    await session.refresh(doctor)
    return _doctor_admin_read(doctor)


@router.post("/doctors/{doctor_id}/account", response_model=DoctorAdminRead, status_code=201)
async def create_doctor_account(
    doctor_id: str,
    payload: DoctorAccountCreate,
    session: AsyncSession = Depends(get_session),
    _user=Depends(require_roles("admin")),
):
    """Gives an existing doctor profile a login (e.g. one of the sample doctors)."""
    doctor = await get_doctor(session, doctor_id)
    if doctor is None:
        raise HTTPException(status_code=404, detail="Doctor not found")
    if doctor.user_id:
        raise HTTPException(status_code=409, detail="This doctor already has a login")
    existing = await session.execute(select(User).where(User.email == payload.email))
    if existing.scalars().first():
        raise HTTPException(status_code=409, detail="A user with that email already exists")

    user = User(
        email=payload.email, name=doctor.name,
        hashed_password=hash_password(payload.password), role=UserRole.DOCTOR.value,
    )
    session.add(user)
    await session.flush()
    doctor.user_id = user.id
    if not doctor.email:
        doctor.email = payload.email
    session.add(doctor)
    await session.commit()
    await session.refresh(doctor)
    return _doctor_admin_read(doctor)


@router.delete("/doctors/{doctor_id}", status_code=204)
async def delete_doctor(
    doctor_id: str,
    session: AsyncSession = Depends(get_session),
    _user=Depends(require_roles("admin")),
):
    doctor = await get_doctor(session, doctor_id)
    if doctor is None:
        raise HTTPException(status_code=404, detail="Doctor not found")
    upcoming = await session.execute(
        select(Booking.id).where(
            Booking.doctor_id == doctor.id,
            Booking.status.in_([BookingStatus.PENDING.value, BookingStatus.ACCEPTED.value]),
            Booking.start_time > datetime.now(timezone.utc),
        ).limit(1)
    )
    if upcoming.first() is not None:
        raise HTTPException(status_code=409, detail="This doctor still has upcoming appointments - cancel or move them first")
    await session.delete(doctor)
    await session.commit()


# ---------------------------------------------------------------------------
# Bookings
# ---------------------------------------------------------------------------
@router.post("/bookings", response_model=BookingRead, status_code=201)
async def create_booking_route(
    payload: BookingCreate,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: Optional[User] = Depends(get_optional_user),
):
    """Anyone can book - no account needed. If a patient is signed in the
    booking is linked to their account."""
    booking = await create_booking(session, background_tasks, payload, patient=user)
    return await serialize_booking(session, booking)


@router.get("/bookings/mine", response_model=List[BookingRead])
async def my_bookings(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_roles("patient")),
):
    rows = await session.execute(
        select(Booking)
        .where(or_(Booking.patient_user_id == user.id, Booking.customer_email == user.email))
        .order_by(Booking.start_time.desc())
    )
    return await serialize_bookings(session, rows.scalars().all())


@router.get("/bookings", response_model=List[BookingRead])
async def list_bookings(
    status_filter: Optional[BookingStatus] = Query(default=None, alias="status"),
    session: AsyncSession = Depends(get_session),
    user: Optional[User] = Depends(require_roles(*_STAFF)),
):
    """Staff view. Admins and nurses see every booking; a doctor sees their own."""
    query = select(Booking).order_by(Booking.start_time)
    if user is not None and user.role == UserRole.DOCTOR.value:
        profile = await doctor_profile_for(session, user)
        if profile is None:
            return []
        query = query.where(Booking.doctor_id == profile.id)
    if status_filter:
        query = query.where(Booking.status == status_filter.value)
    rows = await session.execute(query)
    return await serialize_bookings(session, rows.scalars().all())


@router.get("/bookings/{booking_id}", response_model=BookingRead)
async def get_booking(booking_id: str, session: AsyncSession = Depends(get_session)):
    booking = await session.get(Booking, booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    return await serialize_booking(session, booking)


@router.patch("/bookings/{booking_id}/status", response_model=BookingRead)
async def update_status(
    booking_id: str,
    payload: StatusUpdate,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: Optional[User] = Depends(require_roles(*_STAFF)),
):
    """Staff accepts / rejects / cancels a booking. A doctor can only act on their own."""
    booking = await session.get(Booking, booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if not await can_manage_booking(session, booking, user, None, admin_key_used=user is None):
        raise HTTPException(status_code=403, detail="You don't have permission to change this booking")

    if payload.status == BookingStatus.CANCELLED:
        booking = await cancel_booking(
            session, background_tasks, booking_id, actor=user, admin_key_used=user is None
        )
        return await serialize_booking(session, booking)

    booking.status = payload.status.value
    session.add(booking)
    await session.commit()
    await session.refresh(booking)

    doctor = await get_doctor(session, booking.doctor_id)
    doctor_name = doctor.name if doctor else None
    if payload.status == BookingStatus.ACCEPTED:
        background_tasks.add_task(notify_booking_accepted, booking, doctor_name)
    elif payload.status == BookingStatus.REJECTED:
        background_tasks.add_task(notify_booking_rejected, booking, doctor_name)

    return await serialize_booking(session, booking)


@router.post("/bookings/{booking_id}/cancel", response_model=BookingRead)
async def cancel_booking_route(
    booking_id: str,
    payload: BookingCancel,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: Optional[User] = Depends(get_optional_user),
):
    """Patient-facing cancel. Signed in: must be your booking. Not signed in:
    the booking ID plus the email it was made with."""
    booking = await cancel_booking(
        session, background_tasks, booking_id, actor=user, email=payload.customer_email
    )
    return await serialize_booking(session, booking)


@router.post("/bookings/{booking_id}/reschedule", response_model=BookingRead)
async def reschedule_booking_route(
    booking_id: str,
    payload: BookingReschedule,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: Optional[User] = Depends(get_optional_user),
):
    booking = await reschedule_booking(
        session, background_tasks, booking_id, payload.start_time, payload.end_time,
        actor=user, email=payload.customer_email,
    )
    return await serialize_booking(session, booking)


@router.delete("/bookings/{booking_id}", status_code=204)
async def delete_booking(
    booking_id: str,
    session: AsyncSession = Depends(get_session),
    _user=Depends(require_roles("admin")),
):
    booking = await session.get(Booking, booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    await session.delete(booking)
    await session.commit()


# ---------------------------------------------------------------------------
# Reminders
# ---------------------------------------------------------------------------
@router.post("/reminders/run")
async def run_reminders(_user=Depends(require_roles(*_STAFF))):
    """Sends any reminder that's due right now instead of waiting for the next
    scheduled run - handy for demos and testing."""
    return {"processed": await send_due_reminders()}
