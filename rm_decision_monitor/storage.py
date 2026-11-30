"""SQLite single-writer worker; UI never performs disk writes."""
import json
import sqlite3
import threading
from queue import Queue, Empty, Full
from pathlib import Path
import time

DDL = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    started REAL NOT NULL,
    ended REAL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    ts REAL NOT NULL,
    source TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    ts REAL NOT NULL,
    revision INTEGER NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_run_time ON events(run_id, ts);
CREATE INDEX IF NOT EXISTS idx_snapshots_run_time ON snapshots(run_id, ts);
"""

class StorageWriter:
    def __init__(self, path: str, capacity=8192, run_name="manual_session"):
        self.run_name = run_name
        self.path = path
        self.queue = Queue(maxsize=capacity)
        self.thread = None
        self.run_id = None
        self.dropped = 0
        self.error = None
        self._ready = threading.Event()

    def start(self):
        self.thread = threading.Thread(target=self._worker, daemon=False, name="sqlite-writer")
        self.thread.start()
        if not self._ready.wait(timeout=5):
            raise RuntimeError("Storage initialization timed out")
        if self.error:
            raise RuntimeError("Storage initialization failed") from self.error

    def offer(self, kind: str, payload: dict):
        if self.error:
            return False
        try:
            self.queue.put_nowait((kind, payload))
            return True
        except Full:
            self.dropped += 1
            return False

    def close(self):
        if self.thread:
            self.queue.put(("stop", {}))
            self.thread.join(timeout=10)
            if self.thread.is_alive():
                raise RuntimeError("Storage flush did not finish")
            if self.error:
                raise RuntimeError("Storage error") from self.error

    def _worker(self):
        conn = None
        try:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.executescript(DDL)
            cursor = conn.execute("INSERT INTO runs(name, started) VALUES (?, ?)", (self.run_name, time.time()))
            self.run_id = cursor.lastrowid
            conn.commit()
            self._ready.set()
            while True:
                kind, data = self.queue.get()
                if kind == "stop":
                    break
                # Gather a modest batch to reduce commit overhead.
                batch = [(kind, data)]
                stop_after = False
                while len(batch) < 150:
                    try:
                        more_kind, more_data = self.queue.get_nowait()
                    except Empty:
                        break
                    if more_kind == "stop":
                        stop_after = True
                        break
                    batch.append((more_kind, more_data))
                with conn:
                    for item_kind, item in batch:
                        if item_kind == "event":
                            conn.execute("INSERT INTO events(run_id, ts, source, kind, payload) VALUES (?, ?, ?, ?, ?)", (self.run_id, item["received_at"], item["source"], item["kind"], json.dumps(item["data"], ensure_ascii=False)))
                        elif item_kind == "snapshot":
                            conn.execute("INSERT INTO snapshots(run_id, ts, revision, payload) VALUES (?, ?, ?, ?)", (self.run_id, item["wall_time"], item["revision"], json.dumps(item, ensure_ascii=False)))
                if stop_after:
                    break
            with conn:
                conn.execute("UPDATE runs SET ended=? WHERE id=?", (time.time(), self.run_id))
        except Exception as exc:
            self.error = exc
        finally:
            self._ready.set()
            if conn:
                conn.close()


def load_run(path: str, run_id: int) -> list[dict]:
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT payload FROM snapshots WHERE run_id=? ORDER BY ts, id", (run_id,)).fetchall()
        return [json.loads(row[0]) for row in rows]
    finally:
        conn.close()


def list_runs(path: str):
    if not Path(path).exists():
        return []
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
    try:
        return conn.execute("SELECT id, name, started, ended FROM runs ORDER BY id DESC LIMIT 30").fetchall()
    finally:
        conn.close()
