"""Datos guardados: lo que el usuario confirma una vez se rellena solo la próxima vez."""
import pytest

from hj_archivo.memory import Rule, apply_memory, match, suggestions
from hj_archivo.models import FieldValue, Source, Status
from hj_archivo.service import ServiceError  # noqa: F401
from test_servicio import _ok, _scan, fake_doc, svc  # noqa: F401

CIF = "B12345674"        # CIF ficticio con dígito de control válido


def _row(**cols):
    return {k: v if isinstance(v, FieldValue) else _ok(v) for k, v in cols.items()}


def test_coincidencia_por_palabras_y_lecturas_con_errores():
    r = Rule(1, "L", "CARTUJA", "N", CIF)
    assert match(r, "CONSTRUCCIONES CARTUJA S.L.") == 1.0
    assert match(r, "Cartuja Inmobiliaria") == 1.0
    assert 0.8 <= match(r, "CARTUJ4 INMOBILIARIA") < 1.0       # error de lectura: parecido
    assert match(r, "CARTUJANO") == 0.0                        # palabra distinta
    assert match(Rule(2, "L", "ABC", "N", CIF), "ABD OBRAS") == 0.0  # claves cortas: exactas


def test_rellena_lo_que_falta_y_no_pisa_lo_leido():
    rules = [Rule(1, "L", "CARTUJA", "N", CIF), Rule(2, "M", "CALLE FICTICIA 1", "O", "2900000001")]
    row = _row(L="CARTUJA S.L.", M="CALLE FICTICIA 1, MALAGA",
               N=FieldValue(None, "B1234S674", 0.3, Source.OCR, status=Status.PENDIENTE), O=FieldValue.missing())
    assert sorted(apply_memory(row, rules)) == [1, 2]
    assert row["N"].value == CIF and row["N"].status == Status.OK and row["N"].source == Source.DATABASE
    assert row["O"].value == "2900000001" and "Dato guardado" in row["O"].notes[0]
    # El escaneo dice otro CIF válido: no se sobrescribe, se marca para decidir
    row = _row(L="CARTUJA S.L.", N="A58818501")
    apply_memory(row, rules)
    assert row["N"].value == "A58818501" and row["N"].status == Status.DUDOSO
    # Lo corregido a mano manda
    row = _row(L="CARTUJA S.L.", N=FieldValue("A58818501", None, 1, Source.USER, status=Status.OK))
    assert apply_memory(row, rules) == [] and row["N"].status == Status.OK


def test_dos_datos_guardados_distintos_que_encajan():
    rules = [Rule(1, "L", "CARTUJA", "N", CIF), Rule(2, "L", "OBRAS", "N", "A58818501")]
    row = _row(L="CARTUJA OBRAS", N=FieldValue.missing())
    apply_memory(row, rules)
    assert row["N"].value is None and row["N"].status != Status.OK and "varios" in row["N"].notes[-1]
    rules.append(Rule(3, "L", "CARTUJA OBRAS", "N", CIF))            # la clave más larga gana
    row = _row(L="CARTUJA OBRAS", N=FieldValue.missing())
    assert apply_memory(row, rules) == [3]


def test_corregir_recordar_y_se_aplica_a_los_demas(svc):  # noqa: F811
    def doc(di, nif):
        d = fake_doc(di)
        d.fields["cliente_nombre"] = _ok("CARTUJA INMOBILIARIA S.A.")
        d.fields["cliente_nif"] = FieldValue(None, nif, 0.3, Source.OCR, status=Status.PENDIENTE,
                                             notes=["CIF ilegible"])
        return d
    [a] = svc.process(_scan(svc, "A.pdf", [doc("299000046020269990031", "B1234S674")]))
    [b] = svc.process(_scan(svc, "B.pdf", [doc("299000046020269990032", "8123")]))
    svc.edit(a, "N", CIF)
    prop = svc.memory_proposal(svc.store.document(a), "N")
    assert prop == {"disparador": "L", "clave": "CARTUJA INMOBILIARIA S.A.", "columna": "N", "valor": CIF}
    assert svc.store.document(b).fila["N"].value is None               # nada sin confirmar
    svc.remember("L", "CARTUJA", "N", CIF, origen="corrección")
    nb = svc.store.document(b).fila["N"]
    assert nb.value == CIF and nb.status == Status.OK                  # el otro DI ya se rellena
    assert svc.memory_proposal(svc.store.document(a), "N") is None     # ya guardado: no vuelve a preguntar
    [c] = svc.process(_scan(svc, "C.pdf", [doc("299000046020269990033", "")]))
    assert svc.store.document(c).fila["N"].value == CIF                # y los nuevos también
    assert svc.store.rules()[0].usos >= 2


def test_validacion_y_borrado(svc):  # noqa: F811
    with pytest.raises(ValueError, match="CIF"):
        svc.remember("L", "CARTUJA", "N", "B12345675")
    with pytest.raises(ValueError, match="10 cifras"):
        svc.remember("M", "CALLE FICTICIA", "O", "12345")
    with pytest.raises(ValueError, match="corto"):
        svc.remember("L", "AB", "N", CIF)
    rid = svc.remember("M", "Calle Ficticia 1", "O", "29 0000 0001")
    assert svc.store.rules()[0].valor == "2900000001"
    svc.remember("M", "CALLE FICTICIA 1", "O", "2900000002")            # misma clave: se actualiza
    assert len(svc.store.rules()) == 1 and svc.store.rules()[0].valor == "2900000002"
    svc.forget(rid)
    assert svc.store.rules() == []


def test_propuestas_desde_el_archivo_cronologico():
    rows = [{"L": "CARTUJA S.L.", "N": CIF, "M": "C/ UNO", "O": "2900000001"},
            {"L": "Cartuja S.L.", "N": "B-12345674", "M": "C/ UNO", "O": "2900000001"},
            {"L": "OTRA S.A.", "N": "A58818501", "M": "C/ DOS", "O": "2900000002"},
            {"L": "OTRA S.A.", "N": CIF, "M": "C/ DOS", "O": "2900000003"}]
    props = suggestions(rows, [])
    assert {(p["disparador"], p["columna"], p["valor"]) for p in props} == {("L", "N", CIF), ("M", "O", "2900000001")}
    assert suggestions(rows, [Rule(1, "L", "CARTUJA S L", "N", CIF)]) == [p for p in props if p["columna"] == "O"]
