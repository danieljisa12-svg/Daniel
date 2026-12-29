"""Escritura segura y recuperable en el archivo cronológico de Excel (.xlsx).

Mismas garantías que la escritura en ODS (``ods_writer``):

* Se edita directamente el XML de la hoja dentro del paquete .xlsx: solo cambian las
  celdas A–Z de las filas nuevas. Estilos, formatos, tabla y filtros, anchos, otras hojas
  y el resto de filas quedan idénticos byte a byte (no se abre y se vuelve a guardar el
  libro con otra herramienta, que es como se pierden formatos).
* Cada celda conserva su estilo (las filas vacías ya vienen con formato). Los textos se
  escriben como texto en línea (no se toca la tabla de textos compartidos); los números
  sin notación científica; las fechas como fecha de Excel con el formato de fecha de la
  columna.
* Antes: archivo no abierto (ni en Excel ni en LibreOffice), cabeceras exactas,
  siguiente fila libre según B–Z, celdas destino vacías, DI no registrados.
* Archivo temporal → verificación celda a celda → copia de seguridad → sustitución
  atómica. Si algo falla el original queda intacto. Diario de lotes y reversión.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import uuid
import zipfile
from datetime import date, datetime
from pathlib import Path, PurePosixPath

from lxml import etree

from .. import schema
from ..reader import sha256_file
from .inspect import read_xlsx
from .ods_writer import (ALLOW_STRAY_A, COLS, CellValue, DuplicateDI, FileLocked, WriteError, WriteResult,
                         _number_text, lock_reason, normalize_di)

M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
X = "{%s}" % M
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
PARSER = etree.XMLParser(huge_tree=True, remove_blank_text=False)
EXCEL_EPOCH = date(1899, 12, 30)
BUILTIN_DATE_FMTS = set(range(14, 23)) | {45, 46, 47}


# ------------------------------------------------------------------ paquete
def _sheet_part(payload: dict[str, bytes]) -> str:
    wb = etree.fromstring(payload["xl/workbook.xml"], PARSER)
    rid = None
    for sh in wb.iter(X + "sheet"):
        if sh.get("name") == schema.SHEET_NAME:
            rid = sh.get("{%s}id" % RNS)
    if rid is None:
        raise WriteError(f"No existe la hoja {schema.SHEET_NAME}")
    rels = etree.fromstring(payload["xl/_rels/workbook.xml.rels"], PARSER)
    for rel in rels:
        if rel.get("Id") == rid:
            target = rel.get("Target")
            if target.startswith("/"):
                return target.lstrip("/")
            return str(PurePosixPath("xl") / target)
    raise WriteError("No se encuentra la hoja en el paquete .xlsx")


def _date_styles(payload: dict[str, bytes]) -> set[int]:
    """Índices de estilo de celda (atributo «s») con formato de fecha."""
    if "xl/styles.xml" not in payload:
        return set()
    st = etree.fromstring(payload["xl/styles.xml"], PARSER)
    custom = {}
    nf = st.find(X + "numFmts")
    if nf is not None:
        for f in nf:
            code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", f.get("formatCode", "")).lower()
            custom[int(f.get("numFmtId"))] = bool(re.search(r"[dy]", code)) or ("m" in code and "h" not in code and "s" not in code and "0" not in code)
    out = set()
    xfs = st.find(X + "cellXfs")
    if xfs is not None:
        for i, xf in enumerate(xfs):
            fid = int(xf.get("numFmtId", "0"))
            if fid in BUILTIN_DATE_FMTS or custom.get(fid):
                out.add(i)
    return out


def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n


def _rows_index(sheet_data) -> dict[int, etree._Element]:
    return {int(r.get("r")): r for r in sheet_data.iter(X + "row") if r.get("r")}


def _get_row(sheet_data, rows: dict[int, etree._Element], n: int):
    if n in rows:
        return rows[n]
    new = etree.Element(X + "row", r=str(n))
    after = [k for k in rows if k > n]
    if after:
        rows[min(after)].addprevious(new)
    else:
        sheet_data.append(new)
    rows[n] = new
    return new


def _get_cell(row_el, ref: str):
    for c in row_el.iter(X + "c"):
        if c.get("r") == ref:
            return c
    new = etree.Element(X + "c", r=ref)
    idx = _col_index(ref)
    for c in row_el.iter(X + "c"):
        if c.get("r") and _col_index(c.get("r")) > idx:
            c.addprevious(new)
            return new
    row_el.append(new)
    return new


def _cell_empty(c, shared: list[str] | None = None) -> bool:
    """Vacía si no tiene fórmula ni valor (un texto de solo espacios cuenta como vacío)."""
    if c.find(X + "f") is not None:
        return False
    text = _cell_text(c, shared)
    return text is None or text.strip() == ""


def _clear(c) -> None:
    for ch in list(c):
        c.remove(ch)
    c.attrib.pop("t", None)


def _cell_text(c, shared: list[str] | None = None) -> str | None:
    t = c.get("t")
    if t == "inlineStr":
        is_ = c.find(X + "is")
        return "".join(is_.itertext()) if is_ is not None else None
    v = c.find(X + "v")
    if v is None:
        return None
    if t == "s" and shared is not None:
        return shared[int(v.text)]
    return v.text


def _set_value(c, cv: CellValue, date_styles: set[int], fallback_date_style: str | None) -> str | None:
    _clear(c)
    kind = cv.kind
    warn = None
    if kind == "numero":
        num = _number_text(cv.value)
        if num is None:
            warn = f"{cv.value!r} no es un número seguro: se escribe como texto"
            kind = "texto"
        else:
            etree.SubElement(c, X + "v").text = num
            return warn
    if kind == "fecha":
        if not isinstance(cv.value, date):
            raise WriteError(f"Fecha no válida: {cv.value!r}")
        s = c.get("s")
        if s is None or int(s) not in date_styles:
            if fallback_date_style is None:
                raise WriteError(f"La celda {c.get('r')} no tiene formato de fecha y no hay referencia en la columna")
            c.set("s", fallback_date_style)
        etree.SubElement(c, X + "v").text = str((cv.value - EXCEL_EPOCH).days)
        return warn
    c.set("t", "inlineStr")
    is_ = etree.SubElement(c, X + "is")
    t = etree.SubElement(is_, X + "t")
    t.text = str(cv.value)
    if t.text != t.text.strip():
        t.set(XML_SPACE, "preserve")
    return warn


# ------------------------------------------------------------------ estado del archivo
def _sheet(path: Path):
    sheets, _ = read_xlsx(path)
    for s in sheets:
        if s.name == schema.SHEET_NAME:
            return s
    raise WriteError(f"No existe la hoja {schema.SHEET_NAME}")


def _is_record(r) -> bool:
    # Una celda con solo espacios no cuenta como dato.
    return any((c.value is not None and str(c.value).strip() != "") or c.formula for c in r[1:26])


def existing_records(path: Path) -> tuple[int, set[str]]:
    sheet = _sheet(Path(path))
    last = schema.FIRST_DATA_ROW - 1
    dis = set()
    for n in range(schema.FIRST_DATA_ROW, len(sheet.rows) + 1):
        r = sheet.rows[n - 1]
        if _is_record(r):
            last = n
            if len(r) > 3 and r[3].value:
                dis.add(normalize_di(r[3].value))
    return last + 1, dis


def next_numero(path: Path) -> int:
    sheet = _sheet(Path(path))
    count, best = 0, 0
    for n in range(schema.FIRST_DATA_ROW, len(sheet.rows) + 1):
        r = sheet.rows[n - 1]
        if not _is_record(r):
            continue
        count += 1
        a = r[0].value if r else None
        if a not in (None, ""):
            try:
                f = float(a)
                if f.is_integer():
                    best = max(best, int(f))
            except ValueError:
                pass
    return max(best, count) + 1


# ------------------------------------------------------------------ edición común
def _edit(path: Path, backup_dir: Path, edit, verify) -> tuple[str, str, str]:
    """Aplica ``edit(sheet_root, payload)`` en un temporal, ``verify(orig, tmp)`` y sustituye."""
    reason = lock_reason(path)
    if reason:
        raise FileLocked(reason)
    sha_before = sha256_file(path)
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        payload = {i.filename: z.read(i.filename) for i in infos}
    part = _sheet_part(payload)
    root = etree.fromstring(payload[part], PARSER)
    edit(root, payload)
    payload[part] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".hj_tmp_", suffix=path.suffix, dir=path.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp, "w") as out:
            for i in infos:
                zi = zipfile.ZipInfo(i.filename, date_time=i.date_time)
                zi.compress_type = i.compress_type
                zi.external_attr = i.external_attr
                out.writestr(zi, payload[i.filename])
        verify(path, tmp, part)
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
    return sha_before, sha256_file(path), str(backup)


def _cells_by_ref(root) -> dict[str, bytes]:
    return {c.get("r"): etree.tostring(c) for c in root.iter(X + "c") if c.get("r")}


def _row_attrs(root) -> dict[int, dict]:
    return {int(r.get("r")): dict(r.attrib) for r in root.iter(X + "row") if r.get("r")}


def _verify_only(orig: Path, new: Path, part: str, changed_rows: set[int], cols: str = "".join(COLS)) -> tuple:
    with zipfile.ZipFile(orig) as za, zipfile.ZipFile(new) as zb:
        if za.namelist() != zb.namelist():
            raise WriteError("Verificación: han cambiado las partes del archivo")
        for name in za.namelist():
            if name != part and za.read(name) != zb.read(name):
                raise WriteError(f"Verificación: ha cambiado {name}")
        ra = etree.fromstring(za.read(part), PARSER)
        rb = etree.fromstring(zb.read(part), PARSER)
    for tag in ("cols", "mergeCells", "autoFilter", "conditionalFormatting", "dataValidations", "tableParts", "sheetViews"):
        ea, eb = ra.find(X + tag), rb.find(X + tag)
        if (ea is None) != (eb is None) or (ea is not None and etree.tostring(ea) != etree.tostring(eb)):
            raise WriteError(f"Verificación: ha cambiado {tag}")
    ca, cb = _cells_by_ref(ra), _cells_by_ref(rb)
    for ref in set(ca) | set(cb):
        n = int(re.search(r"\d+", ref).group(0))
        col = re.match(r"[A-Z]+", ref).group(0)
        if n in changed_rows and col in cols:
            continue
        if ca.get(ref) != cb.get(ref):
            raise WriteError(f"Verificación: ha cambiado la celda {ref}")
    aa, ab = _row_attrs(ra), _row_attrs(rb)
    for n in set(aa) | set(ab):
        if n in changed_rows and n not in aa:
            continue  # fila creada para el registro
        if aa.get(n) != ab.get(n):
            raise WriteError(f"Verificación: ha cambiado el formato de la fila {n}")
    import openpyxl  # el archivo resultante debe abrirse sin errores

    openpyxl.load_workbook(new, read_only=True).close()
    return ca, cb, rb


def _journal(journal: Path, entry: dict) -> None:
    journal.parent.mkdir(parents=True, exist_ok=True)
    with open(journal, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")


# ------------------------------------------------------------------ registrar
def append_rows(path: str | Path, rows: list[dict[str, CellValue]], backup_dir: str | Path,
                journal: str | Path, sources: list[dict] | None = None,
                expected_sha: str | None = None, numerar: bool = True) -> WriteResult:
    path, backup_dir, journal = Path(path), Path(backup_dir), Path(journal)
    sources = sources or [{} for _ in rows]
    if not rows:
        raise WriteError("Lote vacío")
    reason = lock_reason(path)
    if reason:
        raise FileLocked(reason)
    if expected_sha and expected_sha != sha256_file(path):
        raise WriteError("El archivo ha cambiado desde la revisión: vuelva a revisar el lote")

    sheet = _sheet(path)
    hdr = [c.value for c in sheet.rows[schema.HEADER_ROW - 1][:26]] if len(sheet.rows) >= schema.HEADER_ROW else []
    problems = schema.compare_headers(hdr)
    if problems:
        raise WriteError("Las cabeceras no coinciden: " + "; ".join(problems))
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

    target_rows = list(range(next_row, next_row + len(rows)))
    warnings: list[str] = []
    cleared: list[dict] = []
    written_styles: dict[str, str | None] = {}

    def edit(root, payload):
        date_styles = _date_styles(payload)
        shared = _shared_strings(payload)
        sd = root.find(X + "sheetData")
        idx = _rows_index(sd)
        # Estilo de fecha de referencia por columna: el del último registro o, si no, el
        # formato de fecha más usado en esa columna.
        fallback: dict[str, str] = {}
        counts: dict[str, dict[str, int]] = {}
        for n in sorted(idx):
            if n < schema.FIRST_DATA_ROW:
                continue
            for c in idx[n].iter(X + "c"):
                st_ = c.get("s")
                if st_ is not None and int(st_) in date_styles:
                    col = re.match(r"[A-Z]+", c.get("r")).group(0)
                    counts.setdefault(col, {}).setdefault(st_, 0)
                    counts[col][st_] += 1
                    if n == next_row - 1:
                        fallback[col] = st_
        for col, cs in counts.items():
            fallback.setdefault(col, max(cs, key=cs.get))
        for n, data in zip(target_rows, rows):
            row_el = _get_row(sd, idx, n)
            for letter in COLS:
                ref = f"{letter}{n}"
                c = _get_cell(row_el, ref)
                if not _cell_empty(c, shared):
                    if letter == "A" and ALLOW_STRAY_A:
                        cleared.append({"celda": ref, "texto": _cell_text(c)})
                        _clear(c)
                    else:
                        raise WriteError(f"La celda {ref} no está vacía: no se sobrescribe")
                cv = data.get(letter)
                if cv is not None and cv.value not in (None, ""):
                    w = _set_value(c, cv, date_styles, fallback.get(letter))
                    if w:
                        warnings.append(f"{ref}: {w}")
                written_styles[ref] = c.get("s")
        dim = root.find(X + "dimension")
        if dim is not None and target_rows:
            m = re.fullmatch(r"([A-Z]+)(\d+):([A-Z]+)(\d+)", dim.get("ref", ""))
            if m and int(m.group(4)) < target_rows[-1]:
                dim.set("ref", f"{m.group(1)}{m.group(2)}:{m.group(3)}{target_rows[-1]}")

    def verify(orig, new, part):
        ca, cb, rb = _verify_only(orig, new, part, set(target_rows))
        with zipfile.ZipFile(new) as z:
            shared = _shared_strings({n: z.read(n) for n in z.namelist() if n == "xl/sharedStrings.xml"})
        for n, data in zip(target_rows, rows):
            for letter in COLS:
                ref = f"{letter}{n}"
                before = etree.fromstring(ca[ref]) if ref in ca else None
                after = etree.fromstring(cb[ref])
                if before is not None and before.get("s") != after.get("s") and data.get(letter, CellValue(None)).kind != "fecha":
                    raise WriteError(f"Verificación: ha cambiado el formato de {ref}")
                cv = data.get(letter)
                got = _cell_text(after, shared)
                if cv is None or cv.value in (None, ""):
                    if got is not None and got.strip() != "":
                        raise WriteError(f"Verificación: {ref} debería estar vacía")
                    continue
                if cv.kind == "fecha":
                    want = str((cv.value - EXCEL_EPOCH).days)
                elif cv.kind == "numero" and _number_text(cv.value) is not None:
                    want = _number_text(cv.value)
                else:
                    want = str(cv.value)
                if got != want:
                    raise WriteError(f"Verificación: {ref} contiene {got!r} en lugar de {want!r}")

    sha_before, sha_after, backup = _edit(path, backup_dir, edit, verify)
    batch_id = f"{datetime.now():%Y%m%d%H%M%S}-{uuid.uuid4().hex[:6]}"
    _journal(journal, {"lote": batch_id, "fecha": datetime.now().isoformat(timespec="seconds"), "accion": "registrar",
                       "archivo": str(path), "formato": "xlsx", "sha_antes": sha_before, "sha_despues": sha_after,
                       "copia": backup,
                       "filas": [{"fila": n, "di": r["D"].value, **s} for n, r, s in zip(target_rows, rows, sources)],
                       "avisos": warnings, "notas_a_borradas": cleared})
    return WriteResult(batch_id, target_rows, sha_before, sha_after, backup, warnings)


# ------------------------------------------------------------------ revertir
def revert_batch(path: str | Path, journal: str | Path, batch_id: str, backup_dir: str | Path) -> WriteResult:
    path, journal, backup_dir = Path(path), Path(journal), Path(backup_dir)
    entries = [json.loads(x) for x in journal.read_text(encoding="utf-8").splitlines() if x.strip()]
    entry = next((e for e in entries if e["lote"] == batch_id and e["accion"] == "registrar"), None)
    if entry is None:
        raise WriteError(f"Lote {batch_id} no encontrado")
    if any(e.get("revierte") == batch_id for e in entries):
        raise WriteError(f"El lote {batch_id} ya se revirtió")
    rows_n = [f["fila"] for f in entry["filas"]]

    def edit(root, payload):
        sd = root.find(X + "sheetData")
        idx = _rows_index(sd)
        shared = _shared_strings(payload)
        for f in entry["filas"]:
            n = f["fila"]
            row_el = idx.get(n)
            d = next((c for c in row_el.iter(X + "c") if c.get("r") == f"D{n}"), None) if row_el is not None else None
            if d is None or _cell_text(d, shared) != str(f["di"]):
                raise WriteError(f"La fila {n} ya no contiene el DI {f['di']}: no se revierte")
            for c in row_el.iter(X + "c"):
                if re.match(r"[A-Z]+", c.get("r", "")).group(0) in COLS:
                    _clear(c)

    def verify(orig, new, part):
        _, cb, _ = _verify_only(orig, new, part, set(rows_n))
        for n in rows_n:
            for letter in COLS:
                ref = f"{letter}{n}"
                if ref in cb and _cell_text(etree.fromstring(cb[ref])) not in (None, ""):
                    raise WriteError(f"Verificación: {ref} no quedó vacía")

    sha_before, sha_after, backup = _edit(path, backup_dir, edit, verify)
    rid = f"{datetime.now():%Y%m%d%H%M%S}-{uuid.uuid4().hex[:6]}"
    _journal(journal, {"lote": rid, "fecha": datetime.now().isoformat(timespec="seconds"), "accion": "revertir",
                       "revierte": batch_id, "archivo": str(path), "sha_antes": sha_before,
                       "sha_despues": sha_after, "copia": backup})
    return WriteResult(rid, rows_n, sha_before, sha_after, backup)


def _shared_strings(payload: dict[str, bytes]) -> list[str]:
    if "xl/sharedStrings.xml" not in payload:
        return []
    sst = etree.fromstring(payload["xl/sharedStrings.xml"], PARSER)
    return ["".join(si.itertext()) for si in sst.iter(X + "si")]


# ------------------------------------------------------------------ notas sueltas de A
def clear_stray_a_notes(path: str | Path, backup_dir: str | Path, journal: str | Path) -> WriteResult:
    path, backup_dir, journal = Path(path), Path(backup_dir), Path(journal)
    sheet = _sheet(path)
    targets = [n for n in range(schema.FIRST_DATA_ROW, len(sheet.rows) + 1)
               if sheet.rows[n - 1] and sheet.rows[n - 1][0].value not in (None,) and not _is_record(sheet.rows[n - 1])]
    if not targets:
        raise WriteError("No hay notas sueltas en la columna A")
    cleared: list[dict] = []

    def edit(root, payload):
        idx = _rows_index(root.find(X + "sheetData"))
        shared = _shared_strings(payload)
        for n in targets:
            c = next((c for c in idx[n].iter(X + "c") if c.get("r") == f"A{n}"), None)
            if c is not None:
                cleared.append({"celda": f"A{n}", "texto": _cell_text(c, shared)})
                _clear(c)

    def verify(orig, new, part):
        _verify_only(orig, new, part, set(targets), cols="A")

    sha_before, sha_after, backup = _edit(path, backup_dir, edit, verify)
    bid = f"{datetime.now():%Y%m%d%H%M%S}-{uuid.uuid4().hex[:6]}"
    _journal(journal, {"lote": bid, "fecha": datetime.now().isoformat(timespec="seconds"), "accion": "borrar_notas_a",
                       "archivo": str(path), "sha_antes": sha_before, "sha_despues": sha_after, "copia": backup,
                       "notas_a_borradas": cleared})
    return WriteResult(bid, targets, sha_before, sha_after, backup)
