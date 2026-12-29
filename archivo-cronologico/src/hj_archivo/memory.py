"""Datos guardados («memoria»): reglas del tipo «cuando en la columna L aparezca
CARTUJA, poner en N el CIF B12345674».

* Solo se guardan con confirmación del usuario (al corregir un dato se le pregunta) o
  escritas a mano en «Datos guardados». Nunca se aprende solo.
* Se aplican a los documentos nuevos y a los que están por revisar.
* Si el escaneo dice otra cosa distinta de lo guardado, no se sobrescribe: se marca como
  dudoso para que el usuario decida. Lo corregido a mano en un documento no se toca.

La empresa del CIF se reconoce por su nombre (L). El NIMA es de cada obra, así que se
reconoce por la dirección de la obra (M), no por el nombre de la empresa.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .models import FieldValue, Source, Status
from .text import strip_accents

TRIGGERS = {"L": "Nombre del cliente (L)", "M": "Dirección de la obra (M)", "N": "CIF del cliente (N)"}
# La dirección de la obra (M) no se rellena desde el nombre: una empresa tiene muchas obras.
TARGETS = {"L": "Nombre del cliente (L)", "N": "CIF del cliente (N)", "O": "NIMA de la obra (O)"}
DEFAULT_TRIGGER = {"N": "L", "O": "M", "L": "N"}
MEMORY_NOTE = "Dato guardado"


@dataclass
class Rule:
    id: int | None
    disparador: str        # columna donde se busca (L, M o N)
    clave: str             # texto a buscar, p. ej. «CARTUJA»
    columna: str           # columna que se rellena
    valor: str
    origen: str = "usuario"
    usos: int = 0
    ultimo_uso: str | None = None
    creado: str | None = None

    def describe(self) -> str:
        return f"cuando en {TRIGGERS.get(self.disparador, self.disparador)} aparece «{self.clave}»"


def words(s: str | None) -> list[str]:
    s = strip_accents(str(s or "")).upper()
    return re.sub(r"[^A-Z0-9Ñ]+", " ", s).split()


def key_norm(s: str | None) -> str:
    return " ".join(words(s))


def same_value(col: str, a, b) -> bool:
    if col in ("N", "O"):
        return re.sub(r"[^A-Z0-9]", "", str(a or "").upper()) == re.sub(r"[^A-Z0-9]", "", str(b or "").upper())
    return key_norm(a) == key_norm(b)


def match(rule: Rule, text: str | None) -> float:
    """1.0 si la clave aparece entera (palabras completas); <1 si se parece (lectura con
    errores); 0 si no aparece."""
    hay, key = words(text), words(rule.clave)
    if not hay or not key:
        return 0.0
    k = len(key)
    if rule.disparador == "N":   # CIF: comparación exacta sin signos
        return 1.0 if "".join(hay) == "".join(key) else 0.0
    best = 0.0
    kj = " ".join(key)
    for i in range(len(hay) - k + 1):
        cand = hay[i:i + k]
        if cand == key:
            return 1.0
        joined = " ".join(cand)
        # Error típico del escáner: una letra cambiada por otra (CARTUJ4, OBRA5), misma longitud.
        if len(kj.replace(" ", "")) >= 5 and len(joined) == len(kj):
            diff = sum(a != b for a, b in zip(joined, kj))
            if diff <= (2 if len(kj) >= 10 else 1):
                best = max(best, 1 - diff / len(kj))
    return best


def _text_of(fv: FieldValue | None) -> str | None:
    if fv is None:
        return None
    return str(fv.value) if fv.value not in (None, "") else fv.raw_text


def apply_memory(row: dict[str, FieldValue], rules: list[Rule], display=str) -> list[int]:
    """Aplica las reglas a una fila (la modifica). Devuelve los id de las reglas usadas."""
    used: list[int] = []
    by_target: dict[str, list[tuple[float, Rule]]] = {}
    for r in rules:
        score = match(r, _text_of(row.get(r.disparador)))
        if score:
            by_target.setdefault(r.columna, []).append((score, r))
    for col, cands in by_target.items():
        cur = row.get(col) or FieldValue.missing()
        if cur.source == Source.USER:
            continue                                     # lo corregido a mano manda
        cands.sort(key=lambda sr: (sr[0], len(key_norm(sr[1].clave))), reverse=True)
        top_score, top = cands[0]
        top_key = f" {key_norm(top.clave)} "
        # Otra regla que también encaja con otro valor es un conflicto, salvo que su clave
        # esté contenida en la ganadora (p. ej. «CARTUJA» frente a «CARTUJA OBRAS»).
        rivals = [r for s, r in cands[1:] if s >= top_score and not same_value(col, r.valor, top.valor)
                  and f" {key_norm(r.clave)} " not in top_key]
        if rivals:
            vals = ", ".join(sorted({top.valor, *(r.valor for r in rivals)}))
            note = f"{MEMORY_NOTE}: hay varios que encajan ({vals}); elija el correcto"
            if note not in cur.notes:
                cur.flag(Status.DUDOSO, note)
            row[col] = cur
            continue
        how = "" if top_score == 1.0 else f" (se parece: {top_score:.0%})"
        note = f"{MEMORY_NOTE}: {top.describe()}{how}"
        from_memory = cur.source == Source.DATABASE and any(n.startswith(MEMORY_NOTE) for n in cur.notes)
        if cur.value in (None, "") or cur.status != Status.OK or from_memory:
            row[col] = FieldValue(top.valor, cur.raw_text, 1.0 if top_score == 1.0 else top_score, Source.DATABASE,
                                  cur.page, status=Status.OK if top_score == 1.0 else Status.DUDOSO,
                                  notes=[note] + ([f"El escaneo decía «{display(cur)}»"] if cur.value not in (None, "")
                                                  and not from_memory else []))
            used.append(top.id)
        elif same_value(col, cur.value, top.valor):
            ok = f"Coincide con el {MEMORY_NOTE.lower()} ({top.describe()})"
            if ok not in cur.notes:
                cur.notes.append(ok)
            used.append(top.id)
        else:
            warn = f"El escaneo dice «{display(cur)}», pero el {MEMORY_NOTE.lower()} es «{top.valor}» ({top.describe()})"
            if warn not in cur.notes:
                cur.flag(Status.DUDOSO, warn)
    return [u for u in used if u is not None]


def suggestions(sheet_rows: list[dict[str, str | None]], existing: list[Rule], min_rows: int = 2) -> list[dict]:
    """Propuestas a partir de lo ya apuntado en el archivo cronológico: clientes que siempre
    llevan el mismo CIF y obras que siempre llevan el mismo NIMA. El usuario elige cuáles
    guardar."""
    have = {(r.disparador, key_norm(r.clave), r.columna) for r in existing}
    out = []
    for trig, col in (("L", "N"), ("M", "O")):
        groups: dict[str, dict] = {}
        for r in sheet_rows:
            k, v = key_norm(r.get(trig)), (r.get(col) or "").strip()
            if not k or not v or v in ("-",):
                continue
            g = groups.setdefault(k, {"texto": r.get(trig).strip(), "valores": {}, "filas": 0})
            compact = re.sub(r"[^A-Z0-9]", "", v.upper())
            g["valores"][compact] = compact if col in ("N", "O") else v
            g["filas"] += 1
        for k, g in groups.items():
            if g["filas"] >= min_rows and len(g["valores"]) == 1 and (trig, k, col) not in have:
                out.append({"disparador": trig, "clave": g["texto"], "columna": col,
                            "valor": next(iter(g["valores"].values())), "filas": g["filas"]})
    out.sort(key=lambda s: (-s["filas"], s["clave"]))
    return out
