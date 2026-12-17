"""AI assistant routes. Thin on purpose: all rules live in services/assistant/service.py."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.assistant import AssistantMessageIn, AssistantOut, AssistantStatusOut
from app.services.assistant import service
from app.services.assistant.llm_client import LlmClient, get_llm_client

router = APIRouter(prefix="/assistant", tags=["Assistant"])


@router.get("/status", response_model=AssistantStatusOut)
async def assistant_status(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> AssistantStatusOut:
    """Does this user have the assistant? The frontend uses it to show or hide the chat."""
    return AssistantStatusOut(enabled=await service.status_for(db, current_user))


@router.post("/message", response_model=AssistantOut)
async def assistant_message(
    body: AssistantMessageIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    llm: LlmClient = Depends(get_llm_client),
) -> AssistantOut:
    return await service.handle_message(db, current_user, body, llm)


@router.post("/actions/{action_id}/confirm", response_model=AssistantOut)
async def confirm_action(
    action_id: uuid.UUID, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> AssistantOut:
    return await service.confirm_action(db, current_user, action_id)


@router.post("/actions/{action_id}/cancel", response_model=AssistantOut)
async def cancel_action(
    action_id: uuid.UUID, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> AssistantOut:
    return await service.cancel_action(db, current_user, action_id)
