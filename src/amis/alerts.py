from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Alert:
    severity: str
    event: str
    message: str


class AlertSink(Protocol):
    name: str
    def send(self, alert: Alert) -> bool: ...


class JsonWebhookSink:
    """Generic HTTPS JSON webhook; use separate endpoints for independent channels."""

    def __init__(self, name: str, endpoint: str, *, timeout_seconds: float = 5.0) -> None:
        if not endpoint.startswith("https://"):
            raise ValueError("alert endpoint must use HTTPS")
        self.name = name
        self.endpoint = endpoint
        self.timeout_seconds = timeout_seconds

    def send(self, alert: Alert) -> bool:
        body = json.dumps({
            "severity": alert.severity, "event": alert.event, "message": alert.message,
        }).encode()
        request = urllib.request.Request(
            self.endpoint, data=body, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                status = int(response.status)
                return 200 <= status < 300
        except (urllib.error.URLError, TimeoutError):
            return False


class AlertDispatcher:
    def __init__(self, sinks: tuple[AlertSink, ...]) -> None:
        self._sinks = sinks

    def dispatch_critical(self, alert: Alert) -> dict[str, bool]:
        if alert.severity.lower() not in {"critical", "emergency"}:
            raise ValueError("dispatch_critical requires critical or emergency severity")
        return {sink.name: sink.send(alert) for sink in self._sinks}

    @staticmethod
    def delivery_satisfied(results: dict[str, bool]) -> bool:
        # Require at least two independent successful destinations.
        return sum(results.values()) >= 2
