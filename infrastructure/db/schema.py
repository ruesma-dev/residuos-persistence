# infrastructure/db/schema.py
from __future__ import annotations

DDL = """
CREATE TABLE IF NOT EXISTS extractions (
  id UUID PRIMARY KEY,
  prompt_key TEXT NOT NULL,
  schema TEXT NOT NULL,
  source_sha256 TEXT NOT NULL,
  source_filename TEXT,
  source_mime_type TEXT,
  model TEXT,
  processed_at_utc TIMESTAMPTZ,
  received_at_utc TIMESTAMPTZ NOT NULL DEFAULT now(),
  envelope_json JSONB NOT NULL,
  UNIQUE(prompt_key, source_sha256)
);

CREATE TABLE IF NOT EXISTS residuos_documents (
  extraction_id UUID PRIMARY KEY REFERENCES extractions(id) ON DELETE CASCADE,
  proveedor TEXT,
  fecha_documento TEXT,
  periodo_inicio TEXT,
  periodo_fin TEXT,
  obra TEXT,
  planta_tipo TEXT,
  confianza_pct NUMERIC,
  observaciones TEXT
);

CREATE TABLE IF NOT EXISTS residuos_items (
  id UUID PRIMARY KEY,
  extraction_id UUID NOT NULL REFERENCES extractions(id) ON DELETE CASCADE,
  ler TEXT,
  tipo_residuo TEXT,
  cantidad NUMERIC,
  unidad TEXT
);
"""
