"""Construcción de la fila de 26 columnas a partir de un documento extraído.

Aplica ``config/columnas.yaml``: campos leídos, constantes, maestros importados del
archivo cronológico, equivalencias, reglas y columnas pendientes o manuales. Cada celda
conserva su procedencia (documento, base de datos, regla) para que la pantalla de
revisión distinga lo leído del documento de lo completado.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path

import yaml

from . import schema
from . import validators as v
from .formats import CONFIG_DIR
from .masters import nif_key
from .models import ExtractedDocument, FieldValue, Source, Status

VALID_TYPES = {"texto", "numero", "fecha"}


@dataclass
class MappingConfig:
    unit: str
    columns: dict[str, dict]
    uppercase: bool = True
    types: dict[str, str] = field(default_factory=dict)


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
    types = {}
    for letter, spec in cols.items():
        t = spec.get("tipo", "texto")
        if t not in VALID_TYPES:
            raise ValueError(f"Columna {letter}: tipo no válido {t!r}")
        types[letter] = t
    return MappingConfig(unit, cols, bool(data.get("mayusculas", True)), types)


def _from_doc(doc: ExtractedDocument, key: str | None) -> FieldValue:
    if not key:
        return FieldValue.missing("Sin campo asociado")
    return doc.fields.get(key, FieldValue.missing(f"El documento no aporta '{key}'"))


def _lookup_key(table: str, value) -> str:
    if value is None:
        return ""
    if table == "ler_descripciones":
        return re.sub(r"\D", "", str(value))
    return nif_key(str(value))


def build_row(doc: ExtractedDocument, cfg: MappingConfig, next_numero: int | None = None,
              masters: dict | None = None) -> dict[str, FieldValue]:
    masters = masters or {}
    row: dict[str, FieldValue] = {}
    for col in schema.COLUMNS:
        spec = cfg.columns[col.letter]
        if spec.get("correlativo"):
            fv = (FieldValue(str(next_numero), confidence=1.0, source=Source.RULE, status=Status.OK,
                             notes=["Correlativo asignado al registrar"])
                  if next_numero is not None else FieldValue.missing("Se asigna al registrar el lote"))
        elif "constante" in spec:
            val = spec["constante"]
            fv = (FieldValue(val, confidence=1.0, source=Source.RULE, status=Status.OK,
                             notes=["Valor fijo configurado por la empresa"])
                  if val not in (None, "") else FieldValue.missing(spec.get("nota") or "Constante sin configurar"))
            chk = spec.get("verificar_con")
            if chk and doc.fields.get(chk) and doc.fields[chk].value is not None:
                if nif_key(str(doc.fields[chk].value)) != nif_key(str(val)):
                    fv.flag(Status.CONTRADICTORIO, f"El documento indica {doc.fields[chk].value} en '{chk}'")
        elif spec.get("pendiente"):
            fv = FieldValue.missing(spec.get("nota") or "Columna aún sin definir con la empresa")
        elif spec.get("vacia"):
            fv = FieldValue(None, status=Status.OK, notes=["Columna que no se rellena"])
        elif spec.get("manual"):
            fv = FieldValue(None, status=Status.OK, notes=["Opcional, a mano"])
        elif spec.get("regla"):
            fv = _from_doc(doc, spec["regla"])
        elif "planta" in spec:
            fv = _from_plant(doc, spec)
        elif "maestro" in spec or "equivalencia" in spec:
            fv = _from_master(doc, spec, masters)
        else:
            fv = _from_doc(doc, spec.get("campo"))

        fv = replace(fv, notes=list(fv.notes))  # copia: no se altera el documento extraído
        _transform(fv, spec, cfg)
        if spec.get("confirmado") is False and fv.value is not None:
            fv.flag(Status.DUDOSO, spec.get("nota") or "Columna con regla aún no confirmada")
        row[col.letter] = fv
    return row


def _from_plant(doc: ExtractedDocument, spec: dict) -> FieldValue:
    from .plants import match_plant

    m = match_plant(doc)
    if m.plant is None:
        return FieldValue.missing("Planta de destino no reconocida (no está en config/plantas.yaml)")
    if not m.plant.active:
        return FieldValue(None, status=Status.CONTRADICTORIO,
                          notes=[f"La planta «{m.plant.id}» aún no está habilitada (config/plantas.yaml)"])
    val = m.plant.columns.get(spec["planta"])
    if val in (None, ""):
        return FieldValue.missing(f"Falta la columna {spec['planta']} de la planta «{m.plant.id}»")
    strong = sum(e.startswith(("CIF", "NIMA")) for e in m.evidence)
    fv = FieldValue(val, raw_text="; ".join(m.evidence), confidence=1.0 if strong else 0.8,
                    source=Source.DATABASE, status=Status.OK,
                    notes=[f"Planta «{m.plant.id}» reconocida por: {', '.join(m.evidence)}"])
    if m.conflicts:
        fv.flag(Status.CONTRADICTORIO, "Datos del DI que apuntan a plantas distintas: " + " | ".join(m.conflicts))
    elif not strong and len(m.evidence) < 2:
        fv.flag(Status.DUDOSO, "Planta reconocida con una sola prueba débil: comprobar")
    return fv


def _from_master(doc: ExtractedDocument, spec: dict, masters: dict) -> FieldValue:
    m = spec.get("maestro") or spec["equivalencia"]
    table = masters.get(m["tabla"], {}) or {}
    key_fv = _from_doc(doc, m["clave"])
    entry = table.get(_lookup_key(m["tabla"], key_fv.value)) if key_fv.value is not None else None
    if entry and "maestro" in spec:
        val = entry.get(m["columna"])
        if val not in (None, ""):
            return FieldValue(val, raw_text=key_fv.raw_text, confidence=key_fv.confidence, source=Source.DATABASE,
                              page=key_fv.page, status=Status.OK if key_fv.status == Status.OK else Status.DUDOSO,
                              notes=[f"Del maestro de instalaciones ({m['clave']} = {key_fv.value})"])
    elif entry:  # equivalencia: {descripción: veces registrada}
        best = max(entry.items(), key=lambda kv: kv[1])[0]
        notes = [f"Descripción que usa el archivo cronológico para {key_fv.value}"]
        if len(entry) > 1:
            notes.append(f"Hay {len(entry)} descripciones distintas registradas para este código")
        return FieldValue(best, raw_text=key_fv.raw_text, confidence=key_fv.confidence, source=Source.DATABASE,
                          page=key_fv.page, status=Status.OK if len(entry) == 1 else Status.DUDOSO, notes=notes)
    if spec.get("respaldo"):
        src = _from_doc(doc, spec["respaldo"])
        fv = replace(src, notes=list(src.notes))
        if fv.value is not None:
            fv.flag(Status.DUDOSO, "No está en el maestro: se toma lo que pone el documento, revisar")
        return fv
    return FieldValue.missing("No está en el maestro importado del archivo cronológico")


def _transform(fv: FieldValue, spec: dict, cfg: MappingConfig) -> None:
    val = fv.value
    if val is None:
        return
    if isinstance(val, v.Weight):
        val = v.kg_to_unit(val.kg, cfg.unit)
    if spec.get("formato") == "ler_compacto":
        val = re.sub(r"\s", "", str(val))
    if spec.get("prefijo") and not str(val).upper().startswith(spec["prefijo"].upper()):
        val = f"{spec['prefijo']}{val}"
    # Los textos leídos del documento se pasan a MAYÚSCULAS como en los registros
    # existentes; los del maestro y las constantes se escriben tal cual.
    if isinstance(val, str) and cfg.uppercase and fv.source not in (Source.DATABASE, Source.RULE):
        val = val.upper()
    fv.value = val


# Columnas que deben tener valor para registrar (A se numera al escribir; U, O y Z
# pueden ir vacías como en los registros existentes).
REQUIRED = tuple("BCDEFGHIJKLMNPQRSTVWXY")  # A se asigna al registrar


def blocking_issues(row: dict[str, FieldValue], required: tuple[str, ...] = REQUIRED) -> list[str]:
    """Motivos que impiden registrar la fila sin revisión humana."""
    issues = []
    for letter, fv in row.items():
        if fv.status == Status.CONTRADICTORIO:
            issues.append(f"{letter}: contradictorio – {'; '.join(fv.notes[-1:])}")
        elif fv.value in (None, "") and fv.status == Status.DUDOSO:
            issues.append(f"{letter}: confirmar – {fv.notes[0] if fv.notes else 'dato en duda'}")
        elif letter in required and fv.value in (None, ""):
            issues.append(f"{letter}: falta el dato – {'; '.join(fv.notes[-1:])}")
        elif fv.status == Status.DUDOSO:
            issues.append(f"{letter}: dudoso – {'; '.join(fv.notes[-1:])}")
    return issues


def row_to_cells(row: dict[str, FieldValue], cfg: MappingConfig):
    from .spreadsheet.ods_writer import CellValue

    return {letter: CellValue(fv.value, cfg.types.get(letter, "texto"))
            for letter, fv in row.items() if fv.value not in (None, "")}
