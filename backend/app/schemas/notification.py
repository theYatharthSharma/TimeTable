import uuid
from datetime import datetime

from pydantic import BaseModel


class NotificationOut(BaseModel):
    id: uuid.UUID
    category: str
    title: str
    message: str
    is_read: bool
    created_at: datetime
