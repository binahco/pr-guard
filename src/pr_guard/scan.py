"""Qué es un hallazgo. Lo decide el código (secure-base), nunca el modelo."""

from __future__ import annotations

import hashlib

from gh_app import AddedBlock, PullChanges
from pydantic import BaseModel
from secure_base import Finding, detect

# Claves y secretos. Correo, teléfono, IP y tarjeta son datos personales: no entran aquí.
LABELS = {
    "aws_access_key": "clave de AWS",
    "github_token": "token de GitHub",
    "private_key": "clave privada",
    "llm_api_key": "clave de un modelo de IA",
    "google_api_key": "clave de Google",
    "slack_token": "token de Slack",
    "jwt": "token JWT",
    "url_userinfo": "contraseña dentro de una dirección",
    "bearer": "token de acceso",
    "assigned_secret": "contraseña o secreto asignado",
}
# Cuando dos detectores ven el mismo tramo, gana el que dice qué es.
_GENERIC = ("bearer", "assigned_secret")


class Hit(BaseModel):
    type: str
    path: str
    line: int
    commit: str | None = None  # None: está en el resultado del PR


def _secrets(text: str) -> list[Finding]:
    found = [f for f in detect(text) if f.type in LABELS]
    chosen: list[Finding] = []
    for f in sorted(found, key=lambda f: (f.type in _GENERIC, -f.length, f.offset)):
        if not any(f.offset < c.offset + c.length and c.offset < f.offset + f.length for c in chosen):
            chosen.append(f)
    return sorted(chosen, key=lambda f: f.offset)


def _scan_blocks(blocks: list[AddedBlock]):
    for block in blocks:
        for f in _secrets(block.text):
            value = block.text[f.offset : f.offset + f.length]
            # La huella solo sirve para no repetir; el valor no sale de esta función.
            digest = hashlib.sha256(value.encode()).hexdigest()
            yield (block.path, f.type, digest), f.type, block.path, block.start_line + f.line - 1


def scan(changes: PullChanges) -> list[Hit]:
    hits: list[Hit] = []
    seen: set[tuple] = set()
    for key, kind, path, line in _scan_blocks(changes.final):
        seen.add(key)
        hits.append(Hit(type=kind, path=path, line=line))
    for sha, blocks in changes.history.items():
        for key, kind, path, line in _scan_blocks(blocks):
            if key not in seen:
                seen.add(key)
                hits.append(Hit(type=kind, path=path, line=line, commit=sha[:7]))
    return hits
