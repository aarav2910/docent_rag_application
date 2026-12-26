"""Limits per user.

Questions and the daily caps are counted in the database (supabase/limits.sql).
Only the pace of uploads is counted in memory, which a restart resets.
"""

import threading
import time
from collections import defaultdict, deque

from postgrest.exceptions import APIError
from supabase import Client

from api.config import Settings
from api.errors import ApiError

MINUTE = 60


class Counter:
    """When each user did something, for as long as it still counts."""

    def __init__(self, window: int):
        self.window = window  # the longest period any limit looks back
        self.times: dict[str, deque[float]] = defaultdict(deque)
        self.lock = threading.Lock()

    def _recent(self, user_id: str, now: float) -> deque[float]:
        times = self.times[user_id]
        while times and now - times[0] >= self.window:
            times.popleft()
        return times

    def add(self, user_id: str, limits: list[tuple[int, int]]) -> int | None:
        """Count one more, unless a (number, seconds) limit is already reached.

        Returns the period of the limit that was reached, or None.
        """
        with self.lock:  # requests run in parallel threads
            now = time.monotonic()
            times = self._recent(user_id, now)
            # Longest period first, so the user hears about the longest wait
            for number, seconds in sorted(limits, key=lambda limit: -limit[1]):
                if sum(now - t < seconds for t in times) >= number:
                    return seconds
            times.append(now)
            return None

    def total(self, user_id: str) -> int:
        with self.lock:
            return len(self._recent(user_id, time.monotonic()))


uploads = Counter(window=MINUTE)
_upload_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


def rate_limited(message: str) -> ApiError:
    return ApiError(429, "RATE_LIMITED", message)


def count_question(client: Client, settings: Settings, own_key: bool) -> None:
    """Counted in the database (limits.sql), so a restart forgets nothing."""
    reached = client.rpc(
        "count_question",
        {
            "p_own": own_key,
            "p_per_minute": settings.questions_per_minute,
            "p_per_day": settings.questions_per_day,
        },
    ).execute().data
    if reached == "day":
        raise rate_limited("You have used all your questions for today.")
    if reached == "minute":
        raise rate_limited("Too many questions. Please wait a minute.")


def questions_today(client: Client) -> int:
    return client.rpc("questions_today", {}).execute().data


def count_upload(user_id: str, settings: Settings) -> None:
    """Only the pace. The daily caps are in limits.sql."""
    if uploads.add(user_id, [(settings.uploads_per_minute, MINUTE)]):
        raise rate_limited("Too many uploads. Please wait a minute.")


def upload_lock(user_id: str) -> threading.Lock:
    """Held from counting a user's documents until the new row exists, so that
    uploads sent together cannot all take the last free place."""
    return _upload_locks[user_id]


# What limits.sql raises, and what the user is told
DATABASE_LIMITS = {
    "DOCUMENT_LIMIT": "You can keep up to 30 documents.",
    "UPLOAD_LIMIT": "You have uploaded too many documents today. Please try tomorrow.",
    "REPROCESS_LIMIT": "You have processed documents again too often today. Please try tomorrow.",
}


def database_limit(error: APIError) -> ApiError | None:
    """The answer for a refusal by the database, or None for any other error."""
    message = DATABASE_LIMITS.get(error.message)
    return ApiError(429, error.message, message) if message else None


def reset() -> None:
    uploads.times.clear()
