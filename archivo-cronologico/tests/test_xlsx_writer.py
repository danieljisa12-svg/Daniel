import shutil
import subprocess
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest
from openpyxl.worksheet.table import Table

from hj_archivo import schema
from hj_archivo.reader import sha256_file
from hj_archivo.spreadsheet import writer as w
from hj_archivo.spreadsheet import xlsx_writer as xw
from hj_archivo.spreadsheet.ods_writer import CellValue

REF = Path(__file__).resolve().parents[1] / "referencias" / "PRUEBA.ods"


def build_xlsx(path, headers=None, records=2, stray=None):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = schema.SHEET_NAME
    ws["B2"] = "ARCHIVO CRONOLOGICO"
    for i, h in enumerate(headers or schema.EXPECTED_HEADERS, 1):
        ws.cell(5, i, h)
    for k in range(records):
        r = 6 + k
        ws.cell(r, 2, 1000 + k)
        ws.cell(r, 3, date(2026, 1, 2)).number_format = "dd/mm/yyyy"
        ws.cell(r, 4, f"DI{k + 1:03d}")
        ws.cell(r, 22, 1400)
    for r in range(6 + records, 40):                # filas vacías ya con formato
        for col in (3, 23, 24):
            ws.cell(r, col).number_format = "dd/mm/yyyy"
        ws.cell(r, 6).number_format = "@"
    for n, note in (stray or {}).items():
        ws.cell(n, 1, note)
    ws.add_table(Table(displayName="Tabla1", ref="A5:Z39"))
    ws2 = wb.create_sheet("Hoja2")
    ws2["A1"] = "otra hoja"
    wb.save(path)
    return path


def _new(di, kg="3320.00"):
    return {"B": CellValue("276503", "numero"), "C": CellValue(date(2026, 11, 30), "fecha"),
            "D": CellValue(di), "E": CellValue("170904", "numero"), "F": CellValue("0123 TEXTO"),
            "V": CellValue(Decimal(kg), "numero"), "W": CellValue(date(2026, 11, 30), "fecha"), "Y": CellValue("SI")}


@pytest.fixture
def xlsx(tmp_path):
    return build_xlsx(tmp_path / "HNOS2026.xlsx")


def _p(tmp_path):
    return tmp_path / "copias", tmp_path / "diario.jsonl"


def test_registro_en_excel(xlsx, tmp_path):
    with zipfile.ZipFile(xlsx) as z:
        before = {n: z.read(n) for n in z.namelist()}
    res = w.append_rows(xlsx, [_new("DI333"), _new("DI444", "1300")], *_p(tmp_path))
    assert res.rows == [8, 9]
    ws = openpyxl.load_workbook(xlsx)[schema.SHEET_NAME]
    assert [ws["A8"].value, ws["A9"].value] == [3, 4]                     # correlativo
    assert ws["B8"].value == 276503 and ws["D8"].value == "DI333"
    assert ws["C8"].value.date() == date(2026, 11, 30) and ws["C8"].number_format == "dd/mm/yyyy"
    assert ws["F8"].value == "0123 TEXTO" and ws["F8"].number_format == "@"  # formato de la celda conservado
    assert ws["V8"].value == 3320 and ws["V9"].value == 1300
    assert list(ws.tables) == ["Tabla1"] and ws.tables["Tabla1"].ref == "A5:Z39"
    assert ws["D6"].value == "DI001" and ws["D7"].value == "DI002"
    with zipfile.ZipFile(xlsx) as z:
        after = {n: z.read(n) for n in z.namelist()}
    part = xw._sheet_part(after)
    assert {n for n in before if before[n] != after[n]} == {part}         # solo cambia la hoja
    assert sha256_file(res.backup) == res.sha_before


def test_duplicados_y_bloqueo(xlsx, tmp_path):
    with pytest.raises(w.DuplicateDI):
        w.append_rows(xlsx, [_new("DI-001")], *_p(tmp_path))
    lock = xlsx.with_name(f"~${xlsx.name}")
    lock.write_text("excel")
    h = sha256_file(xlsx)
    with pytest.raises(w.FileLocked):
        w.append_rows(xlsx, [_new("DI333")], *_p(tmp_path))
    assert sha256_file(xlsx) == h


def test_cabeceras_cambiadas(tmp_path):
    hdr = list(schema.EXPECTED_HEADERS)
    hdr[1] = "NUMERO TICKET"
    x = build_xlsx(tmp_path / "x.xlsx", headers=hdr)
    with pytest.raises(w.WriteError, match="cabeceras"):
        w.append_rows(x, [_new("DI9")], *_p(tmp_path))


def test_corte_durante_la_escritura(xlsx, tmp_path, monkeypatch):
    h = sha256_file(xlsx)
    monkeypatch.setattr(xw, "_verify_only", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("corte")))
    with pytest.raises(RuntimeError):
        w.append_rows(xlsx, [_new("DI333")], *_p(tmp_path))
    assert sha256_file(xlsx) == h and not list(xlsx.parent.glob(".hj_tmp_*"))


def test_deshacer_lote(xlsx, tmp_path):
    bk, jr = _p(tmp_path)
    res = w.append_rows(xlsx, [_new("DI333")], bk, jr)
    w.revert_batch(xlsx, jr, res.batch_id, bk)
    ws = openpyxl.load_workbook(xlsx)[schema.SHEET_NAME]
    assert all(c.value is None for c in ws[8][:26])
    assert ws["C8"].number_format == "dd/mm/yyyy"                          # el formato se queda
    with pytest.raises(w.WriteError, match="ya se revirtió"):
        w.revert_batch(xlsx, jr, res.batch_id, bk)
    assert w.append_rows(xlsx, [_new("DI333")], bk, jr).rows == [8]


def test_notas_sueltas_columna_a(tmp_path):
    x = build_xlsx(tmp_path / "n.xlsx", stray={20: "TIENE 3", 25: "AGO"})
    bk, jr = _p(tmp_path)
    assert w.existing_records(x)[0] == 8                                   # las notas no cuentan
    res = w.clear_stray_a_notes(x, bk, jr)
    assert res.rows == [20, 25]
    ws = openpyxl.load_workbook(x)[schema.SHEET_NAME]
    assert ws["A20"].value is None and ws["D6"].value == "DI001"
    assert "TIENE 3" in jr.read_text(encoding="utf-8")


def test_celda_con_espacio_no_cuenta(tmp_path):
    x = build_xlsx(tmp_path / "e.xlsx")
    wb = openpyxl.load_workbook(x)
    wb[schema.SHEET_NAME]["R30"] = " "
    wb.save(x)
    assert w.existing_records(x)[0] == 8


@pytest.mark.skipif(not REF.exists() or not shutil.which("soffice"), reason="sin PRUEBA.ods o LibreOffice")
def test_archivo_real_convertido_a_excel(tmp_path):
    subprocess.run(["soffice", "--headless", "--convert-to", "xlsx", "--outdir", str(tmp_path), str(REF)],
                   check=True, capture_output=True, timeout=180)
    x = tmp_path / "PRUEBA.xlsx"
    res = w.append_rows(x, [_new("DI299000046020260014729")], *_p(tmp_path))
    assert res.rows == [8]
    ws = openpyxl.load_workbook(x)[schema.SHEET_NAME]
    assert ws["A8"].value == 3 and ws["C8"].number_format.lower().startswith("dd/mm")
    assert list(ws.tables) == ["Tabla1"]
