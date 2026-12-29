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
    cell.setText("avintia sl")                              # corrección a mano
    assert svc.store.document(i).fila["L"].value == "AVINTIA SL"
    w.confirm()
    assert svc.store.document(i).estado == "confirmado"
    w.register()
    assert svc.store.document(i).estado == "registrado" and "Registradas 1 fila" in msgs[-1][1]
    w.undo()
    assert svc.store.document(i).estado == "confirmado"
    w.watcher = None
    w.close()
