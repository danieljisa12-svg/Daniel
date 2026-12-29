"""Base de datos local (SQLite) de escaneos, documentos y actividad.

Guarda cada escaneo por su huella SHA-256 (no se vuelve a procesar el mismo archivo), los
documentos extraídos con la fila propuesta y las correcciones del usuario, el estado de
cada uno y un registro de actividad sin datos personales innecesarios (se apunta el DI y
el archivo, no los datos del cliente).

Estados de un documento: pendiente → confirmado → registrado; o descartado.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from .models import ExtractedDocument, FieldValue, Source, Status
from .validators import Weight

SCHEMA = """
CREATE TABLE IF NOT EXISTS escaneos (
    sha256      TEXT PRIMARY KEY,
    ruta        TEXT NOT NULL,
    estado      TEXT NOT NULL,              -- procesado | error | archivado
    error       TEXT,
    procesado   TEXT NOT NULL,
    archivado   TEXT,
    ruta_archivo TEXT
);
CREATE TABLE IF NOT EXISTS documentos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    sha256      TEXT NOT NULL REFERENCES escaneos(sha256),
    paginas     TEXT NOT NULL,
    formato     TEXT,
    di          TEXT,
    extraido    TEXT NOT NULL,              -- campos leídos (JSON)
    fila        TEXT NOT NULL,              -- 26 columnas propuestas/corregidas (JSON)
    estado      TEXT NOT NULL DEFAULT 'pendiente',
    fila_hoja   INTEGER,
    lote        TEXT,
    archivo_hoja TEXT,
    creado      TEXT NOT NULL,
    actualizado TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS documentos_di ON documentos(di);
