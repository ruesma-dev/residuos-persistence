# infrastructure/db/schema.py
DDL = """
-- 1) Auditoría de extracciones (si ya existe, no se toca)
CREATE TABLE IF NOT EXISTS extractions (
  id UUID PRIMARY KEY,
  prompt_key TEXT NOT NULL,
  schema TEXT NOT NULL,
  source_sha256 TEXT NOT NULL,
  source_filename TEXT,
  source_mime_type TEXT,
  model TEXT,
  processed_at_utc TIMESTAMPTZ,
  envelope_json JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (prompt_key, source_sha256)
);

ALTER TABLE extractions
  ADD COLUMN IF NOT EXISTS document_id UUID;

-- 2) Documento de negocio deduplicado (R12 o R5)
CREATE TABLE IF NOT EXISTS residuos_docs (
  id UUID PRIMARY KEY,
  document_key_sha256 TEXT NOT NULL UNIQUE,

  planta_tipo TEXT NOT NULL CHECK (planta_tipo IN ('R5','R12')),

  certificado_numero TEXT,
  anexo TEXT,

  proveedor_nombre TEXT,
  proveedor_cif TEXT,

  productor_nombre TEXT,
  productor_cif TEXT,

  poseedor_nombre TEXT,
  poseedor_cif TEXT,

  obra TEXT,
  obra_key TEXT,

  fecha_documento DATE,
  periodo_inicio DATE,
  periodo_fin DATE,

  -- Para R5 que viene de R12 (Anejo II.1 suele indicarlo)
  instalacion_entrega_nombre TEXT,
  instalacion_entrega_cif TEXT,
  instalacion_entrega_operacion TEXT, -- ej: 'R12'

  observaciones TEXT,

  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ✅ NUEVO: relación N documentos por 1 extracción (PDF con varios certificados)
CREATE TABLE IF NOT EXISTS extraction_documents (
  extraction_id UUID NOT NULL REFERENCES extractions(id) ON DELETE CASCADE,
  document_id UUID NOT NULL REFERENCES residuos_docs(id) ON DELETE CASCADE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (extraction_id, document_id)
);

CREATE INDEX IF NOT EXISTS idx_extraction_documents_doc
  ON extraction_documents (document_id);

-- 3) Ítems por LER (clave estable: document_id + ler)
CREATE TABLE IF NOT EXISTS residuos_doc_items (
  document_id UUID NOT NULL REFERENCES residuos_docs(id) ON DELETE CASCADE,
  ler TEXT NOT NULL,

  tipo_residuo TEXT,
  cantidad NUMERIC,
  unidad TEXT,

  -- Estado para R12: pendiente hasta que llegue el R5
  pending_r5 BOOLEAN NOT NULL DEFAULT FALSE,

  -- Relación cruzada (sin cantidades)
  r5_document_id UUID NULL REFERENCES residuos_docs(id),
  r12_document_id UUID NULL REFERENCES residuos_docs(id),
  linked_at TIMESTAMPTZ NULL,

  PRIMARY KEY (document_id, ler)
);

-- Índice clave para buscar pendientes por LER
CREATE INDEX IF NOT EXISTS idx_residuos_pending_ler
  ON residuos_doc_items (ler)
  WHERE pending_r5 = TRUE;

-- 4) Transportistas (opcional pero recomendado: guardas todo lo posible)
CREATE TABLE IF NOT EXISTS residuos_transportistas (
  id UUID PRIMARY KEY,
  document_id UUID NOT NULL REFERENCES residuos_docs(id) ON DELETE CASCADE,

  nombre TEXT,
  cif TEXT,
  autorizacion TEXT,
  registro TEXT,
  direccion TEXT,
  texto_bruto TEXT,

  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_residuos_transportistas_doc
  ON residuos_transportistas (document_id);
"""
