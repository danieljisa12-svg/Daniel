"""Escritura segura en el archivo cronológico, sea .ods (LibreOffice) o .xlsx (Excel).

Elige el módulo según la extensión; ambos ofrecen las mismas garantías y funciones.
"""
from __future__ import annotations

from pathlib import Path

from . import ods_writer, xlsx_writer
from .ods_writer import CellValue, DuplicateDI, FileLocked, WriteError, WriteResult, lock_reason, normalize_di  # noqa: F401

SUPPORTED = (".ods", ".xlsx")


def _mod(path):
    ext = Path(path).suffix.lower()
    if ext == ".ods":
        return ods_writer
    if ext == ".xlsx":
        return xlsx_writer
    raise WriteError(f"Formato de archivo no admitido: {ext} (solo .ods o .xlsx)")


def append_rows(path, rows, backup_dir, journal, sources=None, expected_sha=None, numerar=True) -> WriteResult:
    return _mod(path).append_rows(path, rows, backup_dir, journal, sources, expected_sha, numerar=numerar)


def revert_batch(path, journal, batch_id, backup_dir) -> WriteResult:
    return _mod(path).revert_batch(path, journal, batch_id, backup_dir)


def clear_stray_a_notes(path, backup_dir, journal) -> WriteResult:
    return _mod(path).clear_stray_a_notes(path, backup_dir, journal)


def existing_records(path) -> tuple[int, set[str]]:
    return _mod(path).existing_records(Path(path))


def next_numero(path) -> int:
    return _mod(path).next_numero(Path(path))
