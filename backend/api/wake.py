"""Tell the worker that a document is waiting."""

import threading
import time
import urllib.request

WAIT_SECONDS = 60  # at most one call in this time
TIMEOUT_SECONDS = 5

_lock = threading.Lock()
_last: float | None = None


def wake_worker(worker_url: str) -> None:
    """Never raises: the document stays queued if the worker cannot be reached."""
    global _last
    with _lock:
        now = time.monotonic()
        if _last is not None and now - _last < WAIT_SECONDS:
            return
        _last = now
    try:
        request = urllib.request.Request(f"{worker_url}/wake", method="POST")
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS):
            pass
    except Exception:
        pass
