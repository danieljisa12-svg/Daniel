"""Vigilancia de la carpeta del escáner.

Avisa cuando aparece un archivo nuevo, pero solo cuando el escáner ha terminado de
escribirlo (el tamaño no cambia durante unos segundos y se puede abrir). No procesa nada
por sí mismo: llama a ``on_ready(path)`` y el programa decide.

Se usa ``watchdog`` (avisos del sistema) y, además, una revisión periódica de respaldo,
porque en carpetas compartidas por red los avisos del sistema no siempre llegan.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Callable

from .service import SCAN_EXT


def is_candidate(p: Path) -> bool:
    return p.suffix.lower() in SCAN_EXT and not p.name.startswith((".", "~"))


def is_stable(p: Path, wait: float = 2.0, checks: int = 2) -> bool:
    """True si el archivo existe, no cambia de tamaño durante ``wait`` s y se puede abrir."""
    try:
        last = p.stat().st_size
        for _ in range(checks):
            time.sleep(wait / checks)
            size = p.stat().st_size
            if size != last or size == 0:
                return False
            last = size
        with open(p, "rb"):
            pass
        return True
    except OSError:
        return False


class FolderWatcher:
    def __init__(self, folder: Path, on_ready: Callable[[Path], None], poll_seconds: float = 30.0,
                 stable_wait: float = 2.0):
        self.folder = Path(folder)
        self.on_ready = on_ready
        self.poll_seconds = poll_seconds
        self.stable_wait = stable_wait
        self._pending: set[Path] = set()
        self._delivered: dict[Path, tuple[int, int]] = {}   # ya avisados: (tamaño, fecha)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._observer = None
        self._thread: threading.Thread | None = None

    # -- avisos
    @staticmethod
    def _sig(p: Path) -> tuple[int, int] | None:
        try:
            st = p.stat()
            return st.st_size, st.st_mtime_ns
        except OSError:
            return None

    def notify(self, path: str | Path) -> None:
        p = Path(path)
        if p.parent == self.folder and is_candidate(p):
            sig = self._sig(p)
            with self._lock:
                if sig is not None and self._delivered.get(p) == sig:
                    return          # ya avisado y no ha cambiado
                self._pending.add(p)

    def _scan_folder(self) -> None:
        if self.folder.is_dir():
            for p in self.folder.iterdir():
                if p.is_file() and is_candidate(p):
                    self.notify(p)

    def check_pending(self) -> list[Path]:
        """Entrega los archivos ya estables. Los que siguen copiándose esperan a la próxima vuelta."""
        with self._lock:
            todo = sorted(self._pending)
        ready = []
        for p in todo:
            if not p.exists():
                with self._lock:
                    self._pending.discard(p)
            elif is_stable(p, self.stable_wait):
                with self._lock:
                    self._pending.discard(p)
                    self._delivered[p] = self._sig(p)
                ready.append(p)
        for p in ready:
            self.on_ready(p)
        return ready

    # -- ciclo
    def start(self) -> None:
        try:
            from watchdog.events import FileSystemEventHandler
            from watchdog.observers import Observer

            watcher = self

            class _H(FileSystemEventHandler):
                def on_created(self, e):
                    if not e.is_directory:
                        watcher.notify(e.src_path)

                def on_moved(self, e):
                    if not e.is_directory:
                        watcher.notify(e.dest_path)

                def on_modified(self, e):
                    if not e.is_directory:
                        watcher.notify(e.src_path)

            if self.folder.is_dir():
                self._observer = Observer()
                self._observer.schedule(_H(), str(self.folder), recursive=False)
                self._observer.daemon = True
                self._observer.start()
        except Exception:  # noqa: BLE001 – queda la revisión periódica
            self._observer = None
        self._scan_folder()
        self._thread = threading.Thread(target=self._loop, name="vigilante-escaner", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        last_poll = 0.0
        while not self._stop.is_set():
            if time.monotonic() - last_poll >= self.poll_seconds:
                self._scan_folder()
                last_poll = time.monotonic()
            try:
                self.check_pending()
            except Exception:  # noqa: BLE001 – el vigilante no debe caerse
                pass
            self._stop.wait(1.0)

    def stop(self) -> None:
        self._stop.set()
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=5)
        if self._thread is not None:
            self._thread.join(timeout=5)
