"""Borra las notas sueltas de la columna A (filas sin registro en B–Z) del archivo
cronológico, con copia de seguridad, verificación y diario del texto borrado.

    python tools/borrar_notas_columna_a.py <cronologico.ods> [--datos datos]
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hj_archivo.spreadsheet.ods_writer import clear_stray_a_notes  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("archivo", type=Path)
ap.add_argument("--datos", type=Path, default=ROOT / "datos")
a = ap.parse_args()
res = clear_stray_a_notes(a.archivo, a.datos / "copias", a.datos / "registro_lotes.jsonl")
print(f"Notas borradas: {len(res.rows)} (filas {res.rows[0]}–{res.rows[-1]})")
print(f"Copia de seguridad: {res.backup}")
