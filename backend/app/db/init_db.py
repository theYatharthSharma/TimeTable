
"""
One-time bootstrap: create tables, seed the feature catalog, and create
the first admin user if none exists. An existing admin's password is
left alone on every run (safe to run at each container start).

Run with:
    python -m app.db.init_db
    python -m app.db.init_db --reset-admin-password   # deliberately reset it

Use Alembic migrations as the normal production schema-management process.
"""
import asyncio
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import looks_like_placeholder, settings
from app.core.permissions import DEFAULT_FEATURES
from app.core.security import hash_password
from app.db.base import Base  # noqa: F401 - registers models on Base.metadata
from app.db.session import AsyncSessionLocal, engine
from app.models.feature import Feature
from app.models.user import User, UserRole
from app.services.permission_service import grant_missing_default_features


async def create_tables() -> None:
    """Create any database tables that do not already exist."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def seed_features(db: AsyncSession) -> None:
    """Insert missing feature catalog entries."""
    for code, name, description, category in DEFAULT_FEATURES:
        existing = await db.get(Feature, code.value)

        if existing is None:
            db.add(
                Feature(
                    code=code.value,
                    name=name,
                    description=description,
                    category=category,
                )
            )

    await db.commit()


def _require_strong_admin_password() -> None:
    password = settings.FIRST_ADMIN_PASSWORD
    if len(password) < 8 or looks_like_placeholder(password):
        raise RuntimeError(
            "FIRST_ADMIN_PASSWORD is a placeholder or shorter than 8 characters. "
            "Set a real password in .env before creating the admin."
        )


async def seed_principal_grants(db: AsyncSession) -> None:
    """Principals get every active feature by default (never re-enabling one an admin switched off)."""
    principals = (await db.execute(select(User).where(User.role == UserRole.PRINCIPAL))).scalars().all()
    added = await grant_missing_default_features(db, list(principals))
    await db.commit()
    if added:
        print(f"Granted {added} default feature(s) to principals.")


async def seed_admin(db: AsyncSession, reset_password: bool = False) -> None:
    """
    Create the configured admin if no admin exists.

    An existing admin is left untouched unless reset_password=True.
    """
    result = await db.execute(
        select(User).where(User.email == settings.FIRST_ADMIN_EMAIL)
    )
    admin = result.scalar_one_or_none()

    if admin is not None:
        if not reset_password:
            print(f"Admin {settings.FIRST_ADMIN_EMAIL} already exists; password left unchanged.")
            return
        _require_strong_admin_password()
        admin.hashed_password = hash_password(settings.FIRST_ADMIN_PASSWORD)
        await db.commit()
        print(f"Reset admin password for: {settings.FIRST_ADMIN_EMAIL}")
        return

    # Do not silently create a second admin if a different admin exists.
    existing_admin_result = await db.execute(
        select(User).where(User.role == UserRole.ADMIN)
    )
    existing_admin = existing_admin_result.scalar_one_or_none()

    if existing_admin is not None:
        print(
            "An admin account already exists with a different email. "
            "No new admin was created."
        )
        return

    _require_strong_admin_password()
    admin = User(
        full_name=settings.FIRST_ADMIN_NAME,
        email=settings.FIRST_ADMIN_EMAIL,
        hashed_password=hash_password(settings.FIRST_ADMIN_PASSWORD),
        role=UserRole.ADMIN,
        school_id=None,
    )

    db.add(admin)
    await db.commit()
    print(f"Created first admin: {settings.FIRST_ADMIN_EMAIL}")


async def main() -> None:
    """Initialize the database and bootstrap the admin account."""
    await create_tables()

    async with AsyncSessionLocal() as db:
        await seed_features(db)
        await seed_principal_grants(db)
        await seed_admin(db, reset_password="--reset-admin-password" in sys.argv)


if __name__ == "__main__":
    asyncio.run(main())
