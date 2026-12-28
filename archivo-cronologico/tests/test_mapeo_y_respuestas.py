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
    "destinos": {"B12345674": {"Q": "PLANTA EJEMPLO", "R": "B-12345674", "S": "2800011111", "T": "G04/G05"}},
    "ler_descripciones": {"170107": {"MEZCLA DE HORMIGÓN": 3}},
}


def test_fila_formato1(fmts, hj_text):
    doc = _doc(hj_text, fmts["hj_carta_porte"])
    row = build_row(doc, load_mapping(), masters=MASTERS)
    assert row["A"].status == Status.PENDIENTE                    # NUMERO sin definir
    assert row["C"].value.isoformat() == "2026-11-14"
    assert row["D"].value == "DI280001234520260000123"            # prefijo «DI» como en el archivo
    assert row["E"].value == "170107"                             # sin espacios, como en el archivo
    assert row["F"].value == "MEZCLA DE HORMIGÓN" and row["F"].source == Source.DATABASE
    assert [row[c].value for c in "GHIJK"] == ["CUBAS HERMANOS JIMENEZ", "C/SERRANO FERNANDEZ Nº10",
                                               "B92579093", "2990000460", "A02"]
    assert row["I"].status == Status.CONTRADICTORIO               # el DI de ejemplo trae otro CIF de operador
    assert row["L"].value == "CONSTRUCCIONES PÉREZ S.A."          # ORIGEN en mayúsculas
    assert row["M"].value == "C/ MAYOR 12, MÓSTOLES"
    assert row["O"].value is None and row["P"].value == "P03/P04"
    assert row["V"].value == Decimal(11440)                       # kg
    assert row["B"].value is None and row["B"].status == Status.PENDIENTE


def test_destino_desde_maestro_y_respaldo(fmts, hj_text):
    doc = _doc(hj_text, fmts["hj_carta_porte"])
    doc.fields["destino_nif"] = FieldValue("B12345674", "CIF: B12345674", 0.9, Source.OCR, status=Status.OK)
    doc.fields["destino_nombre"] = FieldValue("Planta Ejemplo, S.L.", "x", 0.9, Source.OCR, status=Status.OK)
    row = build_row(doc, load_mapping(), masters=MASTERS)
    assert [row[c].value for c in "QRST"] == ["PLANTA EJEMPLO", "B-12345674", "2800011111", "G04/G05"]
    assert all(row[c].source == Source.DATABASE for c in "QRST")
    row = build_row(doc, load_mapping(), masters={})               # sin maestro: dato del DI, dudoso
    assert row["Q"].value == "PLANTA EJEMPLO, S.L." and row["Q"].status == Status.DUDOSO
    assert row["T"].value is None


def test_mapeo_no_altera_documento(fmts, recy_text):
    doc = _doc(recy_text, fmts["recytrack_di"])
    before = list(doc.fields["destino_nombre"].notes)
    build_row(doc, load_mapping())
    assert doc.fields["destino_nombre"].notes == before
