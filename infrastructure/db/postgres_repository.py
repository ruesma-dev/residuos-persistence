# infrastructure/db/postgres_repository.py
from __future__ import annotations

import logging
from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from domain.models.envelope import Envelope
from domain.models.residuos_models import ResiduosDocumento
from infrastructure.db.schema import DDL

logger = logging.getLogger(__name__)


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


class PostgresRepository:
    def __init__(self, *, target_kwargs: dict, admin_kwargs: dict, db_name: str, owner_user: str) -> None:
        self._target_kwargs = target_kwargs
        self._admin_kwargs = admin_kwargs
        self._db_name = db_name
        self._owner_user = owner_user

    def _admin_connect(self) -> psycopg.Connection:
        candidates = [
            self._admin_kwargs.get("dbname"),
            "postgres",
            "template1",
        ]
        last_exc: Optional[Exception] = None

        for db in [c for c in candidates if c]:
            try:
                kwargs = dict(self._admin_kwargs)
                kwargs["dbname"] = db
                return psycopg.connect(**kwargs, autocommit=True)
            except psycopg.Error as exc:
                last_exc = exc

        raise RuntimeError(
            "No se pudo conectar a una base admin (postgres/template1). "
            f"Revisa PG_ADMIN_* / credenciales. Último error: {last_exc!r}"
        )

    def ensure_database_exists(self) -> None:
        with self._admin_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (self._db_name,))
                if cur.fetchone():
                    logger.info("Base de datos ya existe: %s", self._db_name)
                    return

                logger.warning("La base de datos '%s' no existe. Creándola...", self._db_name)
                try:
                    cur.execute(
                        sql.SQL("CREATE DATABASE {} OWNER {}")
                        .format(sql.Identifier(self._db_name), sql.Identifier(self._owner_user))
                    )
                    logger.info("Base de datos creada: %s (OWNER=%s)", self._db_name, self._owner_user)
                except psycopg.Error as exc:
                    # 42P04 = duplicate_database (race)
                    if getattr(exc, "sqlstate", None) == "42P04":
                        logger.info("La base de datos ya existía (race). Continuando.")
                        return
                    raise

    def ensure_schema(self) -> None:
        statements = [s.strip() for s in DDL.split(";") if s.strip()]
        with psycopg.connect(**self._target_kwargs) as conn:
            with conn.cursor() as cur:
                for stmt in statements:
                    cur.execute(stmt)
            conn.commit()
        logger.info("Schema asegurado (DDL ejecutado).")

    def upsert_envelope(self, envelope: Envelope) -> UUID:
        meta = envelope.meta

        # Compatibilidad: si aún no renombraste schema->schema_name
        schema_name = getattr(meta, "schema_name", None) or getattr(meta, "schema", None)
        if not schema_name:
            raise ValueError("meta.schema (o meta.schema_name) es obligatorio.")

        processed_dt = _parse_dt(getattr(meta, "processed_at_utc", None))

        if not meta.source_sha256:
            raise ValueError("meta.source_sha256 es obligatorio para idempotencia.")

        proposed_id = uuid4()

        with psycopg.connect(**self._target_kwargs) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO extractions (
                      id, prompt_key, schema, source_sha256, source_filename, source_mime_type,
                      model, processed_at_utc, envelope_json
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (prompt_key, source_sha256)
                    DO UPDATE SET
                      schema=EXCLUDED.schema,
                      source_filename=EXCLUDED.source_filename,
                      source_mime_type=EXCLUDED.source_mime_type,
                      model=EXCLUDED.model,
                      processed_at_utc=EXCLUDED.processed_at_utc,
                      envelope_json=EXCLUDED.envelope_json
                    RETURNING id
                    """,
                    (
                        proposed_id,
                        meta.prompt_key,
                        schema_name,
                        meta.source_sha256,
                        meta.source_filename,
                        meta.source_mime_type,
                        meta.model,
                        processed_dt,
                        Jsonb(envelope.model_dump()),
                    ),
                )
                extraction_id: UUID = cur.fetchone()[0]

                if schema_name == "residuos_documento":
                    self._upsert_residuos(cur, extraction_id, envelope)

            conn.commit()
            return extraction_id

    @staticmethod
    def _upsert_residuos(cur, extraction_id: UUID, envelope: Envelope) -> None:
        residuos = ResiduosDocumento.model_validate(envelope.data)

        cur.execute(
            """
            INSERT INTO residuos_documents (
              extraction_id, proveedor, fecha_documento, periodo_inicio, periodo_fin,
              obra, planta_tipo, confianza_pct, observaciones
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (extraction_id)
            DO UPDATE SET
              proveedor=EXCLUDED.proveedor,
              fecha_documento=EXCLUDED.fecha_documento,
              periodo_inicio=EXCLUDED.periodo_inicio,
              periodo_fin=EXCLUDED.periodo_fin,
              obra=EXCLUDED.obra,
              planta_tipo=EXCLUDED.planta_tipo,
              confianza_pct=EXCLUDED.confianza_pct,
              observaciones=EXCLUDED.observaciones
            """,
            (
                extraction_id,
                residuos.proveedor,
                residuos.fecha_documento,
                residuos.periodo_inicio,
                residuos.periodo_fin,
                residuos.obra,
                residuos.planta_tipo,
                residuos.confianza_pct,
                residuos.observaciones,
            ),
        )

        cur.execute("DELETE FROM residuos_items WHERE extraction_id=%s", (extraction_id,))
        for it in residuos.residuos or []:
            cur.execute(
                """
                INSERT INTO residuos_items (id, extraction_id, ler, tipo_residuo, cantidad, unidad)
                VALUES (%s,%s,%s,%s,%s,%s)
                """,
                (uuid4(), extraction_id, it.ler, it.tipo_residuo, it.cantidad, it.unidad),
            )
git init