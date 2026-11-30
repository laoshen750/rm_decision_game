"""Standalone GUI / telemetry recorder; native DDS through rclpy in --live mode."""
import argparse
import time
from pathlib import Path
from queue import Queue, Empty
import yaml

from state_store import StateStore, Event
from ros_interface import RosInterface
from storage import StorageWriter, list_runs, load_run
from demo import generate


def run():
    parser = argparse.ArgumentParser(description="Read-only native DDS decision test monitor")
    parser.add_argument("--config", default="config/platform.yaml")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--demo", action="store_true", help="No ROS2 required")
    modes.add_argument("--live", action="store_true", help="Subscribe to ROS2 DDS topics")
    modes.add_argument("--replay", type=int, metavar="RUN_ID", help="Load stored snapshots (no ROS2)")
    args = parser.parse_args()
    if not (args.demo or args.live or args.replay is not None):
        parser.error("Choose --demo, --live or --replay RUN_ID")

    import pygame  # Keep non-GUI modules importable without pygame.
    from ui import MonitorUI
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    storage_cfg = cfg["storage"]
    db_path = str(Path(storage_cfg["path"]))
    store = StateStore()
    incoming = Queue(maxsize=int(storage_cfg.get("queue_capacity", 8192)))
    bridge = None
    writer = None
    playback = []
    mode = "REPLAY" if args.replay is not None else "LIVE" if args.live else "DEMO"
    if mode == "REPLAY":
        playback = load_run(db_path, args.replay)
        if not playback:
            raise RuntimeError(f"No snapshots found for run id {args.replay}")
    else:
        writer = StorageWriter(db_path, int(storage_cfg.get("queue_capacity", 8192)), run_name=mode.lower())
        writer.start()
        if mode == "LIVE":
            bridge = RosInterface(cfg["ros"], incoming)
            try:
                bridge.start()
            except BaseException:
                writer.close()
                raise
        else:
            store.apply(Event("connection", {"status": "DEMO"}, "demo"))

    try:
        ui = MonitorUI(cfg)
    except BaseException:
        if bridge is not None:
            bridge.stop()
        if writer is not None:
            writer.close()
        raise

    paused = (mode == "REPLAY")
    playback_idx = 0
    started = time.monotonic()
    last_demo = started
    last_snapshot = started
    running = True
    try:
        while running:
            for e in pygame.event.get():
                if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                    running = False
                elif e.type == pygame.KEYDOWN:
                    if e.key == pygame.K_SPACE:
                        paused = not paused
                    elif e.key == pygame.K_r and mode != "REPLAY":
                        store.apply(Event("clear", {}, "ui"))
                    elif e.key == pygame.K_p:
                        runs = list_runs(db_path)
                        completed = [r for r in runs if r[3] is not None]
                        if completed:
                            playback = load_run(db_path, completed[0][0])
                            if playback:
                                playback_idx = 0
                                mode = "REPLAY"
                                paused = True
                    elif mode == "REPLAY" and e.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_HOME, pygame.K_END):
                        if e.key == pygame.K_HOME:
                            playback_idx = 0
                        elif e.key == pygame.K_END:
                            playback_idx = len(playback)-1
                        else:
                            playback_idx = max(0, min(len(playback)-1, playback_idx+(-1 if e.key == pygame.K_LEFT else 1)))
            now = time.monotonic()
            # Drain all streams while replaying or paused, avoiding unbounded growth.
            for _ in range(500):
                try:
                    ev = incoming.get_nowait()
                except Empty:
                    break
                if mode == "LIVE" and not paused and store.apply(ev):
                    writer.offer("event", ev.__dict__)
            if mode == "DEMO" and not paused and now-last_demo >= 0.1:
                for ev in generate(now-started):
                    if store.apply(ev):
                        writer.offer("event", ev.__dict__)
                last_demo = now
            if mode == "REPLAY" and playback:
                state = playback[playback_idx]
            else:
                state = store.snapshot()
            if mode in ("LIVE", "DEMO") and now-last_snapshot >= 1/max(0.2, float(storage_cfg.get("snapshot_hz", 2))):
                writer.offer("snapshot", state)
                last_snapshot = now
            ui.draw(state, store.recent_events, mode, paused,
                    writer.dropped if writer else 0,
                    bridge.dropped if bridge else 0,
                    playback_idx if mode == "REPLAY" else None)
            ui.clock.tick(int(cfg.get("ui", {}).get("fps", 45)))
    finally:
        if bridge is not None:
            bridge.stop()
        if writer is not None:
            writer.close()
        ui.close()


if __name__ == "__main__":
    run()
