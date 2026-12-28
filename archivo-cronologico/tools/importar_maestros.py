"""Importa maestros (instalaciones de destino, descripciones LER…) de los registros ya
verificados del archivo cronológico. Solo lee el archivo.

    python tools/importar_maestros.py referencias/PRUEBA.ods [--salida datos/maestros.yaml]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hj_archivo.masters import DEFAULT_PATH, import_from_spreadsheet, save_masters  # noqa: E402
from hj_archivo.reader import sha256_file  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("archivo", type=Path)
ap.add_argument("--salida", type=Path, default=DEFAULT_PATH)
a = ap.parse_args()
h = sha256_file(a.archivo)
data = import_from_spreadsheet(a.archivo)
assert sha256_file(a.archivo) == h, "El archivo original ha cambiado durante la importación"
out = save_masters(data, a.salida)
print(f"Registros leídos: {data['origen']['registros']}")
print(f"Instalaciones de destino: {len(data['destinos'])} · Productores: {len(data['origenes'])} · "
      f"Códigos LER con descripción: {len(data['ler_descripciones'])}")
print(f"Guardado en {out} (fuera de Git: contiene datos de clientes)")
