from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import advanced_router, router
from app.config import settings
import threading

from app.core import auto_backup, auto_rescan, download_watch
from app.db.connection import get_connection
from app.db.repository import maybe_generate_weekly_report
from app.db.schema import init_db


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    with get_connection() as connection:
        init_db(connection)
        try:
            maybe_generate_weekly_report(connection)  # 偏好开启时,本周首启自动生成周报(纯 SQL)
        except Exception:  # noqa: BLE001 - 自动周报失败不能阻塞启动
            pass
        connection.commit()
    # 自动备份可能要压缩几百 MB 的库,放后台线程,绝不阻塞启动。
    threading.Thread(target=_safe_auto_backup, name="auto-backup", daemon=True).start()
    if settings.auto_rescan_enabled:
        auto_rescan.start()
    if settings.download_watch_enabled:
        download_watch.start()
    yield
    auto_rescan.stop()
    download_watch.stop()


def _safe_auto_backup() -> None:
    try:
        auto_backup.maybe_auto_backup()
    except Exception:  # noqa: BLE001 - 自动备份失败不能影响应用
        pass


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=settings.cors_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(router, prefix="/api")
    if settings.enable_advanced:
        app.include_router(advanced_router, prefix="/api")
    return app


app = create_app()
