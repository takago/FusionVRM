"""Connection-local response lifecycle; owned by one asyncio event loop."""
from dataclasses import dataclass


@dataclass
class ResponseState:
    current_response: str | None = None
    continuation_requested: bool = False
    request_id: str | None = None
    response_deadline: float | None = None

    def clear_request(self):
        self.continuation_requested = False
        self.request_id = None
        self.response_deadline = None

    def clear(self):
        self.current_response = None
        self.clear_request()
