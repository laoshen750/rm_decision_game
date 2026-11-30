"""ROS2 native DDS subscription adapter (rclpy; no rosbridge or websocket).

On the wire ROS2 uses the configured rmw DDS implementation. Only subscribes;
no robot commands, actions, service calls or publishing are implemented.
"""
from __future__ import annotations
import math
import threading
from queue import Full
from state_store import Event


def quaternion_yaw(q):
    """Extract planar yaw from an x,y,z,w quaternion (REP-103)."""
    return math.atan2(2.0 * (q.w * q.z + q.x * q.y),
                      1.0 - 2.0 * (q.y * q.y + q.z * q.z))


def message_to_event(adapter, msg, entity=None, source="dds"):
    """Convert ROS message to transport-neutral event.

    This function deliberately contains no ROS imports so it is unit testable
    even on a non-ROS development machine.
    """
    if adapter == "pose_stamped":
        pose = msg.pose
        return Event("pose", {"entity": entity or "robot", "x": float(pose.position.x),
                              "y": float(pose.position.y), "yaw": quaternion_yaw(pose.orientation)}, source)
    if adapter == "odometry":
        pose = msg.pose.pose
        return Event("pose", {"entity": entity or "robot", "x": float(pose.position.x),
                              "y": float(pose.position.y), "yaw": quaternion_yaw(pose.orientation)}, source)
    if adapter == "diagnostics":
        items = {s.name: {"level": int(s.level), "message": str(s.message)[:256]}
                 for s in msg.status}
        return Event("diagnostics", {"items": items}, source)
    if adapter == "text":
        return Event("bt_status", {"text": str(msg.data)}, source)
    if adapter == "clock":
        return Event("clock", {"seconds": int(msg.clock.sec) + int(msg.clock.nanosec) / 1e9}, source)
    raise ValueError(f"Unsupported adapter: {adapter}")


# Adapter name -> expected fully qualified ROS message type.
TYPE_BY_ADAPTER = {
    "pose_stamped": "geometry_msgs/msg/PoseStamped",
    "odometry": "nav_msgs/msg/Odometry",
    "diagnostics": "diagnostic_msgs/msg/DiagnosticArray",
    "text": "std_msgs/msg/String",
    "clock": "rosgraph_msgs/msg/Clock",
}


class RosInterface:
    """Launch and own a read-only rclpy executor thread.

    Requires ROS2 installation sourced in the invoking shell. For non-ROS
    development import this module normally; import rclpy lazily in start().
    """
    def __init__(self, ros_config, output_queue):
        self.config = ros_config
        self.output = output_queue
        self.thread = None
        self.dropped = 0
        self.error = None
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._context = None
        self._node = None
        self._executor = None

    def _emit(self, event):
        try:
            self.output.put_nowait(event)
        except Full:
            self.dropped += 1

    def start(self):
        if self.thread is not None:
            return
        self.thread = threading.Thread(target=self._run, name="ros2-dds-subscriptions", daemon=False)
        self.thread.start()
        if not self._ready.wait(timeout=10):
            raise RuntimeError("DDS subscriber startup timed out")
        if self.error is not None:
            raise RuntimeError(f"DDS subscriber startup failed: {self.error}") from self.error

    def stop(self):
        self._stop.set()
        if self._executor is not None:
            try:
                self._executor.wake()
            except Exception:
                pass
        if self.thread is not None:
            self.thread.join(timeout=10)
            if self.thread.is_alive():
                raise RuntimeError("DDS subscriber did not stop")
            self.thread = None

    def _run(self):
        context = None
        node = None
        executor = None
        try:
            import rclpy
            from rclpy.context import Context
            from rclpy.node import Node
            from rclpy.executors import SingleThreadedExecutor
            from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy, HistoryPolicy
            from rosidl_runtime_py.utilities import get_message

            context = Context()
            rclpy.init(context=context)
            node = Node(str(self.config.get("node_name", "decision_test_monitor")), context=context)
            executor = SingleThreadedExecutor(context=context)
            executor.add_node(node)
            self._context, self._node, self._executor = context, node, executor

            subscriptions = self.config.get("subscriptions", [])
            if not subscriptions:
                raise ValueError("ros.subscriptions is empty; configure at least one topic")
            for spec in subscriptions:
                adapter = spec["adapter"]
                expected = TYPE_BY_ADAPTER[adapter]
                declared = spec.get("type", expected)
                if declared != expected:
                    raise ValueError(f"{spec['topic']}: adapter {adapter} expects {expected}, got {declared}")
                msg_type = get_message(declared)
                qos = QoSProfile(
                    history=HistoryPolicy.KEEP_LAST,
                    depth=max(1, int(spec.get("depth", 10))),
                    reliability=(ReliabilityPolicy.BEST_EFFORT if spec.get("reliability", "reliable") == "best_effort" else ReliabilityPolicy.RELIABLE),
                    durability=(DurabilityPolicy.TRANSIENT_LOCAL if spec.get("durability") == "transient_local" else DurabilityPolicy.VOLATILE),
                )
                entity, topic = spec.get("entity"), str(spec["topic"])
                def make_callback(_adapter=adapter, _entity=entity, _topic=topic):
                    def callback(msg):
                        try:
                            ev = message_to_event(_adapter, msg, _entity, _topic)
                            self._emit(ev)
                        except Exception as exc:
                            self._emit(Event("notice", {"message": f"Adapter {_topic}: {exc}"}, "dds"))
                    return callback
                node.create_subscription(msg_type, topic, make_callback(), qos)
            self._emit(Event("connection", {"status": "ONLINE"}, "dds"))
            self._ready.set()
            while not self._stop.is_set() and context.ok():
                executor.spin_once(timeout_sec=0.15)
        except Exception as exc:
            self.error = exc
            self._emit(Event("connection", {"status": "ERROR"}, "dds"))
            self._emit(Event("notice", {"message": str(exc)}, "dds"))
        finally:
            self._ready.set()
            self._emit(Event("connection", {"status": "OFFLINE"}, "dds"))
            if executor is not None:
                try:
                    executor.shutdown(timeout_sec=2)
                except Exception:
                    pass
            if node is not None:
                node.destroy_node()
            if context is not None:
                try:
                    import rclpy
                    if context.ok():
                        rclpy.shutdown(context=context)
                except Exception:
                    pass
            self._context = self._node = self._executor = None
