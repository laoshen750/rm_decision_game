import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from state_store import StateStore, Event
from storage import StorageWriter, list_runs, load_run
from ros_interface import message_to_event

class TestCore(unittest.TestCase):
    def test_pose_and_reset(self):
        store = StateStore()
        self.assertTrue(store.apply(Event("pose", {"entity":"r1", "x":1, "y":2, "yaw":0.3})))
        snapshot = store.snapshot()
        self.assertEqual(snapshot["entities"]["r1"]["y"], 2)
        self.assertFalse(store.apply(Event("pose", {"entity":"r1", "x":float("nan"), "y":2, "yaw":0})))
        store.apply(Event("clear"))
        self.assertEqual(store.snapshot()["entities"], {})

    def test_native_adapter(self):
        pos = NS(x=2, y=4, z=0)
        quat = NS(x=0, y=0, z=math.sin(math.pi/4), w=math.cos(math.pi/4))
        evt = message_to_event("pose_stamped", NS(pose=NS(position=pos, orientation=quat)), "robot_a")
        self.assertEqual(evt.kind, "pose")
        self.assertAlmostEqual(evt.data["yaw"], math.pi/2)
        self.assertEqual(message_to_event("text", NS(data="RUNNING")).data["text"], "RUNNING")
        self.assertAlmostEqual(message_to_event("clock", NS(clock=NS(sec=3, nanosec=500000000))).data["seconds"], 3.5)

    def test_sqlite_replay(self):
        with tempfile.TemporaryDirectory() as root:
            db = str(Path(root)/"state.db")
            writer = StorageWriter(db, 100, run_name="test")
            writer.start()
            run_id = writer.run_id
            world = StateStore()
            world.apply(Event("pose", {"entity":"r1", "x":1, "y":2, "yaw":0}))
            self.assertTrue(writer.offer("snapshot", world.snapshot()))
            self.assertTrue(writer.offer("event", Event("notice", {"message":"ok"}).__dict__))
            writer.close()
            self.assertEqual(load_run(db, run_id)[0]["entities"]["r1"]["x"], 1)
            self.assertEqual(list_runs(db)[0][0], run_id)
            self.assertIsNotNone(list_runs(db)[0][3])

if __name__ == "__main__":
    unittest.main()
