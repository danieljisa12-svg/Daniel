"""Lógica del programa (sin pantalla): procesar, revisar, confirmar, registrar y deshacer.

Modo de escritura:

* **Prueba** (por defecto, ``escritura_real_activada: false``): se registra en una COPIA del
  archivo cronológico (``<datos>/pruebas/HNOS2026_PRUEBA.xlsx``) y los escaneos NO se mueven.
  Es la prueba supervisada que se exige antes de tocar el archivo real.
* **Real**: se registra en el archivo cronológico y, cuando todos los documentos de un
  escaneo están registrados (o descartados), el PDF se mueve a PROCESADOS\\AAAA\\MM.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from . import schema
from . import validators as v
from .archive import ArchiveError, archive_original
from .mapping import blocking_issues, build_row, load_mapping, row_to_cells
from .masters import DEFAULT_PATH as REPO_MASTERS
from .masters import load_masters
from .memory import DEFAULT_TRIGGER, TARGETS, TRIGGERS, apply_memory, key_norm, match, same_value, suggestions
from .models import FieldValue, Source, Status
from .pipeline import process_file
from .reader import sha256_file
from .settings import Settings, save_user_settings
from .spreadsheet import writer
from .store import DocRecord, Store

SCAN_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff"}


class ServiceError(RuntimeError):
    pass


@dataclass
class RegisterResult:
    batch_id: str
    rows: list[int]
    target: Path
    real: bool
    backup: str
    archived: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class Service:
    def __init__(self, settings: Settings, store: Store | None = None):
        self.s = settings
        self.store = store or Store(settings.carpeta_datos / "hj_archivo.sqlite")
        self.cfg = load_mapping()
        mpath = settings.maestros if settings.maestros.exists() else REPO_MASTERS
        self.masters = load_masters(mpath)
        self._sheet_cache: tuple[str, set[str]] | None = None

    # ---------------------------------------------------------- modo y destino
    @property
    def real_mode(self) -> bool:
        return self.s.escritura_real_activada

    def real_file(self) -> Path:
        if self.s.archivo_cronologico is None or not self.s.archivo_cronologico.is_file():
            raise ServiceError("; ".join(self.s.avisos) or "No se encuentra el archivo cronológico")
        return self.s.archivo_cronologico

    def test_copy(self) -> Path:
        real = self.real_file()
        return self.s.carpeta_datos / "pruebas" / f"{real.stem}_PRUEBA{real.suffix}"

    def target_file(self) -> Path:
        """Archivo donde se escribe: el real o la copia de prueba (que se crea si no existe)."""
        if self.real_mode:
            return self.real_file()
        t = self.test_copy()
        if not t.exists():
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.real_file(), t)
            self.store.log("prueba", f"Creada la copia de prueba {t.name}")
        return t

    def reset_test_copy(self) -> Path:
        t = self.test_copy()
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.real_file(), t)
        self.store.log("prueba", "Copia de prueba reiniciada desde el archivo real")
        return t

    def supervised_test_done(self) -> int:
        """Número de filas registradas en la copia de prueba (sin deshacer). La escritura en el
        archivo real solo se puede activar tras una prueba supervisada."""
        if not self.s.diario.exists():
            return 0
        entries = [json.loads(x) for x in self.s.diario.read_text(encoding="utf-8").splitlines() if x.strip()]
        undone = {e.get("revierte") for e in entries}
        try:
            test = str(self.test_copy())
        except ServiceError:
            return 0
        return sum(len(e.get("filas", [])) for e in entries
                   if e.get("accion") == "registrar" and e.get("archivo") == test and e["lote"] not in undone)

    def enable_real_mode(self, user_path: Path | None = None) -> None:
        if self.real_mode:
            return
        if self.supervised_test_done() < 1:
            raise ServiceError("Antes de escribir en el archivo real hay que hacer la prueba supervisada: "
                               "registre y revise al menos un lote en la copia de prueba")
        self.real_file()
        save_user_settings({"escritura_real_activada": True}, user_path)
        self.s.escritura_real_activada = True
        self.store.log("modo", "Escritura en el archivo real ACTIVADA")

    def disable_real_mode(self, user_path: Path | None = None) -> None:
        save_user_settings({"escritura_real_activada": False}, user_path)
        self.s.escritura_real_activada = False
        self.store.log("modo", "Vuelta al modo prueba")

    # ---------------------------------------------------------- escaneos
    def scan_file(self, rec: DocRecord) -> Path | None:
        """Dónde está ahora el escaneo del documento (en la carpeta del escáner o ya archivado)."""
        p = Path(rec.ruta)
        if p.exists():
            return p
        r = self.store.db.execute("SELECT ruta_archivo FROM escaneos WHERE sha256=?", (rec.sha256,)).fetchone()
        if r and r["ruta_archivo"] and Path(r["ruta_archivo"]).exists():
            return Path(r["ruta_archivo"])
        return None

    def pending_files(self) -> list[Path]:
        folder = self.s.carpeta_escaner
        if not folder.is_dir():
            return []
        out = []
        for p in sorted(folder.iterdir(), key=lambda x: x.stat().st_mtime):
            if not p.is_file() or p.suffix.lower() not in SCAN_EXT or p.name.startswith((".", "~")):
                continue
            try:
                if not self.store.scan_known(sha256_file(p)):
                    out.append(p)
            except OSError:
                continue  # aún se está copiando
        return out

    @staticmethod
    def analyze(path: str | Path) -> tuple[str, list | None, str | None]:
        """Lectura lenta (OCR). No toca la base de datos: se puede ejecutar en segundo plano.

        Devuelve (sha256, documentos, error)."""
        path = Path(path)
        sha = sha256_file(path)
        try:
            docs = process_file(path)
        except Exception as e:  # noqa: BLE001 – se guarda y se muestra al usuario
            return sha, None, f"{type(e).__name__}: {e}"
        if not docs:
            return sha, None, "No se reconoce ningún formato de DI"
        return sha, docs, None

    def save_analysis(self, path: str | Path, sha: str, docs: list | None, error: str | None) -> list[int]:
        path = Path(path)
        if self.store.scan_known(sha):
            return []
        if error:
            self.store.scan_error(sha, str(path), error)
            raise ServiceError(f"No se pudo leer {path.name}: {error}")
        if all(getattr(d, "format_id", None) is None for d in docs):
            # Foto, DNI u otra hoja que no es un DI: no se muestra para revisar. Queda en
            # «Escaneos con error» y el archivo no se mueve ni se borra.
            msg = "No parece un DI (formato no reconocido): no se apunta"
            self.store.scan_error(sha, str(path), msg)
            raise ServiceError(f"{path.name}: {msg}")
        rows = [build_row(d, self.cfg, masters=self.masters) for d in docs]
        rules = self.store.rules()
        for r in rows:
            self.store.rule_used(apply_memory(r, rules, self._display_raw))
        ids = self.store.add_scan(sha, str(path), docs, rows)
        for i in ids:
            self._flag_duplicates(i)
        return ids

    def process(self, path: str | Path) -> list[int]:
        path = Path(path)
        if self.store.scan_known(sha256_file(path)):
            return []
        return self.save_analysis(path, *self.analyze(path))

    def discard_outside_folder(self) -> int:
        """Documentos por revisar que se leyeron de otra carpeta (p. ej. antes de cambiar la
        carpeta del escáner) pasan a «Descartado». No se toca ningún archivo y se pueden
        recuperar desde el filtro «Descartados»."""
        folder = os.path.normcase(os.path.abspath(self.s.carpeta_escaner))
        n = 0
        for d in self.store.documents(("pendiente",)):
            if os.path.normcase(os.path.abspath(Path(d.ruta).parent)) != folder:
                self.store.set_state(d.id, "descartado")
                n += 1
        if n:
            self.store.log("descartado", f"{n} documento(s) leídos de otra carpeta (recuperables en «Descartados»)")
        return n

    def retry_errors(self) -> int:
        n = 0
        for r in self.store.errors():
            self.store.forget_scan(r["sha256"])
            n += 1
        return n

    # ---------------------------------------------------------- presentación
    @staticmethod
    def display(fv: FieldValue | None) -> str:
        if fv is None or fv.value is None:
            return ""
        v = fv.value
        if isinstance(v, date):
            return v.strftime("%d/%m/%Y")
        if isinstance(v, Decimal):
            t = format(v, "f")
            return t.rstrip("0").rstrip(".") if "." in t else t
        return str(v)

    # ---------------------------------------------------------- duplicados
    def _sheet_dis(self) -> set[str]:
        try:
            t = self.target_file()
        except ServiceError:
            return set()
        sha = sha256_file(t)
        if not self._sheet_cache or self._sheet_cache[0] != sha:
            self._sheet_cache = (sha, writer.existing_records(t)[1])
        return self._sheet_cache[1]

    def duplicate_issues(self, doc_id: int, row: dict[str, FieldValue]) -> list[str]:
        di = row.get("D").value if row.get("D") else None
        if not di:
            return []
        out = []
        for other in self.store.di_in_use(str(di), exclude_id=doc_id):
            out.append(f"El DI ya está en otro documento (nº {other.id}, {other.estado})")
        if writer.normalize_di(str(di)) in self._sheet_dis():
            out.append("El DI ya está apuntado en el archivo cronológico")
        return out

    def _flag_duplicates(self, doc_id: int) -> None:
        rec = self.store.document(doc_id)
        issues = self.duplicate_issues(doc_id, rec.fila)
        if issues:
            d = rec.fila["D"]
            for i in issues:
                d.flag(Status.CONTRADICTORIO, i)
            self.store.save_row(doc_id, rec.fila)

    # ---------------------------------------------------------- revisión
    def issues(self, rec: DocRecord) -> list[str]:
        return blocking_issues(rec.fila) + self.duplicate_issues(rec.id, rec.fila)

    def edit(self, doc_id: int, letter: str, text: str) -> FieldValue:
        """Corrección a mano de una columna. Valida el formato; lanza ValueError si no es válido."""
        rec = self.store.document(doc_id)
        if rec.estado == "registrado":
            raise ServiceError("El documento ya está registrado: deshaga el lote para corregirlo")
        old = rec.fila.get(letter, FieldValue())
        value = self._parse(letter, text)
        before = self.display(old)
        if value is None:
            fv = FieldValue(None, text, 1.0, Source.USER, status=Status.OK,
                            notes=[f"Vaciado a mano (antes: «{before}»)" if before else "Vacío confirmado a mano"])
        else:
            now = self.display(FieldValue(value))
            fv = FieldValue(value, text, 1.0, Source.USER, old.page, status=Status.OK,
                            notes=[f"Corregido a mano (antes: «{before}»)" if before and before != now
                                   else "Confirmado a mano"])
        rec.fila[letter] = fv
        self.store.save_row(doc_id, rec.fila)
        if letter == "D":
            for i in self.duplicate_issues(doc_id, rec.fila):
                fv.flag(Status.CONTRADICTORIO, i)
            self.store.save_row(doc_id, rec.fila)
        if letter in TRIGGERS:
            rec = self.store.document(doc_id)
            self.store.rule_used(apply_memory(rec.fila, self.store.rules(), self._display_raw))
            self.store.save_row(doc_id, rec.fila)
            fv = rec.fila[letter]
        self.store.log("corregido", f"documento {doc_id}, columna {letter}")
        return fv

    # ---------------------------------------------------------- datos guardados
    @classmethod
    def _display_raw(cls, fv: FieldValue) -> str:
        return cls.display(fv) or (fv.raw_text or "")

    def validate_rule(self, disparador: str, clave: str, columna: str, valor: str) -> str:
        """Comprueba la regla y devuelve el valor normalizado. Lanza ValueError si no vale."""
        if disparador not in TRIGGERS:
            raise ValueError("Columna de búsqueda no válida")
        if columna not in TARGETS or columna == disparador:
            raise ValueError("Columna a rellenar no válida")
        if len(key_norm(clave)) < 3:
            raise ValueError("El texto a buscar es demasiado corto (mínimo 3 letras)")
        if disparador == "N":
            c = v.validate_nif(clave)
            if not c.ok:
                raise ValueError(f"El CIF a buscar no es válido: {c.message}")
        if columna == "O":
            s = re.sub(r"\s", "", valor or "")
            if not re.fullmatch(r"\d{10}", s):
                raise ValueError("El NIMA debe tener 10 cifras")
            return s
        val = self._parse(columna, valor)
        if val in (None, ""):
            raise ValueError("Falta el valor a poner")
        return str(val)

    def remember(self, disparador: str, clave: str, columna: str, valor: str, origen: str = "usuario",
                 rule_id: int | None = None) -> int:
        val = self.validate_rule(disparador, clave, columna, valor)
        rid = self.store.save_rule(disparador, clave.strip().upper(), columna, val, origen, rule_id)
        self.store.log("dato guardado", f"{columna} {'modificado' if rule_id else 'guardado'} ({origen})")
        self.last_reapplied = self.reapply_memory()
        return rid

    def forget(self, rule_id: int) -> None:
        self.store.delete_rule(rule_id)
        self.store.log("dato guardado", "borrado")

    def reapply_memory(self) -> int:
        """Aplica los datos guardados a los documentos por revisar. Devuelve cuántos cambian."""
        rules = self.store.rules()
        n = 0
        for d in self.store.documents(("pendiente",)):
            before = {k: (f.value, f.status) for k, f in d.fila.items()}
            used = apply_memory(d.fila, rules, self._display_raw)
            if {k: (f.value, f.status) for k, f in d.fila.items()} != before:
                self.store.save_row(d.id, d.fila)
                self.store.rule_used(used)
                n += 1
        return n

    def memory_proposal(self, rec: DocRecord, letter: str) -> dict | None:
        """Tras corregir ``letter``: propuesta de regla para preguntar «¿lo recuerdo?», o None
        si no procede (columna que no se recuerda, ya guardado, falta el texto a buscar)."""
        if letter not in TARGETS:
            return None
        val = self.display(rec.fila.get(letter))
        trig = DEFAULT_TRIGGER[letter]
        clave = self.display(rec.fila.get(trig))
        if not val or not clave:
            return None
        for r in self.store.rules():
            if r.columna == letter and match(r, clave) == 1.0 and same_value(letter, r.valor, val):
                return None
        return {"disparador": trig, "clave": clave, "columna": letter, "valor": val}

    def sheet_suggestions(self) -> list[dict]:
        """Propuestas leídas del archivo cronológico real (solo lectura)."""
        from .spreadsheet.inspect import read_ods, read_xlsx
        path = self.real_file()
        sheets = read_ods(path) if path.suffix.lower() == ".ods" else read_xlsx(path)[0]
        sheet = next(x for x in sheets if x.name == schema.SHEET_NAME)
        rows = []
        for r in sheet.rows[schema.FIRST_DATA_ROW - 1:]:
            get = {c: (r[i].value if i < len(r) and r[i].value not in (None, "") else None)
                   for c, i in (("L", 11), ("M", 12), ("N", 13), ("O", 14))}
            if any(get.values()):
                rows.append(get)
        return suggestions(rows, self.store.rules())

    def _parse(self, letter: str, text: str):
        t = (text or "").strip()
        if not t:
            return None
        kind = self.cfg.types.get(letter, "texto")
        if letter == "D":
            s = re.sub(r"\s", "", t).upper()
            if not s.startswith("DI"):
                s = "DI" + s
            if not re.fullmatch(r"DI\d{21,22}", s):
                raise ValueError("El DI debe ser «DI» seguido de 21 o 22 cifras")
            return s
        if kind == "fecha":
            c = v.parse_date(t)
            if not c.ok:
                raise ValueError(f"Fecha no válida (use dd/mm/aaaa): {c.message}")
            return c.value
        if kind == "numero":
            if letter == "V":
                c = v.parse_weight(t, default_unit="kg")
                if not c.ok:
                    raise ValueError(f"Peso no válido: {c.message}")
                return c.value.kg
            s = re.sub(r"[\s.]", "", t)
            if not s.isdigit():
                raise ValueError("Escriba solo cifras")
            return s
        if letter == "N":
            c = v.validate_nif(t)
            if not c.ok:
                raise ValueError(f"NIF/CIF no válido: {c.message}")
            return c.value
        return t.upper() if self.cfg.uppercase else t

    def confirm(self, doc_id: int) -> None:
        rec = self.store.document(doc_id)
        issues = self.issues(rec)
        if issues:
            raise ServiceError("Antes de confirmar hay que revisar:\n" + "\n".join(f"• {i}" for i in issues))
        self.store.set_state(doc_id, "confirmado")
        self.store.log("confirmado", f"documento {doc_id}")

    def unconfirm(self, doc_id: int) -> None:
        if self.store.document(doc_id).estado == "confirmado":
            self.store.set_state(doc_id, "pendiente")

    def discard(self, doc_id: int) -> None:
        rec = self.store.document(doc_id)
        if rec.estado == "registrado":
            raise ServiceError("Ya está registrado: deshaga el lote primero")
        self.store.set_state(doc_id, "descartado")
        self.store.log("descartado", f"documento {doc_id}")
        self.archive_finished()

    def restore(self, doc_id: int) -> None:
        if self.store.document(doc_id).estado == "descartado":
            self.store.set_state(doc_id, "pendiente")

    # ---------------------------------------------------------- registrar
    def register(self) -> RegisterResult:
        docs = self.store.documents(("confirmado",))
        if not docs:
            raise ServiceError("No hay documentos confirmados para registrar")
        problems = []
        for d in docs:
            for i in self.issues(d):
                problems.append(f"Documento {d.id} ({d.di or 'sin DI'}): {i}")
        if problems:
            raise ServiceError("No se registra nada:\n" + "\n".join(problems))
        target = self.target_file()
        base = writer.next_numero(target)
        rows = [row_to_cells(d.fila, self.cfg) for d in docs]
        sources = [{"documento": d.id, "archivo": Path(d.ruta).name, "sha256": d.sha256} for d in docs]
        res = writer.append_rows(target, rows, self.s.copias, self.s.diario, sources)
        for k, (d, n) in enumerate(zip(docs, res.rows)):
            d.fila["A"] = FieldValue(str(base + k), None, 1.0, Source.RULE, status=Status.OK,
                                     notes=["Número correlativo asignado al registrar"])
            self.store.save_row(d.id, d.fila)
            self.store.set_state(d.id, "registrado", fila_hoja=n, lote=res.batch_id, archivo_hoja=str(target))
        mode = "REAL" if self.real_mode else "PRUEBA"
        self.store.log("registrado", f"lote {res.batch_id}: {len(docs)} fila(s) en {target.name} ({mode})")
        out = RegisterResult(res.batch_id, res.rows, target, self.real_mode, res.backup, warnings=list(res.warnings))
        if self.real_mode:
            out.archived, errs = self.archive_finished()
            out.warnings += errs
        return out

    def archive_finished(self) -> tuple[list[str], list[str]]:
        """Modo real: mueve a PROCESADOS los escaneos cuyos documentos están todos
        registrados o descartados. En modo prueba no mueve nada."""
        if not self.real_mode:
            return [], []
        shas = [r["sha256"] for r in self.store.db.execute(
            "SELECT sha256 FROM escaneos WHERE estado='procesado'").fetchall()]
        done, errs = [], []
        for sha in shas:
            if self.store.scan_state(sha) == "archivado":
                continue
            docs = self.store.docs_of_scan(sha)
            if not docs or any(d.estado not in ("registrado", "descartado") for d in docs):
                continue
            when = next((d.fila["C"].value for d in docs if isinstance(d.fila.get("C", FieldValue()).value, date)), None)
            try:
                dest = archive_original(docs[0].ruta, self.s.carpeta_procesados, when, expected_sha=sha)
                self.store.mark_archived(sha, str(dest))
                done.append(str(dest))
            except (ArchiveError, OSError) as e:
                errs.append(f"No se archivó {Path(docs[0].ruta).name}: {e}")
                self.store.log("error", errs[-1])
        return done, errs

    def last_batch(self) -> str | None:
        r = self.store.db.execute(
            "SELECT lote FROM documentos WHERE estado='registrado' AND lote IS NOT NULL "
            "ORDER BY actualizado DESC, id DESC LIMIT 1").fetchone()
        return r["lote"] if r else None

    def undo(self, batch_id: str | None = None) -> list[int]:
        batch_id = batch_id or self.last_batch()
        if not batch_id:
            raise ServiceError("No hay ningún lote registrado que deshacer")
        docs = self.store.batch_docs(batch_id)
        target = Path(docs[0].archivo_hoja)
        writer.revert_batch(target, self.s.diario, batch_id, self.s.copias)
        for d in docs:
            d.fila["A"] = FieldValue.missing("Se asigna al registrar el lote")
            self.store.save_row(d.id, d.fila)
            self.store.set_state(d.id, "confirmado", fila_hoja=None, lote=None, archivo_hoja=None)
        self.store.log("deshecho", f"lote {batch_id}: {len(docs)} fila(s) de {target.name}")
        return [d.id for d in docs]

