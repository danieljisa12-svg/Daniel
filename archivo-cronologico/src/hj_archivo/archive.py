"""Archivo de los originales ya registrados.

El PDF escaneado se MUEVE a ``carpeta_procesados/AAAA/MM/`` (por la fecha de traslado del
DI o, si no se conoce, la de hoy). Nunca se borra: primero se copia, se comprueba que la
copia es idéntica (huella SHA-256) y solo entonces se quita de la carpeta del escáner. Si
ya existe un archivo con el mismo nombre, se añade «_2», «_3»… sin sobrescribir.
"""
from __future__ import annotations

import os
import shutil
from datetime import date
from pathlib import Path

from .reader import sha256_file


class ArchiveError(RuntimeError):
    pass


def archive_original(src: str | Path, dest_root: str | Path, when: date | None = None,
                     expected_sha: str | None = None) -> Path:
    src, dest_root = Path(src), Path(dest_root)
    if not src.is_file():
        raise ArchiveError(f"No existe el original: {src}")
    sha = sha256_file(src)
    if expected_sha and sha != expected_sha:
        raise ArchiveError("El original ha cambiado desde que se procesó: no se archiva")
    when = when or date.today()
    folder = dest_root / f"{when:%Y}" / f"{when:%m}"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / src.name
    k = 2
    while dest.exists():
        if sha256_file(dest) == sha:
            # Ya archivado antes (mismo contenido): se deja el original donde está.
            raise ArchiveError(f"Ya existe una copia idéntica en {dest}; el original no se mueve")
        dest = folder / f"{src.stem}_{k}{src.suffix}"
        k += 1
    tmp = dest.with_name(f".{dest.name}.copiando")
    shutil.copy2(src, tmp)
    if sha256_file(tmp) != sha:
        tmp.unlink(missing_ok=True)
        raise ArchiveError("La copia no coincide con el original: no se archiva")
    os.replace(tmp, dest)
    src.unlink()  # el original ya está, idéntico, en la carpeta de procesados
    return dest
