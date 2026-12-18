"""Small in-memory HTTP service with selectable regression fixtures."""

import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from urllib.parse import unquote


PROFILES = ("healthy", "duplicate-cancel", "overbooking", "duplicate-reserve")


class BookingState:
    def __init__(self, capacity, profile):
        self.capacity = capacity
        self.profile = profile
        self.remaining = capacity
        self.active = set()

    def reserve(self, user):
        if user in self.active:
            if self.profile == "duplicate-reserve":
                self.remaining -= 1
            return 200, {"result": "already_reserved"}
        if self.remaining <= 0 and self.profile != "overbooking":
            return 409, {"result": "full"}
        self.active.add(user)
        self.remaining -= 1
        return 201, {"result": "reserved"}

    def cancel(self, user):
        if user not in self.active:
            if self.profile == "duplicate-cancel":
                self.remaining += 1
            return 200, {"result": "already_cancelled"}
        self.active.remove(user)
        self.remaining += 1
        return 200, {"result": "cancelled"}

    def snapshot(self):
        return {
            "capacity": self.capacity,
            "remaining": self.remaining,
            "active_users": sorted(self.active),
        }


def handler_for(state):
    lock = Lock()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/state":
                self.send_json(404, {"error": "unknown route"})
                return
            with lock:
                snapshot = state.snapshot()
            self.send_json(200, snapshot)

        def do_POST(self):
            if self.path != "/bookings":
                self.send_json(404, {"error": "unknown route"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024:
                    raise ValueError("invalid request length")
                body = json.loads(self.rfile.read(length))
                user = body.get("user") if isinstance(body, dict) else None
            except (ValueError, UnicodeError):
                user = None
            if not isinstance(user, str) or not user.strip():
                self.send_json(400, {"error": "user is required"})
                return
            with lock:
                status, body = state.reserve(user)
            self.send_json(status, body)

        def do_DELETE(self):
            prefix = "/bookings/"
            if not self.path.startswith(prefix):
                self.send_json(404, {"error": "unknown route"})
                return
            user = unquote(self.path[len(prefix):])
            if not user.strip():
                self.send_json(400, {"error": "user is required"})
                return
            with lock:
                status, body = state.cancel(user)
            self.send_json(status, body)

        def send_json(self, status, body):
            encoded = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format, *args):
            pass

    return Handler


@contextmanager
def local_service(capacity, profile):
    state = BookingState(capacity, profile)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler_for(state)) as server:
        thread = Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        thread.start()
        try:
            yield "http://127.0.0.1:{}".format(server.server_port)
        finally:
            server.shutdown()
            thread.join()
