from __future__ import annotations

import io
import json
import sqlite3
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.config import settings
from app.db.connection import get_connection, transaction
from app.db.repository import get_app_preferences, get_embedding_settings, get_llm_settings

# 每周自动备份到可配置目录(设成 OneDrive/NAS 路径即自动异地),滚动保留最近 N 份。
AUTO_BACKUP_KEEP = 5
AUTO_BACKUP_INTERVAL_DAYS = 7
BACKUP_PREFIX = "omnisession-backup-"


def build_backup_bytes() -> bytes:
    """构建备份 ZIP(与手动「导出备份」完全同构:数据库 + 配置元数据)。

    数据库快照必须用 sqlite 的在线 backup API:WAL 模式下直接拷贝文件,
    并发写入(启动初扫等)触发 checkpoint 时会得到撕裂的、无法恢复的备份。
    """
    database_path = settings.database_path
    with NamedTemporaryFile(delete=False, suffix=".sqlite3", dir=database_path.parent) as tmp:
        snapshot_path = Path(tmp.name)
    try:
        source = sqlite3.connect(database_path, timeout=30)
        destination = sqlite3.connect(snapshot_path)
        try:
            source.backup(destination)  # 加正确的锁,含 WAL 内容,写入期间快照仍一致
        finally:
            destination.close()
            source.close()
        snapshot_bytes = snapshot_path.read_bytes()
    finally:
        snapshot_path.unlink(missing_ok=True)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("conversations.sqlite3", snapshot_bytes)
        with get_connection() as connection:
            metadata = {
                "app": settings.app_name,
                "database_path": str(database_path),
                "llm": get_llm_settings(connection),
                "embedding": get_embedding_settings(connection),
                "preferences": get_app_preferences(connection),
            }
        archive.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2))
    return buffer.getvalue()


def mark_backup_done(*, auto: bool) -> None:
    with transaction() as connection:
        keys = ["latest_backup"] + (["auto_backup_last"] if auto else [])
        for key in keys:
            connection.execute(
                """
                INSERT INTO app_settings(key, value_json, updated_at)
                VALUES (?, '{}', CURRENT_TIMESTAMP)
                ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP
                """,
                (key,),
            )


def backup_directory() -> Path:
    with get_connection() as connection:
        preferences = get_app_preferences(connection)
    configured = str(preferences.get("backup_dir") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return settings.database_path.parent / "backups"


def maybe_auto_backup() -> Path | None:
    """偏好开启且距上次自动备份 ≥ 7 天时执行一次;滚动删除超出保留数的旧备份。"""
    if not settings.database_path.exists():
        return None
    with get_connection() as connection:
        preferences = get_app_preferences(connection)
        if not preferences.get("auto_backup_enabled"):
            return None
        row = connection.execute("SELECT updated_at FROM app_settings WHERE key = 'auto_backup_last'").fetchone()
    if row and row["updated_at"]:
        try:
            last = datetime.strptime(str(row["updated_at"]), "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
            if (datetime.now(UTC) - last).days < AUTO_BACKUP_INTERVAL_DAYS:
                return None
        except ValueError:
            pass

    target = backup_directory()
    target.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = target / f"{BACKUP_PREFIX}{stamp}.zip"
    # 先写 .tmp 再改名:磁盘满/中途退出不会留下能污染滚动清理的半截 zip。
    partial = path.with_suffix(".zip.tmp")
    partial.write_bytes(build_backup_bytes())
    partial.replace(path)
    mark_backup_done(auto=True)

    # 滚动保留:按文件名(含时间戳)排序,删最旧的。
    backups = sorted(target.glob(f"{BACKUP_PREFIX}*.zip"))
    for old in backups[:-AUTO_BACKUP_KEEP]:
        try:
            old.unlink()
        except OSError:
            pass
    return path
