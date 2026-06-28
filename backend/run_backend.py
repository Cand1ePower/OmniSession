from __future__ import annotations

import argparse
import os
from pathlib import Path

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the AI Conversation Memory backend.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8077)
    parser.add_argument("--database", default=None)
    args = parser.parse_args()

    if args.database:
        database_path = Path(args.database).expanduser().resolve()
        database_path.parent.mkdir(parents=True, exist_ok=True)
        os.environ["AIMEM_DATABASE_PATH"] = str(database_path)

    uvicorn.run("app.main:app", app_dir=str(Path(__file__).parent), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
