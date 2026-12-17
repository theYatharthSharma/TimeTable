"""Per-user message limits. In-process memory: fine for one server process; if the API is
ever run with several workers, move this to a shared store (e.g. Redis) or limits multiply."""
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import HTTPException, status

from app.core.config import settings

_DAY = 86_400
_MINUTE = 60


class RateLimiter:
    def __init__(self, per_minute: int, per_day: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._per_minute, self._per_day, self._clock = per_minute, per_day, clock
        self._events: dict[uuid.UUID, deque[float]] = defaultdict(deque)

    def check(self, user_id: uuid.UUID) -> None:
        now = self._clock()
        events = self._events[user_id]
        while events and now - events[0] >= _DAY:
            events.popleft()
        in_last_minute = sum(1 for t in events if now - t < _MINUTE)
        if in_last_minute >= self._per_minute or len(events) >= self._per_day:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "You are sending messages too quickly. Please wait a bit.")
        events.append(now)


assistant_rate_limiter = RateLimiter(settings.ASSISTANT_RATE_PER_MINUTE, settings.ASSISTANT_RATE_PER_DAY)
