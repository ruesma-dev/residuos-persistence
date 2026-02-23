# infrastructure/db/postgres_repository.py
from __future__ import annotations

import logging
import re
from datetime import datetime, date, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID, uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from domain.models.envelope import Envelope
from domain.models.residuos_models import ResiduosDocumento
from domain.models.residuos_paquete import ResiduosPaquete
from domain.services.document_key import compute_document_key_sha256
from domain.services.normalization import normalize_key, normalize_ler, normalize_unit
from infrastructure.db.schema import DDL

logger = logging.getLogger(__name__)

_PLANTA_RE = re.compile(r"(?<![A-Z0-9])R(?:12|5)(?![A-Z0-9])", re.IGNORECASE)


def _infer_planta_tipo_from_filename(filename: Optional[str]) -> Optional[str]:
    if not filename:
        return None

    hits = {m.group(0).upper() for m in _PLANTA_RE.finditer(filename.upper())}
    hits = {h for h in hits if h in {"R5", "R12"}}

    if len(hits) == 1:
        return next(iter(hits))
    return None


def _parse_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    v = value.strip()
    try:
        return date.fromisoformat(v)
    except Exception:
        return None


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    v = value.strip()
    if v.endswith("Z"):
        v = v[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(v)
    except Exception:
        return None


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class PostgresRepository:
    def __init__(self, *, target_kwargs: dict, admin_kwargs: dict, db_name: str, owner_user: str) -> None:
        self._target_kwargs = target_kwargs
        self._admin_kwargs = admin_kwargs
        self._db_name = db_name
        self._owner_user = owner_user

    # -----------------------
    # Bootstrap DB + schema
    # -----------------------
    def _admin_connect(self) -> psycopg.Connection:
        candidates = [self._admin_kwargs.get("dbname"), "postgres", "template1"]
        last_exc: Optional[Exception] = None
        for db in [c for c in candidates if c]:
            try:
                kwargs = dict(self._admin_kwargs)
                kwargs["dbname"] = db
                return psycopg.connect(**kwargs, autocommit=True)
            except psycopg.Error as exc:
                last_exc = exc
        raise RuntimeError(f"No se pudo conectar a DB admin. Último error: {last_exc!r}")

    def ensure_database_exists(self) -> None:
        with self._admin_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (self._db_name,))
                if cur.fetchone():
                    return
                logger.warning("La base de datos '%s' no existe. Creándola...", self._db_name)
                cur.execute(
                    sql.SQL("CREATE DATABASE {} OWNER {}")
                    .format(sql.Identifier(self._db_name), sql.Identifier(self._owner_user))
                )
                logger.info("Base de datos creada: %s (OWNER=%s)", self._db_name, self._owner_user)

    def ensure_schema(self) -> None:
        statements = [s.strip() for s in DDL.split(";") if s.strip()]
        with psycopg.connect(**self._target_kwargs) as conn:
            with conn.cursor() as cur:
                for stmt in statements:
                    cur.execute(stmt)
            conn.commit()

    # -----------------------
    # Ingest (main entrypoint)
    # -----------------------
    def ingest_envelope(self, envelope: Envelope) -> Dict[str, Any]:
        schema_name = envelope.meta.schema_name

        if schema_name not in {"residuos_documento", "residuos_paquete"}:
            raise ValueError(f"Schema no soportado en persistencia: {schema_name}")

        # 1) Normalizamos a lista de documentos
        docs: List[ResiduosDocumento]
        if schema_name == "residuos_documento":
            docs = [ResiduosDocumento.model_validate(envelope.data)]
        else:
            pack = ResiduosPaquete.model_validate(envelope.data)
            docs = list(pack.documentos or [])

        if not docs:
            raise ValueError("No hay documentos en el envelope (documentos vacío).")

        # 2) Validación + fallback de planta_tipo solo si hay 1 doc (si hay varios, no es seguro inferir por filename)
        if len(docs) == 1 and not docs[0].planta_tipo:
            inferred = _infer_planta_tipo_from_filename(envelope.meta.source_filename)
            if inferred:
                logger.warning(
                    "planta_tipo ausente; inferido=%s desde source_filename=%s",
                    inferred,
                    envelope.meta.source_filename,
                )
                docs[0] = docs[0].model_copy(update={"planta_tipo": inferred})

        # En multi-doc exigimos planta_tipo por doc
        missing = [i for i, d in enumerate(docs) if not d.planta_tipo]
        if missing:
            raise ValueError(
                "planta_tipo es obligatorio (R5/R12) por documento. "
                f"Faltan índices: {missing}. Corrige OCR/prompt."
            )

        # 3) Orden para maximizar linking dentro del mismo PDF: primero R12, luego R5
        def _order_key(d: ResiduosDocumento) -> int:
            if d.planta_tipo == "R12":
                return 0
            if d.planta_tipo == "R5":
                return 1
            return 9

        docs_sorted = sorted(docs, key=_order_key)

        # 4) Persistencia transaccional
        with psycopg.connect(**self._target_kwargs) as conn:
            with conn.transaction():
                extraction_id = self._upsert_extraction(conn, envelope)

                document_ids: List[UUID] = []
                links_all: List[Dict[str, Any]] = []

                for doc in docs_sorted:
                    document_key_sha = compute_document_key_sha256(doc)
                    document_id = self._upsert_residuos_doc(conn, doc, document_key_sha)
                    document_ids.append(document_id)

                    self._upsert_items(conn, document_id, doc)
                    self._replace_transportistas(conn, document_id, doc)

                    if doc.planta_tipo == "R12":
                        self._mark_r12_pending(conn, document_id)
                    elif doc.planta_tipo == "R5":
                        links = self._link_r5_against_pending_r12(conn, document_id)
                        if links:
                            links_all.extend(
                                [{"document_id": str(document_id), **x} for x in links]
                            )

                # 5) Link extracción -> docs (N:N) + compat (document_id “principal”)
                self._link_extraction_to_docs(conn, extraction_id, document_ids)

                return {
                    "ok": True,
                    "extraction_id": str(extraction_id),
                    "document_id": str(document_ids[0]),
                    "document_ids": [str(x) for x in document_ids],
                    "links": links_all,
                }

    # -----------------------
    # Extractions
    # -----------------------
    def _upsert_extraction(self, conn: psycopg.Connection, envelope: Envelope) -> UUID:
        meta = envelope.meta
        if not meta.source_sha256:
            raise ValueError("meta.source_sha256 es obligatorio")

        processed_dt = _parse_dt(meta.processed_at_utc) or _utc_now()
        proposed_id = uuid4()

        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO extractions (
                  id, prompt_key, schema, source_sha256,
                  source_filename, source_mime_type, model,
                  processed_at_utc, envelope_json
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (prompt_key, source_sha256)
                DO UPDATE SET
                  schema=EXCLUDED.schema,
                  source_filename=EXCLUDED.source_filename,
                  source_mime_type=EXCLUDED.source_mime_type,
                  model=EXCLUDED.model,
                  processed_at_utc=EXCLUDED.processed_at_utc,
                  envelope_json=EXCLUDED.envelope_json,
                  updated_at=now()
                RETURNING id
                """,
                (
                    proposed_id,
                    meta.prompt_key,
                    meta.schema_name,
                    meta.source_sha256,
                    meta.source_filename,
                    meta.source_mime_type,
                    meta.model,
                    processed_dt,
                    Jsonb(envelope.model_dump()),
                ),
            )
            return cur.fetchone()[0]

    def _link_extraction_to_docs(self, conn: psycopg.Connection, extraction_id: UUID, document_ids: List[UUID]) -> None:
        if not document_ids:
            return

        primary_doc_id = document_ids[0]

        with conn.cursor() as cur:
            # compat: guardamos uno “principal” (el primero) en extractions.document_id
            cur.execute(
                "UPDATE extractions SET document_id=%s, updated_at=now() WHERE id=%s",
                (primary_doc_id, extraction_id),
            )

            # relación N docs
            for doc_id in document_ids:
                cur.execute(
                    """
                    INSERT INTO extraction_documents (extraction_id, document_id)
                    VALUES (%s, %s)
                    ON CONFLICT (extraction_id, document_id) DO NOTHING
                    """,
                    (extraction_id, doc_id),
                )

    # -----------------------
    # Residuos docs
    # -----------------------
    def _upsert_residuos_doc(self, conn: psycopg.Connection, doc: ResiduosDocumento, key_sha: str) -> UUID:
        obra_key = normalize_key(doc.obra)
        proposed_id = uuid4()

        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO residuos_docs (
                  id, document_key_sha256, planta_tipo,
                  certificado_numero, anexo,
                  proveedor_nombre, proveedor_cif,
                  productor_nombre, productor_cif,
                  poseedor_nombre, poseedor_cif,
                  obra, obra_key,
                  fecha_documento, periodo_inicio, periodo_fin,
                  instalacion_entrega_nombre, instalacion_entrega_cif, instalacion_entrega_operacion,
                  observaciones,
                  created_at, updated_at
                )
                VALUES (
                  %s,%s,%s,
                  %s,%s,
                  %s,%s,
                  %s,%s,
                  %s,%s,
                  %s,%s,
                  %s,%s,%s,
                  %s,%s,%s,
                  %s,
                  now(), now()
                )
                ON CONFLICT (document_key_sha256)
                DO UPDATE SET
                  planta_tipo=EXCLUDED.planta_tipo,
                  certificado_numero=EXCLUDED.certificado_numero,
                  anexo=EXCLUDED.anexo,
                  proveedor_nombre=EXCLUDED.proveedor_nombre,
                  proveedor_cif=EXCLUDED.proveedor_cif,
                  productor_nombre=EXCLUDED.productor_nombre,
                  productor_cif=EXCLUDED.productor_cif,
                  poseedor_nombre=EXCLUDED.poseedor_nombre,
                  poseedor_cif=EXCLUDED.poseedor_cif,
                  obra=EXCLUDED.obra,
                  obra_key=EXCLUDED.obra_key,
                  fecha_documento=EXCLUDED.fecha_documento,
                  periodo_inicio=EXCLUDED.periodo_inicio,
                  periodo_fin=EXCLUDED.periodo_fin,
                  instalacion_entrega_nombre=EXCLUDED.instalacion_entrega_nombre,
                  instalacion_entrega_cif=EXCLUDED.instalacion_entrega_cif,
                  instalacion_entrega_operacion=EXCLUDED.instalacion_entrega_operacion,
                  observaciones=EXCLUDED.observaciones,
                  updated_at=now()
                RETURNING id
                """,
                (
                    proposed_id,
                    key_sha,
                    doc.planta_tipo,
                    doc.certificado_numero,
                    doc.anexo,
                    doc.proveedor,
                    doc.proveedor_cif,
                    doc.productor_nombre,
                    doc.productor_cif,
                    doc.poseedor_nombre,
                    doc.poseedor_cif,
                    doc.obra,
                    obra_key,
                    _parse_date(doc.fecha_documento),
                    _parse_date(doc.periodo_inicio),
                    _parse_date(doc.periodo_fin),
                    doc.instalacion_entrega_nombre,
                    doc.instalacion_entrega_cif,
                    doc.instalacion_entrega_operacion,
                    doc.observaciones,
                ),
            )
            return cur.fetchone()[0]

    # -----------------------
    # Items (LER)
    # -----------------------
    def _upsert_items(self, conn: psycopg.Connection, document_id: UUID, doc: ResiduosDocumento) -> None:
        items = doc.residuos or []
        with conn.cursor() as cur:
            for it in items:
                ler = normalize_ler(it.ler)
                if not ler:
                    continue
                unidad = normalize_unit(it.unidad)

                if doc.planta_tipo == "R12":
                    cur.execute(
                        """
                        INSERT INTO residuos_doc_items (
                          document_id, ler, tipo_residuo, cantidad, unidad,
                          pending_r5, r5_document_id, r12_document_id, linked_at
                        )
                        VALUES (%s,%s,%s,%s,%s, TRUE, NULL, NULL, NULL)
                        ON CONFLICT (document_id, ler)
                        DO UPDATE SET
                          tipo_residuo=EXCLUDED.tipo_residuo,
                          cantidad=EXCLUDED.cantidad,
                          unidad=EXCLUDED.unidad,
                          pending_r5 = CASE WHEN residuos_doc_items.r5_document_id IS NULL THEN TRUE ELSE FALSE END
                        """,
                        (document_id, ler, it.tipo_residuo, it.cantidad, unidad),
                    )
                else:  # R5
                    cur.execute(
                        """
                        INSERT INTO residuos_doc_items (
                          document_id, ler, tipo_residuo, cantidad, unidad,
                          pending_r5, r5_document_id, r12_document_id, linked_at
                        )
                        VALUES (%s,%s,%s,%s,%s, FALSE, NULL, NULL, NULL)
                        ON CONFLICT (document_id, ler)
                        DO UPDATE SET
                          tipo_residuo=EXCLUDED.tipo_residuo,
                          cantidad=EXCLUDED.cantidad,
                          unidad=EXCLUDED.unidad
                        """,
                        (document_id, ler, it.tipo_residuo, it.cantidad, unidad),
                    )

    def _mark_r12_pending(self, conn: psycopg.Connection, r12_document_id: UUID) -> None:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE residuos_doc_items
                SET pending_r5 = CASE WHEN r5_document_id IS NULL THEN TRUE ELSE FALSE END
                WHERE document_id=%s
                """,
                (r12_document_id,),
            )

    # -----------------------
    # Transportistas
    # -----------------------
    def _replace_transportistas(self, conn: psycopg.Connection, document_id: UUID, doc: ResiduosDocumento) -> None:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM residuos_transportistas WHERE document_id=%s", (document_id,))
            for t in (doc.transportistas or []):
                cur.execute(
                    """
                    INSERT INTO residuos_transportistas (
                      id, document_id, nombre, cif, autorizacion, registro, direccion, texto_bruto
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (
                        uuid4(),
                        document_id,
                        t.nombre,
                        t.cif,
                        t.autorizacion,
                        t.registro,
                        t.direccion,
                        t.texto_bruto,
                    ),
                )

    # -----------------------
    # Linking: R5 => R12 pendientes
    # -----------------------
    def _load_doc_match_fields(
        self, conn: psycopg.Connection, document_id: UUID
    ) -> Tuple[Optional[str], Optional[str], Optional[date], Optional[date], Optional[str]]:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT poseedor_cif, obra_key, periodo_inicio, periodo_fin, instalacion_entrega_cif
                FROM residuos_docs
                WHERE id=%s
                """,
                (document_id,),
            )
            row = cur.fetchone()
            if not row:
                return None, None, None, None, None
            return row[0], row[1], row[2], row[3], row[4]

    def _link_r5_against_pending_r12(self, conn: psycopg.Connection, r5_document_id: UUID) -> List[Dict[str, Any]]:
        poseedor_cif, obra_key, p_ini, p_fin, entrega_cif = self._load_doc_match_fields(conn, r5_document_id)

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ler
                FROM residuos_doc_items
                WHERE document_id=%s
                  AND (r12_document_id IS NULL)
                """,
                (r5_document_id,),
            )
            lers = [r[0] for r in cur.fetchall()]

        links: List[Dict[str, Any]] = []

        for ler in lers:
            r12_doc_id = self._find_best_pending_r12(conn, ler, poseedor_cif, obra_key, p_ini, p_fin, entrega_cif)
            if not r12_doc_id:
                continue

            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE residuos_doc_items
                    SET pending_r5=FALSE,
                        r5_document_id=%s,
                        linked_at=now()
                    WHERE document_id=%s
                      AND ler=%s
                      AND pending_r5=TRUE
                      AND r5_document_id IS NULL
                    """,
                    (r5_document_id, r12_doc_id, ler),
                )
                updated_r12 = cur.rowcount

            if updated_r12 == 0:
                continue

            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE residuos_doc_items
                    SET r12_document_id=%s,
                        linked_at=COALESCE(linked_at, now())
                    WHERE document_id=%s
                      AND ler=%s
                      AND r12_document_id IS NULL
                    """,
                    (r12_doc_id, r5_document_id, ler),
                )

            links.append({"ler": ler, "r12_document_id": str(r12_doc_id)})

        return links

    def _find_best_pending_r12(
        self,
        conn: psycopg.Connection,
        ler: str,
        poseedor_cif: Optional[str],
        obra_key: Optional[str],
        p_ini: Optional[date],
        p_fin: Optional[date],
        entrega_cif: Optional[str],
    ) -> Optional[UUID]:
        where = [
            "r12.planta_tipo='R12'",
            "i.pending_r5=TRUE",
            "i.ler=%s",
        ]
        params: List[Any] = [ler]

        if poseedor_cif:
            where.append("r12.poseedor_cif=%s")
            params.append(poseedor_cif)

        if p_ini and p_fin:
            where.append("r12.periodo_inicio=%s AND r12.periodo_fin=%s")
            params.extend([p_ini, p_fin])

        if entrega_cif:
            where.append("r12.proveedor_cif=%s")
            params.append(entrega_cif)

        if (not poseedor_cif) and obra_key:
            where.append("r12.obra_key=%s")
            params.append(obra_key)

        query = f"""
            SELECT r12.id
            FROM residuos_doc_items i
            JOIN residuos_docs r12 ON r12.id=i.document_id
            WHERE {" AND ".join(where)}
            ORDER BY r12.periodo_fin DESC NULLS LAST,
                     r12.fecha_documento DESC NULLS LAST,
                     r12.created_at DESC
            LIMIT 1
        """

        with conn.cursor() as cur:
            cur.execute(query, params)
            row = cur.fetchone()
            return row[0] if row else None
