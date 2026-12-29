"""Entorno de ejecución: programa instalado (PyInstaller) o desde el código fuente.

* Carpeta de configuración: dentro del programa instalado o ``config/`` del repositorio.
* Tesseract: el que va incluido en el instalador (``tesseract\\tesseract.exe``), si no el
  de ``C:\\Program Files\\Tesseract-OCR`` y, si no, el del sistema (PATH).
* Registro de errores en ``<datos>\\registro\\hj_archivo.log`` (rotativo). No se escriben
  contenidos de documentos, solo nombres de archivo y errores.
* Una sola ventana a la vez (si se abre dos veces, dos vigilantes leerían lo mismo).
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import shutil
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)


def base_dir() -> Path:
    if FROZEN:
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def config_dir() -> Path:
    return base_dir() / "config"


def find_tesseract() -> Path | None:
    candidates = []
    if FROZEN:
        candidates += [base_dir() / "tesseract" / "tesseract.exe", Path(sys.executable).parent / "tesseract" / "tesseract.exe"]
    if os.name == "nt":
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            root = os.environ.get(env)
            if root:
                candidates.append(Path(root) / "Tesseract-OCR" / "tesseract.exe")
                candidates.append(Path(root) / "Programs" / "Tesseract-OCR" / "tesseract.exe")
    for c in candidates:
        if c.is_file():
            return c
    found = shutil.which("tesseract")
    return Path(found) if found else None


def configure_tesseract() -> Path | None:
    exe = find_tesseract()
    if exe is None:
        return None
    import pytesseract

    pytesseract.pytesseract.tesseract_cmd = str(exe)
    tessdata = exe.parent / "tessdata"
    if tessdata.is_dir():
        os.environ["TESSDATA_PREFIX"] = str(tessdata)
    return exe


def tesseract_languages() -> set[str]:
    import pytesseract

    try:
        return set(pytesseract.get_languages(config=""))
    except Exception:  # noqa: BLE001
        return set()


def setup_logging(data_dir: Path) -> Path:
    log_dir = Path(data_dir) / "registro"
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / "hj_archivo.log"
    h = logging.handlers.RotatingFileHandler(path, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    if not any(isinstance(x, logging.handlers.RotatingFileHandler) for x in root.handlers):
        root.addHandler(h)
    root.setLevel(logging.INFO)
    return path


def ensure_masters(settings) -> str | None:
    """Primera vez: crea los maestros (destinos, descripciones LER…) leyendo el archivo
    cronológico. Solo lee; comprueba que el archivo no ha cambiado durante la lectura."""
    from .masters import import_from_spreadsheet, save_masters
    from .reader import sha256_file

    target = settings.maestros
    src = settings.archivo_cronologico
    if target.exists() or src is None or not src.is_file():
        return None
    h = sha256_file(src)
    data = import_from_spreadsheet(src)
    if sha256_file(src) != h:
        return None
    save_masters(data, target)
    return f"Datos de referencia leídos de {src.name}: {data['origen']['registros']} registros"
