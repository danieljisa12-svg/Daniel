"""Pruebas con documentos REALES de la empresa.

Los documentos y sus valores verificados (``<nombre>.esperado.json``) se guardan en
``referencias/``, carpeta excluida de Git para no publicar datos de clientes. Si no
están presentes (p. ej. en otro equipo), estas pruebas se omiten.
"""
import json
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path

import pytest

from hj_archivo.mapping import build_row, load_mapping
from hj_archivo.masters import load_masters
from hj_archivo.pipeline import process_file
from hj_archivo.text import norm

REF = Path(__file__).resolve().parents[1] / "referencias"
CASES = sorted(REF.glob("*.esperado.json"))


def _as_str(v):
    if v is None:
        return None
    if hasattr(v, "kg"):
        v = v.kg
    if isinstance(v, Decimal):
        return format(v.normalize(), "f")  # nunca notación científica
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return str(v)


def _check(doc, exp, masters) -> list[str]:
    errors = []
    if doc.format_id != exp["formato"]:
        return [f"formato {doc.format_id!r} (esperado {exp['formato']!r})"]
    for k, want in exp.get("exactos", {}).items():
        got = _as_str(doc.fields[k].value) if k in doc.fields else None
        if got != want:
            errors.append(f"{k}: esperado {want!r}, leído {got!r}")
    for k, want in exp.get("aproximados", {}).items():
        got = _as_str(doc.fields[k].value) if k in doc.fields else ""
        r = SequenceMatcher(None, norm(got or ""), norm(want)).ratio()
        if r < 0.9:
            errors.append(f"{k}: parecido {r:.0%} ({got!r})")
    for k, want in exp.get("estados", {}).items():
        got = doc.fields[k].status.value if k in doc.fields else None
        if got != want:
            errors.append(f"estado de {k}: esperado {want!r}, obtenido {got!r}")
    for k, truth in exp.get("debe_marcarse", {}).items():
        fv = doc.fields.get(k)
        got = _as_str(fv.value) if fv else None
        if got != truth and fv is not None and fv.status.value == "ok":
            errors.append(f"{k}: leído {got!r} (real {truth!r}) SIN marcar para revisión")
    row = build_row(doc, load_mapping(), masters=masters)
    for col, truth in exp.get("columnas_marcar", {}).items():
        fv = row[col]
        if _as_str(fv.value) != truth and fv.status.value == "ok":
            errors.append(f"columna {col}: {fv.value!r} (real {truth!r}) SIN marcar para revisión")
    for col, want in exp.get("columnas", {}).items():
        if not masters and col == "F":
            continue  # la descripción F sale del maestro importado (tools/importar_maestros.py)
        got = _as_str(row[col].value)
        if got != want:
            errors.append(f"columna {col}: esperado {want!r}, obtenido {got!r}")
    return errors


@pytest.mark.skipif(not CASES, reason="No hay documentos reales en referencias/")
@pytest.mark.parametrize("case", CASES, ids=[c.name.split(".")[0] for c in CASES])
def test_documento_real(case):
    exp = json.loads(case.read_text(encoding="utf-8"))
    stem = case.name.split(".esperado")[0]
    src = next(p for p in REF.iterdir() if p.stem == stem and p.suffix.lower() in (".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff"))
    expected_docs = exp.get("documentos") or [exp]
    docs = process_file(src)
    assert len(docs) == len(expected_docs), f"{len(docs)} documentos detectados, esperados {len(expected_docs)}"
    masters = load_masters()
    errors = []
    for i, (doc, e) in enumerate(zip(docs, expected_docs), 1):
        errors += [f"[documento {i}] {x}" for x in _check(doc, e, masters)]
    assert not errors, "\n".join(errors)
