"""Construcción de la fila de 26 columnas a partir de un documento extraído.

Aplica ``config/columnas.yaml``: campos leídos por formato, constantes configuradas,
reglas, correlativo y columnas vacías o manuales. Cada celda conserva su procedencia
para que la pantalla de revisión distinga lo leído del documento de lo completado.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from . import schema
from . import validators as v
from .formats import CONFIG_DIR
from .models import ExtractedDocument, FieldValue, Source, Status


@dataclass
class MappingConfig:
    unit: str
    columns: dict[str, dict]


def load_mapping(path: Path | None = None) -> MappingConfig:
    with open(path or CONFIG_DIR / "columnas.yaml", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    cols = data.get("columnas", {})
    missing = [c.letter for c in schema.COLUMNS if c.letter not in cols]
    if missing:
        raise ValueError(f"Faltan columnas en el mapeo: {', '.join(missing)}")
    unit = data.get("unidad_cantidad")
    if unit not in ("kg", "t"):
        raise ValueError("unidad_cantidad debe ser 'kg' o 't'")
    return MappingConfig(unit, cols)


def build_row(doc: ExtractedDocument, cfg: MappingConfig, next_numero: int | None = None) -> dict[str, FieldValue]:
    row: dict[str, FieldValue] = {}
    for col in schema.COLUMNS:
        spec = cfg.columns[col.letter]
        fv: FieldValue
        if spec.get("correlativo"):
            fv = (FieldValue(str(next_numero), confidence=1.0, source=Source.RULE, status=Status.OK,
                             notes=["Correlativo asignado al registrar"])
                  if next_numero is not None else FieldValue.missing("Se asigna al registrar el lote"))
        elif "constante" in spec:
            val = spec["constante"]
            fv = (FieldValue(val, confidence=1.0, source=Source.RULE, status=Status.OK,
                             notes=["Valor fijo configurado por la empresa"])
                  if val not in (None, "") else FieldValue.missing(spec.get("nota") or "Constante sin configurar"))
        elif spec.get("pendiente"):
            fv = FieldValue.missing(spec.get("nota") or "Columna aún sin definir con la empresa")
        elif spec.get("vacia"):
            fv = FieldValue(None, status=Status.OK, notes=["Columna que no se rellena"])
        elif spec.get("manual"):
            fv = FieldValue(None, status=Status.OK, notes=["Opcional, a mano"])
        elif spec.get("regla"):
            fv = doc.fields.get(spec["regla"], FieldValue.missing("Regla sin resultado"))
        else:
            key = spec.get(doc.format_id or "")
            fv = doc.fields.get(key, FieldValue.missing()) if key else FieldValue.missing(
                "Este formato no aporta esta columna")
        fv = replace(fv, notes=list(fv.notes))  # copia: no se altera el documento extraído
        if isinstance(fv.value, v.Weight):
            fv.value = v.kg_to_unit(fv.value.kg, cfg.unit)
        if not spec.get("confirmado", True) and fv.value is not None:
            fv.flag(Status.DUDOSO, "Columna con mapeo aún no confirmado")
        row[col.letter] = fv
    return row
