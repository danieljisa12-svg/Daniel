"""Flujo completo sin pantalla: escaneo → revisión → confirmación → registro → deshacer."""
from datetime import date
from decimal import Decimal

import openpyxl
import pytest

from hj_archivo import schema, service as svc_mod
from hj_archivo.models import ExtractedDocument, FieldValue, Source, Status
from hj_archivo.reader import sha256_file
from hj_archivo.service import Service, ServiceError
from hj_archivo.settings import Settings
from hj_archivo.validators import Weight

from test_xlsx_writer import build_xlsx


def _ok(v):
    return FieldValue(v, str(v), 0.95, Source.OCR, 1, status=Status.OK)


def fake_doc(di="299000046020269990001", kg="10240"):
    f = {
        "di": _ok(di), "fecha_traslado": _ok(date(2026, 10, 19)), "fecha_entrega": _ok(date(2026, 10, 19)),
        "numero_ticket": _ok("271515"), "codigo_ler": _ok("17 01 01"),
        "descripcion_residuo": _ok("170101 HORMIGON LIMPIO CON O SIN FERRALLA"),
        "cliente_nombre": _ok("CONSTRUCCIONES EJEMPLO S.L."), "cliente_nif": _ok("B12345674"),
        "obra_direccion": _ok("CALLE FICTICIA 1"), "cliente_nima": FieldValue(None, "-", 0, Source.OCR, status=Status.OK),
        "tratamiento": _ok("R5"), "cantidad_recibida": _ok(Weight(Decimal(kg), kg, None, False)),
        "aceptacion": FieldValue("SI", None, 0.9, Source.RULE, status=Status.OK),
        "destino_nif": _ok("B92198522"), "destino_nima": _ok("2990000273"), "operador_nif": _ok("B92579093"),
    }
    return ExtractedDocument("hj_carta_porte", 1.0, f, pages=[1])


@pytest.fixture
def svc(tmp_path, monkeypatch):
    scan = tmp_path / "ESCANER"
    scan.mkdir()
    desk = tmp_path / "Escritorio"
    desk.mkdir()
    real = build_xlsx(desk / "HNOS2026.xlsx")
    s = Settings(scan, real, scan / "PROCESADOS", tmp_path / "datos")
    queue = {}

    def fake_process(path):
        return queue[path.name]
    monkeypatch.setattr(svc_mod, "process_file", fake_process)
    service = Service(s)
    service._queue = queue
    return service


def _scan(svc, name, docs):
    p = svc.s.carpeta_escaner / name
    p.write_bytes(f"%PDF-1.4 {name}".encode())
    svc._queue[name] = docs
    return p


def test_flujo_completo_en_modo_prueba(svc):
    real = svc.s.archivo_cronologico
    h_real = sha256_file(real)
    p = _scan(svc, "DI1.pdf", [fake_doc()])
    assert svc.pending_files() == [p]
    [doc_id] = svc.process(p)
    assert svc.pending_files() == []                       # no se procesa dos veces
    rec = svc.store.document(doc_id)
    assert rec.fila["Q"].value == "ARECOSUR" and not svc.issues(rec)
    svc.confirm(doc_id)
    res = svc.register()
    assert res.real is False and res.rows == [8] and res.target.name == "HNOS2026_PRUEBA.xlsx"
    assert sha256_file(real) == h_real                     # el archivo real NO se toca
    assert p.exists()                                      # en prueba no se mueve el escaneo
    ws = openpyxl.load_workbook(res.target)[schema.SHEET_NAME]
    assert ws["A8"].value == 3 and ws["D8"].value == "DI299000046020269990001" and ws["V8"].value == 10240
    assert svc.store.document(doc_id).estado == "registrado"
    # Deshacer
    svc.undo()
    ws = openpyxl.load_workbook(res.target)[schema.SHEET_NAME]
    assert ws["D8"].value is None and svc.store.document(doc_id).estado == "confirmado"


def test_modo_real_archiva_el_escaneo(svc):
    svc.s.escritura_real_activada = True
    p = _scan(svc, "DI1.pdf", [fake_doc()])
    [i] = svc.process(p)
    svc.confirm(i)
    res = svc.register()
    assert res.real and res.target == svc.s.archivo_cronologico
    assert not p.exists() and res.archived[0].endswith("2026/10/DI1.pdf".replace("/", __import__("os").sep))


def test_escaneo_con_varios_di_se_archiva_al_terminar_todos(svc):
    svc.s.escritura_real_activada = True
    p = _scan(svc, "VARIOS.pdf", [fake_doc("299000046020269990011"), fake_doc("299000046020269990012")])
    a, b = svc.process(p)
    svc.confirm(a)
    svc.register()
    assert p.exists()                                      # falta el segundo
    svc.discard(b)                                         # el descartado cuenta como terminado
    assert not p.exists()
    assert svc.store.scan_state(svc.store.document(a).sha256) == "archivado"


