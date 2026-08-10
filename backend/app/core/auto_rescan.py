from __future__ import annotations

import threading
from datetime import UTC, datetime
from pathlib import Path

from app.config import settings
from app.importers.grok import default_grok_sessions

# Phase 2:启动时 + 后台周期性地增量重扫本机 agent 会话目录。
# "增量"的判据是目录指纹(所有 *.jsonl 的路径 + mtime_ns + size):
# 指纹没变直接跳过;变了才触发一次完整扫描,导入层按 source_conversation_id 去重/替换。
DEFAULT_AGENT_DIRS: dict[str, Path] = {
    "codex": Path.home() / ".codex" / "sessions",
    "claude_code": Path.home() / ".claude" / "projects",
    "antigravity": Path.home() / ".gemini",
    "grok": default_grok_sessions(),
}

_lock = threading.Lock()
_stop_event = threading.Event()
_thread: threading.Thread | None = None
_state: dict = {
    "running": False,
    "last_run_at": None,
    "sources": {},
}


def _fingerprint(root: Path, kind: str | None = None) -> tuple | None:
    """None = 目录不存在;() = 没有匹配文件;否则为 (path, mtime_ns, size) 元组序列。"""
    if not root.exists():
        return None
    entries = []
    if kind == "antigravity":
        patterns = ("*.jsonl", "*.db", "*.vscdb")
    elif kind == "grok":
        patterns = ("updates.jsonl", "chat_history.jsonl", "summary.json")
    else:
        patterns = ("*.jsonl",)
    for pattern in patterns:
        for file in sorted(root.rglob(pattern)):
            try:
                stat = file.stat()
            except OSError:
                continue
            entries.append((str(file), stat.st_mtime_ns, stat.st_size))
    return tuple(entries)


def check_and_rescan_once(dirs: dict[str, Path] | None = None) -> list[dict]:
    """检查每个 agent 目录,有变化才重扫。首次调用(无历史指纹)必然重扫 = 启动时自动重扫。"""
    from app.api.routes import _scan_agent_logs, _scan_antigravity  # 延迟导入,避免 core -> api 的模块级依赖

    from app.api.routes import _scan_grok

    results: list[dict] = []
    for kind, root in (dirs if dirs is not None else DEFAULT_AGENT_DIRS).items():
        checked_at = datetime.now(UTC).isoformat(timespec="seconds")
        fingerprint = _fingerprint(root, kind=kind)
        with _lock:
            previous = dict(_state["sources"].get(kind, {}))
        entry = {
            "kind": kind,
            "root": str(root),
            "exists": fingerprint is not None,
            "checked_at": checked_at,
            "changed": False,
            "status": previous.get("status") or "pending",
            "task_id": previous.get("task_id"),
            "imported_items": previous.get("imported_items", 0),
            "skipped_items": previous.get("skipped_items", 0),
            "error": previous.get("error"),
        }
        if fingerprint is None:
            entry["status"] = "missing"
        elif not fingerprint:
            entry["status"] = "empty"
        elif fingerprint == previous.get("fingerprint"):
            entry["status"] = "unchanged"
        else:
            entry["changed"] = True
            try:
                if kind == "antigravity":
                    task = _scan_antigravity(path=root)
                elif kind == "grok":
                    task = _scan_grok(path=root)
                else:
                    task = _scan_agent_logs(kind=kind, path=root)
                entry["status"] = task.status
                entry["task_id"] = task.id
                entry["imported_items"] = task.imported_items
                entry["skipped_items"] = task.skipped_items
                entry["error"] = task.error_message
            except Exception as exc:  # noqa: BLE001 - 单个来源失败不能中断轮询线程
                entry["status"] = "error"
                entry["error"] = str(exc)
                fingerprint = previous.get("fingerprint")  # 失败不推进指纹,下一轮重试
        with _lock:
            _state["sources"][kind] = {**entry, "fingerprint": fingerprint}
            _state["last_run_at"] = checked_at
        results.append(entry)
    return results


def _loop() -> None:
    while not _stop_event.wait(settings.auto_rescan_interval_seconds):
        try:
            check_and_rescan_once()
        except Exception:  # noqa: BLE001 - 轮询线程必须活着
            pass


def start() -> None:
    global _thread
    with _lock:
        if _state["running"]:
            return
        _state["running"] = True
    _stop_event.clear()

    def _run() -> None:
        try:
            check_and_rescan_once()  # 启动时先扫一轮
        except Exception:  # noqa: BLE001
            pass
        _loop()

    _thread = threading.Thread(target=_run, name="auto-rescan", daemon=True)
    _thread.start()


def stop() -> None:
    global _thread
    _stop_event.set()
    with _lock:
        _state["running"] = False
    if _thread and _thread.is_alive():
        _thread.join(timeout=2)
    _thread = None


def get_status() -> dict:
    with _lock:
        known = dict(_state["sources"])
        running = _state["running"]
        last_run_at = _state["last_run_at"]
    sources = []
    for kind, root in DEFAULT_AGENT_DIRS.items():
        entry = known.pop(kind, None)
        if entry is None:
            sources.append({"kind": kind, "root": str(root), "exists": root.exists(), "status": "pending"})
        else:
            sources.append({key: value for key, value in entry.items() if key != "fingerprint"})
    for entry in known.values():
        sources.append({key: value for key, value in entry.items() if key != "fingerprint"})
    return {
        "enabled": settings.auto_rescan_enabled,
        "running": running,
        "interval_seconds": settings.auto_rescan_interval_seconds,
        "last_run_at": last_run_at,
        "sources": sources,
    }
