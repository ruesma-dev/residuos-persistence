# domain/models/residuos_models.py
from __future__ import annotations

from typing import List, Optional, Literal

from pydantic import BaseModel, Field


class Transportista(BaseModel):
    nombre: Optional[str] = None
    cif: Optional[str] = None
    autorizacion: Optional[str] = None
    registro: Optional[str] = None
    direccion: Optional[str] = None
    texto_bruto: Optional[str] = None


class ResiduosLinea(BaseModel):
    ler: Optional[str] = None
    tipo_residuo: Optional[str] = None
    cantidad: Optional[float] = None
    unidad: Optional[str] = None


class ResiduosDocumento(BaseModel):
    # Compatibilidad con el schema actual del OCR
    proveedor: Optional[str] = None
    proveedor_cif: Optional[str] = None

    fecha_documento: Optional[str] = None
    periodo_inicio: Optional[str] = None
    periodo_fin: Optional[str] = None

    obra: Optional[str] = None
    planta_tipo: Optional[Literal["R5", "R12"]] = None

    # NUEVO (recomendado)
    certificado_numero: Optional[str] = None
    anexo: Optional[str] = None

    productor_nombre: Optional[str] = None
    productor_cif: Optional[str] = None

    poseedor_nombre: Optional[str] = None
    poseedor_cif: Optional[str] = None

    # Para R5 desde R12 (Anejo II.1 suele traer “instalación que realiza la entrega”)
    instalacion_entrega_nombre: Optional[str] = None
    instalacion_entrega_cif: Optional[str] = None
    instalacion_entrega_operacion: Optional[str] = None

    transportistas: Optional[List[Transportista]] = Field(default=None)

    residuos: Optional[List[ResiduosLinea]] = Field(default=None)

    observaciones: Optional[str] = None
    confianza_pct: Optional[float] = None
