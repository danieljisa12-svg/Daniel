"""Escritura segura y recuperable en el archivo cronológico (ODS).

Garantías:

* Solo se modifican las celdas A–Z de las filas nuevas; cada celda conserva su estilo
  (las filas vacías del archivo real ya vienen formateadas). Cabeceras, filtros,
  estilos, otras hojas y el resto de filas quedan idénticos; se verifica después.
* Antes de escribir: archivo no bloqueado, cabeceras exactas, siguiente fila libre
  calculada sobre B–Z, filas destino vacías (también A), DI no registrados ya.
* Se escribe en un archivo temporal de la misma carpeta, se verifica releyéndolo, se
  hace copia de seguridad del original y se sustituye de forma atómica. Si algo falla
  el original queda intacto.
* Cada lote queda en un diario (JSON por línea) con las huellas antes/después, la copia
  y las filas, para no registrar dos veces tras un reinicio y poder revertirlo.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from lxml import etree

from .. import schema
from ..reader import sha256_file
from .inspect import NS, read_ods

T = "{%s}" % NS["table"]
O = "{%s}" % NS["office"]
TX = "{%s}" % NS["text"]
COLS = [c.letter for c in schema.COLUMNS]


class WriteError(RuntimeError):
    pass


class FileLocked(WriteError):
    pass


class DuplicateDI(WriteError):
    pass


@dataclass
class CellValue:
    value: object
    kind: str = "texto"  # texto | numero | fecha


@dataclass
class WriteResult:
    batch_id: str
    rows: list[int]
    sha_before: str
    sha_after: str
    backup: str
    warnings: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ bloqueo
def lock_reason(path: Path) -> str | None:
    """Motivo por el que el archivo parece abierto para edición, o None."""
    lo = path.with_name(f".~lock.{path.name}#")
    if lo.exists():
        return f"LibreOffice lo tiene abierto (existe {lo.name})"
    ms = path.with_name(f"~${path.name}")
    if ms.exists():
        return f"Excel lo tiene abierto (existe {ms.name})"
    try:
        with open(path, "r+b"):
            pass
    except PermissionError:
        return "El sistema no permite abrirlo para escritura (¿abierto en otro programa?)"
    return None


# ------------------------------------------------------------------ XML
def _rows_of(table) -> list:
    return [r for r in table.iter(T + "table-row")]


def _materialize(elems: list, attr: str, target: int):
    """Devuelve el elemento que ocupa la posición ``target`` (0-based), separando el
    bloque repetido que lo contiene en «antes / él / después» si hace falta."""
    pos = 0
    for el in elems:
        rep = int(el.get(attr, "1"))
        if pos <= target < pos + rep:
            if rep == 1:
                return el
            before, after = target - pos, pos + rep - target - 1
            parent = el.getparent()
            idx = parent.index(el)
            new = []
            if before:
                b = _clone(el)
                _set_rep(b, attr, before)
                new.append(b)
            me = _clone(el)
            _set_rep(me, attr, 1)
            new.append(me)
            if after:
                a = _clone(el)
                _set_rep(a, attr, after)
                new.append(a)
            parent.remove(el)
            for k, n in enumerate(new):
                parent.insert(idx + k, n)
            return me
        pos += rep
    raise WriteError(f"Posición {target + 1} fuera de la hoja")


def _clone(el):
    return etree.fromstring(etree.tostring(el))


def _set_rep(el, attr: str, n: int) -> None:
    if n == 1:
        el.attrib.pop(attr, None)
    else:
        el.set(attr, str(n))


def _row_cells(row) -> list:
    return [c for c in row if c.tag in (T + "table-cell", T + "covered-table-cell")]


def _cell_is_empty(c) -> bool:
    return c.get(O + "value-type") is None and c.get(T + "formula") is None and not "".join(c.itertext()).strip()


def _number_text(value) -> str | None:
    """Texto numérico sin notación científica, o None si no es un número seguro."""
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        return None
    if not d.is_finite():
        return None
    s = format(d.normalize(), "f")
    if isinstance(value, str) and (value.startswith("0") and len(value) > 1 and "." not in value):
        return None  # cero inicial: debe ir como texto
    if len(s.replace(".", "").replace("-", "")) > 15:
        return None  # más de 15 cifras: se perdería precisión como número
    return s


def _set_cell(cell, cv: CellValue) -> str | None:
    """Escribe el valor conservando el estilo. Devuelve un aviso si cambia el tipo."""
    for a in list(cell.attrib):
        if a.startswith(O) or a == T + "formula":
            del cell.attrib[a]
    for ch in list(cell):
        cell.remove(ch)
    warn = None
    kind = cv.kind
    if kind == "numero":
        num = _number_text(cv.value)
        if num is None:
            warn = f"{cv.value!r} no es un número seguro: se escribe como texto"
            kind = "texto"
        else:
            cell.set(O + "value-type", "float")
            cell.set(O + "value", num)
            p = etree.SubElement(cell, TX + "p")
            p.text = num
            return warn
    if kind == "fecha":
        if not isinstance(cv.value, date):
            raise WriteError(f"Fecha no válida: {cv.value!r}")
        cell.set(O + "value-type", "date")
        cell.set(O + "date-value", cv.value.strftime("%Y-%m-%dT00:00:00"))
        p = etree.SubElement(cell, TX + "p")
        p.text = cv.value.strftime("%d/%m/%Y")
        return warn
    cell.set(O + "value-type", "string")
    p = etree.SubElement(cell, TX + "p")
    p.text = str(cv.value)
    return warn


# Las notas sueltas de la columna A (sin datos en B–Z) son observaciones antiguas de la
# empresa: pidió ignorarlas y borrarlas (2026-12-29).
ALLOW_STRAY_A = True


def _clear_cell(cell) -> None:
    for a in list(cell.attrib):
        if a.startswith(O) or a == T + "formula":
            del cell.attrib[a]
    for ch in list(cell):
        cell.remove(ch)


def clear_stray_a_notes(path: str | Path, backup_dir: str | Path, journal: str | Path) -> WriteResult:
    """Borra las notas sueltas de la columna A (filas sin datos en B–Z).

    Conserva el formato de cada celda; copia de seguridad, verificación (solo cambian
    esas celdas A) y diario con el texto borrado, como en cualquier escritura.
    """
    path, backup_dir, journal = Path(path), Path(backup_dir), Path(journal)
    reason = lock_reason(path)
    if reason:
        raise FileLocked(reason)
    sha_before = sha256_file(path)
    sheet = next(s for s in read_ods(path) if s.name == schema.SHEET_NAME)
    targets = [n for n in range(schema.FIRST_DATA_ROW, len(sheet.rows) + 1)
               if sheet.rows[n - 1] and (sheet.rows[n - 1][0].value not in (None, "")
                                         or sheet.rows[n - 1][0].value_type is not None)
               and not any((c.value not in (None, "")) or c.formula for c in sheet.rows[n - 1][1:26])]
    if not targets:
        raise WriteError("No hay notas sueltas en la columna A")
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        payload = {i.filename: z.read(i.filename) for i in infos}
    root = etree.fromstring(payload["content.xml"])
    table = next(t for t in root.iter(T + "table") if t.get(T + "name") == schema.SHEET_NAME)
    cleared = []
    for n in targets:
        row_el = _materialize(_rows_of(table), T + "number-rows-repeated", n - 1)
        cell = _materialize(_row_cells(row_el), T + "number-columns-repeated", 0)
        cleared.append({"celda": f"A{n}", "texto": "".join(cell.itertext())})
        _clear_cell(cell)
    payload["content.xml"] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".hj_tmp_", suffix=".ods", dir=path.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp, "w") as out:
            for i in infos:
                zi = zipfile.ZipInfo(i.filename, date_time=i.date_time)
                zi.compress_type = i.compress_type
                zi.external_attr = i.external_attr
                out.writestr(zi, payload[i.filename])
        # Verificación: idéntico salvo las celdas A borradas (mismo estilo, sin valor).
        a, b = read_ods(path), read_ods(tmp)
        tset = set(targets)
        for sa, sb in zip(a, b):
            for i in range(max(len(sa.rows), len(sb.rows))):
                ra_ = sa.rows[i] if i < len(sa.rows) else []
                rb_ = sb.rows[i] if i < len(sb.rows) else []
                for j in range(max(len(ra_), len(rb_))):
                    ca = _cell_sig(ra_[j]) if j < len(ra_) else (None,) * 5
                    cb = _cell_sig(rb_[j]) if j < len(rb_) else (None,) * 5
                    if sa.name == schema.SHEET_NAME and j == 0 and (i + 1) in tset:
                        if cb[0] is not None or cb[2] != ca[2]:
                            raise WriteError(f"Verificación: A{i + 1} no quedó vacía con su formato")
                        continue
                    if ca != cb and not (ca[0] is None and cb[0] is None and ca[1] is None and cb[1] is None):
                        raise WriteError(f"Verificación: ha cambiado {sa.name}!{j + 1}/{i + 1}")
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / f"{path.stem}_{datetime.now():%Y%m%d_%H%M%S}_{sha_before[:8]}{path.suffix}"
        shutil.copy2(path, backup)
        if sha256_file(backup) != sha_before:
            raise WriteError("La copia de seguridad no coincide con el original")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    sha_after = sha256_file(path)
    bid = f"{datetime.now():%Y%m%d%H%M%S}-{uuid.uuid4().hex[:6]}"
    journal.parent.mkdir(parents=True, exist_ok=True)
    with open(journal, "a", encoding="utf-8") as f:
        f.write(json.dumps({"lote": bid, "fecha": datetime.now().isoformat(timespec="seconds"),
                            "accion": "borrar_notas_a", "archivo": str(path), "sha_antes": sha_before,
                            "sha_despues": sha_after, "copia": str(backup), "notas_a_borradas": cleared},
                           ensure_ascii=False) + "\n")
    return WriteResult(bid, targets, sha_before, sha_after, str(backup))


# ------------------------------------------------------------------ lectura de estado
def existing_records(path: Path) -> tuple[int, set[str]]:
    """(siguiente fila libre según B–Z, DI ya registrados en D)."""
    sheet = next(s for s in read_ods(path) if s.name == schema.SHEET_NAME)
    last = schema.FIRST_DATA_ROW - 1
    dis = set()
    for n in range(schema.FIRST_DATA_ROW, len(sheet.rows) + 1):
        r = sheet.rows[n - 1]
        if any((c.value not in (None, "")) or c.formula for c in r[1:26]):
            last = n
            d = r[3].value if len(r) > 3 else None
            if d:
                dis.add(normalize_di(d))
    return last + 1, dis


def next_numero(path: Path) -> int:
    """Siguiente número correlativo de la columna A (NUMERO).

    Se cuentan los registros (filas con datos en B–Z). Si alguno ya tiene número en A,
    se continúa desde el mayor; si no, el número es la posición del registro
    (1.º registro = 1). Las notas sueltas de A sin registro no cuentan.
    """
    sheet = next(s for s in read_ods(path) if s.name == schema.SHEET_NAME)
    count, best = 0, 0
    for n in range(schema.FIRST_DATA_ROW, len(sheet.rows) + 1):
        r = sheet.rows[n - 1]
        if not any((c.value not in (None, "")) or c.formula for c in r[1:26]):
            continue
        count += 1
        a = r[0].value if r else None
        if a not in (None, "") and str(a).strip().isdigit():
            best = max(best, int(str(a).strip()))
    return max(best, count) + 1


def normalize_di(s: str) -> str:
    s = "".join(ch for ch in str(s).upper() if ch.isalnum())
    return s[2:] if s.startswith("DI") else s


# ------------------------------------------------------------------ escritura
def append_rows(path: str | Path, rows: list[dict[str, CellValue]], backup_dir: str | Path,
                journal: str | Path, sources: list[dict] | None = None,
                expected_sha: str | None = None, numerar: bool = True) -> WriteResult:
    """Añade ``rows`` (columna → CellValue) tras el último registro.

    ``numerar``: asigna el número correlativo de la columna A en el momento de
    escribir (calculado sobre el archivo tal como está ahora).

    ``expected_sha``: si se indica, la huella actual del archivo debe coincidir (el
    archivo no ha cambiado desde que el usuario revisó el lote).
    """
    path = Path(path)
    backup_dir, journal = Path(backup_dir), Path(journal)
    sources = sources or [{} for _ in rows]
    if not rows:
        raise WriteError("Lote vacío")
    reason = lock_reason(path)
    if reason:
        raise FileLocked(reason)
    sha_before = sha256_file(path)
    if expected_sha and expected_sha != sha_before:
        raise WriteError("El archivo ha cambiado desde la revisión: vuelva a revisar el lote")

    # Duplicados: contra el archivo y dentro del propio lote.
    next_row, dis = existing_records(path)
    if numerar:
        base = next_numero(path)
        rows = [{**r, "A": CellValue(str(base + i), "numero")} for i, r in enumerate(rows)]
    seen = set()
    for r in rows:
        d = r.get("D")
        if d is None or d.value in (None, ""):
            raise WriteError("Fila sin DI: no se puede registrar")
        k = normalize_di(d.value)
        if k in dis:
            raise DuplicateDI(f"El DI {d.value} ya está en el archivo cronológico")
        if k in seen:
            raise DuplicateDI(f"El DI {d.value} está dos veces en el lote")
        seen.add(k)

    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        payload = {i.filename: z.read(i.filename) for i in infos}
    root = etree.fromstring(payload["content.xml"])
    table = next((t for t in root.iter(T + "table") if t.get(T + "name") == schema.SHEET_NAME), None)
    if table is None:
        raise WriteError(f"No existe la hoja {schema.SHEET_NAME}")

    before = read_ods(path)
    sheet = next(s for s in before if s.name == schema.SHEET_NAME)
    hdr = [c.value for c in sheet.rows[schema.HEADER_ROW - 1][:26]]
    problems = schema.compare_headers(hdr)
    if problems:
        raise WriteError("Las cabeceras no coinciden: " + "; ".join(problems))

    warnings: list[str] = []
    cleared: list[dict] = []
    target_rows = list(range(next_row, next_row + len(rows)))
    for n, data in zip(target_rows, rows):
        row_el = _materialize(_rows_of(table), T + "number-rows-repeated", n - 1)
        cells = _row_cells(row_el)
        for letter in COLS:
            cell = _materialize(cells, T + "number-columns-repeated", schema.column_index(letter))
            cells = _row_cells(row_el)
            if not _cell_is_empty(cell):
                if letter == "A" and ALLOW_STRAY_A:
                    # Nota suelta de la empresa en A (sin registro en B–Z): la empresa
                    # pidió ignorarlas y borrarlas. Se apunta en el diario lo que había.
                    cleared.append({"celda": f"A{n}", "texto": "".join(cell.itertext())})
                    _clear_cell(cell)
                else:
                    raise WriteError(f"La celda {letter}{n} no está vacía: no se sobrescribe")
            cv = data.get(letter)
            if cv is not None and cv.value not in (None, ""):
                w = _set_cell(cell, cv)
                if w:
                    warnings.append(f"{letter}{n}: {w}")

    payload["content.xml"] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    # Archivo temporal en la misma carpeta (sustitución atómica en el mismo disco).
    fd, tmp_name = tempfile.mkstemp(prefix=".hj_tmp_", suffix=".ods", dir=path.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp, "w") as out:
            for i in infos:  # mismo orden; «mimetype» primero y sin comprimir
                zi = zipfile.ZipInfo(i.filename, date_time=i.date_time)
                zi.compress_type = i.compress_type
                zi.external_attr = i.external_attr
                out.writestr(zi, payload[i.filename])
        verify_append(path, tmp, target_rows, rows)

        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / f"{path.stem}_{datetime.now():%Y%m%d_%H%M%S}_{sha_before[:8]}{path.suffix}"
        shutil.copy2(path, backup)
        if sha256_file(backup) != sha_before:
            raise WriteError("La copia de seguridad no coincide con el original")
        if lock_reason(path):
            raise FileLocked("El archivo se ha abierto durante la escritura")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise

    sha_after = sha256_file(path)
    batch_id = f"{datetime.now():%Y%m%d%H%M%S}-{uuid.uuid4().hex[:6]}"
    entry = {"lote": batch_id, "fecha": datetime.now().isoformat(timespec="seconds"), "accion": "registrar",
             "archivo": str(path), "sha_antes": sha_before, "sha_despues": sha_after, "copia": str(backup),
             "filas": [{"fila": n, "di": r["D"].value, **s} for n, r, s in zip(target_rows, rows, sources)],
             "avisos": warnings, "notas_a_borradas": cleared}
    journal.parent.mkdir(parents=True, exist_ok=True)
    with open(journal, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    return WriteResult(batch_id, target_rows, sha_before, sha_after, str(backup), warnings)


def _cell_sig(c) -> tuple:
    return (c.value, c.value_type, c.style, c.formula, c.raw_value)


def verify_append(original: Path, new: Path, target_rows: list[int], rows: list[dict[str, CellValue]]) -> None:
    """Comprueba que el archivo nuevo solo difiere en las celdas escritas."""
    a, b = read_ods(original), read_ods(new)
    if [s.name for s in a] != [s.name for s in b]:
        raise WriteError("Verificación: han cambiado las hojas")
    with zipfile.ZipFile(original) as za, zipfile.ZipFile(new) as zb:
        for name in za.namelist():
            if name != "content.xml" and za.read(name) != zb.read(name):
                raise WriteError(f"Verificación: ha cambiado {name}")
        ra = etree.fromstring(za.read("content.xml"))
        rb = etree.fromstring(zb.read("content.xml"))
    for tag in ("automatic-styles", "font-face-decls"):
        ea, eb = ra.find(O + tag), rb.find(O + tag)
        if (ea is None) != (eb is None) or (ea is not None and etree.tostring(ea) != etree.tostring(eb)):
            raise WriteError(f"Verificación: ha cambiado {tag}")
    dra = [etree.tostring(x) for x in ra.iter(T + "database-range")]
    drb = [etree.tostring(x) for x in rb.iter(T + "database-range")]
    if dra != drb:
        raise WriteError("Verificación: han cambiado los filtros")
    targets = set(target_rows)
    for sa, sb in zip(a, b):
        n = max(len(sa.rows), len(sb.rows))
        for i in range(n):
            ra_ = sa.rows[i] if i < len(sa.rows) else []
            rb_ = sb.rows[i] if i < len(sb.rows) else []
            if sa.name == schema.SHEET_NAME and (i + 1) in targets:
                continue
            width = max(len(ra_), len(rb_))
            for j in range(width):
                ca = _cell_sig(ra_[j]) if j < len(ra_) else (None,) * 5
                cb = _cell_sig(rb_[j]) if j < len(rb_) else (None,) * 5
                empty = lambda s: s[0] is None and s[1] is None and s[3] is None  # noqa: E731
                # Filas de un bloque vacío muy repetido que el lector no expande: al
                # separarlo, la fila aparece en el nuevo archivo con el mismo estilo.
                same_empty = empty(ca) and empty(cb) and (ca[2] == cb[2] or not ra_)
                if ca != cb and not same_empty:
                    raise WriteError(f"Verificación: ha cambiado la celda {sa.name}!{j + 1}/{i + 1}")
    sheet_b = next(s for s in b if s.name == schema.SHEET_NAME)
    sheet_a = next(s for s in a if s.name == schema.SHEET_NAME)
    for n, data in zip(target_rows, rows):
        rb_ = sheet_b.rows[n - 1]
        ra_ = sheet_a.rows[n - 1] if n - 1 < len(sheet_a.rows) else None
        for letter in COLS:
            j = schema.column_index(letter)
            cv = data.get(letter)
            got = rb_[j]
            if ra_ is not None and j < len(ra_) and got.style != ra_[j].style:
                raise WriteError(f"Verificación: ha cambiado el formato de {letter}{n}")
            if cv is None or cv.value in (None, ""):
                if got.value not in (None, ""):
                    raise WriteError(f"Verificación: {letter}{n} debería estar vacía")
                continue
            want = cv.value.strftime("%d/%m/%Y") if isinstance(cv.value, date) else (
                _number_text(cv.value) if cv.kind == "numero" and _number_text(cv.value) else str(cv.value))
            if got.value != want:
                raise WriteError(f"Verificación: {letter}{n} contiene {got.value!r} en lugar de {want!r}")


# ------------------------------------------------------------------ revertir
def revert_batch(path: str | Path, journal: str | Path, batch_id: str, backup_dir: str | Path) -> WriteResult:
    """Vacía las filas de un lote (conservando su formato) si siguen intactas.

    No restaura la copia completa: así no se pierden registros añadidos después a
    mano o por otros lotes. Antes se comprueba que cada fila contiene exactamente el DI
    que se registró.
    """
    path, journal = Path(path), Path(journal)
    entries = [json.loads(x) for x in journal.read_text(encoding="utf-8").splitlines() if x.strip()]
    entry = next((e for e in entries if e["lote"] == batch_id and e["accion"] == "registrar"), None)
    if entry is None:
        raise WriteError(f"Lote {batch_id} no encontrado")
    if any(e.get("revierte") == batch_id for e in entries):
        raise WriteError(f"El lote {batch_id} ya se revirtió")
    reason = lock_reason(path)
    if reason:
        raise FileLocked(reason)
    sha_before = sha256_file(path)
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        payload = {i.filename: z.read(i.filename) for i in infos}
    root = etree.fromstring(payload["content.xml"])
    table = next(t for t in root.iter(T + "table") if t.get(T + "name") == schema.SHEET_NAME)
    for fila in entry["filas"]:
        n = fila["fila"]
        row_el = _materialize(_rows_of(table), T + "number-rows-repeated", n - 1)
        cells = _row_cells(row_el)
        d_cell = _materialize(cells, T + "number-columns-repeated", schema.column_index("D"))
        if "".join(d_cell.itertext()) != str(fila["di"]):
            raise WriteError(f"La fila {n} ya no contiene el DI {fila['di']}: no se revierte")
        for letter in COLS:
            cells = _row_cells(row_el)
            cell = _materialize(cells, T + "number-columns-repeated", schema.column_index(letter))
            for a in list(cell.attrib):
                if a.startswith(O) or a == T + "formula":
                    del cell.attrib[a]
            for ch in list(cell):
                cell.remove(ch)
    payload["content.xml"] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".hj_tmp_", suffix=".ods", dir=path.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp, "w") as out:
            for i in infos:
                zi = zipfile.ZipInfo(i.filename, date_time=i.date_time)
                zi.compress_type = i.compress_type
                zi.external_attr = i.external_attr
                out.writestr(zi, payload[i.filename])
        Path(backup_dir).mkdir(parents=True, exist_ok=True)
        backup = Path(backup_dir) / f"{path.stem}_{datetime.now():%Y%m%d_%H%M%S}_{sha_before[:8]}{path.suffix}"
        shutil.copy2(path, backup)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    sha_after = sha256_file(path)
    rid = f"{datetime.now():%Y%m%d%H%M%S}-{uuid.uuid4().hex[:6]}"
    with open(journal, "a", encoding="utf-8") as f:
        f.write(json.dumps({"lote": rid, "fecha": datetime.now().isoformat(timespec="seconds"), "accion": "revertir",
                            "revierte": batch_id, "archivo": str(path), "sha_antes": sha_before,
                            "sha_despues": sha_after, "copia": str(backup)}, ensure_ascii=False) + "\n")
    return WriteResult(rid, [f["fila"] for f in entry["filas"]], sha_before, sha_after, str(backup))
