"""Who may use the AI assistant.

Admin grants `use_ai_assistant` to a principal. Teachers are never granted it
directly: they may use it while an active principal of their school holds it.
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import FeatureCode
from app.models.permission_grant import PermissionGrant
from app.models.user import User, UserRole
from app.services.permission_service import user_has_feature

_CODE = FeatureCode.USE_AI_ASSISTANT.value


async def assistant_allowed(db: AsyncSession, user: User) -> bool:
    if not user.is_active or user.school_id is None:
        return False
    if user.role == UserRole.PRINCIPAL:
        return await user_has_feature(db, user=user, feature_code=_CODE)
    if user.role == UserRole.TEACHER:
        principal_id = (
            await db.execute(
                select(User.id)
                .join(PermissionGrant, PermissionGrant.grantee_id == User.id)
                .where(
                    User.school_id == user.school_id,
                    User.role == UserRole.PRINCIPAL,
                    User.is_active.is_(True),
                    PermissionGrant.feature_code == _CODE,
                    PermissionGrant.is_active.is_(True),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        return principal_id is not None
    return False
