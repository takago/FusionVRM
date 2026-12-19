"""Connection-local response lifecycle; owned by one asyncio event loop."""
from dataclasses import dataclass, field
from asyncio import Task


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


@dataclass
class InputActivity:
    """Voice input and transport-idle state, local to a single connection."""
    quiet_since: float
    user_busy: bool = False
    user_deadline: float | None = None
    user_phase: str | None = None
    idle_since: float | None = None
    idle_reported: bool = False


@dataclass
class ToolBatch:
    """One in-flight tool batch; mutable collections are connection-local."""
    task: Task | None = None
    calls: list = field(default_factory=list)
    sent: set = field(default_factory=set)


@dataclass
class UnsolicitedState:
    """Pending notification and touch responses for a single connection."""
    last_notice: float = -1e9
    notice_requested: bool = False
    notice_response: str | None = None
    touch_pending: str | None = None


@dataclass
class SessionInput:
    """Input ownership and negotiated output mode for one connection."""
    ready: bool = False
    modality: list = field(default_factory=list)
    text_sending: bool = False
    voice_id: str | None = None
    clearing_voice: bool = False
    auto_response_seen: bool = False


@dataclass
class CameraTurn:
    """Camera attachment ownership and pending turn tasks."""
    for_next: bool = False
    cleanup_task: Task | None = None
    turn_task: Task | None = None


@dataclass
class ToolDiscovery:
    """Published tool configuration and asynchronous rediscovery."""
    definitions: list | None = None
    published_camera: bool | None = None
    published_config: object = None
    task: Task | None = None
    key: object = None
