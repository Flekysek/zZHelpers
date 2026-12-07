from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass
from typing import List
from xml.dom import minidom
from xml.parsers.expat import ExpatError

from .base64_tools import decode_base64_text

# DASTA vkládá přílohy jako <dsip:ktext encode="Base64" typ="text/xml">…</dsip:ktext>.
# Prefix i název elementu se mezi verzemi liší, proto se hledá podle atributu encode.
_B64_ELEMENT_RE = re.compile(
    r"<(?P<tag>[A-Za-z_][\w.:-]*)(?P<attrs>[^>]*?\bencode\s*=\s*[\"']base64[\"'][^>]*?)>"
    r"(?P<body>.*?)</(?P=tag)\s*>",
    re.DOTALL | re.IGNORECASE,
)
_TYP_RE = re.compile(r"\btyp\s*=\s*[\"'](?P<typ>[^\"']+)[\"']", re.IGNORECASE)


@dataclass(frozen=True)
class EmbeddedBlob:
    index: int
    tag: str
    typ: str | None
    data: bytes

    @property
    def is_xml(self) -> bool:
        return self.data.lstrip()[:5].lower().startswith(b"<?xml") or self.data.lstrip()[:1] == b"<"

    @property
    def suggested_ext(self) -> str:
        if self.is_xml:
            return "xml"
        if self.typ and "/" in self.typ:
            sub = self.typ.rsplit("/", 1)[1].strip().lower()
            if sub in ("pdf", "png", "jpeg", "html", "plain"):
                return "txt" if sub == "plain" else sub
        return "txt"


def decode_bytes_to_text(data: bytes) -> str:
    """Obsah DASTA souboru bývá UTF-8, starší exporty windows-1250."""
    for enc in ("utf-8-sig", "utf-8", "cp1250"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def find_embedded_base64(text: str) -> List[EmbeddedBlob]:
    if not text:
        raise ValueError("Chybí vstupní text.")

    blobs: List[EmbeddedBlob] = []
    for i, m in enumerate(_B64_ELEMENT_RE.finditer(text)):
        body = re.sub(r"\s+", "", m.group("body"))
        if not body:
            continue
        try:
            data = base64.b64decode(body, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError(f"Element <{m.group('tag')}> neobsahuje platný base64.") from None
        if not data:
            continue
        typ_m = _TYP_RE.search(m.group("attrs"))
        blobs.append(
            EmbeddedBlob(
                index=i,
                tag=m.group("tag"),
                typ=typ_m.group("typ").strip() if typ_m else None,
                data=data,
            )
        )
    return blobs


def extract_from_dasta(text: str) -> List[EmbeddedBlob]:
    """
    Najde base64 přílohy v DASTA obálce. Když žádný takový element není,
    zkusí celý vstup jako holý base64 — ať jde vložit i samotný řetězec.
    """
    blobs = find_embedded_base64(text)
    if blobs:
        return blobs

    res = decode_base64_text(text)
    return [EmbeddedBlob(index=0, tag="(holý base64)", typ=res.detected_mime, data=res.data)]


def pretty_xml(data: bytes) -> str:
    """
    Zalomí XML na čitelné řádky. Mění bílé znaky uvnitř elementů,
    takže výsledek je ke čtení a ručním úpravám, ne k dalšímu odeslání.
    """
    try:
        dom = minidom.parseString(data)
    except (ExpatError, ValueError):
        raise ValueError("Obsah není validní XML, naformátovat ho nelze.") from None

    out = dom.toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")
    return "\n".join(line for line in out.splitlines() if line.strip())
