"""Safe subprocess execution wrapper.

Enforces:
- `shell=False` always
- Argument list only
- Bounded stdout/stderr capture
- Cooperative cancellation via `threading.Event` with terminate -> kill escalation
- Timeout enforcement
- No console window popup on Windows (`CREATE_NO_WINDOW`)
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SubprocessResult:
    returncode: int
    stdout: bytes
    stderr: bytes
    timed_out: bool = False
    cancelled: bool = False
    elapsed_ms: int = 0


def run_safe_subprocess(
    args: list[str],
    *,
    cwd: Path | None = None,
    timeout_seconds: float = 120.0,
    cancel_event: threading.Event | None = None,
    max_output_bytes: int = 16 * 1024 * 1024,
) -> SubprocessResult:
    if not args:
        raise ValueError("Subprocess args cannot be empty")

    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

    start = time.monotonic()
    proc = subprocess.Popen(
        args,
        cwd=str(cwd) if cwd else None,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        shell=False,
        creationflags=creationflags,
    )

    stdout_chunks: list[bytes] = []
    stderr_chunks: list[bytes] = []

    def _drain(stream, bucket: list[bytes]) -> None:
        total = 0
        try:
            while True:
                chunk = stream.read(65536)
                if not chunk:
                    break
                if total < max_output_bytes:
                    allowed = max_output_bytes - total
                    bucket.append(chunk[:allowed])
                    total += len(chunk)
        finally:
            try:
                stream.close()
            except OSError:
                pass

    t_out = threading.Thread(target=_drain, args=(proc.stdout, stdout_chunks), daemon=True)
    t_err = threading.Thread(target=_drain, args=(proc.stderr, stderr_chunks), daemon=True)
    t_out.start()
    t_err.start()

    timed_out = False
    cancelled = False

    while proc.poll() is None:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            _terminate_process(proc)
            break
        if (time.monotonic() - start) > timeout_seconds:
            timed_out = True
            _terminate_process(proc)
            break
        time.sleep(0.05)

    t_out.join(timeout=5.0)
    t_err.join(timeout=5.0)
    elapsed_ms = int((time.monotonic() - start) * 1000)

    return SubprocessResult(
        returncode=proc.returncode if proc.returncode is not None else -1,
        stdout=b"".join(stdout_chunks),
        stderr=b"".join(stderr_chunks),
        timed_out=timed_out,
        cancelled=cancelled,
        elapsed_ms=elapsed_ms,
    )


def _terminate_process(proc: subprocess.Popen) -> None:
    try:
        proc.terminate()
        proc.wait(timeout=3.0)
    except Exception:
        try:
            proc.kill()
            proc.wait(timeout=3.0)
        except Exception:
            pass
