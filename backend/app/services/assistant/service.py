"""The assistant's brain: turns a message into a proposal, and runs it only after the user confirms.

Rules that never bend:
- The model's output is only a draft. Nothing changes until `confirm_action` is called by the user.
- Access (admin grant -> principal -> that school's teachers) is re-checked on every call, including Confirm.
- Execution reuses the same functions as the normal screens, as the logged-in user, so every rule applies.
"""
import logging
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.assistant_action import AssistantAction, claim_for_execution
from app.models.user import User, UserRole
from app.schemas.assistant import AssistantMessageIn, AssistantOut, ProposalOut
from app.schemas.leave import LeaveRequestCreate
from app.schemas.swap import SwapCreate
from app.services.assistant.builders import BuildResult, build_leave, build_notice, build_swap, fmt_date
from app.services.assistant.llm_client import LlmClient, LlmUnavailable
from app.services.assistant.rate_limit import assistant_rate_limiter
from app.services.assistant.resolver import school_today
from app.services.assistant_access import assistant_allowed
from app.services.leave_actions import create_leave
from app.services.notice_service import publish_notice
from app.services.swap_actions import create_swap

logger = logging.getLogger(__name__)

ALLOWED = {
    UserRole.TEACHER: {"apply_leave", "request_swap"},
    UserRole.PRINCIPAL: {"publish_notice"},
}
BUILDERS = {"apply_leave": build_leave, "request_swap": build_swap, "publish_notice": build_notice}
WRONG_ROLE = {
    "publish_notice": "Publishing notices is only available to principals.",
    "apply_leave": "Leave and swap requests are for teachers.",
    "request_swap": "Leave and swap requests are for teachers.",
}
HELP = {
    UserRole.TEACHER: "I can help you apply for leave or request a lesson swap. For example: \"Apply leave for 16 Dec for personal reasons\".",
    UserRole.PRINCIPAL: "I can help you publish a notice to your teachers. For example: \"Tell all teachers the PTM is on Saturday at 10 am\".",
}
UNAVAILABLE = "The assistant is unavailable right now. Nothing was changed. Please try again in a moment."
EXPIRED = "That question has expired. Please start again and tell me what you need."


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _reply(text: str) -> AssistantOut:
    return AssistantOut(kind="reply", text=text)


