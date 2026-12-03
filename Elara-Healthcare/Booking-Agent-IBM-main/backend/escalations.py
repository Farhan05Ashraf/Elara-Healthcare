"""
Emergency / pregnancy override: opens a case and hands the conversation to
doctors and nurses. Nothing in here calls the language model.
"""

from typing import Optional

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models import Escalation, EscalationMessage, User, UserRole
from notifications import notify_escalation


async def clinical_staff_emails(session: AsyncSession) -> list[str]:
    rows = await session.execute(
        select(User.email).where(User.role.in_([UserRole.DOCTOR.value, UserRole.NURSE.value]))
    )
    return [email for (email,) in rows.all()]


async def open_escalation(
    session: AsyncSession,
    background_tasks: BackgroundTasks,
    category: str,
    trigger_text: str,
    patient: Optional[User] = None,
) -> Escalation:
    escalation = Escalation(
        category=category,
        trigger_text=trigger_text[:1000],
        patient_user_id=patient.id if patient is not None else None,
        patient_name=(patient.name or patient.email) if patient is not None else None,
        patient_email=patient.email if patient is not None else None,
    )
    session.add(escalation)
    await session.flush()

    # The patient's own words become the first message of the case thread.
    session.add(
        EscalationMessage(
            escalation_id=escalation.id,
            sender_role="patient",
            sender_name=escalation.patient_name or "Patient",
            content=trigger_text[:2000],
        )
    )
    await session.commit()
    await session.refresh(escalation)

    emails = await clinical_staff_emails(session)
    if emails:
        background_tasks.add_task(notify_escalation, emails, escalation)
    return escalation
