# interface_adapters/cli/ingest_stdin.py
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict

from config.logging_config import configure_logging
from config.settings import Settings
from domain.models.envelope import Envelope
from infrastructure.db.postgres_repository import PostgresRepository

logger = logging.getLogger(__name__)


def main() -> int:
    settings = Settings()
    configure_logging(Path(settings.log_dir), settings.log_level)

    raw = sys.stdin.read()
    if not raw.strip():
        print("No input on stdin", file=sys.stderr)
        return 2

    payload: Dict[str, Any] = json.loads(raw)
    envelope = Envelope.model_validate(payload)

    repo = PostgresRepository(
        target_kwargs=settings.target_connect_kwargs(),
        admin_kwargs=settings.admin_connect_kwargs(),
        db_name=settings.pg_db,
        owner_user=settings.pg_user,  # ✅ para CREATE DATABASE OWNER
    )

    repo.ensure_database_exists()
    repo.ensure_schema()

    extraction_id = repo.upsert_envelope(envelope)

    sys.stdout.write(json.dumps({"ok": True, "extraction_id": str(extraction_id)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
