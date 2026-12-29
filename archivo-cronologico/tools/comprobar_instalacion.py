"""Comprueba (y, con --crear, prepara) la instalación en el equipo de la empresa.

    python tools/comprobar_instalacion.py [--crear]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hj_archivo.settings import check_installation, load_settings, user_settings_path  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--crear", action="store_true", help="crear las carpetas de procesados y datos")
a = ap.parse_args()
s = load_settings()
problems, info = check_installation(s, create=a.crear)
print(f"Ajustes del equipo: {user_settings_path()}")
for i in info:
    print("  ✓", i)
for p in problems:
    print("  ✗", p)
sys.exit(1 if problems else 0)
