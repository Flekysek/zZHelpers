from __future__ import annotations

import base64

from flask import Blueprint, Response, jsonify, request

from zzhelpers.dasta_tools import (
    EmbeddedBlob,
    decode_bytes_to_text,
    extract_from_dasta,
    pretty_xml,
)

bp = Blueprint("dasta", __name__)


def _blob_payload(blob: EmbeddedBlob, pretty: bool) -> dict:
    out = {
        "index": blob.index,
        "tag": blob.tag,
        "typ": blob.typ,
        "size": len(blob.data),
        "is_xml": blob.is_xml,
        "ext": blob.suggested_ext,
        "data_b64": base64.b64encode(blob.data).decode("ascii"),
        "text": None,
        "pretty": None,
        "pretty_error": None,
    }

    try:
        out["text"] = blob.data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            out["text"] = blob.data.decode("cp1250")
        except UnicodeDecodeError:
            out["text"] = None

    if pretty and blob.is_xml:
        try:
            out["pretty"] = pretty_xml(blob.data)
        except ValueError as e:
            out["pretty_error"] = str(e)

    return out


@bp.post("/api/dasta/extract")
def extract() -> Response:
    try:
        f = request.files.get("file")
        if not f or not f.readable():
            raise ValueError("Chybí soubor: file")
        raw = f.read()
        if not raw:
            raise ValueError("Soubor je prázdný.")

        pretty = (request.form.get("pretty") or "1").strip() not in ("0", "false", "")

        blobs = extract_from_dasta(decode_bytes_to_text(raw))
        return jsonify({"count": len(blobs), "blobs": [_blob_payload(b, pretty) for b in blobs]})
    except ValueError as e:
        return Response(str(e) or "Neplatné vstupy.", status=400, mimetype="text/plain; charset=utf-8")
    except Exception:
        return Response(
            "Neočekávaná chyba při hledání base64 v souboru.",
            status=500,
            mimetype="text/plain; charset=utf-8",
        )


@bp.post("/api/dasta/decode")
def decode() -> Response:
    try:
        payload = request.get_json(silent=True) or {}
        if not isinstance(payload, dict):
            raise ValueError("Neplatné JSON tělo požadavku.")

        text = str(payload.get("text") or "")
        if not text.strip():
            raise ValueError("Chybí vstupní text.")

        pretty = bool(payload.get("pretty", True))

        blobs = extract_from_dasta(text)
        return jsonify({"count": len(blobs), "blobs": [_blob_payload(b, pretty) for b in blobs]})
    except ValueError as e:
        return Response(str(e) or "Neplatné vstupy.", status=400, mimetype="text/plain; charset=utf-8")
    except Exception:
        return Response(
            "Neočekávaná chyba při dekódování.", status=500, mimetype="text/plain; charset=utf-8"
        )
