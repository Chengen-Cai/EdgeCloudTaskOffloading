"""One multipart codec for upload, fixed download and fixture replay."""
from dataclasses import asdict
from email.parser import BytesParser
from email.policy import default
import json
from .contracts import (VERSION, MAX_BATCH, MAX_META, MAX_FACES, Payload, FaceMetadata,
                        Grant, check, ident, uid)


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def envelope(cfg, epoch, kind, body):
    return {"type":kind, "version":VERSION, "sender":cfg.node, "sender_epoch":epoch,
            "message_id":uid(), "experiment_id":cfg.experiment_id, "body":body}


def headers(g, run, download=False):
    return {"X-Peer":g.receiver if download else g.source,
            "X-Epoch":g.receiver_epoch if download else g.source_epoch,
            "X-Grant-Key":g.grant_key, "X-Stage":g.stage, "X-Experiment-ID":run,
            "X-Protocol-Version":str(VERSION)}


def pack(grant, batch):
    boundary = "M0-" + uid()
    parts = []
    manifest = dict(version=VERSION, grant=asdict(grant), items=[])
    for transfer, data, p in batch:
        refs = []
        for raw in p.parts:
            if not raw:
                refs.append(None)
                continue
            name = "p" + str(len(parts))
            typ = "application/octet-stream" if p.stage == "S3" else (
                "image/png" if raw.startswith(b"\x89PNG") else "image/jpeg")
            refs.append(dict(name=name, size=len(raw), type=typ))
            parts.append((name, typ, raw))
        manifest["items"].append(dict(transfer_key=transfer, task=data,
                width=p.width, height=p.height, faces=[asdict(f) for f in p.faces], parts=refs))
    meta = dumps(manifest).encode()
    check(len(meta) <= MAX_META)
    out = bytearray()
    for name, typ, raw in [("manifest","application/json",meta), *parts]:
        out.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n'
                    f'Content-Type: {typ}\r\n\r\n').encode())
        out.extend(raw)
        out.extend(b"\r\n")
    out.extend(f"--{boundary}--\r\n".encode())
    return f"multipart/form-data; boundary={boundary}", bytes(out)


def unpack(content_type, raw, limit=MAX_BATCH):
    check(len(raw) <= limit + MAX_META + 131072 and len(content_type) < 180)
    check(content_type.startswith("multipart/form-data;") and "\n" not in content_type and "\r" not in content_type)
    msg = BytesParser(policy=default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii") + b"\r\nMIME-Version: 1.0\r\n\r\n" + raw)
    check(msg.is_multipart() and not msg.defects and not msg.epilogue)
    parts = {}
    for part in msg.iter_parts():
        name = ident(part.get_param("name",header="content-disposition"))
        check(name not in parts and not part.is_multipart() and not part.get_filename()
              and not part.defects and part.get("content-transfer-encoding","binary") == "binary")
        parts[name] = (part.get_content_type(), part.get_payload(decode=True))
        check(len(parts) <= 1 + 32 * MAX_FACES)
    typ, meta = parts.pop("manifest")
    check(typ == "application/json" and len(meta) <= MAX_META)
    m = json.loads(meta)
    g = Grant(**m["grant"])
    check(m["version"] == VERSION and len(m["items"]) <= g.count)
    batch, total = [], 0
    for item in m["items"]:
        check(len(item["faces"]) <= MAX_FACES and len(item["parts"]) <= MAX_FACES)
        blobs = []
        for ref in item["parts"]:
            if ref is None:
                blobs.append(b"")
                continue
            typ, blob = parts.pop(ref["name"])
            expected = "application/octet-stream" if g.stage == "S3" else (
                "image/png" if blob.startswith(b"\x89PNG") else "image/jpeg")
            check(typ == ref["type"] == expected and 0 < len(blob) == ref["size"])
            total += len(blob)
            blobs.append(blob)
        p = Payload(g.stage,item["width"],item["height"],
                    tuple(FaceMetadata(**f) for f in item["faces"]),tuple(blobs))
        batch.append((ident(item["transfer_key"]),item["task"],p))
    check(not parts and total <= min(limit, g.max_bytes))
    return g, batch
