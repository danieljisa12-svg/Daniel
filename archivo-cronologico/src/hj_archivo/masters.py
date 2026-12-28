"""Maestros importados de registros ya verificados del archivo cronológico.

La especificación permite importar información verificada del archivo cronológico.
Se extraen:

* ``destinos``: instalaciones de destino (Q–T) por NIF, tal como la empresa las
  escribe (p. ej. «ARECOSUR», «B-92198522», «G04/G05»).
* ``ler_descripciones``: descripción usada en F para cada código LER (E).
* ``operador``: valores de G–K (siempre Hermanos Jiménez).
* ``origenes``: productores (L–P) por NIF, solo como sugerencia: una empresa puede
  tener varias obras con direcciones y NIMA distintos, así que nunca se completan
  automáticamente la dirección ni el NIMA a partir del nombre.

El archivo resultante contiene datos de clientes y se guarda en ``datos/`` (excluido de
Git). Nada se aprende de correcciones sin confirmación: solo se importa lo que ya
está registrado en el archivo cronológico.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import yaml

from . import schema
from .reader import sha256_file
from .spreadsheet.inspect import read_ods, read_xlsx

DATA_DIR = Path(__file__).resolve().parents[2] / "datos"
DEFAULT_PATH = DATA_DIR / "maestros.yaml"


def nif_key(s: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def _cell_str(c) -> str | None:
    if c is None or c.value in (None, ""):
        return None
    return c.value.strip()


def import_from_spreadsheet(path: str | Path) -> dict:
    path = Path(path)
    if path.suffix.lower() == ".ods":
        sheets = read_ods(path)
    else:
        sheets, _ = read_xlsx(path)
    sheet = next(s for s in sheets if s.name == schema.SHEET_NAME)
    destinos: dict[str, dict] = {}
    dest_count: Counter = Counter()
    origenes: dict[str, list] = defaultdict(list)
    ler: dict[str, Counter] = defaultdict(Counter)
    operador: Counter = Counter()
    n_rows = 0
    for n in range(schema.FIRST_DATA_ROW, len(sheet.rows) + 1):
        r = sheet.rows[n - 1]
        get = {col.letter: _cell_str(r[schema.column_index(col.letter)]) if schema.column_index(col.letter) < len(r) else None
               for col in schema.COLUMNS}
        if not any(get[c] for c in "BCDEFGHIJKLMNOPQRSTUVWXY"):
            continue
        n_rows += 1
        if get["R"]:
            k = nif_key(get["R"])
            dest_count[k] += 1
            destinos.setdefault(k, {c: get[c] for c in "QRST"} | {"filas": []})
            destinos[k]["filas"].append(n)
        if get["N"]:
            entry = {c: get[c] for c in "LMNOP"}
            if entry not in [{c: e[c] for c in "LMNOP"} for e in origenes[nif_key(get["N"])]]:
                origenes[nif_key(get["N"])].append(entry | {"fila": n})
        if get["E"] and get["F"]:
            ler[re.sub(r"\D", "", get["E"])][get["F"]] += 1
        operador[tuple(get[c] for c in "GHIJK")] += 1
    op = operador.most_common(1)[0][0] if operador else (None,) * 5
    return {
        "origen": {"archivo": path.name, "sha256": sha256_file(path), "importado": datetime.now().isoformat(timespec="seconds"),
                   "registros": n_rows},
        "operador": dict(zip("GHIJK", op)),
        "destinos": destinos,
        "origenes": dict(origenes),
        "ler_descripciones": {k: dict(v) for k, v in ler.items()},
    }


def save_masters(data: dict, path: Path = DEFAULT_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


def load_masters(path: Path = DEFAULT_PATH) -> dict:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
