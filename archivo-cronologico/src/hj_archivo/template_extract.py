"""Extracción por plantilla de zonas (formularios de maquetación fija).

Usa la sección ``plantilla`` del YAML del formato. Cada valor conserva el texto OCR
de su zona, la confianza y el origen. Las reglas de negocio (peso real, aceptación por
sello, ticket nunca inventado) se aplican después con ``extraction.apply_rules``.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

import numpy as np

from . import validators as v
from .extraction import _find_hits, apply_rules, parse_typed
from .formats import FieldDef, FormatDef
from .models import ExtractedDocument, FieldValue, Source, Status
from .template import (fit_lines, fix_code, ocr_short, Frame, checkbox_score, choose_checkbox, crop, find_frame,
                       ocr_lines, ocr_words, ocr_zone)
from .text import norm, norm_keep

MIN_CONF = 0.80
_LER_ALL = re.compile(r"(?<!\d)(\d{2})\s?(\d{2})\s?(\d{2})(\*?)(?!\d)")


def _strip_label(fd: FieldDef, text: str) -> str:
    """Quita la etiqueta impresa («C.I.F.:», «NIMA:»…) y devuelve el valor."""
    tn = norm_keep(text)
    hits = _find_hits(tn, [fd], None)
    if hits:
        return text[hits[0].end:].lstrip(" :;,.=|\t").strip()
    return text.strip()


def _fix_case(text: str) -> tuple[str, bool]:
    """Corrige «i»/«l» minúsculas aisladas dentro de palabras en MAYÚSCULAS (SAiN22 → SAIN22)."""
    changed = False

    def fix(m: re.Match) -> str:
        nonlocal changed
        w = m.group(0)
        letters = [c for c in w if c.isalpha()]
        lower = [c for c in letters if c.islower()]
        if len(letters) >= 3 and lower and all(c in "il" for c in lower) and len(lower) <= len(letters) // 3:
            changed = True
            return w.replace("i", "I").replace("l", "I")
        return w

    return re.sub(r"\S+", fix, text), changed


def _fix_address(text: str) -> tuple[str, bool]:
    """Errores típicos de OCR en direcciones: «Cf»→«C/», «n*»→«nº»."""
    new = re.sub(r"^(?:Cf|cf|C1|c1|Ci)(?=\s)", lambda m: "C/" if m.group(0)[0] == "C" else "c/", text)
    new = re.sub(r"\bn[*°]", "nº", new)
    return new, new != text


# Palabra con letras y un «0»/«1» suelto pegado al final (LIMP10, CAM1NO): típico del OCR.
# No se marcan códigos (LER170904, SAIN22) porque la cifra no es 0/1 o va en un número largo.
_LOOKALIKE_WORD = re.compile(r"\b[A-ZÁÉÍÓÚÑ]{2,}[01]{1,2}[A-ZÁÉÍÓÚÑ]*\b")

_DATE_SPACED = re.compile(r"(\d ?\d?)\s*[-/.]\s*(\d ?\d?)\s*[-/.]\s*(\d ?\d ?\d ?\d|\d ?\d)(?!\d)")


def _field_value(fd: FieldDef, zone_text: str, conf: float, page: int, catalogs: dict | None) -> FieldValue:
    raw_value = _strip_label(fd, zone_text.replace("\n", " "))
    raw_value = raw_value.strip().rstrip(" |'\"`´!¡").strip()
    notes: list[str] = []
    if raw_value.strip(" -–.") == "":
        # El formulario indica «-» (o deja la celda en blanco): no hay dato.
        status = Status.OK if raw_value.strip() else Status.PENDIENTE
        return FieldValue(None, zone_text or None, 0.0, Source.OCR, page, status=status,
                          notes=["El documento indica «-»: sin dato" if raw_value.strip() else "Celda vacía en el documento"])
    if fd.type == "texto":
        raw_value = raw_value.lstrip(" ;,:|").rstrip(" ,;")
        if re.search(r"\$\.?\s?L\.?(?:U\.?)?\b", raw_value):
            raw_value = re.sub(r"\$(?=\.?\s?L\.?(?:U\.?)?\b)", "S", raw_value)
            notes.append("Corregido «$.L.» → «S.L.» (lectura típica del OCR)")
        odd = _LOOKALIKE_WORD.findall(raw_value.upper())
        if odd:
            notes.append(f"Posible confusión de letra y número en «{', '.join(odd)}» (O/0, I/1): comprobar")
        raw_value, fixed = _fix_case(raw_value)
        if fixed:
            notes.append("Corregida una «i» minúscula dentro de una palabra en mayúsculas: verificar")
        if "direccion" in fd.key:
            raw_value, fixed = _fix_address(raw_value)
            if fixed:
                notes.append("Corregido «Cf»→«C/» o «n*»→«nº» (lectura típica del OCR)")
    value, status, pnotes = parse_typed(fd, raw_value, catalogs)
    if fd.type == "fecha" and value is None:
        # Letra grande: el OCR a veces separa las cifras («1 6-1 0-2026»).
        m = _DATE_SPACED.search(raw_value)
        if m:
            joined = "-".join(g.replace(" ", "") for g in m.groups())
            v2, s2, n2 = parse_typed(fd, joined, catalogs)
            if v2 is not None:
                value, status, pnotes = v2, s2, list(n2) + [f"Cifras separadas por el OCR unidas: «{m.group(0)}»"]
    notes += [n for n in pnotes if n]
    if fd.type == "peso" and value is not None:
        # Solo cuentan números de 2 o más cifras (un «1» suelto suele ser ruido de la
        # línea de abajo; una corrección a mano como «-400» sí cuenta).
        nums = [n for n in re.findall(r"\d[\d.,]*", raw_value) if sum(ch.isdigit() for ch in n) >= 2]
        if len(nums) > 1:
            status = Status.CONTRADICTORIO
            notes.append(f"La celda tiene más de un número ({' / '.join(nums)}): posible corrección a mano. "
                         "Comprobar en el papel")
    if fd.type == "ler" and value is not None:
        codes = {f"{a} {b} {c}{d}" for a, b, c, d in _LER_ALL.findall(zone_text)}
        if len(codes) > 1:
            status = Status.DUDOSO
            notes.append(f"Lecturas distintas del código LER en la celda: {', '.join(sorted(codes))}")
    if value is not None and status == Status.OK and any(n.startswith("Posible confusión") for n in notes):
        status = Status.DUDOSO
    if value is not None and conf < MIN_CONF and status == Status.OK:
        if fd.type == "nif":
            # La letra/dígito de control valida la lectura completa.
            notes.append(f"Confianza OCR {conf:.0%}, pero el dígito de control es correcto")
        else:
            status = Status.DUDOSO
            notes.append(f"Confianza de lectura baja ({conf:.0%})")
    return FieldValue(value=value, raw_text=zone_text or None, confidence=conf if value is not None else 0.0,
                      source=Source.OCR, page=page, status=status if value is not None else Status.PENDIENTE,
                      notes=notes)


# Lecturas adicionales por tipo de campo (comprobadas con documentos reales):
# códigos de operación → recorte al texto ×4 suavizado y ×2 nítido; pesos → ×2 nítido.
CONSENSUS_READINGS = {
    "operacion": [dict(scale=4.0, tight=True, blur=True), dict(scale=2.0, tight=True, blur=False)],
    "peso": [dict(scale=2.0, tight=True, blur=False)],
    "fecha": [dict(scale=3.0, tight=True, blur=False), dict(scale=4.0, tight=True, blur=True)],
}


def _same(a, b) -> bool:
    ka = a.kg if isinstance(a, v.Weight) else a
    kb = b.kg if isinstance(b, v.Weight) else b
    return ka == kb


def _consensus(fd: FieldDef, img: np.ndarray, text: str, conf: float, page: int,
               catalogs: dict | None) -> FieldValue:
    """Varias lecturas de la misma celda: si al menos dos coinciden se confirma el valor;
    si discrepan queda dudoso con todas las lecturas a la vista. Nunca se elige un valor
    que solo salga en una lectura dudosa sin avisar."""
    readings = [(text, conf)] + [ocr_short(img, **kw) for kw in CONSENSUS_READINGS[fd.type]]
    fvs = []
    for t, c in readings:
        fixed = False
        if fd.type == "operacion":
            t, fixed = fix_code(_strip_label(fd, t))
        fv = _field_value(fd, t, c, page, catalogs)
        if fixed and fv.value is not None:
            fv.notes.append(f"Leído «{readings[len(fvs)][0].strip()}»: en un código de operación la «S» es un 5")
        fvs.append((fv, t))
    first = fvs[0][0]
    if first.status == Status.CONTRADICTORIO:
        return first  # p. ej. corrección a mano en el peso: no se decide por consenso
    valid = [(f, t) for f, t in fvs if f.value is not None and f.status in (Status.OK, Status.DUDOSO)]
    if not valid:
        return first
    groups: list[list[tuple[FieldValue, str]]] = []
    for item in valid:
        for g in groups:
            if _same(g[0][0].value, item[0].value):
                g.append(item)
                break
        else:
            groups.append([item])
    groups.sort(key=lambda g: (len(g), max(f.confidence for f, _ in g)), reverse=True)
    best = groups[0]
    if len(best) >= 2 and (len(groups) == 1 or len(best) > len(groups[1])):
        f, t = max(best, key=lambda x: x[0].confidence)
        # Estado sin contar la confianza: si solo era «confianza baja», queda confirmado.
        clean = _field_value(fd, t, 1.0, page, catalogs)
        out = FieldValue(f.value, f.raw_text or text, max(x[0].confidence for x in best), Source.OCR, page,
                         status=clean.status if clean.value is not None else f.status,
                         notes=[n for n in f.notes if not n.startswith("Confianza")]
                         + [f"Confirmado: {len(best)} de {len(readings)} lecturas coinciden"])
        if len(groups) > 1:
            out.flag(Status.DUDOSO, "Otra lectura distinta: " + ", ".join(t for g in groups[1:] for _, t in g))
        return out
    if len(groups) > 1:
        f = best[0][0]
        f = FieldValue(f.value, f.raw_text, f.confidence, f.source, page, status=Status.DUDOSO,
                       notes=list(f.notes) + ["Lecturas distintas: " + " / ".join(t for g in groups for _, t in g)])
        return f
    return best[0][0]


def _ticket_and_stamp(img: np.ndarray, pattern: str, page: int) -> tuple[FieldValue, FieldValue]:
    """Sello (texto) y ticket (número solo en su línea, separado del texto del sello)."""
    words = ocr_words(img, psm=11, scale=2.0)
    alpha = [w for w in words if sum(c.isalpha() for c in w["text"]) >= 4]
    stamp_text = " ".join(w["text"] for w in words if sum(c.isalnum() for c in w["text"]) >= 2)
    if len(alpha) >= 2:
        conf = float(np.mean([w["conf"] for w in alpha]))
        stamp = FieldValue(stamp_text, stamp_text, conf, Source.STAMP, page, status=Status.OK,
                           notes=["Sello detectado bajo el formulario"])
    else:
        stamp = FieldValue.missing("No se detecta sello bajo el formulario")

    # El ticket es el número aislado situado DEBAJO de todo el texto del sello (los
    # números del sello —teléfono, CP— quedan dentro o a la altura del sello).
    stamp_bottom = max((a["y"] + a["h"] for a in alpha), default=-1.0)
    cands = []
    for w in words:
        t = w["text"].strip(".,;:")
        if not re.fullmatch(pattern, t):
            continue
        if alpha and w["y"] + w["h"] / 2 <= stamp_bottom:
            continue  # dentro del sello (CP, teléfono…)
        band = (w["y"] - w["h"] * 0.5, w["y"] + w["h"] * 1.5)
        if any(a is not w and band[0] <= a["y"] + a["h"] / 2 <= band[1] for a in alpha):
            continue  # en una línea con texto
        cands.append((t, w["conf"], w))
    if len(cands) == 1:
        t, c, w = cands[0]
        notes = ["Número aislado bajo el sello (báscula del vertedero)"]
        st = Status.OK if c >= MIN_CONF else Status.DUDOSO
        # Segunda lectura del recorte de la palabra (una línea, ×2): en las pruebas con
        # documentos reales acierta también cuando la primera falla una cifra.
        m = max(w["h"], 8)
        y0, y1 = int(max(w["y"] - m, 0)), int(min(w["y"] + w["h"] + m, img.shape[0]))
        x0, x1 = int(max(w["x"] - m, 0)), int(min(w["x"] + w["w"] + m, img.shape[1]))
        t2, c2 = ocr_short(img[y0:y1, x0:x1], scale=2.0, tight=False, blur=False)
        t2 = t2.replace(" ", "").strip(".,;:")
        if t2 == t:
            c = max(c, c2)
            st = Status.OK if c >= MIN_CONF else Status.DUDOSO
            notes.append("Confirmado con una segunda lectura")
        elif re.fullmatch(pattern, t2 or ""):
            st = Status.DUDOSO
            notes.append(f"Dos lecturas distintas: {t2} (se propone) / {t}: comprobar en el papel")
            t, c = t2, min(c, c2)
        if st == Status.DUDOSO and len(notes) == 1:
            notes.append(f"Confianza de lectura baja ({c:.0%})")
        ticket = FieldValue(t, t, c, Source.STAMP, page, status=st, notes=notes)
    elif cands:
        ticket = FieldValue(None, " / ".join(t for t, _, _ in cands), 0.0, Source.STAMP, page,
                            status=Status.CONTRADICTORIO,
                            notes=[f"Varios números candidatos a ticket: {', '.join(t for t, _, _ in cands)}"])
    else:
        ticket = FieldValue.missing("No se encontró el número de báscula junto al sello")
    return stamp, ticket


def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


def extract_with_template(gray: np.ndarray, fmt: FormatDef, catalogs: dict | None = None,
                          page: int = 1) -> ExtractedDocument:
    tpl = fmt.template
    if not tpl:
        raise ValueError(f"El formato {fmt.id} no tiene plantilla")
    l, t, r, b = tpl["marco_referencia"]
    ref = Frame(l, r, t, b, 0.0)
    gray, frame = find_frame(gray)  # FrameNotFound si no se reconoce el formulario
    if tpl.get("lineas_referencia"):
        frame = fit_lines(gray, frame, ref, tpl["lineas_referencia"])
    doc = ExtractedDocument(format_id=fmt.id, format_score=1.0, pages=[page])
    doc.warnings.append(f"Plantilla aplicada (enderezado {frame.angle_deg:+.2f}°)")

    for key, z in tpl.get("zonas", {}).items():
        img = crop(gray, frame, z["caja"], ref)
        text, conf = ocr_zone(img)
        fv = _field_value(fmt.fields[key], text, conf, page, catalogs)
        if fmt.fields[key].type in CONSENSUS_READINGS:
            fv = _consensus(fmt.fields[key], img, text, conf, page, catalogs)
        doc.fields[key] = fv

    # Casillas: se elige la marcada y se leen los campos de su bloque.
    for key, options in tpl.get("casillas", {}).items():
        scores = [checkbox_score(crop(gray, frame, o["casilla"], ref)) for o in options]
        idx, why = choose_checkbox(scores)
        block_fields = [f for f in fmt.fields.values() if f.block == key]
        if idx is None:
            doc.fields[key] = FieldValue(None, f"puntuaciones {[round(s, 2) for s in scores]}", 0.0,
                                         Source.CHECKBOX, page,
                                         status=Status.CONTRADICTORIO if "Varias" in why else Status.PENDIENTE,
                                         notes=[why])
            for f in block_fields:
                doc.fields[f.key] = FieldValue.missing(f"Depende de la casilla: {why}")
            continue
        bimg = crop(gray, frame, options[idx]["bloque"], ref)
        text, conf = ocr_zone(bimg)
        lines = ocr_lines(bimg)
        for f in block_fields:
            val = FieldValue.missing("Etiqueta no encontrada en el bloque marcado")
            for ln, lconf in lines:
                hits = _find_hits(norm_keep(ln), block_fields, None)
                for j, h in enumerate(hits):
                    if h.field.key != f.key:
                        continue
                    end = hits[j + 1].start if j + 1 < len(hits) else len(ln)
                    val = _field_value(f, ln[h.start:end], lconf, page, catalogs)
                    break
                if val.value is not None:
                    break
            doc.fields[f.key] = val
        name = doc.fields.get("destino_nombre", FieldValue.missing()).value
        doc.fields[key] = FieldValue(name or f"opción {idx + 1}", text, conf, Source.CHECKBOX, page,
                                     status=Status.OK if name else Status.DUDOSO,
                                     notes=[f"Casilla {idx + 1} de {len(options)} marcada "
                                            f"(puntuaciones {[round(s, 2) for s in scores]})"])

    # Zonas que deben estar vacías (p. ej. filas 2–10 de la tabla de residuos).
    for key, z in tpl.get("vacias", {}).items():
        words = ocr_words(crop(gray, frame, z["caja"], ref))
        tokens = [w["text"] for w in words if w["conf"] >= 0.70 and sum(c.isalnum() for c in w["text"]) >= 3]
        if tokens:
            doc.warnings.append(f"Hay texto en '{key}' ({' '.join(tokens)[:60]}): ¿más de un residuo en el DI?")

    # Sello y ticket.
    if "sello" in tpl:
        tk = fmt.fields.get("numero_ticket")
        stamp, ticket = _ticket_and_stamp(crop(gray, frame, tpl["sello"]["caja"], ref),
                                          (tk.pattern if tk and tk.pattern else r"\d{4,10}"), page)
        doc.fields["sello_texto"] = stamp
        doc.fields["numero_ticket"] = ticket

    for f in fmt.fields.values():
        doc.fields.setdefault(f.key, FieldValue.missing("Sin zona en la plantilla"))

    _cross_checks(doc, fmt)
    apply_rules(doc, fmt)
    return doc


def _cross_checks(doc: ExtractedDocument, fmt: FormatDef) -> None:
    f = doc.fields
    # 1) Coherencia destino marcado ↔ sello del vertedero.
    if fmt.rules.get("coherencia_destino_sello") and f.get("sello_texto") and f["sello_texto"].value:
        stamp = f["sello_texto"].value
        refs = [x for x in (f.get("destino_nombre", FieldValue()).value,) if x]
        email = f.get("destino_email", FieldValue()).value or ""
        dom = re.search(r"[@f]([a-z0-9\-]+)\.(?:com|es|net|org)", email.lower())
        if dom:
            refs.append(dom.group(1))
        best = 0.0
        for ref in refs:
            rn = norm(ref)
            if rn and rn in norm(stamp):
                best = 1.0
            words = [w for w in rn.split() if len(w) >= 4]
            if words:
                hit = sum(any(_similar(w, sw) >= 0.8 for sw in norm(stamp).split()) for w in words) / len(words)
                best = max(best, hit)
        dest = f.get("destino_marcado")
        if refs and dest is not None:
            if best >= 0.5:
                dest.notes.append("El sello coincide con la instalación marcada")
            else:
                dest.flag(Status.CONTRADICTORIO, "El sello no parece corresponder a la instalación marcada")
    # 2) El DI empieza por el NIMA del operador y contiene el año del traslado.
    if fmt.rules.get("di_empieza_por_nima_operador"):
        di, nima, fecha = f.get("di"), f.get("operador_nima"), f.get("fecha_traslado")
        if di and di.value and nima and nima.value:
            if not str(di.value).startswith(str(nima.value)):
                di.flag(Status.DUDOSO, "El DI no empieza por el NIMA del operador")
            elif fecha and fecha.value and str(di.value)[10:14] != str(fecha.value.year):
                di.flag(Status.DUDOSO, "El año del DI no coincide con la fecha de traslado")
            else:
                _confirm(di, "Estructura verificada: NIMA del operador + año + secuencia")
    # 3b) Fecha de entrega igual a la de traslado (lo habitual): se confirman mutuamente.
    e, a0 = f.get("fecha_entrega"), f.get("fecha_traslado")
    if e and a0 and e.value and a0.value and e.value == a0.value:
        _confirm(e, "Coincide con la fecha de traslado")
    # 3) Fecha de traslado de cabecera = fecha de inicio del pie.
    a, b = f.get("fecha_traslado"), f.get("fecha_inicio_traslado")
    if a and b and a.value and b.value and a.value == b.value:
        _confirm(a, "Coincide con la fecha de inicio del pie del documento")
    elif a and b and a.value and b.value and a.value != b.value:
        a.flag(Status.CONTRADICTORIO, f"La fecha de inicio del pie es {b.value:%d/%m/%Y}")
    elif a and b and a.value is None and b.value is not None:
        f["fecha_traslado"] = FieldValue(b.value, b.raw_text, b.confidence, b.source, b.page, status=Status.DUDOSO,
                                         notes=["Tomada de «Fecha inicio de traslado» (la de cabecera no se leyó)"])


def _confirm(fv: FieldValue, why: str) -> None:
    """Una comprobación cruzada superada confirma un valor marcado solo por baja confianza."""
    fv.notes.append(why)
    if fv.status == Status.DUDOSO and all("Confianza" in n or n == why for n in fv.notes):
        fv.status = Status.OK
