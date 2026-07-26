from __future__ import annotations

import threading
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from app.config import settings
from app.db.connection import get_connection, transaction

# Phase 2:监听下载目录,自动识别 ChatGPT / Gemini / DeepSeek 导出包并导入。
# 原则:
# 1. 只导入"启动之后新落地"的文件——启动时把已存在的候选记为 baseline,永不自动导入,避免吓人的批量导入。
# 2. 识别必须保守:宁可漏掉让用户手动导入,也不要把无关 zip 吸进来。
# 3. 每个文件的处理结果落库(watched_downloads),重启后不会重复导入。

MIN_FILE_AGE_SECONDS = 5.0  # mtime 距今至少这么久才处理,避免半截下载
_IGNORED_SUFFIXES = {".crdownload", ".part", ".tmp", ".download"}
_CANDIDATE_SUFFIXES = {".zip", ".json", ".html", ".htm", ".txt", ".md"}

_lock = threading.Lock()
_stop_event = threading.Event()
_thread: threading.Thread | None = None
_state: dict = {"running": False, "last_checked_at": None}


def watch_directory() -> Path:
    if settings.download_watch_dir:
        return Path(settings.download_watch_dir).expanduser()
    return Path.home() / "Downloads"


def detect_kind(path: Path) -> str | None:
    """按名字和内容保守识别导出包来源;识别不出返回 None(绝不猜)。"""
    name = path.name.casefold()
    suffix = path.suffix.casefold()
    if suffix in _IGNORED_SUFFIXES or suffix not in _CANDIDATE_SUFFIXES:
        return None
    if "deepseek" in name:
        return "deepseek"
    if "claude" in name:
        return "claude"
    if suffix == ".zip":
        if "takeout" in name:
            return "gemini"
        try:
            with zipfile.ZipFile(path) as archive:
                members = archive.namelist()
        except (OSError, zipfile.BadZipFile):
            return None  # 损坏或还在下载
        basenames = {member.rsplit("/", 1)[-1].casefold() for member in members}
        if any(member.endswith("conversations.json") for member in members):
            # ChatGPT 和 Claude 的导出包都有 conversations.json:
            # Claude 特征是 users.json / projects.json;ChatGPT 特征是 chat.html / user.json。
            if "users.json" in basenames or "projects.json" in basenames:
                return "claude"
            return "chatgpt"
        if any(member.startswith("Takeout/") for member in members):
            return "gemini"
        return None
    if suffix == ".json" and "conversations" in name:
        return "chatgpt"
    return None


def _candidates(directory: Path, *, min_age_seconds: float) -> list[tuple[Path, int, int, str]]:
    if not directory.exists():
        return []
    now = datetime.now(UTC).timestamp()
    results: list[tuple[Path, int, int, str]] = []
    for file in sorted(directory.iterdir()):
        try:
            if not file.is_file():
                continue
            kind = detect_kind(file)
            if not kind:
                continue
            stat = file.stat()
        except OSError:
            continue
        # min_age_seconds <= 0 表示不等待。注意不能写成 `now - mtime < 0` 的隐式判断:
        # Windows 上新文件的 mtime 可比 datetime.now() 快约 1µs(时钟源不同),会被误判成"未来文件"。
        if min_age_seconds > 0 and now - stat.st_mtime < min_age_seconds:
            continue
        results.append((file, stat.st_mtime_ns, stat.st_size, kind))
    return results


def record_baseline(directory: Path | None = None) -> int:
    """启动时把已存在的候选文件记为 baseline:可见,但不自动导入。"""
    target = directory if directory is not None else watch_directory()
    count = 0
    with transaction() as connection:
        for file, mtime_ns, size, kind in _candidates(target, min_age_seconds=0):
            row = connection.execute(
                "SELECT path FROM watched_downloads WHERE path = ?", (str(file),)
            ).fetchone()
            if row is None:
                connection.execute(
                    "INSERT INTO watched_downloads(path, mtime_ns, size, detected_kind, status) VALUES (?, ?, ?, ?, 'baseline')",
                    (str(file), mtime_ns, size, kind),
                )
                count += 1
    return count


def check_once(directory: Path | None = None, *, min_age_seconds: float = MIN_FILE_AGE_SECONDS) -> list[dict]:
    """扫一轮下载目录,导入新出现或内容有变化的导出包。"""
    from app.api.routes import _persist_parse_result  # 延迟导入,避免 core -> api 的模块级依赖
    from app.db.repository import create_import_task, finish_import_task
    from app.importers.chatgpt import parse_chatgpt_export
    from app.importers.vendor_files import parse_vendor_export

    target = directory if directory is not None else watch_directory()
    checked_at = datetime.now(UTC).isoformat(timespec="seconds")
    events: list[dict] = []
    candidates = _candidates(target, min_age_seconds=min_age_seconds)
    with get_connection() as connection:
        known = {
            row["path"]: row
            for row in connection.execute("SELECT path, mtime_ns, size FROM watched_downloads").fetchall()
        }
    for file, mtime_ns, size, kind in candidates:
        previous = known.get(str(file))
        if previous is not None and previous["mtime_ns"] == mtime_ns and previous["size"] == size:
            continue  # 已处理过且内容没变(含 baseline)

        with transaction() as connection:
            task_id = create_import_task(connection, kind)
        status = "imported"
        error = None
        try:
            parse_result = (
                parse_chatgpt_export(file) if kind == "chatgpt" else parse_vendor_export(file, source_kind=kind)
            )
            _persist_parse_result(
                task_id=task_id,
                kind=kind,
                name=file.name,
                original_path=str(file),
                parse_result=parse_result,
            )
        except Exception as exc:  # noqa: BLE001 - 单个包坏了不能停掉监听
            status = "failed"
            error = str(exc)
            with transaction() as connection:
                finish_import_task(
                    connection,
                    task_id,
                    status="failed",
                    total_items=0,
                    processed_items=0,
                    imported_items=0,
                    skipped_items=0,
                    error_message=str(exc),
                )
        with transaction() as connection:
            connection.execute(
                """
                INSERT INTO watched_downloads(path, mtime_ns, size, detected_kind, status, task_id, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(path) DO UPDATE SET
                    mtime_ns = excluded.mtime_ns,
                    size = excluded.size,
                    detected_kind = excluded.detected_kind,
                    status = excluded.status,
                    task_id = excluded.task_id,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (str(file), mtime_ns, size, kind, status, task_id),
            )
        events.append({"path": str(file), "kind": kind, "status": status, "task_id": task_id, "error": error})
    with _lock:
        _state["last_checked_at"] = checked_at
    return events


def _loop() -> None:
    while not _stop_event.wait(settings.download_watch_interval_seconds):
        try:
            check_once()
        except Exception:  # noqa: BLE001 - 监听线程必须活着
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
            record_baseline()
        except Exception:  # noqa: BLE001
            pass
        _loop()

    _thread = threading.Thread(target=_run, name="download-watch", daemon=True)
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
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT path, detected_kind, status, task_id, updated_at
            FROM watched_downloads
            ORDER BY updated_at DESC, path DESC
            LIMIT 20
            """
        ).fetchall()
    with _lock:
        running = _state["running"]
        last_checked_at = _state["last_checked_at"]
    return {
        "enabled": settings.download_watch_enabled,
        "running": running,
        "directory": str(watch_directory()),
        "interval_seconds": settings.download_watch_interval_seconds,
        "last_checked_at": last_checked_at,
        "recent": [
            {
                "path": row["path"],
                "file_name": Path(row["path"]).name,
                "detected_kind": row["detected_kind"],
                "status": row["status"],
                "task_id": row["task_id"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ],
    }
