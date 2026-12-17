import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, StringConstraints

NOTICE_BODY_MAX = 2000


class NoticeCreate(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)] = ""
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NOTICE_BODY_MAX)]


class NoticeOut(BaseModel):
    id: uuid.UUID
    title: str
    body: str
    created_at: datetime
    recipient_count: int
