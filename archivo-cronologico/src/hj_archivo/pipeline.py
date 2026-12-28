"""Procesamiento completo de un archivo escaneado: páginas → documentos → campos.

1. Se leen todas las páginas (texto del PDF u OCR, orientación, QR).
2. Separación de documentos: una página en la que se detecta un formato abre un
   documento nuevo; una página sin formato reconocible se une al documento anterior
   como continuación (o forma un documento «sin formato» que va a revisión).
3. Extracción: por plantilla de zonas si el formato la tiene y el marco del formulario
   se localiza; si no, por etiquetas sobre el texto. Siempre se registra el método.
"""
from __future__ import annotations

import logging
from pathlib import Path

from .catalogs import load_catalogs
from .extraction import extract_fields
from .formats import FormatDef, detect_format, load_formats
from .models import ExtractedDocument, FieldValue, Source, Status
from .reader import PageResult, read_document, sha256_file
from .template import FrameNotFound
from .template_extract import extract_with_template

log = logging.getLogger(__name__)


def split_documents(pages: list[PageResult], formats: list[FormatDef]) -> list[tuple[FormatDef | None, float, list[PageResult]]]:
    groups: list[tuple[FormatDef | None, float, list[PageResult]]] = []
    for pg in pages:
        text = "\n".join(ln.text for ln in pg.lines)
        det = detect_format(text, formats)
        if det.format is not None or not groups:
            groups.append((det.format, det.score, [pg]))
        else:
            groups[-1][2].append(pg)  # continuación del documento anterior
    return groups


def extract_group(fmt: FormatDef | None, score: float, pages: list[PageResult], catalogs: dict) -> ExtractedDocument:
    if fmt is None:
        doc = ExtractedDocument(format_id=None, format_score=score, pages=[p.page for p in pages])
        doc.warnings.append("Formato no reconocido: revisión manual completa")
        return doc
    doc = None
    fallback_reason = "sin plantilla"
    if fmt.template and pages[0].image is not None:
        try:
            doc = extract_with_template(pages[0].image, fmt, catalogs, page=pages[0].page)
            doc.format_score = score
        except FrameNotFound as e:
            log.info("Plantilla no aplicable: %s", e)
            doc = None
            fallback_reason = str(e)
    if doc is None:
        lines = [ln for p in pages for ln in p.lines]
        doc = extract_fields(lines, fmt, catalogs)
        doc.format_score = score
        if fmt.template:
            doc.warnings.append(f"Lectura por etiquetas (respaldo): {fallback_reason}")
    if len(pages) > 1:
        doc.pages = [p.page for p in pages]
        doc.warnings.append(f"Documento de {len(pages)} páginas: revisar las páginas de continuación")
    qrs = [q for p in pages for q in p.qr]
    if qrs:
        doc.fields["qr"] = FieldValue(qrs[0], qrs[0], 1.0, Source.QR, pages[0].page, status=Status.OK,
                                      notes=["Contenido del QR (identificador único del DI; no se abre el enlace)"])
        if len(set(qrs)) > 1:
            doc.warnings.append("Varios códigos QR distintos en el mismo documento")
    else:
        doc.fields["qr"] = FieldValue.missing("QR no leído")
    return doc


def process_file(path: str | Path, formats: list[FormatDef] | None = None,
                 catalogs: dict | None = None) -> list[ExtractedDocument]:
    path = Path(path)
    formats = formats or load_formats()
    catalogs = catalogs or load_catalogs()
    digest = sha256_file(path)
    pages = read_document(path)
    docs = []
    for fmt, score, group in split_documents(pages, formats):
        doc = extract_group(fmt, score, group, catalogs)
        doc.source_file = str(path)
        doc.file_sha256 = digest
        docs.append(doc)
    return docs
