"""Background job manager — run grid/eval commands, stream stdout via SSE.

A Job wraps a ``subprocess.Popen`` plus a reader thread that pushes stdout
lines into a queue. The SSE endpoint in ``server.py`` tails that queue and
forwards lines to the browser as ``data: <line>`` events.

Design goals:
- In-memory only (no DB, no disk persistence beyond subprocess stdout capture)
- Process-safe: all mutation happens under ``_jobs_lock``
- Clean shutdown: ``cancel()`` sends SIGTERM then SIGKILL after a grace period
- Extensible: ``start(command, cwd, label)`` is generic — any CLI command works
"""
from __future__ import annotations

import itertools
import os
import queue
import shlex
import signal
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

_jobs_lock = threading.Lock()
_jobs: dict[str, "Job"] = {}
_SENTINEL = object()
_MAX_BUFFER_LINES = 5000  # keep this many lines in memory per job

_job_counter = itertools.count(1)


@dataclass
class JobEvent:
    """One line of stdout (or a status event) from a running job."""

    seq: int
    kind: str  # "stdout", "status", "error"
    text: str
    timestamp: float = field(default_factory=time.time)


@dataclass
class Job:
    """A single background command execution."""

    job_id: str
    label: str
    command: list[str]
    cwd: str
    status: str = "pending"  # pending | running | success | failed | cancelled
    exit_code: int | None = None
    started_at: float | None = None
    finished_at: float | None = None
    process: subprocess.Popen | None = None
    events: list[JobEvent] = field(default_factory=list)
    _subscribers: list["queue.Queue[JobEvent | object]"] = field(default_factory=list)
    _reader_thread: threading.Thread | None = None

    def to_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "label": self.label,
            "command": self.command,
            "cwd": self.cwd,
            "status": self.status,
            "exit_code": self.exit_code,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "num_events": len(self.events),
        }

    def add_event(self, kind: str, text: str) -> JobEvent:
        with _jobs_lock:
            seq = len(self.events) + 1
            ev = JobEvent(seq=seq, kind=kind, text=text)
            self.events.append(ev)
            if len(self.events) > _MAX_BUFFER_LINES:
                # Keep the last half to bound memory
                self.events = self.events[-_MAX_BUFFER_LINES // 2:]
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(ev)
            except queue.Full:
                pass
        return ev

    def notify_terminal(self) -> None:
        with _jobs_lock:
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(_SENTINEL)
            except queue.Full:
                pass

    def subscribe(self) -> "queue.Queue[JobEvent | object]":
        """Return a queue that receives future events. Existing events are NOT replayed
        (use ``events`` list for backlog)."""
        q: queue.Queue = queue.Queue(maxsize=1024)
        with _jobs_lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: "queue.Queue[JobEvent | object]") -> None:
        with _jobs_lock:
            try:
                self._subscribers.remove(q)
            except ValueError:
                pass


def start(
    command: list[str],
    cwd: str,
    label: str = "",
    env_overrides: dict | None = None,
) -> Job:
    """Start a background command. Returns a Job you can poll or stream.

    The command is run as a detached subprocess with combined stdout/stderr.
    A reader thread streams lines into the Job's event buffer.
    """
    if not command:
        raise ValueError("command is empty")

    job_id = f"job_{next(_job_counter):04d}_{uuid.uuid4().hex[:6]}"
    job = Job(job_id=job_id, label=label or " ".join(command), command=list(command), cwd=cwd)

    env = os.environ.copy()
    if env_overrides:
        env.update(env_overrides)
    # Force unbuffered stdout for real-time streaming
    env.setdefault("PYTHONUNBUFFERED", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")

    try:
        proc = subprocess.Popen(
            command,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except FileNotFoundError as e:
        job.status = "failed"
        job.finished_at = time.time()
        job.add_event("error", f"failed to start: {e}")
        job.notify_terminal()
        with _jobs_lock:
            _jobs[job_id] = job
        return job

    job.process = proc
    job.status = "running"
    job.started_at = time.time()

    with _jobs_lock:
        _jobs[job_id] = job

    t = threading.Thread(target=_reader_loop, args=(job,), daemon=True)
    job._reader_thread = t
    t.start()
    return job


def _reader_loop(job: Job) -> None:
    proc = job.process
    assert proc is not None
    assert proc.stdout is not None
    try:
        for line in proc.stdout:
            if line.endswith("\n"):
                line = line[:-1]
            if line:
                job.add_event("stdout", line)
    except Exception as e:
        job.add_event("error", f"reader exception: {e}")
    finally:
        try:
            exit_code = proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            exit_code = -1
        job.exit_code = exit_code
        job.finished_at = time.time()
        if job.status == "running":
            job.status = "success" if exit_code == 0 else "failed"
        job.add_event("status", f"exited with code {exit_code} ({job.status})")
        job.notify_terminal()


def cancel(job_id: str, grace_seconds: float = 3.0) -> bool:
    """Terminate a running job. Returns True if cancel signal was sent."""
    job = get(job_id)
    if job is None or job.process is None or job.status != "running":
        return False
    try:
        if sys.platform == "win32":
            job.process.terminate()
        else:
            job.process.send_signal(signal.SIGTERM)
    except Exception:
        pass
    try:
        job.process.wait(timeout=grace_seconds)
    except subprocess.TimeoutExpired:
        try:
            job.process.kill()
        except Exception:
            pass
    job.status = "cancelled"
    job.add_event("status", "cancelled by user")
    return True


def get(job_id: str) -> Job | None:
    with _jobs_lock:
        return _jobs.get(job_id)


def list_jobs() -> list[Job]:
    with _jobs_lock:
        return list(_jobs.values())


def stream_events(job_id: str, since_seq: int = 0) -> Iterator[JobEvent]:
    """Iterator that yields all events for a job.

    1. Replay buffered events with seq > since_seq
    2. Subscribe to future events until the job finishes
    Caller is responsible for consuming promptly; the iterator ends when the
    job exits and the subscriber receives the sentinel.
    """
    job = get(job_id)
    if job is None:
        return

    # Replay backlog
    for ev in list(job.events):
        if ev.seq > since_seq:
            yield ev

    if job.status not in ("running", "pending"):
        return

    q = job.subscribe()
    try:
        while True:
            try:
                item = q.get(timeout=30.0)
            except queue.Empty:
                # Send a keep-alive ping
                yield JobEvent(seq=0, kind="ping", text="")
                continue
            if item is _SENTINEL:
                return
            yield item  # type: ignore[misc]
    finally:
        job.unsubscribe(q)


def clear_finished(older_than_seconds: float = 3600.0) -> int:
    """Drop finished jobs older than N seconds. Returns number removed."""
    now = time.time()
    removed = 0
    with _jobs_lock:
        for jid in list(_jobs.keys()):
            j = _jobs[jid]
            if j.status in ("success", "failed", "cancelled") \
                    and j.finished_at is not None \
                    and now - j.finished_at > older_than_seconds:
                del _jobs[jid]
                removed += 1
    return removed