def test_no_confirma_con_datos_pendientes_y_correccion_a_mano(svc):
    d = fake_doc(kg="1")
    d.fields["cantidad_recibida"] = FieldValue(None, "1,00 -400", 0, Source.OCR, status=Status.DUDOSO,
                                               notes=["La planta pone «1,00»: menos de 1 tonelada. Confirmar el peso exacto"])
    [i] = svc.process(_scan(svc, "DI1.pdf", [d]))
    with pytest.raises(ServiceError, match="menos de 1 tonelada"):
        svc.confirm(i)
    fv = svc.edit(i, "V", "400")
    assert fv.value == Decimal("400") and fv.source == Source.USER and fv.status == Status.OK
    svc.confirm(i)
    assert svc.store.document(i).estado == "confirmado"


def test_validacion_de_correcciones(svc):
    [i] = svc.process(_scan(svc, "DI1.pdf", [fake_doc()]))
    with pytest.raises(ValueError, match="21 o 22 cifras"):
        svc.edit(i, "D", "1234")
    assert svc.edit(i, "D", "2990000460 2026 9990002").value == "DI299000046020269990002"
    with pytest.raises(ValueError, match="Fecha"):
        svc.edit(i, "C", "31/02/2026")
    with pytest.raises(ValueError, match="NIF"):
        svc.edit(i, "N", "B85084136")
    assert svc.edit(i, "L", "ejemplo s.l.").value == "EJEMPLO S.L."
    assert "antes" in svc.store.document(i).fila["L"].notes[0]


def test_di_duplicado_entre_escaneos_y_en_el_archivo(svc):
    [a] = svc.process(_scan(svc, "A.pdf", [fake_doc()]))
    [b] = svc.process(_scan(svc, "B.pdf", [fake_doc()]))      # mismo DI en otro escaneo
    rec = svc.store.document(b)
    assert rec.fila["D"].status == Status.CONTRADICTORIO
    with pytest.raises(ServiceError, match="otro documento"):
        svc.confirm(b)
    [c] = svc.process(_scan(svc, "C.pdf", [fake_doc("DI001")]))  # ya en el archivo (fila 6)
    assert any("archivo cronológico" in n for n in svc.store.document(c).fila["D"].notes)


def test_error_de_lectura_queda_registrado(svc, monkeypatch):
    p = _scan(svc, "ROTO.pdf", [])
    monkeypatch.setattr(svc_mod, "process_file", lambda path: (_ for _ in ()).throw(ValueError("PDF dañado")))
    with pytest.raises(ServiceError, match="PDF dañado"):
        svc.process(p)
    assert svc.pending_files() == [] and len(svc.store.errors()) == 1
    assert svc.retry_errors() == 1 and svc.pending_files() == [p]


def test_sin_archivo_cronologico(svc):
    svc.s.archivo_cronologico = None
    svc.s.avisos = ["No se encuentra HNOS2026 en el escritorio"]
    [i] = svc.process(_scan(svc, "DI1.pdf", [fake_doc()]))   # se puede revisar igualmente
    svc.confirm(i)
    with pytest.raises(ServiceError, match="HNOS2026"):
        svc.register()


def test_modo_real_exige_prueba_supervisada(svc, tmp_path):
    ajustes = tmp_path / "ajustes.yaml"
    with pytest.raises(ServiceError, match="prueba supervisada"):
        svc.enable_real_mode(ajustes)
    [i] = svc.process(_scan(svc, "DI1.pdf", [fake_doc()]))
    svc.confirm(i)
    svc.register()
    assert svc.supervised_test_done() == 1
    svc.enable_real_mode(ajustes)
    assert svc.real_mode and "escritura_real_activada: true" in ajustes.read_text(encoding="utf-8")
    svc.disable_real_mode(ajustes)
    assert not svc.real_mode


def test_lo_que_no_es_un_di_no_aparece_para_revisar(svc):
    from hj_archivo.models import ExtractedDocument
    foto = ExtractedDocument(format_id=None, format_score=0.0, pages=[1])   # p. ej. la foto de un DNI
    p = _scan(svc, "FOTO.jpg", [foto])
    with pytest.raises(ServiceError, match="No parece un DI"):
        svc.process(p)
    assert svc.store.documents() == [] and len(svc.store.errors()) == 1
    assert p.exists() and svc.pending_files() == []                       # no se toca ni se repite


def test_al_cambiar_de_carpeta_lo_leido_de_otra_queda_descartado(svc, tmp_path):
    otra = tmp_path / "VIEJA"
    otra.mkdir()
    p = otra / "FOTO_DNI.pdf"
    p.write_bytes(b"%PDF vieja")
    svc._queue["FOTO_DNI.pdf"] = [fake_doc("299000046020269990021")]
    [vieja] = svc.process(p)
    [buena] = svc.process(_scan(svc, "DI1.pdf", [fake_doc()]))
    assert svc.discard_outside_folder() == 1
    assert svc.store.document(vieja).estado == "descartado" and svc.store.document(buena).estado == "pendiente"
    assert p.exists()                                      # el archivo no se toca
