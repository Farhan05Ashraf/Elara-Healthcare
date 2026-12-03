import asyncio
import contextlib
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import AsyncSessionLocal, init_db, get_session
from knowledge import seed_knowledge, seed_sample_doctors
from models import User, UserRole
from reminders import reminder_loop
from schemas import PatientRegister, TokenResponse, UserLogin, UserRead, UserSignup
from auth import (
    hash_password, verify_password, create_access_token,
    get_current_user, require_roles,
)
from routes_ai import router as ai_router
from routes_bookings import router as bookings_router
from routes_clinical import router as clinical_router


# ---------------------------------------------------------------------------
# Startup: create the database tables, load the reference data, and start the
# background reminder job
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    async with AsyncSessionLocal() as session:
        await seed_knowledge(session)
        if settings.SEED_SAMPLE_DATA:
            await seed_sample_doctors(session)

    reminder_task = asyncio.create_task(reminder_loop())
    try:
        yield
    finally:
        reminder_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await reminder_task


app = FastAPI(title=f"{settings.BUSINESS_NAME} Hospital Management API", lifespan=lifespan)

# ---------------------------------------------------------------------------
# CORS - lets a frontend hosted on a different origin (e.g. your Vercel
# deployment) call this API from the browser. Configure allowed origins via
# the CORS_ORIGINS env var (comma-separated). Falls back to "*" for local
# dev if not set.
# ---------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------
@app.get("/health")
async def health():
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Auth routes
# ---------------------------------------------------------------------------
async def _email_taken(session: AsyncSession, email: str) -> bool:
    result = await session.execute(select(User.id).where(func.lower(User.email) == email.lower()).limit(1))
    return result.first() is not None


@app.post("/auth/signup", response_model=UserRead, status_code=201)
async def signup(
    payload: UserSignup,
    session: AsyncSession = Depends(get_session),
    _admin=Depends(require_roles("admin")),
):
    """
    Create an admin or nurse login. Protected by the admin key (or an existing
    admin's login) so random people can't create their own staff accounts.
    Doctors are added from the Doctors screen (they need a profile too) and
    patients register themselves at /auth/register.
    """
    if payload.role in (UserRole.DOCTOR, UserRole.PATIENT):
        raise HTTPException(
            status_code=422,
            detail="Doctors are added from the Doctors screen, and patients register themselves.",
        )
    if await _email_taken(session, payload.email):
        raise HTTPException(status_code=409, detail="A user with that email already exists")

    user = User(
        email=payload.email,
        name=payload.name,
        hashed_password=hash_password(payload.password),
        role=payload.role.value,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


@app.post("/auth/register", response_model=UserRead, status_code=201)
async def register_patient(payload: PatientRegister, session: AsyncSession = Depends(get_session)):
    """Open self-registration - always creates a *patient* account, nothing else."""
    if await _email_taken(session, payload.email):
        raise HTTPException(status_code=409, detail="An account with that email already exists")

    user = User(
        email=payload.email,
        name=payload.name.strip(),
        hashed_password=hash_password(payload.password),
        role=UserRole.PATIENT.value,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


@app.post("/auth/login", response_model=TokenResponse)
async def login(payload: UserLogin, session: AsyncSession = Depends(get_session)):
    result = await session.execute(select(User).where(func.lower(User.email) == payload.email.lower()))
    user = result.scalars().first()

    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Incorrect email or password")

    token = create_access_token(user_id=user.id, email=user.email, role=user.role)
    return TokenResponse(access_token=token)


@app.get("/auth/me", response_model=UserRead)
async def read_current_user(current_user: User = Depends(get_current_user)):
    return current_user


app.include_router(bookings_router)
app.include_router(clinical_router)
app.include_router(ai_router)
