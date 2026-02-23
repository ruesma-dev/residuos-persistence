# domain/services/document_key.py
from __future__ import annotations

import hashlib
import json
from typing import Set

from domain.models.residuos_models import ResiduosDocumento
from domain.services.normalization import normalize_key, normalize_ler


def compute_document_key_sha256(doc: ResiduosDocumento) -> str:
    """
    Clave de documento (negocio) SIN cantidades:
    - Preferente: certificado_numero
    - Fallback: planta_tipo + proveedor + poseedor/productor/obra + periodo + set(LER)
    """
    planta = doc.planta_tipo or ""
    proveedor = doc.proveedor_cif or doc.proveedor or ""
    poseedor = doc.poseedor_cif or doc.poseedor_nombre or ""
    productor = doc.productor_cif or doc.productor_nombre or ""
    obra = doc.obra or ""

    lers: Set[str] = set()
    for it in (doc.residuos or []):
        ler = normalize_ler(it.ler)
        if ler:
            lers.add(ler)

    if doc.certificado_numero:
        payload = {
            "v": 1,
            "mode": "cert",
            "planta": planta,
            "proveedor": normalize_key(proveedor),
            "certificado": normalize_key(doc.certificado_numero),
        }
    else:
        payload = {
            "v": 1,
            "mode": "fallback",
            "planta": planta,
            "proveedor": normalize_key(proveedor),
            "poseedor": normalize_key(poseedor),
            "productor": normalize_key(productor),
            "obra": normalize_key(obra),
            "periodo_inicio": (doc.periodo_inicio or "").strip(),
            "periodo_fin": (doc.periodo_fin or "").strip(),
            "lers": sorted(lers),
        }

    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
