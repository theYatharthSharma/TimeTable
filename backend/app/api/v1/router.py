from fastapi import APIRouter

from app.api.v1.endpoints import (
    academic,
    admin,
    ai_constraints,
    assistant,
    auth,
    availability,
    leave,
    notices,
    notifications,
    principal,
    swap,
    settings,
    subjects,
    teachers,
    timetable,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(principal.router)
api_router.include_router(settings.router)
api_router.include_router(academic.router)
api_router.include_router(subjects.router)
api_router.include_router(teachers.router)
api_router.include_router(availability.router)
api_router.include_router(timetable.router)
api_router.include_router(ai_constraints.router)
api_router.include_router(leave.router)
api_router.include_router(notifications.router)
api_router.include_router(swap.router)
api_router.include_router(notices.router)
api_router.include_router(assistant.router)
