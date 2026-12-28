"""Prueba supervisada de registro: procesa escaneos y los añade a una COPIA del
archivo cronológico. Nunca escribe en el archivo original.

    python tools/registro_prueba.py <cronologico.ods> <escaneo.pdf> [...] [--forzar]

Muestra la fila propuesta (26 columnas) con el estado y el origen de cada dato. Si hay
datos pendientes o dudosos no escribe, salvo con --forzar (solo para pruebas: deja las
celdas pendientes vacías).
"""
import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hj_archivo.mapping import blocking_issues, build_row, load_mapping, row_to_cells  # noqa: E402
from hj_archivo.masters import load_masters  # noqa: E402
from hj_archivo.pipeline import process_file  # noqa: E402
from hj_archivo.reader import sha256_file  # noqa: E402
from hj_archivo.spreadsheet.ods_writer import append_rows  # noqa: E402

MARK = {"ok": " ", "dudoso": "?", "pendiente": "·", "contradictorio": "!"}

ap = argparse.ArgumentParser()
ap.add_argument("cronologico", type=Path)
ap.add_argument("escaneos", type=Path, nargs="+")
ap.add_argument("--forzar", action="store_true")
ap.add_argument("--datos", type=Path, default=ROOT / "datos")
a = ap.parse_args()

original_sha = sha256_file(a.cronologico)
cfg, masters = load_mapping(), load_masters()
rows, sources, blocked = [], [], False
for scan in a.escaneos:
    for doc in process_file(scan):
        row = build_row(doc, cfg, masters=masters)
        print(f"\n=== {scan.name} · formato {doc.format_id} · páginas {doc.pages}")
        for w in doc.warnings:
            print(f"  aviso: {w}")
        for letter, fv in row.items():
            src = fv.source.value if fv.source else "-"
            print(f"  {MARK[fv.status.value]} {letter} {str(fv.value if fv.value is not None else ''):55.55} [{src}]")
        issues = blocking_issues(row)
        if issues:
            blocked = True
            print("  Pendiente de revisión:")
            for i in issues:
                print(f"    - {i}")
        rows.append(row_to_cells(row, cfg))
        sources.append({"archivo": scan.name, "sha256": doc.file_sha256})

if blocked and not a.forzar:
    print("\nNo se escribe: hay datos pendientes de revisión (use --forzar solo en pruebas).")
    sys.exit(1)

dest_dir = a.datos / "pruebas"
dest_dir.mkdir(parents=True, exist_ok=True)
copy = dest_dir / f"{a.cronologico.stem}_PRUEBA_{datetime.now():%Y%m%d_%H%M%S}{a.cronologico.suffix}"
shutil.copy2(a.cronologico, copy)
res = append_rows(copy, rows, a.datos / "copias", a.datos / "registro_lotes.jsonl", sources)
assert sha256_file(a.cronologico) == original_sha, "¡El original ha cambiado!"
print(f"\nEscrito en la COPIA {copy}")
print(f"Filas: {res.rows} · lote {res.batch_id} · copia de seguridad {res.backup}")
for w in res.warnings:
    print(f"  aviso: {w}")
print("Original sin cambios (huella verificada).")
