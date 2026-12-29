"""Autoprueba del programa instalado: ``ArchivoCronologico.exe --autoprueba``.

Comprueba, sin tocar ningún archivo del usuario, que todas las piezas funcionan:
configuración, lector de texto con español, lectura de un DI sintético, escritura segura
en un Excel temporal y la pantalla. Escribe el resultado en la consola y en
``autoprueba.txt`` junto al ejecutable (o en la carpeta temporal).
"""
from __future__ import annotations

import os
import sys
import tempfile
import traceback
from datetime import date
from decimal import Decimal
from pathlib import Path


def _checks(out):
    from . import __version__, runtime
    out(f"Archivo Cronológico v{__version__} · Python {sys.version.split()[0]} · {sys.platform}")
    out(f"Programa instalado: {runtime.FROZEN} · configuración: {runtime.config_dir()}")

    from .formats import load_formats
    from .mapping import load_mapping
    from .plants import load_plants
    fm = load_formats()
    assert fm, "no hay formatos"
    load_mapping()
    out(f"Configuración: {len(fm)} formato(s), {len(load_plants())} planta(s)")

    exe = runtime.configure_tesseract()
    assert exe, "no se encuentra tesseract"
    import pytesseract
    langs = runtime.tesseract_languages()
    out(f"Tesseract {pytesseract.get_tesseract_version()} en {exe} · idiomas {sorted(langs)}")
    assert {"spa", "eng", "osd"} <= langs, "faltan idiomas"

    import cv2
    import numpy as np
    img = np.full((220, 1400), 255, np.uint8)
    cv2.putText(img, "Fecha traslado: 14/11/2026  DI 299000046020260015615", (20, 120),
                cv2.FONT_HERSHEY_SIMPLEX, 1.3, 0, 3, cv2.LINE_AA)
    txt = pytesseract.image_to_string(img, lang="spa", config="--psm 6")
    assert "299000046020260015615" in txt.replace(" ", ""), f"OCR: {txt!r}"
    out("Lectura de texto: correcta")

    from .reader import read_qr
    out(f"Lector de QR: disponible ({len(read_qr(img))} códigos en la imagen de prueba)")

    import openpyxl
    from . import schema
    from .spreadsheet import writer
    from .spreadsheet.ods_writer import CellValue
    with tempfile.TemporaryDirectory() as td:
        x = Path(td) / "HNOS_PRUEBA.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = schema.SHEET_NAME
        for i, h in enumerate(schema.EXPECTED_HEADERS, 1):
            ws.cell(5, i, h)
        ws.cell(6, 4, "DI1")
        ws.cell(6, 3, date(2026, 1, 1)).number_format = "dd/mm/yyyy"
        wb.save(x)
        res = writer.append_rows(x, [{"C": CellValue(date(2026, 1, 2), "fecha"), "D": CellValue("DI2"),
                                       "V": CellValue(Decimal("3320.00"), "numero")}],
                                 Path(td) / "copias", Path(td) / "diario.jsonl")
        ws = openpyxl.load_workbook(x)[schema.SHEET_NAME]
        assert res.rows == [7] and ws["D7"].value == "DI2" and ws["V7"].value == 3320 and ws["A7"].value == 2
        writer.revert_batch(x, Path(td) / "diario.jsonl", res.batch_id, Path(td) / "copias")
    out("Escritura segura en Excel (copia temporal): correcta")

    import pymupdf
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "prueba")
    assert doc[0].get_pixmap(dpi=50).width > 0
    out(f"PDF (PyMuPDF {pymupdf.VersionBind}): correcto")

    if "--sin-pantalla" in sys.argv:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from .settings import Settings
    from .service import Service
    from .gui import MainWindow
    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as td:
        s = Settings(Path(td), None, Path(td) / "P", Path(td) / "datos")
        svc = Service(s)
        w = MainWindow(svc, watch=False)
        w.close()
        svc.store.close()
    del app
    out("Pantalla: correcta")


def run() -> int:
    lines = []

    def out(msg):
        lines.append(msg)
        try:
            print(msg, flush=True)
        except Exception:  # noqa: BLE001 – sin consola en el programa con ventana
            pass
    try:
        _checks(out)
        out("AUTOPRUEBA CORRECTA")
        code = 0
    except Exception:  # noqa: BLE001
        out("AUTOPRUEBA FALLIDA\n" + traceback.format_exc())
        code = 1
    for d in (Path(sys.executable).parent, Path(tempfile.gettempdir())):
        try:
            (d / "autoprueba.txt").write_text("\n".join(lines), encoding="utf-8")
            break
        except OSError:
            continue
    return code
