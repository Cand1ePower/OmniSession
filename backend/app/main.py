from __future__ import annotations

import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import advanced_router, router
from app.config import settings
from app.core import auto_backup, auto_rescan, download_watch
from app.db.connection import get_connection
from app.db.instance_lock import DatabaseInstanceLock
from app.db.repository import maybe_generate_weekly_report
from app.db.schema import init_db


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # One backend owns the database for its whole lifetime. This prevents a
    # second launcher from starting another auto-rescan/download-watch set.
    with DatabaseInstanceLock(settings.database_path):
        with get_connection() as connection:
            init_db(connection)
            try:
                maybe_generate_weekly_report(connection)
            except Exception:  # noqa: BLE001 - reports must not block startup
                pass
            connection.commit()

        _backup_stop.clear()
        threading.Thread(target=_auto_backup_loop, name="auto-backup", daemon=True).start()
        if settings.auto_rescan_enabled:
            auto_rescan.start()
        if settings.download_watch_enabled:
            download_watch.start()
        try:
            yield
        finally:
            _backup_stop.set()
            auto_rescan.stop()
            download_watch.stop()


_backup_stop = threading.Event()


def _auto_backup_loop() -> None:
    while True:
        try:
            auto_backup.maybe_auto_backup()
        except Exception:  # noqa: BLE001 - backup failures must not stop the app
            pass
        if _backup_stop.wait(3600):
            return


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
