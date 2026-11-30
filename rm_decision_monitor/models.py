"""Only generic monitoring fields; no robot command or combat interfaces."""
from dataclasses import dataclass, field, asdict
from typing import Any
import time

@dataclass
class Entity:
    x: float = 0.0
    y: float = 0.0
    yaw: float = 0.0
    source: str = ""
    stamp: float = 0.0

@dataclass
class World:
    revision: int = 0
    wall_time: float = field(default_factory=time.time)
    sim_time: float | None = None
    connection: str = "OFFLINE"
    entities: dict[str, Entity] = field(default_factory=dict)
    diagnostics: dict[str, dict[str, Any]] = field(default_factory=dict)
    bt_text: str = ""
    event_text: str = "Ready"

    def json_obj(self) -> dict:
        return asdict(self)
