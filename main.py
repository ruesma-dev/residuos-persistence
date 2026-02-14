# main.py
from __future__ import annotations

import logging
from pathlib import Path

import uvicorn

from config.logging_config import configure_logging
from config.settings import Settings
from interface_adapters.api.app import build_app

logger = logging.getLogger(__name__)


def main() -> int:
    settings = Settings()
    configure_logging(Path(settings.log_dir), settings.log_level)

    app = build_app(settings)

    logger.info("Arranque residuos-persistence")
    logger.info("db=%s", settings.database_url)
    logger.info("listen=%s:%s", settings.api_host, settings.api_port)

    uvicorn.run(app, host=settings.api_host, port=settings.api_port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
