"""Lectura por zonas para formularios de maquetación fija (plantillas).

Un formulario impreso siempre por el mismo programa (p. ej. la Carta de Porte de
Hermanos Jiménez) se lee mejor recortando cada campo que con OCR de página completa:
las tablas y columnas confunden al OCR general.

Proceso:
1. Se localizan los bordes verticales izquierdo y derecho de las tablas del
   formulario; su inclinación da el ángulo exacto para enderezar.
2. Tras enderezar, esos bordes y sus extremos definen el «marco» del formulario.
3. Cada zona se define en coordenadas relativas al marco (0..1), de modo que la
   plantilla tolera desplazamientos y cambios de escala del escáner.
4. Cada zona se lee con el método que le corresponde: OCR de línea, casilla marcada
   (densidad de tinta), QR o región de sello.

Si no se encuentra el marco, la plantilla no se aplica y el documento pasa a
revisión: nunca se leen zonas sobre una imagen mal alineada.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import cv2

import numpy as np

log = logging.getLogger(__name__)


@dataclass
class Frame:
    left: float
    right: float
    top: float
    bottom: float
    angle_deg: float

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.bottom - self.top

    def map_ref(self, box, ref: "Frame") -> tuple[int, int, int, int]:
        """Caja en píxeles de la imagen de referencia → píxeles de esta imagen."""
        sx, sy = self.width / ref.width, self.height / ref.height
        x0, y0, x1, y1 = box
        return (int(round(self.left + (x0 - ref.left) * sx)), int(round(self.top + (y0 - ref.top) * sy)),
                int(round(self.left + (x1 - ref.left) * sx)), int(round(self.top + (y1 - ref.top) * sy)))

    def to_px(self, box: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
        """Caja relativa (x0, y0, x1, y1) en 0..1 → píxeles (x0, y0, x1, y1)."""
        x0, y0, x1, y1 = box
        return (int(round(self.left + x0 * self.width)), int(round(self.top + y0 * self.height)),
                int(round(self.left + x1 * self.width)), int(round(self.top + y1 * self.height)))


class FrameNotFound(RuntimeError):
    pass


def binarize(gray: np.ndarray) -> np.ndarray:
    """Tinta = 255. Otsu funciona tanto en escaneos 1 bit como en gris."""
    return cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]


def _vertical_segments(bw: np.ndarray, min_len: int) -> list[tuple[float, float, float, float]]:
    ver = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, min_len)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(ver)
    segs = []
    for i in range(1, n):
        x, y, w, h, _ = st[i]
        if h < min_len or w > 12:
            continue
        ys, xs = np.nonzero(lab[y:y + h, x:x + w] == i)
        top_x = xs[ys == ys.min()].mean() + x
        bot_x = xs[ys == ys.max()].mean() + x
        segs.append((float(top_x), float(y), float(bot_x), float(y + h)))
    return segs


def _border(segs, lo: float, hi: float, tol: float = 20.0):
    """Segmentos del borde: los alineados con el segmento más largo de la franja.

    Así se descartan trazos verticales de logotipos o letras grandes."""
    cand = [s for s in segs if lo <= (s[0] + s[2]) / 2 <= hi]
    if not cand:
        return []
    ref = max(cand, key=lambda s: s[3] - s[1])
    rx = (ref[0] + ref[2]) / 2
    # La tolerancia admite la inclinación antes de enderezar (≈ 1° en toda la altura).
    return [s for s in cand if abs((s[0] + s[2]) / 2 - rx) <= tol + abs((s[1] + s[3]) / 2 - (ref[1] + ref[3]) / 2) * 0.02]


def find_frame(gray: np.ndarray, min_border_px: float = 0.25) -> tuple[np.ndarray, Frame]:
    """Endereza la imagen y devuelve (imagen_enderezada, marco).

    ``min_border_px``: fracción mínima de la altura que deben cubrir los segmentos de
    cada borde para considerar fiable el marco.
    """
    h, w = gray.shape
    bw = binarize(gray)
    segs = _vertical_segments(bw, max(40, h // 40))
    left = _border(segs, 0, 0.15 * w)
    right = _border(segs, 0.80 * w, 0.995 * w)  # se descarta el borde físico de la hoja
    cover = lambda ss: sum(s[3] - s[1] for s in ss) / h  # noqa: E731
    if cover(left) < min_border_px or cover(right) < min_border_px:
        raise FrameNotFound(f"Bordes del formulario no encontrados (izq. {cover(left):.0%}, der. {cover(right):.0%})")

    # Pendiente x = a·y + b ajustada con los extremos de los segmentos de ambos bordes.
    slopes = []
    for ss in (left, right):
        ys = np.array([v for s in ss for v in (s[1], s[3])])
        xs = np.array([v for s in ss for v in (s[0], s[2])])
        if np.ptp(ys) > h * 0.2:
            slopes.append(np.polyfit(ys, xs, 1)[0])
    angle = float(np.degrees(np.arctan(np.mean(slopes)))) if slopes else 0.0
    if abs(angle) > 0.05:
        m = cv2.getRotationMatrix2D((w / 2, h / 2), -angle, 1.0)
        gray = cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)
        bw = binarize(gray)
        segs = _vertical_segments(bw, max(40, h // 40))
        left = _border(segs, 0, 0.15 * w)
        right = _border(segs, 0.80 * w, 0.995 * w)
        if not left or not right:
            raise FrameNotFound("Bordes perdidos tras enderezar")
    lx = float(np.median([(s[0] + s[2]) / 2 for s in left]))
    rx = float(np.median([(s[0] + s[2]) / 2 for s in right]))
    # Altura del marco: solo el borde izquierdo (continuo de la primera a la última
    # tabla); el derecho incluye cajas de cabecera que no siempre se detectan.
    top = float(min(s[1] for s in left))
    bottom = float(max(s[3] for s in left))
    return gray, Frame(lx, rx, top, bottom, angle)


def _horizontal_lines(bw: np.ndarray, lx: float, rx: float, min_fill: float = 0.25) -> list[float]:
    """Alturas de las líneas horizontales de tabla dentro del marco (de lado a lado
    de al menos ``min_fill`` del ancho, sumando los trozos de una misma fila)."""
    width = rx - lx
    hor = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(20, int(width * 0.08)), 1)))
    hor = cv2.morphologyEx(hor, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (25, 3)))
    rows = (hor[:, int(max(lx, 0)):int(rx)] > 0).mean(axis=1)
    groups: list[list[int]] = []
    for y in np.where(rows > min_fill)[0]:
        if groups and y - groups[-1][-1] <= 4:
            groups[-1].append(int(y))
        else:
            groups.append([int(y)])
    return [float(np.mean(g)) for g in groups]


def fit_lines(gray: np.ndarray, frame: Frame, ref: Frame, ref_lines: list[float],
              min_match: float = 0.6) -> Frame:
    """Ajusta la altura del marco haciendo coincidir las líneas de tabla del escaneo con
    las de la plantilla (``ref_lines``, en píxeles de referencia).

    Corrige marcos con el borde superior o inferior mal detectado (trozos del borde
    izquierdo perdidos en el escaneo). Si no hay coincidencia suficiente se deja el
    marco como estaba.
    """
    bw = binarize(gray)
    ys = _horizontal_lines(bw, frame.left, frame.right)
    if not ys or not ref_lines:
        return frame
    s0 = (frame.right - frame.left) / (ref.right - ref.left)
    tol = 6.0 * s0
    best = (0, 0.0, frame.top, s0)
    for s in np.arange(s0 * 0.97, s0 * 1.03, s0 * 0.002):
        for y in ys:
            for r in ref_lines:
                top = y - (r - ref.top) * s
                hits = 0
                err = 0.0
                for rr in ref_lines:
                    yy = top + (rr - ref.top) * s
                    d = min(abs(yy - q) for q in ys)
                    if d <= tol:
                        hits += 1
                        err += d
                if (hits, -err) > (best[0], -best[1]):
                    best = (hits, err, top, s)
    hits, _, top, s = best
    if hits < min_match * len(ref_lines):
        return frame
    return Frame(frame.left, frame.right, float(top), float(top + (ref.bottom - ref.top) * s), frame.angle_deg)


# ------------------------------------------------------------------ lectura de zonas
def crop(gray: np.ndarray, frame: Frame, box, ref: Frame | None = None) -> np.ndarray:
    x0, y0, x1, y1 = frame.map_ref(box, ref) if ref else frame.to_px(box)
    h, w = gray.shape
    return gray[max(0, y0):min(h, y1), max(0, x0):min(w, x1)]


def remove_lines(img: np.ndarray) -> np.ndarray:
    """Borra las líneas de tabla (horizontales y verticales) de un recorte."""
    h, w = img.shape
    bw = binarize(img) if img.std() > 1 else (img < 128).astype(np.uint8) * 255
    lines = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, w // 4), 1)))
    lines |= cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(15, int(h * 0.7)))))
    out = img.copy()
    out[cv2.dilate(lines, np.ones((3, 3), np.uint8)) > 0] = 255
    return out


def ink_ratio(img: np.ndarray) -> float:
    """Proporción de píxeles con tinta, sin contar líneas de tabla."""
    if img.size == 0:
        return 0.0
    return float((remove_lines(img) < 128).mean())


def checkbox_score(img: np.ndarray) -> float:
    """Tinta en el interior de la casilla impresa (0..1).

    Se localiza el cuadrado impreso (contorno casi cuadrado) dentro del recorte y se
    mide solo su interior, para que el propio contorno no cuente como marca.
    """
    if img.size == 0:
        return 0.0
    h, w = img.shape
    bw = (img < 128).astype(np.uint8) * 255
    cnts, _ = cv2.findContours(bw, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for c in cnts:
        x, y, cw, ch = cv2.boundingRect(c)
        if 0.35 * min(h, w) <= cw <= 0.95 * w and 0.35 * min(h, w) <= ch <= 0.95 * h and 0.75 <= cw / ch <= 1.33:
            if best is None or cw * ch > best[2] * best[3]:
                best = (x, y, cw, ch)
    if best is None:  # sin cuadrado reconocible: interior aproximado del recorte
        m = int(min(h, w) * 0.25)
        inner = img[m:h - m, m:w - m]
    else:
        x, y, cw, ch = best
        m = max(2, int(min(cw, ch) * 0.18))
        inner = img[y + m:y + ch - m, x + m:x + cw - m]
    return float((inner < 128).mean()) if inner.size else 0.0


def choose_checkbox(scores: list[float], min_score: float = 0.06, min_margin: float = 0.05) -> tuple[int | None, str]:
    """Índice de la casilla marcada, o None con el motivo si no hay una clara."""
    if not scores:
        return None, "Sin casillas"
    order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    top = scores[order[0]]
    second = scores[order[1]] if len(order) > 1 else 0.0
    if top < min_score:
        return None, "Ninguna casilla marcada"
    if top - second < min_margin:
        return None, "Varias casillas parecen marcadas"
    return order[0], "ok"


def _prep_for_ocr(img: np.ndarray, scale: float) -> np.ndarray:
    img = remove_lines(img)
    if scale != 1:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        img = cv2.GaussianBlur(img, (3, 3), 0)  # suaviza los bordes de escaneos de 1 bit
    return cv2.copyMakeBorder(img, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=255)


def ocr_words(img: np.ndarray, psm: int = 6, lang: str = "spa", scale: float = 3.0) -> list[dict]:
    """Palabras con caja (en coordenadas del recorte original) y confianza."""
    import pytesseract

    if img.size == 0:
        return []
    d = pytesseract.image_to_data(_prep_for_ocr(img, scale), lang=lang, config=f"--psm {psm}",
                                  output_type=pytesseract.Output.DICT)
    out = []
    for i, t in enumerate(d["text"]):
        if not t.strip():
            continue
        out.append({"text": t, "conf": float(d["conf"][i]) / 100,
                    "x": (d["left"][i] - 30) / scale, "y": (d["top"][i] - 30) / scale,
                    "w": d["width"][i] / scale, "h": d["height"][i] / scale,
                    "line": (d["block_num"][i], d["par_num"][i], d["line_num"][i])})
    return out


def tight_text_crop(img: np.ndarray, pad: int = 6) -> np.ndarray:
    """Recorta al bloque de texto: descarta bordes de celda, restos de líneas y puntos.

    Se binariza (Otsu), se eliminan los componentes que tocan el borde o son líneas
    (muy anchos o muy bajos) y se recorta a la caja de los componentes restantes con
    altura de letra.
    """
    if img.size == 0:
        return img
    g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, b = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    n, _, st, _ = cv2.connectedComponentsWithStats(b, connectivity=8)
    H, W = b.shape
    keep = []
    for x, y, w, h, area in st[1:]:
        if x <= 1 or y <= 1 or x + w >= W - 1 or y + h >= H - 1:
            continue
        if h < H * 0.18 or w > W * 0.6 or area < 12:
            continue
        keep.append((x, y, w, h))
    if not keep:
        return img
    hmax = max(h for _, _, _, h in keep)
    keep = [k for k in keep if k[3] >= hmax * 0.45]
    x0 = max(min(k[0] for k in keep) - pad, 0)
    y0 = max(min(k[1] for k in keep) - pad, 0)
    x1 = min(max(k[0] + k[2] for k in keep) + pad, W)
    y1 = min(max(k[1] + k[3] for k in keep) + pad, H)
    return g[y0:y1, x0:x1]


def ocr_short(img: np.ndarray, scale: float = 4.0, lang: str = "spa", tight: bool = True,
              blur: bool = True) -> tuple[str, float]:
    """Segunda lectura de un texto corto (código, número aislado), como una sola línea.

    Valores comprobados con documentos reales: códigos de operación (R5) → recorte al
    texto, ×4 y suavizado; ticket de báscula → recorte de la palabra, ×2 sin suavizar.
    """
    import pytesseract

    if tight:
        img = tight_text_crop(img)
    if img.size == 0:
        return "", 0.0
    big = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC) if scale != 1 else img
    if blur:
        big = cv2.GaussianBlur(big, (3, 3), 0)
    big = cv2.copyMakeBorder(big, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255)
    d = pytesseract.image_to_data(big, lang=lang, config="--psm 7", output_type=pytesseract.Output.DICT)
    ws = [(t, float(c) / 100) for t, c in zip(d["text"], d["conf"]) if t.strip()]
    if not ws:
        return "", 0.0
    return " ".join(t for t, _ in ws), min(c for _, c in ws)


_DIGIT_LOOKALIKE = str.maketrans({"S": "5", "s": "5", "O": "0", "o": "0", "I": "1", "l": "1", "|": "1", "B": "8"})


def fix_code(text: str) -> tuple[str, bool]:
    """«RS» → «R5», «D1O» → «D10»: solo en el patrón de un código de operación."""
    t = text.strip().replace(" ", "")
    m = re.fullmatch(r"([RDrd])([0-9SsOoIl|B]{1,2})", t)
    if not m:
        return text, False
    fixed = m.group(1).upper() + m.group(2).translate(_DIGIT_LOOKALIKE)
    return fixed, fixed != t


def ocr_zone(img: np.ndarray, psm: int = 6, lang: str = "spa", scale: float = 3.0) -> tuple[str, float]:
    """OCR de una zona; devuelve (texto por líneas, confianza media 0..1)."""
    words = ocr_words(img, psm, lang, scale)
    if not words:
        return "", 0.0
    lines: dict[tuple, list[str]] = {}
    for w_ in words:
        lines.setdefault(w_["line"], []).append(w_["text"])
    text = "\n".join(" ".join(ws) for _, ws in sorted(lines.items()))
    confs = [w_["conf"] for w_ in words if w_["conf"] >= 0]
    return text, (sum(confs) / len(confs)) if confs else 0.0


def ocr_lines(img: np.ndarray, psm: int = 6, lang: str = "spa", scale: float = 3.0) -> list[tuple[str, float]]:
    """Líneas de texto de una zona con la confianza media de cada línea."""
    lines: dict[tuple, list[dict]] = {}
    for w_ in ocr_words(img, psm, lang, scale):
        lines.setdefault(w_["line"], []).append(w_)
    out = []
    for _, ws in sorted(lines.items()):
        confs = [w_["conf"] for w_ in ws if w_["conf"] >= 0]
        out.append((" ".join(w_["text"] for w_ in ws), (sum(confs) / len(confs)) if confs else 0.0))
    return out
