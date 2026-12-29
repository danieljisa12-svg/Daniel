"""Pantalla de revisión del Archivo Cronológico (Hermanos Jiménez).

Izquierda: lista de documentos y la página escaneada. Derecha: las 26 columnas con su
estado (colores) y la explicación al pasar el ratón. Nada se escribe en la hoja sin
pulsar «Registrar» y confirmar.
"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QBrush, QColor, QFont, QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
                               QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSplitter, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from . import __version__, schema
from .memory import TARGETS, TRIGGERS
from .models import Source, Status
from .reader import sha256_file
from .service import Service, ServiceError
from .settings import check_installation, load_settings
from .store import DocRecord
from .watcher import FolderWatcher

# Colores de la empresa: amarillo, negro y blanco.
AMARILLO = "#FFD200"
NEGRO = "#111111"
BLANCO = "#FFFFFF"
STATUS_BG = {
    Status.OK: QColor(BLANCO),
    Status.DUDOSO: QColor("#FFF3B0"),          # amarillo claro: revisar
    Status.PENDIENTE: QColor("#E6E6E6"),       # gris: falta el dato
    Status.CONTRADICTORIO: QColor("#FFC9C9"),  # rojo claro: hay un conflicto
}
STATUS_TXT = {Status.OK: "Correcto", Status.DUDOSO: "Dudoso – revisar", Status.PENDIENTE: "Pendiente – falta el dato",
              Status.CONTRADICTORIO: "Contradictorio – hay que decidir"}
SOURCE_TXT = {Source.PDF_TEXT: "texto del PDF", Source.OCR: "lectura del escaneo", Source.QR: "código QR",
              Source.CHECKBOX: "casilla marcada", Source.STAMP: "sello", Source.AI: "IA externa",
              Source.DATABASE: "datos guardados", Source.RULE: "regla acordada", Source.USER: "corregido a mano"}
ESTADO_TXT = {"pendiente": "Por revisar", "confirmado": "Confirmado", "registrado": "Registrado",
              "descartado": "Descartado"}
FILTROS = [("Por revisar y confirmados", ("pendiente", "confirmado")), ("Registrados", ("registrado",)),
           ("Descartados", ("descartado",)), ("Todos", ("pendiente", "confirmado", "registrado", "descartado"))]

STYLE = f"""
QMainWindow, QWidget {{ background: {BLANCO}; color: {NEGRO}; font-size: 10pt; }}
QPushButton {{ background: {NEGRO}; color: {AMARILLO}; border: none; padding: 7px 12px; font-weight: bold;
               border-radius: 3px; }}