CREATE TABLE IF NOT EXISTS memoria (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    disparador  TEXT NOT NULL,              -- columna donde se busca (L, M, N)
    clave       TEXT NOT NULL,              -- texto a buscar (p. ej. CARTUJA)
    clave_norm  TEXT NOT NULL,
    columna     TEXT NOT NULL,              -- columna que se rellena
    valor       TEXT NOT NULL,
    origen      TEXT NOT NULL,              -- usuario | corrección | archivo cronológico
    creado      TEXT NOT NULL,
    actualizado TEXT NOT NULL,
    usos        INTEGER NOT NULL DEFAULT 0,
    ultimo_uso  TEXT,
    UNIQUE (disparador, clave_norm, columna)
);
CREATE TABLE IF NOT EXISTS actividad (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha   TEXT NOT NULL,
    tipo    TEXT NOT NULL,
    detalle TEXT
);
"""

ESTADOS = ("pendiente", "confirmado", "registrado", "descartado")


# ------------------------------------------------------------------ serialización
def _enc_value(v):
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, Weight):
        return {"_t": "peso", "kg": format(v.kg, "f"), "raw": v.raw, "unidad": v.unit_found, "ambiguo": v.ambiguous}
    if isinstance(v, Decimal):
        return {"_t": "dec", "v": format(v, "f")}
    if isinstance(v, date):
        return {"_t": "fecha", "v": v.isoformat()}
    return {"_t": "str", "v": str(v)}


def _dec_value(v):
    if not isinstance(v, dict):
        return v
    t = v.get("_t")
    if t == "peso":
        return Weight(Decimal(v["kg"]), v["raw"], v["unidad"], v["ambiguo"])
    if t == "dec":
        return Decimal(v["v"])
    if t == "fecha":
        return date.fromisoformat(v["v"])
    return v.get("v")


def fv_to_json(fv: FieldValue) -> dict:
    return {"value": _enc_value(fv.value), "raw": fv.raw_text, "conf": fv.confidence,
            "source": fv.source.value if fv.source else None, "page": fv.page,
            "bbox": list(fv.bbox) if fv.bbox else None, "status": fv.status.value, "notes": list(fv.notes)}


def fv_from_json(d: dict) -> FieldValue:
    return FieldValue(_dec_value(d.get("value")), d.get("raw"), float(d.get("conf") or 0.0),
                      Source(d["source"]) if d.get("source") else None, d.get("page"),
                      tuple(d["bbox"]) if d.get("bbox") else None, Status(d.get("status", "pendiente")),
                      list(d.get("notes") or []))


def fields_to_json(fields: dict[str, FieldValue]) -> str:
    return json.dumps({k: fv_to_json(v) for k, v in fields.items()}, ensure_ascii=False)


def fields_from_json(s: str) -> dict[str, FieldValue]:
    return {k: fv_from_json(v) for k, v in json.loads(s).items()}


# ------------------------------------------------------------------ acceso
@dataclass
class DocRecord:
    id: int
    sha256: str
    ruta: str
    paginas: list[int]
    formato: str | None
    di: str | None
    extraido: dict[str, FieldValue]
    fila: dict[str, FieldValue]
    estado: str
    fila_hoja: int | None
    lote: str | None
    archivo_hoja: str | None
    warnings: list[str]


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    # ---------------------------------------------------------- actividad
    def log(self, tipo: str, detalle: str = "") -> None:
        self.db.execute("INSERT INTO actividad(fecha, tipo, detalle) VALUES (?,?,?)", (_now(), tipo, detalle))
        self.db.commit()

    def activity(self, limit: int = 200) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM actividad ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

    # ---------------------------------------------------------- datos guardados
    def rules(self) -> list:
        from .memory import Rule
        return [Rule(r["id"], r["disparador"], r["clave"], r["columna"], r["valor"], r["origen"], r["usos"],
                     r["ultimo_uso"], r["creado"])
                for r in self.db.execute("SELECT * FROM memoria ORDER BY columna, clave").fetchall()]

    def save_rule(self, disparador: str, clave: str, columna: str, valor: str, origen: str,
                  rule_id: int | None = None) -> int:
        from .memory import key_norm
        now = _now()
        kn = key_norm(clave)
        if rule_id is not None:
            self.db.execute("UPDATE memoria SET disparador=?, clave=?, clave_norm=?, columna=?, valor=?, actualizado=? "
                            "WHERE id=?", (disparador, clave, kn, columna, valor, now, rule_id))
            self.db.commit()
            return rule_id
        cur = self.db.execute(
            "INSERT INTO memoria(disparador, clave, clave_norm, columna, valor, origen, creado, actualizado) "
            "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(disparador, clave_norm, columna) DO UPDATE SET "
            "clave=excluded.clave, valor=excluded.valor, origen=excluded.origen, actualizado=excluded.actualizado",
            (disparador, clave, kn, columna, valor, origen, now, now))
        self.db.commit()
        return cur.lastrowid or self.db.execute(
            "SELECT id FROM memoria WHERE disparador=? AND clave_norm=? AND columna=?", (disparador, kn, columna)
        ).fetchone()["id"]

    def delete_rule(self, rule_id: int) -> None:
        self.db.execute("DELETE FROM memoria WHERE id=?", (rule_id,))
        self.db.commit()

    def rule_used(self, ids: list[int]) -> None:
        now = _now()
        for i in ids:
            self.db.execute("UPDATE memoria SET usos=usos+1, ultimo_uso=? WHERE id=?", (now, i))
        self.db.commit()

    # ---------------------------------------------------------- escaneos
    def scan_known(self, sha: str) -> bool:
        return self.db.execute("SELECT 1 FROM escaneos WHERE sha256=?", (sha,)).fetchone() is not None

    def scan_state(self, sha: str) -> str | None:
        r = self.db.execute("SELECT estado FROM escaneos WHERE sha256=?", (sha,)).fetchone()
        return r["estado"] if r else None

    def add_scan(self, sha: str, ruta: str, docs: list[ExtractedDocument], rows: list[dict[str, FieldValue]]) -> list[int]:
        now = _now()
        self.db.execute("INSERT OR REPLACE INTO escaneos(sha256, ruta, estado, error, procesado) VALUES (?,?,?,?,?)",
                        (sha, ruta, "procesado", None, now))
        ids = []
        for d, row in zip(docs, rows):
            di = d.fields.get("di").value if d.fields.get("di") else None
            extra = dict(d.fields)
            extra["_avisos"] = FieldValue(None, notes=list(d.warnings))
            cur = self.db.execute(
                "INSERT INTO documentos(sha256, paginas, formato, di, extraido, fila, estado, creado, actualizado) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (sha, json.dumps(d.pages), d.format_id, str(di) if di else None, fields_to_json(extra),
                 fields_to_json(row), "pendiente", now, now))
            ids.append(cur.lastrowid)
        self.db.commit()
        self.log("procesado", f"{Path(ruta).name}: {len(docs)} documento(s)")
        return ids

    def scan_error(self, sha: str, ruta: str, error: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO escaneos(sha256, ruta, estado, error, procesado) VALUES (?,?,?,?,?)",
                        (sha, ruta, "error", error[:500], _now()))
        self.db.commit()
        self.log("error", f"{Path(ruta).name}: {error[:200]}")

    def forget_scan(self, sha: str) -> None:
        """Permite volver a procesar un escaneo con error."""
        self.db.execute("DELETE FROM escaneos WHERE sha256=? AND estado='error'", (sha,))
        self.db.commit()

    def errors(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM escaneos WHERE estado='error' ORDER BY procesado DESC").fetchall()

    def mark_archived(self, sha: str, dest: str) -> None:
        self.db.execute("UPDATE escaneos SET estado='archivado', archivado=?, ruta_archivo=? WHERE sha256=?",
                        (_now(), dest, sha))
        self.db.commit()
        self.log("archivado", Path(dest).name)

    # ---------------------------------------------------------- documentos
    def _rec(self, r: sqlite3.Row) -> DocRecord:
        extra = fields_from_json(r["extraido"])
        warn = extra.pop("_avisos", FieldValue()).notes
        ruta = self.db.execute("SELECT ruta FROM escaneos WHERE sha256=?", (r["sha256"],)).fetchone()
        return DocRecord(r["id"], r["sha256"], ruta["ruta"] if ruta else "", json.loads(r["paginas"]), r["formato"],
                         r["di"], extra, fields_from_json(r["fila"]), r["estado"], r["fila_hoja"], r["lote"],
                         r["archivo_hoja"], warn)

    def documents(self, estados: tuple[str, ...] = ESTADOS) -> list[DocRecord]:
        q = f"SELECT * FROM documentos WHERE estado IN ({','.join('?' * len(estados))}) ORDER BY id"
        return [self._rec(r) for r in self.db.execute(q, estados).fetchall()]

    def document(self, doc_id: int) -> DocRecord:
        return self._rec(self.db.execute("SELECT * FROM documentos WHERE id=?", (doc_id,)).fetchone())

    def save_row(self, doc_id: int, row: dict[str, FieldValue]) -> None:
        di = row.get("D").value if row.get("D") else None
        self.db.execute("UPDATE documentos SET fila=?, di=?, actualizado=? WHERE id=?",
                        (fields_to_json(row), str(di) if di else None, _now(), doc_id))
        self.db.commit()

    def set_state(self, doc_id: int, estado: str, **extra) -> None:
        if estado not in ESTADOS:
            raise ValueError(estado)
        sets, vals = ["estado=?", "actualizado=?"], [estado, _now()]
        for k in ("fila_hoja", "lote", "archivo_hoja"):
            if k in extra:
                sets.append(f"{k}=?")
                vals.append(extra[k])
        self.db.execute(f"UPDATE documentos SET {', '.join(sets)} WHERE id=?", (*vals, doc_id))
        self.db.commit()

    def di_in_use(self, di: str, exclude_id: int | None = None) -> list[DocRecord]:
        """Otros documentos con el mismo DI (no descartados)."""
        from .spreadsheet.ods_writer import normalize_di

        key = normalize_di(di)
        out = []
        for r in self.db.execute("SELECT * FROM documentos WHERE estado != 'descartado' AND di IS NOT NULL").fetchall():
            if r["id"] != exclude_id and normalize_di(r["di"]) == key:
                out.append(self._rec(r))
        return out

    def batch_docs(self, lote: str) -> list[DocRecord]:
        return [self._rec(r) for r in self.db.execute("SELECT * FROM documentos WHERE lote=?", (lote,)).fetchall()]

    def docs_of_scan(self, sha: str) -> list[DocRecord]:
        return [self._rec(r) for r in self.db.execute("SELECT * FROM documentos WHERE sha256=?", (sha,)).fetchall()]
