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
    return {f.id: f for f in load_formats()}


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


def test_fila_formato1(fmts, hj_text):
    row = build_row(_doc(hj_text, fmts["hj_carta_porte"]), load_mapping(), next_numero=125)
    assert row["A"].value == "125"
    assert row["C"].value.isoformat() == "2026-11-14"
    assert row["D"].value == "280001234520260000123"
    assert row["E"].value == "17 01 07"
    assert row["F"].value == "170107 MIXTO HORMIGON LER 170107"   # tal como en el DI
    assert row["G"].value == "Construcciones Pérez S.A."
    assert row["H"].value == "C/ Mayor 12, Móstoles"
    assert row["K"].value == "A02"
    assert row["P"].value == "P03/P04"
    assert all(row[c].status == Status.PENDIENTE for c in "LMNO")   # sin definir aún
    assert row["J"].value is None                                     # «NIMA: -» en el DI
    assert row["V"].value == Decimal(11440)                        # kg
    assert row["W"].value.isoformat() == "2026-11-14"
    assert row["B"].value is None and row["B"].status == Status.PENDIENTE


def test_fila_formato2(fmts, recy_text):
    row = build_row(_doc(recy_text, fmts["recytrack_di"]), load_mapping())
    assert row["A"].status == Status.PENDIENTE   # se asigna al registrar
    assert row["V"].value == Decimal(4340)
    assert row["G"].value == "Promociones Norte S.L." and row["J"].value == "2800099999"
    assert row["Q"].value == "Planta de Reciclaje Ejemplo S.L."   # Q–T: planta de reciclaje
    assert row["S"].value == "2800011111"
    assert row["X"].status == Status.PENDIENTE   # sin «Fecha de entrega» en el ejemplo
    assert row["U"].status == Status.PENDIENTE   # tratamiento vacío en el DI


def test_mapeo_no_altera_documento(fmts, recy_text):
    doc = _doc(recy_text, fmts["recytrack_di"])
    before = list(doc.fields["destino_nombre"].notes)
    build_row(doc, load_mapping())
    assert doc.fields["destino_nombre"].notes == before
