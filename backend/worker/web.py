"""The worker as a small web service, for a host that only runs those.

    python -m worker.web

GET /health answers ok. POST /wake processes the waiting documents in the
background. It also processes them when it starts. The port is in PORT.
"""

import logging
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from worker import db, ingest, storage

log = logging.getLogger("ingest")


class Runner:
    """Runs `work` in the background, never twice at the same time."""

    def __init__(self, work):
        self.work = work
        self.lock = threading.Lock()
        self.running = False
        self.again = False

    def wake(self) -> None:
        with self.lock:
            if self.running:
                self.again = True  # something may have arrived since the run last looked
                return
            self.running = True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        while True:
            try:
                self.work()
            except Exception as error:  # the next wake must still work
                log.error("Run stopped: %s", type(error).__name__)
            with self.lock:
                if not self.again:
                    self.running = False
                    return
                self.again = False


def process_waiting() -> None:
    ingest.run(once=True, stop=threading.Event())


def handler(runner: Runner) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def answer(self, status: int, text: str) -> None:
            body = text.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/health":
                self.answer(200, "ok")
            else:
                self.answer(404, "not found")

        def do_POST(self) -> None:
            if self.path != "/wake":
                self.answer(404, "not found")
                return
            runner.wake()
            self.answer(202, "accepted")

        def log_message(self, *args) -> None:
            pass  # the health check would fill the log

    return Handler


class Server(ThreadingHTTPServer):
    request_queue_size = 32  # the default of 5 refuses a burst of calls


def main() -> int:
    ingest.quiet_libraries()
    try:  # fail now, not on the first document, if the settings are missing
        db.database_url()
        db.openai_api_key()
        storage.get_client()
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    ingest.remove_leftovers()

    runner = Runner(process_waiting)
    port = int(os.environ.get("PORT", "10000"))
    server = Server(("0.0.0.0", port), handler(runner))
    print(f"Listening on port {port}", flush=True)
    runner.wake()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
