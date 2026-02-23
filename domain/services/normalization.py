# domain/services/normalization.py
from __future__ import annotations

import re
from typing import Optional


def normalize_text(value: Optional[str]) -> str:
    if not value:
        return ""
    v = value.strip().upper()
    v = re.sub(r"\s+", " ", v)
    return v


def normalize_key(value: Optional[str]) -> str:
    """
    Llave "estable": solo A-Z0-9, sin espacios/puntuación.
    """
    if not value:
        return ""
    v = normalize_text(value)
    v = re.sub(r"[^A-Z0-9]+", "", v)
    return v


def normalize_ler(value: Optional[str]) -> str:
    if not value:
        return ""
    v = value.strip().upper()
    v = v.replace(".", "").replace("-", "").replace(" ", "")
    return v


def normalize_unit(value: Optional[str]) -> str:
    if not value:
        return ""
    u = value.strip().lower().replace("³", "3")
    mapping = {"tn": "t", "ton": "t", "toneladas": "t", "m3": "m3", "m^3": "m3", "m³": "m3"}
    return mapping.get(u, u)
