"""Limits per user, counted in memory.

This is enough for one API process. The counts reset when it restarts.
"""

import threading
import time
from collections import defaultdict, deque

from api.config import Settings
from api.errors import ApiError

MINUTE = 60
DAY = 24 * 60 * MINUTE  # the last 24 hours, not the calendar day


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


questions = Counter(window=DAY)
uploads = Counter(window=MINUTE)
own_questions = Counter(window=MINUTE)  # asked with the user's own key
_upload_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


def rate_limited(message: str) -> ApiError:
    return ApiError(429, "RATE_LIMITED", message)


def count_question(user_id: str, settings: Settings) -> None:
    reached = questions.add(
        user_id,
        [(settings.questions_per_minute, MINUTE), (settings.questions_per_day, DAY)],
    )
    if reached == DAY:
        raise rate_limited("You have used all your questions for today.")
    if reached == MINUTE:
        raise rate_limited("Too many questions. Please wait a minute.")


def count_own_question(user_id: str, settings: Settings) -> None:
    """These cost the app no AI credit, so only the pace is limited."""
    if own_questions.add(user_id, [(settings.questions_per_minute, MINUTE)]):
        raise rate_limited("Too many questions. Please wait a minute.")


def count_upload(user_id: str, settings: Settings) -> None:
    if uploads.add(user_id, [(settings.uploads_per_minute, MINUTE)]):
        raise rate_limited("Too many uploads. Please wait a minute.")


def upload_lock(user_id: str) -> threading.Lock:
    """Held from counting a user's documents until the new row exists, so that
    uploads sent together cannot all take the last free place."""
    return _upload_locks[user_id]


def reset() -> None:
    questions.times.clear()
    uploads.times.clear()
    own_questions.times.clear()