async def _require_access(db: AsyncSession, user: User) -> None:
    if not await assistant_allowed(db, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The AI assistant is not enabled for your school.")


async def status_for(db: AsyncSession, user: User) -> bool:
    return await assistant_allowed(db, user)


async def _get_own(db: AsyncSession, user_id: uuid.UUID, action_id: uuid.UUID) -> AssistantAction | None:
    # Takes the id, not the User: after a rollback the User object is expired and cannot be read.
    stmt = (
        select(AssistantAction)
        .where(AssistantAction.id == action_id, AssistantAction.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def _own_draft(db: AsyncSession, user: User, draft_id: uuid.UUID) -> AssistantAction | None:
    row = await _get_own(db, user.id, draft_id)
    if row is None or row.status != "needs_input" or row.expires_at <= _now():
        return None
    return row


# --------------------------------------------------------------------------- message
async def handle_message(
    db: AsyncSession, user: User, body: AssistantMessageIn, llm: LlmClient, today: date | None = None
) -> AssistantOut:
    await _require_access(db, user)
    assistant_rate_limiter.check(user.id)
    today = today or school_today()
    draft = await _own_draft(db, user, body.draft_id) if body.draft_id else None

    if body.choice is not None:
        if draft is None:
            return _reply(EXPIRED)
        intent = draft.action_type
        fields = {**draft.payload, body.choice.field: body.choice.value}
        said = f"[chose {body.choice.field}: {body.choice.label}]"
    else:
        try:
            parsed = await llm.parse(
                body.text, today=today, role=user.role.value, draft=draft.payload if draft else None
            )
        except LlmUnavailable:
            return _reply(UNAVAILABLE)
        said = body.text
        if parsed.intent == "unsupported":
            if draft is None:
                return _reply(HELP.get(user.role, "I can't help with that."))
            intent, fields = draft.action_type, dict(draft.payload)  # keep the draft; ask the question again
        else:
            intent = parsed.intent
            new_fields = parsed.model_dump(exclude_none=True, exclude={"intent"})
            if draft is not None and draft.action_type == intent:
                fields = {**draft.payload, **new_fields}
            else:
                if draft is not None:
                    draft.status = "cancelled"  # the user moved on to something else
                    draft = None
                fields = new_fields

    if intent not in ALLOWED.get(user.role, set()):
        if draft is not None:
            draft.status = "cancelled"
        await db.commit()
        return _reply(WRONG_ROLE[intent])

    result = await BUILDERS[intent](db, user, fields, today)
    return await _finish(db, user, intent, draft, result, said)


async def _finish(
    db: AsyncSession, user: User, intent: str, draft: AssistantAction | None, result: BuildResult, said: str
) -> AssistantOut:
    if result.kind == "reply":
        if draft is not None:
            draft.status = "cancelled"
        await db.commit()
        return _reply(result.text)

    expires = _now() + timedelta(minutes=settings.ASSISTANT_ACTION_TTL_MINUTES)
    if draft is None:
        draft = AssistantAction(user_id=user.id, school_id=user.school_id, action_type=intent, original_text=said)
        db.add(draft)
    else:
        draft.original_text = f"{draft.original_text}\n{said}"[:2000]
    draft.payload = result.payload
    draft.status = "pending" if result.kind == "proposal" else "needs_input"
    draft.expires_at = expires
    await db.flush()  # session has autoflush off; this also assigns the id
    action_id = draft.id
    await db.commit()

    if result.kind == "proposal":
        return AssistantOut(
            kind="proposal", text=result.text,
            proposal=ProposalOut(action_id=action_id, action_type=intent, rows=result.rows, expires_at=expires),
        )
    return AssistantOut(kind="needs_input", text=result.text, draft_id=action_id, choices=result.choices or None)


# --------------------------------------------------------------------------- confirm / cancel
async def confirm_action(db: AsyncSession, user: User, action_id: uuid.UUID) -> AssistantOut:
    await _require_access(db, user)
    user_id = user.id  # read now; a rollback below expires the User object
    claimed = await claim_for_execution(db, action_id, user_id)
    if claimed is None:
        await _explain_refusal(db, user_id, action_id)  # always raises
    action_type, payload = claimed.action_type, dict(claimed.payload)

    try:
        if action_type not in ALLOWED.get(user.role, set()):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account cannot do that.")
        text = await _run(db, user, action_type, payload)
        outcome, ok = text, True
    except HTTPException as exc:
        await db.rollback()
        outcome, ok = f"I couldn't do that: {exc.detail}", False
    except ValidationError as exc:
        await db.rollback()
        outcome, ok = f"I couldn't do that: {exc.errors()[0]['msg'].removeprefix('Value error, ')}", False
    except Exception:  # never leave the user hanging, never hide it from the logs
        logger.exception("Assistant action %s failed", action_id)
        await db.rollback()
        outcome, ok = "I couldn't do that because something went wrong on our side. Nothing was changed.", False

    row = await _get_own(db, user_id, action_id)
    row.result_text = outcome
    if not ok:
        row.status = "failed"
    await db.commit()
    return _reply(outcome)


async def _explain_refusal(db: AsyncSession, user_id: uuid.UUID, action_id: uuid.UUID) -> None:
    row = await _get_own(db, user_id, action_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "I can't find that request.")
    if row.status == "pending":  # the claim failed, so it must have expired
        row.status = "expired"
        await db.commit()
    if row.status == "expired":
        raise HTTPException(status.HTTP_410_GONE, "That request expired. Please ask again.")
    if row.status == "needs_input":
        raise HTTPException(status.HTTP_409_CONFLICT, "That request is not finished yet.")
    raise HTTPException(status.HTTP_409_CONFLICT, "That request was already handled.")


async def _run(db: AsyncSession, user: User, action_type: str, payload: dict) -> str:
    if action_type == "apply_leave":
        out = await create_leave(db, user, LeaveRequestCreate(**payload))
        span = fmt_date(out.start_date) if out.start_date == out.end_date else f"{fmt_date(out.start_date)} to {fmt_date(out.end_date)}"
        return f"Done. Your leave request for {span} has been submitted for approval."
    if action_type == "request_swap":
        out = await create_swap(db, user, SwapCreate(**payload))
        return f"Done. Swap request sent to {out.target_name}. They need to accept it before anything changes."
    if action_type == "publish_notice":
        out = await publish_notice(db, user, payload["title"], payload["body"])
        n = out.recipient_count
        return f"Done. Notice published to {n} teacher{'s' if n != 1 else ''}."
    raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown action.")


async def cancel_action(db: AsyncSession, user: User, action_id: uuid.UUID) -> AssistantOut:
    await _require_access(db, user)
    row = await _get_own(db, user.id, action_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "I can't find that request.")
    if row.status not in ("pending", "needs_input"):
        raise HTTPException(status.HTTP_409_CONFLICT, "That request can no longer be cancelled.")
    row.status = "cancelled"
    await db.commit()
    return _reply("Okay, cancelled. Nothing was changed.")
