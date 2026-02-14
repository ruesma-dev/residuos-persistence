# domain/models/envelope.py
from __future__ import annotations

from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class EnvelopeMeta(BaseModel):
    prompt_key: str

    # ✅ evitamos shadowing: internamente schema_name, pero aceptamos input key "schema"
    schema_name: str = Field(alias="schema")

    source_sha256: Optional[str] = None
    source_filename: Optional[str] = None
    source_mime_type: Optional[str] = None
    model: Optional[str] = None
    processed_at_utc: Optional[str] = None
    context: Optional[Dict[str, Any]] = None

    class Config:
        populate_by_name = True


class Envelope(BaseModel):
    meta: EnvelopeMeta
    data: Dict[str, Any]
