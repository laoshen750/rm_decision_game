"""Single-writer state reducer: receive events on main thread, return immutable copies."""
from collections import deque
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any
import math
import time
from models import World, Entity

@dataclass(frozen=True)
class Event:
    kind: str
    data: dict[str, Any] = field(default_factory=dict)
    source: str = "system"
    received_at: float = field(default_factory=time.time)

class StateStore:
    def __init__(self):
        self.world = World()
        self.recent_events = deque(maxlen=12)

    def apply(self, event: Event):
        w = self.world
        if event.kind == "connection":
            w.connection = str(event.data.get("status", "OFFLINE"))[:32]
        elif event.kind == "pose":
            name = str(event.data.get("entity", "unknown"))[:64]
            xyz = [float(event.data[k]) for k in ("x", "y", "yaw")]
            if not all(math.isfinite(v) for v in xyz):
                return False
            w.entities[name] = Entity(*xyz, event.source, event.received_at)
        elif event.kind == "diagnostics":
            incoming = event.data.get("items", {})
            if not isinstance(incoming, dict):
                return False
            w.diagnostics = deepcopy(incoming)
        elif event.kind == "bt_status":
            w.bt_text = str(event.data.get("text", ""))[:1024]
        elif event.kind == "clock":
            w.sim_time = float(event.data["seconds"])
        elif event.kind == "notice":
            w.event_text = str(event.data.get("message", ""))[:256]
        elif event.kind == "clear":
            self.world = World(connection=w.connection)
            w = self.world
        else:
            return False
        w.revision += 1
        w.wall_time = event.received_at
        self.recent_events.append(event)
        return True

    def snapshot(self) -> dict:
        return self.world.json_obj()
