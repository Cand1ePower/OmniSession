from __future__ import annotations

import json
import os
import socket
from datetime import UTC, datetime
from pathlib import Path
from typing import IO


class DatabaseInstanceLocked(RuntimeError):
    """Raised when another OmniSession backend owns the database instance."""


class DatabaseInstanceLock:
    """Hold one OS-level lock for the lifetime of a backend process."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = Path(database_path)
        self.lock_path = Path(f"{self.database_path}.instance.lock")
        self._handle: IO[bytes] | None = None

    def acquire(self) -> DatabaseInstanceLock:
        if self._handle is not None:
            return self

        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.lock_path.open("a+b")
        try:
            # msvcrt.locking() requires an existing byte at the locked offset.
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            self._lock_handle(handle)
            self._handle = handle
            self._write_metadata()
            return self
        except (OSError, ValueError) as exc:
            holder = self._read_metadata(handle)
            handle.close()
            detail = ""
            if holder:
                detail = f" (last holder: PID {holder.get('pid', '?')} on {holder.get('host', '?')})"
            raise DatabaseInstanceLocked(
                f"Database instance is already running for {self.database_path}{detail}. "
                "Reuse the existing backend or stop the duplicate instance first."
            ) from exc

    def release(self) -> None:
        handle = self._handle
        if handle is None:
            return

        try:
            self._write_metadata(released=True)
            self._unlock_handle(handle)
        finally:
            handle.close()
            self._handle = None

    def __enter__(self) -> DatabaseInstanceLock:
        return self.acquire()

    def __exit__(self, _exc_type, _exc_value, _traceback) -> None:
        self.release()

    def _write_metadata(self, released: bool = False) -> None:
        if self._handle is None:
            return
        metadata = {
            "pid": os.getpid(),
            "host": socket.gethostname(),
            "database": str(self.database_path),
            "started_at": datetime.now(UTC).isoformat(),
            "released_at": datetime.now(UTC).isoformat() if released else None,
        }
        self._handle.seek(0)
        self._handle.truncate()
        self._handle.write(json.dumps(metadata, ensure_ascii=False).encode("utf-8"))
        self._handle.flush()

    @staticmethod
    def _read_metadata(handle: IO[bytes]) -> dict:
        try:
            handle.seek(0)
            value = json.loads(handle.read().decode("utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return {}

    @staticmethod
    def _lock_handle(handle: IO[bytes]) -> None:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            return

        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def _unlock_handle(handle: IO[bytes]) -> None:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            return

        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
