# application/services/ingest_result_service.py
from __future__ import annotations

import logging
from uuid import UUID

from domain.models.envelope import Envelope
from domain.models.residuos_models import ResiduosDocumento
from domain.ports.extraction_repository import ExtractionRepository, IngestResult

logger = logging.getLogger(__name__)


class IngestResultService:
    def __init__(self, repo: ExtractionRepository) -> None:
        self._repo = repo

    def ingest(self, envelope: Envelope) -> IngestResult:
        # Validación adicional mínima
        meta = envelope.meta
        if not meta.prompt_key or not meta.schema or not meta.source_sha256:
            raise ValueError("Envelope meta incompleto (prompt_key/schema/source_sha256).")

        # Si schema == residuos_documento, validamos data para normalización
        if meta.schema == "residuos_documento":
            _ = ResiduosDocumento.model_validate(envelope.data)

        return self._repo.upsert_envelope(envelope)
