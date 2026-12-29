from hj_archivo.formats import FieldDef
from hj_archivo.models import Status
from hj_archivo.template import fix_code
from hj_archivo.template_extract import _field_value


def test_codigo_operacion_s_por_5():
    assert fix_code("RS") == ("R5", True)
    assert fix_code("D1O") == ("D10", True)
    assert fix_code("R5") == ("R5", False)
    assert fix_code("RESIDUO")[1] is False      # fuera del patrón no se toca


def test_fecha_con_cifras_separadas():
    fd = FieldDef("fecha_entrega", "fecha", ["Fecha entrega"], None)
    fv = _field_value(fd, "Fecha entrega: 1 6-1 0-2026", 0.95, 1, None)
    assert fv.value.isoformat() == "2026-10-16" and fv.status == Status.OK
    assert any("unidas" in n for n in fv.notes)


def test_peso_con_correccion_a_mano():
    fd = FieldDef("kilos_reales", "peso", [], None, unit="kg")
    fv = _field_value(fd, "1,00 -400", 0.9, 1, None)
    assert fv.status == Status.CONTRADICTORIO
    assert any("corrección a mano" in n for n in fv.notes)
    ok = _field_value(fd, "4.600,00", 0.96, 1, None)
    assert ok.status == Status.OK and ok.value.kg == 4600


def test_menos_de_una_tonelada_queda_en_duda():
    from hj_archivo.extraction import apply_rules
    from hj_archivo.formats import load_formats
    from hj_archivo.models import ExtractedDocument

    fmt = next(f for f in load_formats() if f.id == "hj_carta_porte")
    fd = fmt.fields["kilos_reales"]
    for raw in ("1,00 -400", "1,00"):
        doc = ExtractedDocument(format_id=fmt.id, format_score=1.0, pages=[1])
        doc.fields["kilos_reales"] = _field_value(fd, raw, 0.9, 1, None)
        apply_rules(doc, fmt)
        for k in ("kilos_reales", "cantidad_recibida"):
            fv = doc.fields[k]
            assert fv.value is None and fv.status == Status.DUDOSO, (raw, k)
            assert "menos de 1 tonelada" in fv.notes[0]
