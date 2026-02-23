# application/services/ingest_result_service.py
from __future__ import annotations

import logging

from domain.models.envelope import Envelope
from domain.models.residuos_models import ResiduosDocumento
from domain.models.residuos_paquete import ResiduosPaquete
from domain.ports.extraction_repository import ExtractionRepository, IngestResult

logger = logging.getLogger(__name__)


class IngestResultService:
    def __init__(self, repo: ExtractionRepository) -> None:
        self._repo = repo

    def ingest(self, envelope: Envelope) -> IngestResult:
        meta = envelope.meta
        if not meta.prompt_key or not meta.schema_name or not meta.source_sha256:
            raise ValueError("Envelope meta incompleto (prompt_key/schema/source_sha256).")

        if meta.schema_name == "residuos_documento":
            _ = ResiduosDocumento.model_validate(envelope.data)
        elif meta.schema_name == "residuos_paquete":
            _ = ResiduosPaquete.model_validate(envelope.data)

        return self._repo.upsert_envelope(envelope)
