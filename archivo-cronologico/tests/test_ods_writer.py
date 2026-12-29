from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from hj_archivo import schema
from hj_archivo.reader import sha256_file
from hj_archivo.spreadsheet import ods_writer as w
from hj_archivo.spreadsheet.inspect import read_ods
from hj_archivo.spreadsheet.ods_writer import CellValue, append_rows, revert_batch

from conftest import build_ods

REF = Path(__file__).resolve().parents[1] / "referencias" / "PRUEBA.ods"


def _existing(di):
    r = [(None, None)] * 26
    r[1] = ("1000", "float")
    r[3] = (di, "string")
    return r


def _new(di, kg="3320.00"):
    return {"B": CellValue("276503", "numero"), "C": CellValue(date(2026, 11, 30), "fecha"),
            "D": CellValue(di), "E": CellValue("170904", "numero"), "V": CellValue(Decimal(kg), "numero"),
            "Y": CellValue("SI")}


@pytest.fixture
def ods(tmp_path):
    return build_ods(tmp_path / "crono.ods", schema.EXPECTED_HEADERS, [_existing("DI111"), _existing("DI222")])


def _paths(tmp_path):
    return tmp_path / "copias", tmp_path / "diario.jsonl"


def test_anade_tras_el_ultimo_registro(ods, tmp_path):
    bk, jr = _paths(tmp_path)
    before = read_ods(ods)[0]
    res = append_rows(ods, [_new("DI333"), _new("DI444")], bk, jr)
    assert res.rows == [8, 9]
    sheet = read_ods(ods)[0]
    r8 = sheet.rows[7]
    assert r8[1].value == "276503" and r8[1].value_type == "float"
    assert r8[2].value == "30/11/2026" and r8[2].value_type == "date" and r8[2].raw_value == "2026-11-30T00:00:00"
    assert r8[3].value == "DI333" and r8[3].value_type == "string"
    assert r8[21].value == "3320" and r8[21].raw_value == "3320"     # sin «3.32E+3»
    for i in range(7):                                                  # filas anteriores intactas
        assert [(c.value, c.value_type) for c in sheet.rows[i][:26]] == [(c.value, c.value_type) for c in before.rows[i][:26]]
    assert Path(res.backup).exists() and sha256_file(res.backup) == res.sha_before
    assert jr.read_text().count('"accion": "registrar"') == 1


def test_duplicados(ods, tmp_path):
    bk, jr = _paths(tmp_path)
    with pytest.raises(w.DuplicateDI):
        append_rows(ods, [_new("DI-222")], bk, jr)           # ya registrado (formato distinto)
    with pytest.raises(w.DuplicateDI):
        append_rows(ods, [_new("DI555"), _new("555")], bk, jr)  # repetido en el lote
    append_rows(ods, [_new("DI555")], bk, jr)
    with pytest.raises(w.DuplicateDI):                       # tras «reiniciar», no se repite
        append_rows(ods, [_new("DI555")], bk, jr)


def test_archivo_bloqueado(ods, tmp_path):
    bk, jr = _paths(tmp_path)
    lock = ods.with_name(f".~lock.{ods.name}#")
    lock.write_text("usuario")
    h = sha256_file(ods)
    with pytest.raises(w.FileLocked):
        append_rows(ods, [_new("DI333")], bk, jr)
    assert sha256_file(ods) == h


def test_cabeceras_alteradas(tmp_path):
    hdr = list(schema.EXPECTED_HEADERS)
    hdr[1] = "NUMERO TICKET"
    ods = build_ods(tmp_path / "x.ods", hdr, [_existing("DI1")])
    with pytest.raises(w.WriteError, match="cabeceras"):
        append_rows(ods, [_new("DI2")], *_paths(tmp_path))


def test_interrupcion_deja_el_original_intacto(ods, tmp_path, monkeypatch):
    bk, jr = _paths(tmp_path)
    h = sha256_file(ods)

    def boom(*a, **k):
        raise RuntimeError("corte de luz simulado")
    monkeypatch.setattr(w, "verify_append", boom)
    with pytest.raises(RuntimeError):
        append_rows(ods, [_new("DI333")], bk, jr)
    assert sha256_file(ods) == h
    assert not list(ods.parent.glob(".hj_tmp_*")) and not jr.exists()


def test_archivo_cambiado_desde_la_revision(ods, tmp_path):
    with pytest.raises(w.WriteError, match="cambiado"):
        append_rows(ods, [_new("DI333")], *_paths(tmp_path), expected_sha="0" * 64)


