# interface_adapters/api/app.py
from __future__ import annotations

import logging
from typing import Any, Dict
from uuid import UUID

from fastapi import FastAPI, HTTPException
from pydantic import ValidationError

from config.settings import Settings
from domain.models.envelope import Envelope
from application.services.ingest_result_service import IngestResultService
from infrastructure.db.pool import create_pool
from infrastructure.db.schema import ensure_schema
from infrastructure.db.postgres_repository import PostgresExtractionRepository

logger = logging.getLogger(__name__)


def build_app(settings: Settings) -> FastAPI:
    pool = create_pool(settings.database_url, settings.db_pool_min, settings.db_pool_max)
    ensure_schema(pool)

    repo = PostgresExtractionRepository(pool)
    service = IngestResultService(repo)

    app = FastAPI(title="Residuos Persistence", version="0.1.0")

    @app.get("/health")
    def health() -> Dict[str, Any]:
        return {"ok": True}

    @app.post("/v1/results")
    def ingest(envelope_dict: Dict[str, Any]) -> Dict[str, Any]:
        try:
            envelope = Envelope.model_validate(envelope_dict)
        except ValidationError as e:
            raise HTTPException(status_code=400, detail=e.errors()) from e

        try:
            res = service.ingest(envelope)
            return {"ok": True, "extraction_id": str(res.extraction_id)}
        except Exception as e:
            logger.exception("Error ingestando envelope")
            raise HTTPException(status_code=500, detail=str(e)) from e

    return app
