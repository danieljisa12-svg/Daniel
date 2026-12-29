"""Reglas acordadas con la empresa el 2026-12-28 (docs/preguntas-pendientes.md)."""
from decimal import Decimal

import pytest

from hj_archivo.catalogs import load_catalogs
from hj_archivo.extraction import Line, apply_rules, extract_fields
from hj_archivo.formats import load_formats
from hj_archivo.mapping import build_row, load_mapping
from hj_archivo.models import FieldValue, Source, Status


@pytest.fixture(scope="module")
def fmts():
    return {f.id: f for f in load_formats(include_inactive=True)}


def _doc(text, fmt):
    return extract_fields([Line(t) for t in text.splitlines() if t.strip()], fmt, load_catalogs())


def test_aceptacion_si_con_sello_del_vertedero(fmts, hj_text):
    fmt = fmts["hj_carta_porte"]
    doc = _doc(hj_text, fmt)
    assert doc.fields["aceptacion"].value is None          # sin sello → pendiente
    doc.fields["sello_texto"] = FieldValue("PLANTA X – RECIBIDO", "PLANTA X – RECIBIDO", 0.9, Source.STAMP, status=Status.OK)
    apply_rules(doc, fmt)
    acc = doc.fields["aceptacion"]
    assert acc.value == "SI" and acc.source == Source.RULE and acc.status == Status.OK


MASTERS = {
    "ler_descripciones": {"170107": {"MEZCLA DE HORMIGÓN": 3}},
}


def test_fila_formato1(fmts, hj_text):
    doc = _doc(hj_text, fmts["hj_carta_porte"])
    row = build_row(doc, load_mapping(), masters=MASTERS)
    assert row["A"].value is None and "registrar" in row["A"].notes[-1]   # se numera al escribir
    assert row["C"].value.isoformat() == "2026-11-14"
    assert row["D"].value == "DI280001234520260000123"            # prefijo «DI» como en el archivo
    assert row["E"].value == "170107"                             # sin espacios, como en el archivo
    assert row["F"].value == doc.fields["descripcion_residuo"].value.upper()   # tal como viene en el DI
    assert row["T"].value == "G04/G05"
    assert [row[c].value for c in "GHIJK"] == ["CUBAS HERMANOS JIMENEZ", "C/SERRANO FERNANDEZ Nº10",
                                               "B92579093", "2990000460", "A02"]
    assert row["I"].status == Status.CONTRADICTORIO               # el DI de ejemplo trae otro CIF de operador
    assert row["L"].value == "CONSTRUCCIONES PÉREZ S.A."          # ORIGEN en mayúsculas
    assert row["M"].value == "C/ MAYOR 12, MÓSTOLES"
    assert row["O"].value is None and row["P"].value == "P03/P04"
    assert row["V"].value == Decimal(11440)                       # kg
    assert row["B"].value is None and row["B"].status == Status.PENDIENTE


def test_planta_habilitada_y_no_habilitada(fmts, hj_text):
    doc = _doc(hj_text, fmts["hj_carta_porte"])
    doc.fields["destino_nif"] = FieldValue("B92198522", "CIF: B92198522", 0.9, Source.OCR, status=Status.OK)
    row = build_row(doc, load_mapping(), masters=MASTERS)
    assert [row[c].value for c in "QRST"] == ["ARECOSUR", "B-92198522", "2990000273", "G04/G05"]
    assert all(row[c].source == Source.DATABASE and row[c].status == Status.OK for c in "QRS")
    # Planta conocida pero aún no habilitada: se bloquea con aviso claro.
    doc.fields["destino_nif"] = FieldValue("A93746584", "CIF: A93746584", 0.9, Source.OCR, status=Status.OK)
    row = build_row(doc, load_mapping(), masters=MASTERS)
    assert row["Q"].value is None and row["Q"].status == Status.CONTRADICTORIO
    assert "no está habilitada" in row["Q"].notes[-1]


def test_planta_sin_cif_reconocida_por_nima_y_nombre(fmts, hj_text):
    doc = _doc(hj_text, fmts["hj_carta_porte"])
    doc.fields.pop("destino_nif", None)
    doc.fields["destino_nima"] = FieldValue("2990000273", "NIMA: 2990000273", 0.7, Source.OCR, status=Status.DUDOSO)
    doc.fields["destino_nombre"] = FieldValue("Áridos Ecológicos del Sur, S.L.", "x", 0.9, Source.OCR, status=Status.OK)
    row = build_row(doc, load_mapping(), masters=MASTERS)
    assert row["Q"].value == "ARECOSUR" and row["Q"].status == Status.OK


def test_planta_datos_contradictorios(fmts, hj_text):
    doc = _doc(hj_text, fmts["hj_carta_porte"])
    doc.fields["destino_nif"] = FieldValue("A93746584", "x", 0.9, Source.OCR, status=Status.OK)
    doc.fields["destino_nima"] = FieldValue("2990000273", "x", 0.9, Source.OCR, status=Status.OK)
    doc.fields["destino_nombre"] = FieldValue("Áridos Ecológicos del Sur", "x", 0.9, Source.OCR, status=Status.OK)
    row = build_row(doc, load_mapping(), masters=MASTERS)
    assert row["Q"].status == Status.CONTRADICTORIO


def test_planta_no_reconocida(fmts, hj_text):
    doc = _doc(hj_text, fmts["hj_carta_porte"])
    for k in [k for k in doc.fields if k.startswith("destino") or k == "sello_texto"]:
        doc.fields.pop(k)
    row = build_row(doc, load_mapping(), masters=MASTERS)
    assert row["Q"].value is None and row["Q"].status == Status.PENDIENTE


def test_mapeo_no_altera_documento(fmts, recy_text):
    doc = _doc(recy_text, fmts["recytrack_di"])
    before = list(doc.fields["destino_nombre"].notes)
    build_row(doc, load_mapping())
    assert doc.fields["destino_nombre"].notes == before