QPushButton:hover {{ background: #333; }}
QPushButton:disabled {{ background: #BBB; color: #EEE; }}
QPushButton#principal {{ background: {AMARILLO}; color: {NEGRO}; border: 2px solid {NEGRO}; }}
QPushButton#principal:disabled {{ background: #EEE; color: #AAA; border: 2px solid #CCC; }}
QListWidget, QTableWidget, QPlainTextEdit {{ border: 1px solid #CCC; }}
QListWidget::item:selected {{ background: {AMARILLO}; color: {NEGRO}; }}
QTableWidget::item:selected {{ background: {AMARILLO}; color: {NEGRO}; }}
QHeaderView::section {{ background: {NEGRO}; color: {AMARILLO}; padding: 4px; border: none; font-weight: bold; }}
QStatusBar {{ background: {NEGRO}; color: {BLANCO}; }}
"""


# ------------------------------------------------------------------ trabajo en segundo plano
class _Signals(QObject):
    done = Signal(str, object)      # ruta, (sha, docs, error)
    ready = Signal(str)             # vigilante: archivo nuevo listo


class _Analyze(QRunnable):
    def __init__(self, path: Path, signals: _Signals):
        super().__init__()
        self.path, self.signals = path, signals

    def run(self):
        try:
            res = Service.analyze(self.path)
        except Exception as e:  # noqa: BLE001
            res = ("", None, f"{type(e).__name__}: {e}")
        self.signals.done.emit(str(self.path), res)


# ------------------------------------------------------------------ visor de páginas
class PageViewer(QWidget):
    def __init__(self):
        super().__init__()
        self.pages: list[QImage] = []
        self.index = 0
        self.zoom = 1.0
        self.label = QLabel("Sin documento")
        self.label.setAlignment(Qt.AlignCenter)
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.label)
        self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignCenter)
        self.info = QLabel("")
        bar = QHBoxLayout()
        for txt, fn in (("◀", lambda: self.go(-1)), ("▶", lambda: self.go(1)), ("−", lambda: self.set_zoom(0.8)),
                        ("+", lambda: self.set_zoom(1.25)), ("Ajustar", self.fit)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addWidget(self.info, 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(bar)
        lay.addWidget(self.scroll, 1)

    def load(self, path: Path | None, pages: list[int]):
        self.pages, self.index = [], 0
        if path is None:
            self.label.setText("No se encuentra el escaneo original")
            self.label.adjustSize()
            self.info.setText("")
            return
        try:
            if path.suffix.lower() == ".pdf":
                import pymupdf

                with pymupdf.open(path) as doc:
                    for n in pages or range(1, doc.page_count + 1):
                        pix = doc[n - 1].get_pixmap(dpi=110)
                        fmt = QImage.Format_RGB888 if pix.n == 3 else QImage.Format_Grayscale8
                        self.pages.append(QImage(pix.samples, pix.width, pix.height, pix.stride, fmt).copy())
            else:
                self.pages.append(QImage(str(path)))
        except Exception as e:  # noqa: BLE001
            self.label.setText(f"No se puede mostrar el escaneo: {e}")
            self.label.adjustSize()
            return
        self.fit()

    def go(self, step):
        if self.pages:
            self.index = max(0, min(len(self.pages) - 1, self.index + step))
            self.show_page()

    def set_zoom(self, f):
        self.zoom = max(0.2, min(4.0, self.zoom * f))
        self.show_page()

    def fit(self):
        if self.pages:
            w = max(200, self.scroll.viewport().width() - 10)
            self.zoom = w / self.pages[self.index].width()
            self.show_page()

    def show_page(self):
        img = self.pages[self.index]
        pm = QPixmap.fromImage(img).scaledToWidth(int(img.width() * self.zoom), Qt.SmoothTransformation)
        self.label.setPixmap(pm)
        self.label.resize(pm.size())
        self.info.setText(f"Página {self.index + 1} de {len(self.pages)}")


# ------------------------------------------------------------------ ventana principal
class MainWindow(QMainWindow):
    def __init__(self, svc: Service, watch: bool = True):
        super().__init__()
        self.svc = svc
        self.current: DocRecord | None = None
        self._filling = False
        self._queue: list[Path] = []
        self._busy: Path | None = None
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1)          # un escaneo cada vez (el OCR ya usa varios núcleos)
        self.signals = _Signals()
        self.signals.done.connect(self._analysis_done)
        self.signals.ready.connect(lambda p: self.enqueue([Path(p)]))
        self.setWindowTitle(f"Archivo Cronológico – Hermanos Jiménez  (v{__version__})")
        self.resize(1500, 900)
        self._build()
        self.refresh_mode()
        self.reload_list()
        self.watcher = None
        if watch:
            self.watcher = FolderWatcher(svc.s.carpeta_escaner, lambda p: self.signals.ready.emit(str(p)))
            self.watcher.start()
            QTimer.singleShot(300, lambda: self.enqueue(self.svc.pending_files()))

    # -------------------------------------------------- construcción
    def _build(self):
        self.banner = QLabel()
        self.banner.setAlignment(Qt.AlignCenter)
        self.banner.setFont(QFont(self.font().family(), 12, QFont.Bold))

        tb = QHBoxLayout()
        self.b_scan = self._btn("Buscar escaneos", self.scan_now, tip="Revisa la carpeta del escáner ahora")
        self.b_confirm = self._btn("Confirmar  ✔", self.confirm, primary=True, key="Ctrl+Return",
                                   tip="Marca el documento como revisado (Ctrl+Intro)")
        self.b_unconfirm = self._btn("Volver a revisar", self.unconfirm)
        self.b_discard = self._btn("Descartar", self.discard, tip="No es un DI o no se debe apuntar")
        self.b_register = self._btn("Registrar confirmados", self.register, primary=True)
        self.b_undo = self._btn("Deshacer último lote", self.undo)
        for b in (self.b_scan, self.b_confirm, self.b_unconfirm, self.b_discard):
            tb.addWidget(b)
        tb.addStretch(1)
        tb.addWidget(self.b_register)
        tb.addWidget(self.b_undo)

        # Izquierda
        self.filter = QComboBox()
        self.filter.addItems([f[0] for f in FILTROS])
        self.filter.currentIndexChanged.connect(self.reload_list)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._select)
        self.viewer = PageViewer()
        left_top = QWidget()
        lt = QVBoxLayout(left_top)
        lt.setContentsMargins(0, 0, 0, 0)
        lt.addWidget(self.filter)
        lt.addWidget(self.list)
        left = QSplitter(Qt.Vertical)
        left.addWidget(left_top)
        left.addWidget(self.viewer)
        left.setSizes([220, 680])

        # Derecha
        self.head = QLabel("Seleccione un documento")
        self.head.setWordWrap(True)
        self.head.setFont(QFont(self.font().family(), 11, QFont.Bold))
        self.issues = QLabel("")
        self.issues.setWordWrap(True)
        self.issues.setTextFormat(Qt.RichText)
        self.table = QTableWidget(len(schema.COLUMNS), 3)
        self.table.setHorizontalHeaderLabels(["Col.", "Cabecera", "Valor"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
                                   | QAbstractItemView.AnyKeyPressed)
        self.table.itemChanged.connect(self._edited)
        legend = QLabel("Blanco: correcto · <span style='background:#FFF3B0'>&nbsp;Amarillo: dudoso&nbsp;</span> · "
                        "<span style='background:#E6E6E6'>&nbsp;Gris: falta&nbsp;</span> · "
                        "<span style='background:#FFC9C9'>&nbsp;Rojo: contradictorio&nbsp;</span> · "
                        "Doble clic para corregir. Pase el ratón para ver de dónde sale cada dato.")
        legend.setWordWrap(True)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        rl.addWidget(self.head)
        rl.addWidget(self.issues)
        rl.addWidget(self.table, 1)
        rl.addWidget(legend)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([720, 780])

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.addWidget(self.banner)
        lay.addLayout(tb)
        lay.addWidget(split, 1)
        self.setCentralWidget(central)

        m = self.menuBar().addMenu("Herramientas")
        for txt, fn in (("Datos guardados…", self.show_memory), ("Comprobar instalación", self.show_check), ("Actividad", self.show_activity),
                        ("Escaneos con error…", self.show_errors), ("Reiniciar copia de prueba…", self.reset_test),
                        ("Activar escritura en el archivo REAL…", self.toggle_real)):
            a = QAction(txt, self)
            a.triggered.connect(fn)
            m.addAction(a)
        self.act_real = m.actions()[-1]

    def _btn(self, text, fn, primary=False, key=None, tip=None):
        b = QPushButton(text)
        if primary:
            b.setObjectName("principal")
        b.clicked.connect(fn)
        if key:
            b.setShortcut(QKeySequence(key))
        if tip:
            b.setToolTip(tip)
        return b

    # -------------------------------------------------- modo
    def refresh_mode(self):
        if self.svc.real_mode:
            self.banner.setText("MODO REAL – Se escribe en el archivo cronológico de verdad")
            self.banner.setStyleSheet(f"background:{NEGRO}; color:{AMARILLO}; padding:6px;")
            self.act_real.setText("Volver al modo prueba")
        else:
            try:
                target = self.svc.test_copy().name
            except ServiceError:
                target = "(falta el archivo cronológico)"
            self.banner.setText(f"MODO PRUEBA – Se escribe en una COPIA ({target}); el archivo real no se toca "
                                "y los escaneos no se mueven")
            self.banner.setStyleSheet(f"background:{AMARILLO}; color:{NEGRO}; padding:6px;")
            self.act_real.setText("Activar escritura en el archivo REAL…")

    # -------------------------------------------------- procesamiento
    def scan_now(self):
        files = self.svc.pending_files()
        if not files and not self._queue and not self._busy:
            self.statusBar().showMessage("No hay escaneos nuevos en " + str(self.svc.s.carpeta_escaner), 6000)
        self.enqueue(files)

    def enqueue(self, files):
        for p in files:
            if p in self._queue or p == self._busy:
                continue
            try:
                if self.svc.store.scan_known(sha256_file(p)):
                    continue            # ya leído (o con error registrado)
            except OSError:
                continue
            self._queue.append(p)
        self._next()

    def _next(self):
        if self._busy or not self._queue:
            self._status()
            return
        self._busy = self._queue.pop(0)
        if not self._busy.exists():
            self._busy = None
            return self._next()
        self._status()
        self.pool.start(_Analyze(self._busy, self.signals))

    def _analysis_done(self, path, res):
        sha, docs, error = res
        try:
            if sha:
                ids = self.svc.save_analysis(path, sha, docs, error)
                if ids:
                    self.statusBar().showMessage(f"{Path(path).name}: {len(ids)} documento(s) leído(s)", 8000)
            else:
                self.statusBar().showMessage(f"{Path(path).name}: {error}", 10000)
        except ServiceError as e:
            self.statusBar().showMessage(str(e), 10000)
        self._busy = None
        self.reload_list(keep=True)
        self._next()

    def _status(self):
        n = len(self._queue) + (1 if self._busy else 0)
        if n:
            self.statusBar().showMessage(f"Leyendo {self._busy.name if self._busy else ''}… "
                                         f"({n} escaneo(s) en cola; unos 15 s por DI)")
        self._update_buttons()

    # -------------------------------------------------- lista
    def reload_list(self, *_, keep=False):
        sel = self.current.id if (keep and self.current) else None
        estados = FILTROS[self.filter.currentIndex()][1]
        docs = self.svc.store.documents(estados)
        self.list.blockSignals(True)
        self.list.clear()
        select_row = 0
        for i, d in enumerate(docs):
            issues = self.svc.issues(d) if d.estado == "pendiente" else []
            mark = {"pendiente": "⚠ " if issues else "• ", "confirmado": "✔ ", "registrado": "■ ",
                    "descartado": "✖ "}[d.estado]
            pages = ",".join(map(str, d.paginas))
            it = QListWidgetItem(f"{mark}{_di(d)}   ·   {Path(d.ruta).name} p.{pages}   ·   "
                                 f"{ESTADO_TXT[d.estado]}" + (f" (fila {d.fila_hoja})" if d.fila_hoja else ""))
            it.setData(Qt.UserRole, d.id)
            if d.estado == "confirmado":
                it.setForeground(QBrush(QColor("#1B6E20")))
            elif d.estado in ("registrado", "descartado"):
                it.setForeground(QBrush(QColor("#777")))
            elif issues:
                it.setForeground(QBrush(QColor("#9A5B00")))
            self.list.addItem(it)
            if d.id == sel:
                select_row = i
        self.list.blockSignals(False)
        if docs:
            self.list.setCurrentRow(select_row)
            self._select(self.list.currentItem(), None)
        else:
            self.current = None
            self._show(None)
        n = len(self.svc.store.documents(("confirmado",)))
        self.b_register.setText(f"Registrar confirmados ({n})")
        self._update_buttons()

    def _select(self, item, _prev):
        if item is None:
            return
        rec = self.svc.store.document(item.data(Qt.UserRole))
        changed = self.current is None or self.current.id != rec.id
        self.current = rec
        self._show(rec)
        if changed:
            self.viewer.load(self.svc.scan_file(rec), rec.paginas)

    # -------------------------------------------------- detalle
    def _show(self, rec: DocRecord | None):
        self._filling = True
        try:
            if rec is None:
                self.head.setText("No hay documentos" if self.list.count() == 0 else "Seleccione un documento")
                self.issues.setText("")
                self.table.clearContents()
                self.viewer.load(None, [])
                return
            self.head.setText(f"{_di(rec)}  —  {ESTADO_TXT[rec.estado]}"
                              + (f", fila {rec.fila_hoja}" if rec.fila_hoja else "")
                              + f"   ({Path(rec.ruta).name}, página {','.join(map(str, rec.paginas))})")
            issues = self.svc.issues(rec) if rec.estado in ("pendiente", "confirmado") else []
            warns = list(rec.warnings)
            html = ""
            if issues:
                html += "<b style='color:#B00000'>Falta revisar:</b><br>" + "<br>".join(f"• {_esc(i)}" for i in issues)
            elif rec.estado == "pendiente":
                html += "<b style='color:#1B6E20'>Todo leído. Compruebe con el escaneo y pulse Confirmar.</b>"
            if warns:
                html += "<br><span style='color:#555'>" + "<br>".join(f"ℹ {_esc(w)}" for w in warns) + "</span>"
            self.issues.setText(html)
            editable = rec.estado in ("pendiente", "confirmado")
            for i, col in enumerate(schema.COLUMNS):
                fv = rec.fila.get(col.letter)
                a = QTableWidgetItem(col.letter)
                a.setFlags(Qt.ItemIsEnabled)
                a.setTextAlignment(Qt.AlignCenter)
                b = QTableWidgetItem(col.header)
                b.setFlags(Qt.ItemIsEnabled)
                c = QTableWidgetItem(self.svc.display(fv))
                c.setData(Qt.UserRole, col.letter)
                flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
                if editable and col.letter != "A":
                    flags |= Qt.ItemIsEditable
                c.setFlags(flags)
                st = fv.status if fv else Status.PENDIENTE
                if col.letter == "A" and (fv is None or fv.value is None):
                    st = Status.OK
                    c.setText("(se numera al registrar)")
                    c.setForeground(QBrush(QColor("#888")))
                for it in (a, b, c):
                    it.setBackground(STATUS_BG.get(st, QColor(BLANCO)))
                c.setToolTip(_tooltip(col.letter, fv))
                b.setToolTip(c.toolTip())
                self.table.setItem(i, 0, a)
                self.table.setItem(i, 1, b)
                self.table.setItem(i, 2, c)
        finally:
            self._filling = False
            self._update_buttons()

    def _edited(self, item: QTableWidgetItem):
        if self._filling or item.column() != 2 or self.current is None:
            return
        letter = item.data(Qt.UserRole)
        try:
            self.svc.edit(self.current.id, letter, item.text())
            if self.current.estado == "confirmado":
                self.svc.unconfirm(self.current.id)
                self.statusBar().showMessage("Corregido: el documento vuelve a «Por revisar» para confirmarlo", 6000)
        except (ValueError, ServiceError) as e:
            QMessageBox.warning(self, "Valor no válido", f"Columna {letter}: {e}")
            self.reload_list(keep=True)
            return
        prop = self.svc.memory_proposal(self.svc.store.document(self.current.id), letter)
        if prop:
            dlg = RuleDialog(self, self.svc, prop, question=True)
            if dlg.exec() == QDialog.Accepted:
                n = getattr(self.svc, "last_reapplied", 0)
                self.statusBar().showMessage(f"Dato guardado. Rellenado también en {n} documento(s) más por revisar."
                                             if n else "Dato guardado para la próxima vez.", 8000)
        self.reload_list(keep=True)

    def _update_buttons(self):
        st = self.current.estado if self.current else None
        self.b_confirm.setEnabled(st == "pendiente")
        self.b_unconfirm.setEnabled(st == "confirmado")
        self.b_discard.setEnabled(st in ("pendiente", "confirmado", "descartado"))
        self.b_discard.setText("Recuperar" if st == "descartado" else "Descartar")
        self.b_undo.setEnabled(self.svc.last_batch() is not None)

    # -------------------------------------------------- acciones
    def confirm(self):
        if not self.current or self.current.estado != "pendiente":
            return
        try:
            self.svc.confirm(self.current.id)
        except ServiceError as e:
            QMessageBox.information(self, "Todavía no", str(e))
            return
        self._goto_next_pending()

    def _goto_next_pending(self):
        self.reload_list(keep=True)
        for i in range(self.list.count()):
            d = self.svc.store.document(self.list.item(i).data(Qt.UserRole))
            if d.estado == "pendiente":
                self.list.setCurrentRow(i)
                return

    def unconfirm(self):
        if self.current:
            self.svc.unconfirm(self.current.id)
            self.reload_list(keep=True)

    def discard(self):
        if not self.current:
            return
        if self.current.estado == "descartado":
            self.svc.restore(self.current.id)
        else:
            if QMessageBox.question(self, "Descartar", f"¿Descartar {_di(self.current)}?\n\n"
                                    "No se apuntará en el archivo cronológico. Se puede recuperar después.") \
                    != QMessageBox.Yes:
                return
            self.svc.discard(self.current.id)
        self.reload_list(keep=True)

    def register(self):
        docs = self.svc.store.documents(("confirmado",))
        if not docs:
            QMessageBox.information(self, "Registrar", "No hay documentos confirmados.")
            return
        try:
            target = self.svc.target_file() if not self.svc.real_mode else self.svc.real_file()
        except ServiceError as e:
            QMessageBox.warning(self, "Registrar", str(e))
            return
        lista = "\n".join(f"  • {_di(d)}  ({self.svc.display(d.fila.get('L'))})" for d in docs[:15])
        if len(docs) > 15:
            lista += f"\n  … y {len(docs) - 15} más"
        modo = ("ARCHIVO REAL" if self.svc.real_mode else "COPIA DE PRUEBA")
        msg = (f"Se van a añadir {len(docs)} fila(s) al final de:\n{target}\n({modo})\n\n{lista}\n\n"
               "Antes se hace una copia de seguridad y después se comprueba celda a celda.\n"
               "El archivo debe estar CERRADO en Excel.\n\n¿Registrar?")
        if QMessageBox.question(self, "Registrar en el archivo cronológico", msg) != QMessageBox.Yes:
            return
        try:
            res = self.svc.register()
        except Exception as e:  # noqa: BLE001 – el original queda intacto
            QMessageBox.critical(self, "No se ha registrado nada",
                                 f"{e}\n\nEl archivo cronológico no se ha modificado.")
            self.reload_list(keep=True)
            return
        txt = (f"Registradas {len(res.rows)} fila(s) en {res.target.name}: filas {res.rows[0]}–{res.rows[-1]}.\n"
               f"Copia de seguridad: {res.backup}")
        if res.archived:
            txt += f"\n\nEscaneos movidos a PROCESADOS: {len(res.archived)}"
        if res.warnings:
            txt += "\n\nAvisos:\n" + "\n".join(res.warnings)
        QMessageBox.information(self, "Registrado", txt)
        self.reload_list(keep=True)

    def undo(self):
        lote = self.svc.last_batch()
        if not lote:
            return
        docs = self.svc.store.batch_docs(lote)
        msg = (f"Se quitarán del archivo {Path(docs[0].archivo_hoja).name} las {len(docs)} fila(s) del último lote "
               f"(filas {', '.join(str(d.fila_hoja) for d in docs)}) y los documentos volverán a «Confirmado».\n\n"
               "Los escaneos ya movidos a PROCESADOS se quedan allí.\n\n¿Deshacer?")
        if QMessageBox.question(self, "Deshacer último lote", msg) != QMessageBox.Yes:
            return
        try:
            self.svc.undo(lote)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "No se ha deshecho", str(e))
        self.reload_list(keep=True)

    # -------------------------------------------------- herramientas
    def show_memory(self):
        MemoryDialog(self, self.svc).exec()
        self.reload_list(keep=True)

    def show_check(self):
        problems, info = check_installation(self.svc.s, create=True)
        txt = ("PROBLEMAS:\n" + "\n".join(f"✖ {p}" for p in problems) + "\n\n" if problems else "Todo correcto.\n\n")
        _text_dialog(self, "Comprobar instalación", txt + "\n".join(f"✔ {i}" for i in info))

    def show_activity(self):
        rows = self.svc.store.activity(300)
        _text_dialog(self, "Actividad", "\n".join(f"{r['fecha']}  {r['tipo']:<11} {r['detalle']}" for r in rows)
                     or "Sin actividad")

    def show_errors(self):
        errs = self.svc.store.errors()
        if not errs:
            QMessageBox.information(self, "Escaneos con error", "No hay escaneos con error.")
            return
        txt = "\n\n".join(f"{Path(r['ruta']).name}\n   {r['error']}" for r in errs)
        if QMessageBox.question(self, "Escaneos con error", txt + "\n\n¿Volver a intentarlo?") == QMessageBox.Yes:
            self.svc.retry_errors()
            self.scan_now()

    def reset_test(self):
        if QMessageBox.question(self, "Reiniciar copia de prueba",
                                "La copia de prueba se sustituye por una copia nueva del archivo real. "
                                "Lo registrado en la prueba se pierde (el archivo real no cambia).\n\n¿Continuar?") \
                != QMessageBox.Yes:
            return
        try:
            self.svc.reset_test_copy()
        except ServiceError as e:
            QMessageBox.warning(self, "Copia de prueba", str(e))

    def toggle_real(self):
        if self.svc.real_mode:
            self.svc.disable_real_mode()
            self.refresh_mode()
            return
        n = self.svc.supervised_test_done()
        if n < 1:
            QMessageBox.information(self, "Prueba supervisada pendiente",
                                    "Antes de escribir en el archivo real hay que hacer la prueba supervisada:\n"
                                    "registre varios DI en la copia de prueba, ábrala con Excel y compruebe "
                                    "que todo está bien.")
            return
        text, ok = QInputDialog.getText(
            self, "Activar escritura en el archivo REAL",
            f"Prueba supervisada: {n} fila(s) registradas en la copia.\n\nA partir de ahora se escribirá en "
            f"{self.svc.real_file().name} y los escaneos registrados se moverán a PROCESADOS.\n\n"
            "Escriba ACTIVAR para confirmar:")
        if ok and text.strip().upper() == "ACTIVAR":
            try:
                self.svc.enable_real_mode()
            except ServiceError as e:
                QMessageBox.warning(self, "No activado", str(e))
            self.refresh_mode()

    def closeEvent(self, e):
        if self._busy or self._queue:
            if QMessageBox.question(self, "Salir", "Aún se están leyendo escaneos. Se leerán la próxima vez.\n\n"
                                    "¿Salir?") != QMessageBox.Yes:
                e.ignore()
                return
        if self.watcher:
            self.watcher.stop()
        super().closeEvent(e)


# ------------------------------------------------------------------ datos guardados
class RuleDialog(QDialog):
    """Guardar o modificar un dato: «cuando en [columna] aparezca [texto], poner en [columna] [valor]»."""

    def __init__(self, parent, svc: Service, data: dict, question=False, rule_id=None):
        super().__init__(parent)
        self.svc, self.rule_id = svc, rule_id
        self.setWindowTitle("¿Recordar este dato?" if question else "Dato guardado")
        self.resize(620, 0)
        self.trig = QComboBox()
        for k, t in TRIGGERS.items():
            self.trig.addItem(t, k)
        self.trig.setCurrentIndex(list(TRIGGERS).index(data.get("disparador", "L")))
        self.key = QLineEdit(data.get("clave", ""))
        self.target = QComboBox()
        for k, t in TARGETS.items():
            self.target.addItem(t, k)
        self.target.setCurrentIndex(list(TARGETS).index(data.get("columna", "N")))
        self.value = QLineEdit(data.get("valor", ""))
        form = QFormLayout()
        form.addRow("Cuando en", self.trig)
        form.addRow("aparezca el texto", self.key)
        form.addRow("poner en", self.target)
        form.addRow("el valor", self.value)
        intro = QLabel(
            ("Acaba de corregir este dato. ¿Quiere que el programa lo rellene solo la próxima vez?\n\n"
             if question else "")
            + "Puede acortar el texto a buscar (por ejemplo, dejar solo «CARTUJA»): basta con que aparezca "
              "dentro del nombre o la dirección. Si el escaneo dice otra cosa, se marcará en amarillo para que "
              "usted decida.")
        intro.setWordWrap(True)
        bb = QDialogButtonBox()
        bb.addButton("Recordar" if question else "Guardar", QDialogButtonBox.AcceptRole)
        bb.addButton("Solo esta vez" if question else "Cancelar", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(intro)
        lay.addLayout(form)
        lay.addWidget(bb)

    def _save(self):
        try:
            self.svc.remember(self.trig.currentData(), self.key.text(), self.target.currentData(), self.value.text(),
                              origen="corrección" if self.windowTitle().startswith("¿") else "usuario",
                              rule_id=self.rule_id)
        except ValueError as e:
            QMessageBox.warning(self, "No se puede guardar", str(e))
            return
        self.accept()


class MemoryDialog(QDialog):
    """Lista de datos guardados: añadir, modificar, borrar y proponer desde el archivo cronológico."""

    COLS = ["Cuando en", "aparece", "poner en", "valor", "origen", "veces usado", "último uso"]

    def __init__(self, parent, svc: Service):
        super().__init__(parent)
        self.svc = svc
        self.setWindowTitle("Datos guardados")
        self.resize(1100, 600)
        info = QLabel("Datos que el programa rellena solo cuando los reconoce en un DI. Se guardan en este "
                      "ordenador y no se envían a ningún sitio.")
        info.setWordWrap(True)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.doubleClicked.connect(self.edit)
        bar = QHBoxLayout()
        for txt, fn in (("Añadir…", self.add), ("Modificar…", self.edit), ("Borrar", self.delete),
                        ("Proponer desde HNOS2026…", self.propose)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch(1)
        close = QPushButton("Cerrar")
        close.clicked.connect(self.accept)
        bar.addWidget(close)
        lay = QVBoxLayout(self)
        lay.addWidget(info)
        lay.addWidget(self.table, 1)
        lay.addLayout(bar)
        self.load()

    def load(self):
        self.rules = self.svc.store.rules()
        self.table.setRowCount(len(self.rules))
        for i, r in enumerate(self.rules):
            vals = [TRIGGERS.get(r.disparador, r.disparador), r.clave, TARGETS.get(r.columna, r.columna), r.valor,
                    r.origen, str(r.usos), (r.ultimo_uso or "").replace("T", " ")[:16]]
            for j, v in enumerate(vals):
                self.table.setItem(i, j, QTableWidgetItem(v))

    def _selected(self):
        row = self.table.currentRow()
        return self.rules[row] if 0 <= row < len(self.rules) else None

    def add(self):
        if RuleDialog(self, self.svc, {"disparador": "L", "columna": "N"}).exec() == QDialog.Accepted:
            self.load()

    def edit(self, *_):
        r = self._selected()
        if r and RuleDialog(self, self.svc, {"disparador": r.disparador, "clave": r.clave, "columna": r.columna,
                                             "valor": r.valor}, rule_id=r.id).exec() == QDialog.Accepted:
            self.load()

    def delete(self):
        r = self._selected()
        if r and QMessageBox.question(self, "Borrar", f"¿Borrar el dato guardado {r.describe()} → {r.valor}?\n\n"
                                      "Lo ya rellenado en documentos no cambia.") == QMessageBox.Yes:
            self.svc.forget(r.id)
            self.load()

    def propose(self):
        try:
            props = self.svc.sheet_suggestions()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Proponer", f"No se puede leer el archivo cronológico: {e}")
            return
        if not props:
            QMessageBox.information(self, "Proponer", "No hay propuestas nuevas: o ya están guardadas o en el "
                                    "archivo cronológico no se repiten con el mismo valor.")
            return
        d = QDialog(self)
        d.setWindowTitle("Propuestas desde HNOS2026")
        d.resize(1000, 600)
        lab = QLabel(f"Clientes que en HNOS2026 llevan siempre el mismo CIF y obras que llevan siempre el mismo "
                     f"NIMA ({len(props)}). Marque los que quiera guardar.")
        lab.setWordWrap(True)
        t = QTableWidget(len(props), 5)
        t.setHorizontalHeaderLabels(["Guardar", "Cuando en", "aparece", "poner en", "valor (veces en la hoja)"])
        t.verticalHeader().setVisible(False)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        for i, p in enumerate(props):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            chk.setCheckState(Qt.Unchecked)
            t.setItem(i, 0, chk)
            for j, v in enumerate([TRIGGERS[p["disparador"]], p["clave"], TARGETS[p["columna"]],
                                   f"{p['valor']}  ({p['filas']})"], 1):
                it = QTableWidgetItem(v)
                it.setFlags(Qt.ItemIsEnabled)
                t.setItem(i, j, it)
        bb = QDialogButtonBox()
        bb.addButton("Guardar los marcados", QDialogButtonBox.AcceptRole)
        bb.addButton("Cancelar", QDialogButtonBox.RejectRole)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        lay = QVBoxLayout(d)
        lay.addWidget(lab)
        lay.addWidget(t, 1)
        lay.addWidget(bb)
        if d.exec() != QDialog.Accepted:
            return
        saved, errors = 0, []
        for i, p in enumerate(props):
            if t.item(i, 0).checkState() == Qt.Checked:
                try:
                    self.svc.remember(p["disparador"], p["clave"], p["columna"], p["valor"],
                                      origen="archivo cronológico")
                    saved += 1
                except ValueError as e:
                    errors.append(f"{p['clave']}: {e}")
        self.load()
        QMessageBox.information(self, "Propuestas", f"Guardados: {saved}"
                                + ("\n\nNo guardados:\n" + "\n".join(errors) if errors else ""))


# ------------------------------------------------------------------ utilidades
def _di(d: DocRecord) -> str:
    return Service.display(d.fila.get("D")) or (f"DI{d.di}" if d.di else "DI sin leer")


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _tooltip(letter, fv) -> str:
    if fv is None:
        return "Sin dato"
    parts = [f"Estado: {STATUS_TXT.get(fv.status, fv.status)}"]
    if fv.source:
        parts.append(f"Origen: {SOURCE_TXT.get(fv.source, fv.source)}")
    if fv.source in (Source.OCR, Source.STAMP, Source.CHECKBOX) and fv.confidence:
        parts.append(f"Confianza de la lectura: {fv.confidence:.0%}")
    if fv.raw_text and fv.raw_text != str(fv.value):
        parts.append(f"Texto leído: «{fv.raw_text}»")
    parts += [f"• {n}" for n in fv.notes]
    return "\n".join(parts)


def _text_dialog(parent, title, text):
    d = QDialog(parent)
    d.setWindowTitle(title)
    d.resize(800, 500)
    t = QPlainTextEdit(text)
    t.setReadOnly(True)
    bb = QDialogButtonBox(QDialogButtonBox.Close)
    bb.rejected.connect(d.reject)
    lay = QVBoxLayout(d)
    lay.addWidget(t)
    lay.addWidget(bb)
    d.exec()


def main(argv=None) -> int:
    import logging

    from PySide6.QtCore import QLockFile

    from . import runtime

    argv = list(sys.argv if argv is None else argv)
    if "--autoprueba" in argv:
        from .selftest import run

        return run()
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("Archivo Cronológico")
    app.setStyleSheet(STYLE)
    try:
        s = load_settings()
        problems, _ = check_installation(s, create=True)
        log_path = runtime.setup_logging(s.carpeta_datos)
        log = logging.getLogger("hj_archivo")

        def hook(et, ev, tb):
            log.error("Error no controlado", exc_info=(et, ev, tb))
            QMessageBox.critical(None, "Error", f"{ev}\n\nSe ha guardado el detalle en:\n{log_path}")
        sys.excepthook = hook
        lock = QLockFile(str(s.carpeta_datos / "programa.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(100):
            QMessageBox.information(None, "Archivo Cronológico", "El programa ya está abierto.")
            return 0
        exe = runtime.configure_tesseract()
        if exe is None:
            problems.append("No se encuentra el lector de texto (Tesseract): reinstale el programa")
        elif "spa" not in runtime.tesseract_languages():
            problems.append("Falta el idioma español del lector de texto: reinstale el programa")
        try:
            note = runtime.ensure_masters(s)
            if note:
                log.info(note)
        except Exception as e:  # noqa: BLE001 – los maestros son una ayuda, no imprescindibles
            log.warning("No se pudieron leer los datos de referencia: %s", e)
        svc = Service(s)
        svc.discard_outside_folder()
        log.info("Inicio v%s (modo %s)", __version__, "REAL" if s.escritura_real_activada else "prueba")
    except Exception as e:  # noqa: BLE001
        QMessageBox.critical(None, "Archivo Cronológico", f"No se puede iniciar:\n\n{e}\n\n{traceback.format_exc()}")
        return 1
    w = MainWindow(svc)
    w.show()
    if problems:
        QMessageBox.warning(w, "Revise la instalación", "\n".join(f"• {p}" for p in problems))
    code = app.exec()
    lock.unlock()
    return code


if __name__ == "__main__":
    sys.exit(main())
