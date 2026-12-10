"""Entry point for running the Night Watch service directly.

    python -m nightwatch.main          # listens on 0.0.0.0:8080
    PORT=9000 python -m nightwatch.main
"""

from __future__ import annotations

import os

import uvicorn


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    host = os.environ.get("HOST", "0.0.0.0")
    uvicorn.run(
        "nightwatch.app:app",
        host=host,
        port=port,
        workers=1,
        timeout_keep_alive=30,
        access_log=False,
    )


if __name__ == "__main__":
    main()
