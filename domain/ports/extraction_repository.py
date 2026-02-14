# domain/ports/extraction_repository.py
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from uuid import UUID

from domain.models.envelope import Envelope


@dataclass(frozen=True)
class IngestResult:
    extraction_id: UUID


class ExtractionRepository(ABC):
    @abstractmethod
    def upsert_envelope(self, envelope: Envelope) -> IngestResult:
        raise NotImplementedError
