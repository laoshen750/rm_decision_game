"""Synthetic generic mobile-robot status for exercising the UI without ROS."""
import math
from state_store import Event


def generate(t: float) -> list[Event]:
    return [
        Event("pose", {"entity": "robot_1", "x": 5*math.cos(t/8), "y": 3*math.sin(t/8), "yaw": t/8}, "demo"),
        Event("pose", {"entity": "robot_2", "x": -3*math.cos(t/11), "y": 2*math.sin(t/11), "yaw": -t/11}, "demo"),
        Event("clock", {"seconds": t}, "demo"),
        Event("bt_status", {"text": "Generic test: RUNNING" if int(t)%12 < 9 else "Generic test: IDLE"}, "demo")
    ]