def test_revertir_lote(ods, tmp_path):
    bk, jr = _paths(tmp_path)
    res = append_rows(ods, [_new("DI333")], bk, jr)
    revert_batch(ods, jr, res.batch_id, bk)
    r8 = read_ods(ods)[0].rows[7]
    assert all(c.value in (None, "") for c in r8[:26])
    with pytest.raises(w.WriteError, match="ya se revirtió"):
        revert_batch(ods, jr, res.batch_id, bk)
    # y se puede volver a registrar
    append_rows(ods, [_new("DI333")], bk, jr)


def test_revertir_rechaza_fila_modificada(ods, tmp_path):
    bk, jr = _paths(tmp_path)
    res = append_rows(ods, [_new("DI333")], bk, jr)
    other = ods.with_name("otro.ods")
    import shutil
    shutil.copy2(ods, other)
    # Se simula que alguien cambió la fila 8 a mano: se borra con revert en otra ruta
    # y se registra un DI distinto en su lugar.
    revert_batch(ods, jr, res.batch_id, bk)
    res2 = append_rows(ods, [_new("DI999")], bk, jr)
    assert res2.rows == [8]
    jr2 = tmp_path / "d2.jsonl"
    jr2.write_text(jr.read_text().splitlines()[0] + "\n")
    with pytest.raises(w.WriteError, match="ya no contiene"):
        revert_batch(ods, jr2, res.batch_id, bk)


def test_numeros_seguros():
    assert w._number_text(Decimal("3320.00")) == "3320"
    assert w._number_text("2990000460") == "2990000460"
    assert w._number_text("0123") is None                      # cero inicial → texto
    assert w._number_text("2990000460202699990003") is None    # > 15 cifras → texto
    assert w._number_text("B92579093") is None


@pytest.mark.skipif(not REF.exists(), reason="PRUEBA.ods real no disponible")
def test_archivo_real_en_copia(tmp_path):
    import shutil
    copy = tmp_path / "PRUEBA.ods"
    shutil.copy2(REF, copy)
    h = sha256_file(REF)
    res = append_rows(copy, [_new("DI299000046020269990003")], *_paths(tmp_path))
    assert res.rows == [8]                                     # ignora las notas sueltas de la columna A
    sheet = next(s for s in read_ods(copy) if s.name == schema.SHEET_NAME)
    r8, r7 = sheet.rows[7], sheet.rows[6]
    r7_before = next(s for s in read_ods(REF) if s.name == schema.SHEET_NAME).rows[6][3].value
    assert [c.style for c in r8[:26]] == [c.style for c in read_ods(REF)[0].rows[7][:26]]  # formato conservado
    assert r8[3].value == "DI299000046020269990003" and r7[3].value == r7_before
    assert sha256_file(REF) == h


def test_numeracion_correlativa_columna_a(ods, tmp_path):
    bk, jr = _paths(tmp_path)
    assert w.next_numero(ods) == 3                       # 2 registros sin número → sigue el 3
    append_rows(ods, [_new("DI333"), _new("DI444")], bk, jr)
    sheet = read_ods(ods)[0]
    assert [sheet.rows[7][0].value, sheet.rows[8][0].value] == ["3", "4"]
    assert sheet.rows[7][0].value_type == "float"
    assert w.next_numero(ods) == 5


def test_numeracion_continua_desde_el_mayor(tmp_path):
    r = _existing("DI1")
    r[0] = ("40", "float")
    ods = build_ods(tmp_path / "n.ods", schema.EXPECTED_HEADERS, [r])
    assert w.next_numero(ods) == 41


def _stray(note):
    return [(note, "string")] + [(None, None)] * 25


def test_borrar_notas_sueltas_columna_a(tmp_path):
    rows = [_existing("DI1"), [(None, None)] * 26, _stray("TIENE 3"), _stray("AGO")]
    ods = build_ods(tmp_path / "n.ods", schema.EXPECTED_HEADERS, rows)
    bk, jr = _paths(tmp_path)
    res = w.clear_stray_a_notes(ods, bk, jr)
    assert res.rows == [8, 9]
    sheet = read_ods(ods)[0]
    assert sheet.rows[7][0].value is None and sheet.rows[8][0].value is None
    assert sheet.rows[5][3].value == "DI1"                         # el registro sigue igual
    assert "TIENE 3" in jr.read_text(encoding="utf-8")             # queda constancia
    assert sha256_file(res.backup) == res.sha_before


def test_registro_sobre_fila_con_nota_suelta(tmp_path):
    rows = [_existing("DI1"), _stray("REVISAR")]
    ods = build_ods(tmp_path / "n.ods", schema.EXPECTED_HEADERS, rows)
    bk, jr = _paths(tmp_path)
    res = append_rows(ods, [_new("DI2")], bk, jr)
    assert res.rows == [7]
    r7 = read_ods(ods)[0].rows[6]
    assert r7[0].value == "2" and r7[3].value == "DI2"            # la nota se sustituye por el número
    assert "REVISAR" in jr.read_text(encoding="utf-8")
