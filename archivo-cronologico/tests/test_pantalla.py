"""Prueba de la pantalla sin monitor (Qt «offscreen»)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from hj_archivo import gui, schema  # noqa: E402
from test_servicio import _scan, fake_doc, svc  # noqa: E402,F401


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_revisar_corregir_confirmar_registrar(app, svc, monkeypatch):  # noqa: F811
    QMB = QtWidgets.QMessageBox
    msgs = []
    monkeypatch.setattr(QMB, "question", staticmethod(lambda *a, **k: QMB.Yes))
    for n in ("information", "warning", "critical"):
        monkeypatch.setattr(QMB, n, staticmethod(lambda p, t, m, *a, **k: msgs.append((t, m))))
    monkeypatch.setattr(gui.RuleDialog, "exec", lambda dlg: QtWidgets.QDialog.Rejected)   # «Solo esta vez»
    d = fake_doc()
    d.fields["cliente_nombre"].flag(gui.Status.DUDOSO, "Posible confusión")
    [i] = svc.process(_scan(svc, "DI1.pdf", [d]))
    w = gui.MainWindow(svc, watch=False)
    assert w.list.count() == 1 and w.list.item(0).text().startswith("⚠")
    row_l = [c.letter for c in schema.COLUMNS].index("L")
    cell = w.table.item(row_l, 2)
    assert cell.background().color() == gui.STATUS_BG[gui.Status.DUDOSO]
    w.confirm()
    assert "Posible confusión" in msgs[-1][1]               # no deja confirmar
    cell.setText("ejemplo sl")                              # corrección a mano
    assert svc.store.document(i).fila["L"].value == "EJEMPLO SL"
    w.confirm()
    assert svc.store.document(i).estado == "confirmado"
    w.register()
    assert svc.store.document(i).estado == "registrado" and "Registradas 1 fila" in msgs[-1][1]
    w.undo()
    assert svc.store.document(i).estado == "confirmado"
    w.watcher = None
    w.close()


def test_corregir_y_recordar_desde_la_pantalla(app, svc, monkeypatch):  # noqa: F811
    from hj_archivo.models import FieldValue, Source, Status
    QMB = QtWidgets.QMessageBox
    monkeypatch.setattr(QMB, "question", staticmethod(lambda *a, **k: QMB.Yes))
    asked = []

    def fake_exec(dlg):
        asked.append((dlg.key.text(), dlg.value.text()))
        dlg.key.setText("CARTUJA")
        dlg._save()
        return QtWidgets.QDialog.Accepted
    monkeypatch.setattr(gui.RuleDialog, "exec", fake_exec)

    def doc(di):
        d = fake_doc(di)
        d.fields["cliente_nombre"] = FieldValue("CARTUJA OBRAS S.L.", None, 0.9, Source.OCR, 1, status=Status.OK)
        d.fields["cliente_nif"] = FieldValue(None, "B1Z345674", 0.2, Source.OCR, status=Status.PENDIENTE)
        return d
    [a] = svc.process(_scan(svc, "A.pdf", [doc("299000046020269990041")]))
    [b] = svc.process(_scan(svc, "B.pdf", [doc("299000046020269990042")]))
    w = gui.MainWindow(svc, watch=False)
    w.list.setCurrentRow(0)
    row_n = [c.letter for c in schema.COLUMNS].index("N")
    w.table.item(row_n, 2).setText("B12345674")
    assert asked == [("CARTUJA OBRAS S.L.", "B12345674")]
    assert svc.store.document(b).fila["N"].value == "B12345674"
    assert "Rellenado también en 1" in w.statusBar().currentMessage()
    d = gui.MemoryDialog(w, svc)
    assert d.table.rowCount() == 1 and d.table.item(0, 1).text() == "CARTUJA"
    d.close()
    w.close()
