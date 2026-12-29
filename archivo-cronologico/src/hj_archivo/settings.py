"""Ajustes de la instalación: carpetas del escáner, archivo cronológico, procesados y datos.

Los valores por defecto están en ``config/instalacion.yaml``; cada equipo guarda los suyos en
``%LOCALAPPDATA%\\HJArchivo\\ajustes.yaml`` (fuera del programa y de Git). Ninguna ruta del
cliente está escrita en el código.
"""
from __future__ import annotations

import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path, PureWindowsPath

import yaml

from .formats import CONFIG_DIR


@dataclass
class Settings:
    carpeta_escaner: Path
    archivo_cronologico: Path | None          # None si no se ha encontrado
    carpeta_procesados: Path
    carpeta_datos: Path
    usuarios: int = 1
    escritura_real_activada: bool = False
    ia_externa_activada: bool = False
    avisos: list[str] = field(default_factory=list)

    @property
    def copias(self) -> Path:
        return self.carpeta_datos / "copias"

    @property
    def diario(self) -> Path:
        return self.carpeta_datos / "registro_lotes.jsonl"

    @property
    def maestros(self) -> Path:
        return self.carpeta_datos / "maestros.yaml"


# ------------------------------------------------------------------ carpetas del sistema
def desktop_dir() -> Path:
    """Escritorio del usuario. En Windows se pregunta al sistema (también cuando el
    escritorio está en OneDrive o en otra unidad)."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            import uuid

            guid = uuid.UUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641")  # FOLDERID_Desktop
            buf = ctypes.c_wchar_p()
            g = (ctypes.c_byte * 16).from_buffer_copy(guid.bytes_le)
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(buf)) == 0:
                p = Path(buf.value)
                ctypes.windll.ole32.CoTaskMemFree(buf)
                return p
        except Exception:  # noqa: BLE001 – se prueban las rutas habituales
            pass
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    for c in (home / "Desktop", home / "Escritorio", home / "OneDrive" / "Desktop", home / "OneDrive" / "Escritorio"):
        if c.is_dir():
            return c
    return home / "Desktop"


def local_data_dir() -> Path:
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"])
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def user_settings_path() -> Path:
    if os.environ.get("HJ_ARCHIVO_AJUSTES"):
        return Path(os.environ["HJ_ARCHIVO_AJUSTES"])
    return local_data_dir() / "HJArchivo" / "ajustes.yaml"


def _expand(s: str) -> Path:
    s = s.replace("{ESCRITORIO}", str(desktop_dir())).replace("{DATOS_LOCALES}", str(local_data_dir()))
    if os.name != "nt" and "\\" in s:
        # Fuera de Windows (pruebas) las rutas «C:\...» se interpretan como relativas.
        return Path(*PureWindowsPath(s).parts)
    return Path(s)


def find_cronologico(folder: Path, name: str, exts: list[str]) -> tuple[Path | None, list[str]]:
    """Busca «HNOS2026.ods» / «HNOS2026.xlsx» en la carpeta (sin distinguir mayúsculas)."""
    if not folder.is_dir():
        return None, [f"No existe la carpeta del archivo cronológico: {folder}"]
    found = sorted(p for p in folder.iterdir()
                   if p.is_file() and p.stem.lower() == name.lower() and p.suffix.lower() in exts
                   and not p.name.startswith((".~lock", "~$")))
    if not found:
        return None, [f"No se encuentra {name} ({' o '.join(exts)}) en {folder}"]
    if len(found) > 1:
        return None, [f"Hay más de un {name} en {folder}: {', '.join(p.name for p in found)}. "
                      "Indique cuál usar en los ajustes"]
    return found[0], []


# ------------------------------------------------------------------ carga y guardado
def load_settings(defaults_path: Path | None = None, user_path: Path | None = None) -> Settings:
    defaults = yaml.safe_load((defaults_path or CONFIG_DIR / "instalacion.yaml").read_text(encoding="utf-8")) or {}
    user_path = user_path or user_settings_path()
    user = yaml.safe_load(user_path.read_text(encoding="utf-8")) if user_path.exists() else {}
    data = dict(defaults)
    for k, v in (user or {}).items():  # un bloque cambiado en parte conserva el resto
        data[k] = {**data[k], **v} if isinstance(v, dict) and isinstance(data.get(k), dict) else v
    warnings: list[str] = []
    ac = data.get("archivo_cronologico")
    if isinstance(ac, dict):
        path, warnings = find_cronologico(_expand(ac["carpeta"]), ac["nombre"], [e.lower() for e in ac["extensiones"]])
    else:
        path = _expand(ac) if ac else None
        if path and not path.is_file():
            warnings.append(f"No se encuentra el archivo cronológico: {path}")
    return Settings(
        carpeta_escaner=_expand(data["carpeta_escaner"]),
        archivo_cronologico=path,
        carpeta_procesados=_expand(data["carpeta_procesados"]),
        carpeta_datos=_expand(data["carpeta_datos"]),
        usuarios=int(data.get("usuarios", 1)),
        escritura_real_activada=bool(data.get("escritura_real_activada", False)),
        ia_externa_activada=bool(data.get("ia_externa_activada", False)),
        avisos=warnings,
    )


def save_user_settings(changes: dict, user_path: Path | None = None) -> Path:
    """Guarda solo los ajustes cambiados por el usuario (el resto sigue por defecto)."""
    user_path = user_path or user_settings_path()
    cur = yaml.safe_load(user_path.read_text(encoding="utf-8")) if user_path.exists() else {}
    cur = {**(cur or {}), **{k: (str(v) if isinstance(v, Path) else v) for k, v in changes.items()}}
    user_path.parent.mkdir(parents=True, exist_ok=True)
    user_path.write_text(yaml.safe_dump(cur, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return user_path


# ------------------------------------------------------------------ comprobación
def check_installation(s: Settings, create: bool = False) -> tuple[list[str], list[str]]:
    """(problemas, información). Con ``create`` crea las carpetas de procesados y datos."""
    problems, info = list(s.avisos), []
    if s.carpeta_escaner.is_dir():
        n = sum(1 for p in s.carpeta_escaner.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
        info.append(f"Carpeta del escáner: {s.carpeta_escaner} ({n} PDF pendientes)")
    else:
        problems.append(f"No existe la carpeta del escáner: {s.carpeta_escaner}")
    if s.archivo_cronologico:
        info.append(f"Archivo cronológico: {s.archivo_cronologico}")
        if s.archivo_cronologico.suffix.lower() not in (".ods", ".xlsx"):
            problems.append(f"Formato no admitido: {s.archivo_cronologico.suffix} (solo .ods o .xlsx)")
    for label, d in (("procesados", s.carpeta_procesados), ("datos", s.carpeta_datos)):
        if not d.exists() and create:
            d.mkdir(parents=True, exist_ok=True)
            info.append(f"Creada la carpeta de {label}: {d}")
        if d.is_dir():
            try:
                t = d / ".hj_prueba_escritura"
                t.write_text("ok")
                t.unlink()
                info.append(f"Carpeta de {label}: {d} (se puede escribir)")
            except OSError as e:
                problems.append(f"No se puede escribir en la carpeta de {label} {d}: {e}")
        else:
            problems.append(f"Falta la carpeta de {label}: {d}")
    if sys.version_info < (3, 11):
        problems.append("Se necesita Python 3.11 o posterior")
    info.append("Escritura en el archivo real: " + ("ACTIVADA" if s.escritura_real_activada
                                                    else "desactivada hasta la prueba supervisada"))
    return problems, info


def as_dict(s: Settings) -> dict:
    d = asdict(s)
    return {k: (str(v) if isinstance(v, Path) else v) for k, v in d.items()}
