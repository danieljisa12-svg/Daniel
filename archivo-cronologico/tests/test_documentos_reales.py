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


@pytest.mark.skipif(not CASES, reason="No hay documentos reales en referencias/")
@pytest.mark.parametrize("case", CASES, ids=[c.name.split(".")[0] for c in CASES])
def test_documento_real(case):
    exp = json.loads(case.read_text(encoding="utf-8"))
    src = next(p for p in REF.iterdir() if p.name.startswith(case.name.split(".esperado")[0]) and p.suffix.lower() in (".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff"))
    docs = process_file(src)
    assert len(docs) == 1
    doc = docs[0]
    assert doc.format_id == exp["formato"]
    errors = []
    for k, want in exp.get("exactos", {}).items():
        got = _as_str(doc.fields[k].value)
        if got != want:
            errors.append(f"{k}: esperado {want!r}, leído {got!r}")
    for k, want in exp.get("aproximados", {}).items():
        got = _as_str(doc.fields[k].value) or ""
        r = SequenceMatcher(None, norm(got), norm(want)).ratio()
        if r < 0.9:
            errors.append(f"{k}: parecido {r:.0%} ({got!r})")
    masters = load_masters()
    row = build_row(doc, load_mapping(), masters=masters)
    for col, want in exp.get("columnas", {}).items():
        if not masters and col in "QRST":
            continue  # sin maestro importado (tools/importar_maestros.py) no se comprueban
        got = _as_str(row[col].value)
        if got != want:
            errors.append(f"columna {col}: esperado {want!r}, obtenido {got!r}")
    assert not errors, "\n".join(errors)
