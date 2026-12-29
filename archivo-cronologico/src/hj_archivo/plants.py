"""Plantas de destino habilitadas (``config/plantas.yaml``) y su reconocimiento en un DI.

La planta se identifica con varias pruebas independientes (CIF, NIMA, nombre, dominio
del correo, texto del sello). Si apuntan a plantas distintas se marca como
contradictorio; si la planta no está activa, el registro se bloquea con un aviso claro.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

import yaml

from .formats import CONFIG_DIR
from .masters import nif_key
from .models import ExtractedDocument
from .text import norm


@dataclass
class Plant:
    id: str
    active: bool
    columns: dict[str, str | None]
    nif: str | None = None
    nima: str | None = None
    names: list[str] = field(default_factory=list)
    domain: str | None = None


@dataclass
class PlantMatch:
    plant: Plant | None
    evidence: list[str]
    conflicts: list[str]


@lru_cache(maxsize=4)
def _load(path: str) -> tuple[Plant, ...]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    out = []
    for p in data.get("plantas", []):
        r = p.get("reconocer", {}) or {}
        cols = p.get("columnas", {}) or {}
        if set(cols) - set("QRS"):
            raise ValueError(f"Planta {p.get('id')}: columnas no válidas {sorted(set(cols) - set('QRS'))}")
        out.append(Plant(p["id"], bool(p.get("activa", False)), {c: cols.get(c) for c in "QRS"},
                         nif_key(r.get("nif")) or None, str(r["nima"]) if r.get("nima") else None,
                         list(r.get("nombres", [])), (r.get("dominio_correo") or "").lower() or None))
    ids = [p.id for p in out]
    if len(ids) != len(set(ids)):
        raise ValueError("Hay plantas con el mismo id")
    return tuple(out)


def load_plants(path: Path | None = None) -> tuple[Plant, ...]:
    return _load(str(path or CONFIG_DIR / "plantas.yaml"))


def _val(doc: ExtractedDocument, key: str) -> str | None:
    f = doc.fields.get(key)
    return None if f is None or f.value is None else str(f.value)


def _name_hit(text: str, names: list[str]) -> bool:
    t = norm(text)
    for n in names:
        nn = norm(n)
        if nn and (nn in t or SequenceMatcher(None, nn, t[: len(nn) + 6]).ratio() >= 0.8):
            return True
    return False


def match_plant(doc: ExtractedDocument, plants: tuple[Plant, ...] | None = None) -> PlantMatch:
    plants = plants if plants is not None else load_plants()
    votes: dict[str, list[str]] = {}
    nif = nif_key(_val(doc, "destino_nif"))
    nima = re.sub(r"\D", "", _val(doc, "destino_nima") or "")
    name = _val(doc, "destino_nombre") or _val(doc, "destino_marcado") or ""
    # Texto completo de la casilla marcada: el nombre se ve aunque la etiqueta
    # «Razón social» salga mal leída.
    box = (doc.fields.get("destino_marcado").raw_text or "") if doc.fields.get("destino_marcado") else ""
    email = re.sub(r"\s", "", (_val(doc, "destino_email") or "").lower())
    stamp = _val(doc, "sello_texto") or ""
    for p in plants:
        ev = []
        if nif and p.nif and nif == p.nif:
            ev.append(f"CIF {nif}")
        if nima and p.nima and nima == p.nima:
            ev.append(f"NIMA {nima}")
        if name and p.names and _name_hit(name, p.names):
            ev.append(f"nombre «{name}»")
        elif box and p.names and any(norm(n) in norm(box) for n in p.names):
            ev.append("nombre en la casilla marcada")
        if email and p.domain and email.endswith(p.domain):
            ev.append(f"correo {email}")
        if stamp and p.names and any(norm(n) in norm(stamp) for n in p.names):
            ev.append("sello")
        if ev:
            votes[p.id] = ev
    conflicts = []
    if not votes:
        return PlantMatch(None, [], [])
    if len(votes) > 1:
        conflicts = [f"{pid}: {', '.join(ev)}" for pid, ev in votes.items()]
    best = max(votes, key=lambda k: len(votes[k]))
    return PlantMatch(next(p for p in plants if p.id == best), votes[best], conflicts)
